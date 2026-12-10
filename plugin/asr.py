"""Whole-part transcription via the OpenAI Audio API."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import wave

import av
import httpx

import core
from frames import media_url_allowed
from vault import atomic_write, state_dir


MODEL = "gpt-4o-transcribe-diarize"
UPLOAD_LIMIT = 24_000_000


async def download(payload, target):
    if payload.get("is_drm") or payload.get("drm_tech_type"):
        raise core.BiliError("不支持受保护的播放源。")
    streams = (payload.get("dash") or {}).get("audio") or []
    for stream in sorted(streams, key=lambda s: s.get("bandwidth", 0)):
        url = stream.get("baseUrl") or stream.get("base_url") or ""
        if media_url_allowed(url):
            break
    else:
        raise core.BiliError("该分P没有可访问的普通 DASH 音轨。")
    async with httpx.AsyncClient(headers=core.HEADERS, timeout=30) as client:
        async with client.stream("GET", url) as response:
            response.raise_for_status()
            with target.open("wb") as f:
                async for chunk in response.aiter_bytes():
                    if f.tell() + len(chunk) > 256 * 1024**2:
                        raise core.BiliError("音轨超过 256 MiB 限额。")
                    f.write(chunk)


def convert(source, target):
    with av.open(str(source), options={"protocol_whitelist": "file"}) as media, wave.open(str(target), "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        resample = av.AudioResampler(format="s16", layout="mono", rate=16000)
        def write(frames):
            for frame in frames:
                if wav.getnframes() + frame.samples > 16000 * 4 * 3600:
                    raise core.BiliError("单个分P超过四小时。")
                wav.writeframesraw(bytes(frame.planes[0])[:frame.samples * 2])
        for frame in media.decode(audio=0):
            write(resample.resample(frame))
        write(resample.resample(None))


async def request_segments(client, path, language, start):
    fields = {"model": MODEL, "response_format": "diarized_json", "chunking_strategy": "auto"}
    if language != "auto":
        fields["language"] = language
    with path.open("rb") as audio:
        response = await client.post("https://api.openai.com/v1/audio/transcriptions",
                                     data=fields, files={"file": (path.name, audio)})
    if response.is_error:
        raise core.BiliError(f"OpenAI 转写接口返回 HTTP {response.status_code}。")
    return [{"from": start + row["start"], "to": start + row["end"], "text": row["text"].strip()}
            for row in response.json()["segments"] if row["text"].strip()]


async def recognize(source, language, key):
    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {key}"}, timeout=600) as client:
        if source.stat().st_size <= UPLOAD_LIMIT:
            return await request_segments(client, source, language, 0)
        pcm = source.with_suffix(".wav")
        await asyncio.to_thread(convert, source, pcm)
        part = source.with_name("part.wav")
        segments = []
        with wave.open(str(pcm), "rb") as full:
            while full.tell() < full.getnframes():
                start = full.tell() / full.getframerate()
                with wave.open(str(part), "wb") as chunk:
                    chunk.setparams(full.getparams())
                    chunk.writeframes(full.readframes(16000 * 600))
                segments.extend(await request_segments(client, part, language, start))
        return segments


async def transcribe(bvid, page=1, language="zh", offset=0, limit=100):
    try:
        bvid = core.normalize_bvid(bvid)
        core.slice_segments([], 0, None, offset, limit)
        if page < 1 or not re.fullmatch(r"auto|[a-z]{2,3}", language):
            raise core.BiliError("请检查分P编号和语种代码。")
        cred = core.credential()
        video = core.video.Video(bvid=bvid, credential=cred)
        parts = (await video.get_info()).get("pages") or []
        if page > len(parts):
            raise core.BiliError("分P超出范围。")
        cid = parts[page - 1]["cid"]
        identity = getattr(cred, "dedeuserid", None)
        key = hashlib.sha256(f"{identity}:{bvid}:{cid}:{language}:openai:{MODEL}".encode()).hexdigest()
        root = state_dir() / "asr"
        root.mkdir(mode=0o700, exist_ok=True)
        cache = root / (key + ".json")
        if cache.exists():
            segments = json.loads(cache.read_text(encoding="utf-8"))
        else:
            api_key = os.environ.get("OPENAI_API_KEY")
            if not api_key:
                raise core.BiliError("请在执行端配置 OpenAI API 凭据 OPENAI_API_KEY。")
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                directory = Path(tmp)
                await download(await video.get_download_url(cid=cid), directory / "audio.m4a")
                segments = await recognize(directory / "audio.m4a", language, api_key)
            atomic_write(cache, json.dumps(segments, ensure_ascii=False).encode("utf-8"))
        return {"status": "ok", "source": "openai", "model": MODEL, "bvid": bvid,
                "page": page, "language": language, **core.slice_segments(segments, 0, None, offset, limit)}
    except core.BiliError as exc:
        return {"error": str(exc)}
    except Exception as exc:
        return {"error": type(exc).__name__, "message": "音轨获取、解码或识别失败。"}
