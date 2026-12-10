"""Prepare an authorized audio URL, then recognize it outside the MCP deadline."""
import asyncio
import fcntl
import hashlib
import httpx
from urllib.parse import urlsplit
from uuid import uuid4
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

import core
import asr
from site_config import site_origin
from vault import atomic_write, state_dir


async def transcribe(bvid, audio_headers, page=1, language='zh', offset=0, limit=100):
    core.slice_segments([], 0, None, offset, limit)
    if not isinstance(page,int) or page < 1 or not re.fullmatch(r'auto|[a-z]{2,3}', language):
        raise core.BiliError('分页或语言参数无效')
    model = "paraformer-v2"
    account = core.credential(True)
    video = core.video.Video(bvid=bvid, credential=account)
    parts = (await video.get_info())['pages']
    if page > len(parts):
        raise core.BiliError('分 P 超出范围')
    cid = parts[page-1]['cid']
    key = hashlib.sha256(f'{account.dedeuserid}:{cid}:{language}:dashscope-beijing:{model}'.encode()).hexdigest()
    root = state_dir() / 'recognition' / key
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    output = root / 'segments.json'
    meta = dict(bvid=bvid, page=page, language=language, source='阿里云百炼（北京）', model=model)
    if output.exists():
        return dict(meta,status='ok',**core.slice_segments(json.loads(output.read_bytes()),0,None,offset,limit))
    pending = dict(meta,status='processing',message='正在转写，请稍后用相同视频、分 P 和语言查询。')
    with (root/'lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return pending
        error = root/'error'
        if error.exists() and time.time()-error.stat().st_mtime < 60:
            raise core.BiliError(error.read_text())
        payload = await video.get_download_url(cid=cid)
        if payload.get('is_drm') or payload.get('drm_tech_type'):
            raise core.BiliError('不支持受保护的音轨')
        streams = sorted((payload.get('dash') or {}).get('audio') or [],key=lambda s:s.get('bandwidth',0))
        urls = []
        for stream in streams:
            candidates = [stream.get('baseUrl') or stream.get('base_url'),
                          *(stream.get('backupUrl') or stream.get('backup_url') or [])]
            urls = list(dict.fromkeys(u for u in candidates if u and asr.media_url_allowed(u)))
            if urls:
                break
        if not urls:
            raise core.BiliError('没有可读取的普通 DASH 音轨')
        child = subprocess.Popen([sys.executable,__file__,str(root),language], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True,pass_fds=(lock.fileno(),))
        child.stdin.write(json.dumps([urls,audio_headers]).encode())
        child.stdin.close()
    return pending


async def recognize(root, language):
    try:
        urls, headers = json.load(sys.stdin)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            directory = Path(tmp)
            task_file = root/'task.json'
            async with httpx.AsyncClient(timeout=180,follow_redirects=False) as client:
                async def api(action, body=None):
                    response = await client.post(
                        site_origin() + '/linux/paraformer/'+action,
                        headers=headers,json=body or {})
                    if not response.is_success:
                        detail = response.json().get('error') if 'application/json' in response.headers.get('content-type','') else None
                        raise core.BiliError(detail or f'Sites 百炼接口 HTTP {response.status_code}')
                    return response.json()

                if task_file.exists():
                    task_id = json.loads(task_file.read_bytes())['id']
                else:
                    audio = directory/'audio.m4a'
                    for index, url in enumerate(urls):
                        try:
                            await asr.download({'dash':{'audio':[{'baseUrl':url}]}},audio)
                            break
                        except httpx.HTTPStatusError as exc:
                            if exc.response.status_code < 500 or index + 1 == len(urls):
                                raise

                    policy = await api('upload')
                    target = urlsplit(policy['upload_host'])
                    if target.scheme != 'https' or not target.hostname.endswith('.aliyuncs.com') or target.username or target.password or target.port:
                        raise core.BiliError('百炼上传地址异常')
                    key = policy['upload_dir'].rstrip('/')+'/'+uuid4().hex+'.m4a'
                    fields = {'OSSAccessKeyId':policy['oss_access_key_id'],'Signature':policy['signature'],
                        'policy':policy['policy'],'x-oss-object-acl':policy['x_oss_object_acl'],
                        'x-oss-forbid-overwrite':policy['x_oss_forbid_overwrite'],'key':key,'success_action_status':'200'}
                    with audio.open('rb') as stream:
                        response = await client.post(target.geturl(),data=fields,files={'file':('audio.m4a',stream,'audio/mp4')})
                    if not response.is_success:
                        raise core.BiliError(f'百炼临时存储上传 HTTP {response.status_code}')
                    task_id = (await api('start',{'object':'oss://'+key,'language':language}))['id']
                    atomic_write(task_file,json.dumps({'id':task_id}).encode())
                for _ in range(360):
                    result = await api('status',{'id':task_id})
                    if result['status'] == 'ok':
                        rows = result['segments']
                        break
                    await asyncio.sleep(10)
                else:
                    raise core.BiliError('百炼任务仍在处理，可稍后再次查询')
            atomic_write(root/'segments.json',json.dumps(rows,ensure_ascii=False).encode())
    except httpx.HTTPStatusError as exc:
        atomic_write(root/'error', f'B 站音频 CDN HTTP {exc.response.status_code}（{exc.request.url.host}）'.encode())
    except Exception as exc:
        atomic_write(root/'error',('转写失败：'+(str(exc) if isinstance(exc,core.BiliError) else type(exc).__name__)).encode())


if __name__ == '__main__':
    asyncio.run(recognize(Path(sys.argv[1]),sys.argv[2]))
