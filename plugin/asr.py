"""Whole-part, local speech recognition. Only public tool input is a video ID."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import wave

import av
import httpx

import core
from frames import media_url_allowed
from vault import atomic_write, state_dir


def runtime():
    cli = shutil.which(os.environ.get("BILI_WHISPER_CLI", "whisper-cli"))
    model = Path(os.environ.get("BILI_WHISPER_MODEL", "")).expanduser()
    if not cli or not model.is_file():
        raise core.BiliError("请设置 BILI_WHISPER_CLI 和 BILI_WHISPER_MODEL，分别指向 whisper-cli 和多语言 GGML 模型。")
    return cli, model.resolve()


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
            if response.status_code == 567 and 'text/html' in response.headers.get('content-type', ''):
                sample = bytearray()
                async for chunk in response.aiter_bytes(2048):
                    sample.extend(chunk)
                    if len(sample) >= 16384:
                        break
                if '请求已被站点的安全策略拦截'.encode() in sample and b'EdgeOne' in sample:
                    raise core.BiliError('B 站音频 CDN HTTP 567：EdgeOne 返回站点安全策略拦截页，未取得音频。')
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


async def recognize(cli, model, language, directory):
    output = directory / "speech"
    model_arg = str(model)
    if os.name == "nt" and not model_arg.isascii():
        try:
            model_arg = os.path.relpath(model, directory)
        except ValueError:
            pass  # Different Windows drives.
        if not model_arg.isascii():
            model_arg = "model.bin"
            try:
                os.link(model, directory / model_arg)
            except OSError:
                await asyncio.to_thread(shutil.copyfile, model, directory / model_arg)
    process = await asyncio.create_subprocess_exec(
        cli, "-m", model_arg, "-f", "audio.wav", "-l", language,
        "-oj", "-of", "speech", cwd=directory, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        if await process.wait():
            raise core.BiliError("whisper-cli 转写失败，请检查模型与运行库。")
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    rows = json.loads(output.with_suffix(".json").read_text(encoding="utf-8"))["transcription"]
    return [{"from": row["offsets"]["from"] / 1000, "to": row["offsets"]["to"] / 1000,
             "text": row["text"].strip()} for row in rows if row["text"].strip()]


async def transcribe(bvid, page=1, language="zh", offset=0, limit=100):
    try:
        bvid = core.normalize_bvid(bvid)
        core.slice_segments([], 0, None, offset, limit)
        if page < 1 or not re.fullmatch(r"auto|[a-z]{2,3}", language):
            raise core.BiliError("请检查分P编号和语种代码。")
        cli, model = runtime()
        cred = core.credential()
        video = core.video.Video(bvid=bvid, credential=cred)
        parts = (await video.get_info()).get("pages") or []
        if page > len(parts):
            raise core.BiliError("分P超出范围。")
        cid = parts[page - 1]["cid"]
        identity = getattr(cred, "dedeuserid", None)
        key = hashlib.sha256(f"{identity}:{bvid}:{cid}:{language}:{model}:{model.stat().st_mtime_ns}".encode()).hexdigest()
        root = state_dir() / "asr"
        root.mkdir(mode=0o700, exist_ok=True)
        cache = root / (key + ".json")
        if cache.exists():
            segments = json.loads(cache.read_text(encoding="utf-8"))
        else:
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                directory = Path(tmp)
                await download(await video.get_download_url(cid=cid), directory / "audio.m4a")
                await asyncio.to_thread(convert, directory / "audio.m4a", directory / "audio.wav")
                segments = await recognize(cli, model, language, directory)
            atomic_write(cache, json.dumps(segments, ensure_ascii=False).encode("utf-8"))
        return {"status": "ok", "source": "whisper.cpp", "model": model.name, "bvid": bvid,
                "page": page, "language": language, **core.slice_segments(segments, 0, None, offset, limit)}
    except core.BiliError as exc:
        return {"error": str(exc)}
    except Exception as exc:
        return {"error": type(exc).__name__, "message": "音轨获取、解码或识别失败。"}
