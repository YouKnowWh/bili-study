"""Serve the owner's three Sites read tools using the selected account vault."""
import asyncio
import getpass
import json
import base64
import resource
import sys
import time
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import os

import httpx
import core
import site_asr
import frames
from pathlib import Path
from share_link import resolve

from site_config import site_origin
TOOLS = {
    'bili_video_frame': (frames.video_frame, {'bvid', 'seconds', 'page', 'max_width'}),
    'bili_search': (core.search_videos, {'keyword', 'page'}),
    'bili_whoami': (core.whoami, set()),
    'bili_mentions': (core.mentions, {'limit'}),
    'bili_transcribe': (site_asr.transcribe, {'bvid','page','language','offset','limit'}),
    'bili_video_info': (core.video_info, {'bvid'}),
    'bili_subtitles': (core.subtitles, {'bvid', 'page', 'limit', 'offset', 'language', 'start', 'end'}),
    'bili_comments': (core.comments, {'bvid', 'page', 'order', 'root_id', 'limit'}),
}


async def main():
    if len(sys.argv) == 3 and sys.argv[1] == '--config':
        auth = json.loads(Path(sys.argv[2]).read_text())
        os.environ['BILI_SITE_URL'] = auth['url']
    else:
        auth = json.loads(getpass.getpass('Private Site credentials: '))
    headers = {'OAI-Sites-Authorization': 'Bearer ' + auth['site'], 'X-Linux-Agent': auth['agent']}
    async with httpx.AsyncClient(base_url=site_origin(), headers=headers, follow_redirects=False, timeout=15) as client:
        while True:
            try:
                response = await client.post('/linux/v2/next')
                if response.status_code == 204:
                    await asyncio.sleep(2)
                    continue
                response.raise_for_status()
                job = response.json()
                result = {'id': job['id']}
                try:
                    child = await asyncio.create_subprocess_exec(
                        sys.executable, __file__, '--job', stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
                    audio_headers = headers if job['name'] == 'bili_transcribe' else None
                    payload = json.dumps([job, auth['key'], auth['uid'], audio_headers]).encode()
                    try:
                        output, _ = await asyncio.wait_for(child.communicate(payload), 24)
                    finally:
                        if child.returncode is None:
                            child.kill()
                            await child.wait()
                    if child.returncode:
                        raise RuntimeError('Job failed')
                    result.update(json.loads(output))
                except Exception as exc:
                    result['error'] = 'Linux 读取失败：' + type(exc).__name__
                reply = await client.post('/linux/finish', json=result)
                print(job['name'], job['id'], reply.status_code, flush=True)
            except httpx.HTTPError as exc:
                print('Sites transport', type(exc).__name__, getattr(getattr(exc,'response',None),'status_code',None),flush=True)
                await asyncio.sleep(8)


async def read_job():
    job, key, uid, audio_headers = json.load(sys.stdin)
    raw = AESGCM(base64.b64decode(key)).decrypt(
        base64.b64decode(job['nonce']), base64.b64decode(job['session']), job['id'].encode())
    account = json.loads(raw)
    if time.time()*1000 >= job['expires'] or account['dedeuserid'] != uid:
        raise ValueError('Expired job or account mismatch')
    core.session_override.set(account)
    who = await core.whoami()
    if not who['logged_in'] or who['uid'] != uid:
        raise ValueError('Account mismatch')
    fn, allowed = TOOLS[job['name']]
    if not job['args'].keys() <= allowed:
        raise ValueError('Unknown argument')
    args = dict(job['args'])
    if fn is core.whoami:
        return who
    if 'bvid' in allowed:
        args['bvid'], linked_page = await resolve(args['bvid'])
        if fn in (core.subtitles, site_asr.transcribe, frames.video_frame):
            args.setdefault('page', linked_page)
    if fn is site_asr.transcribe:
        args['audio_headers'] = audio_headers
    data = await fn(**args)
    data.pop('cached_file', None)
    if fn is frames.video_frame:
        png = Path(data.pop('image_path')).read_bytes()
        data['frame_png'] = base64.b64encode(png).decode('ascii')
    elif fn is core.video_info:
        data['uploader'] = data['author']
    elif fn is core.subtitles:
        data['total'] = data.get('total_segments')
    elif fn is core.comments:
        data['comments'] = [dict(id=r['id'], author=r['author'], text=r['content'], likes=r['likes'], replies=r['reply_count']) for r in data.pop('items')]
    return data


if __name__ == '__main__':
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if '--job' in sys.argv:
        try:
            result = {'data': asyncio.run(read_job())}
        except Exception as exc:
            result = {'error': str(exc) if isinstance(exc, core.BiliError) else 'Linux 读取失败：' + type(exc).__name__}
        print(json.dumps(result))
    else:
        asyncio.run(main())
