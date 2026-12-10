"""Resolve video identifiers and Bilibili's official share text without cookies."""
import re
from urllib.parse import urljoin, urlsplit, parse_qs

import httpx
import core

SHORT = {'b23.tv', 'bili2233.cn'}
VIDEO = {'www.bilibili.com', 'bilibili.com', 'm.bilibili.com'}
LINK = re.compile(r'(?:https?://)?(?:www\.bilibili\.com|m\.bilibili\.com|bilibili\.com|b23\.tv|bili2233\.cn)/[A-Za-z0-9_%/?&=+#.~-]+', re.I)


async def resolve(value):
    if not isinstance(value, str) or len(value) > 8192:
        raise core.BiliError('请输入 BV 号或 B 站视频分享链接')
    value = value.strip()
    if re.fullmatch(r'BV[0-9A-Za-z]{10}', value):
        return value, 1
    match = LINK.search(value)
    if not match:
        raise core.BiliError('分享内容中没有 B 站视频链接')
    url = match.group()
    url = 'https://' + re.sub(r'^https?://', '', url, flags=re.I)
    async with httpx.AsyncClient(timeout=6, follow_redirects=False) as client:
        for _ in range(4):
            u = urlsplit(url)
            if u.scheme != 'https' or u.username or u.password or u.port not in (None, 443):
                break
            if u.hostname in VIDEO:
                video = re.fullmatch(r'/video/(BV[0-9A-Za-z]{10}|av[1-9][0-9]{0,15})/?', u.path)
                if not video:
                    break
                ident = video[1]
                page = parse_qs(u.query).get('p', ['1'])[0]
                return (core.aid2bvid(int(ident[2:])) if ident.startswith('av') else ident,
                        int(page) if re.fullmatch(r'[1-9][0-9]{0,4}', page) else 1)
            if u.hostname not in SHORT or not re.fullmatch(r'/[0-9A-Za-z]+/?', u.path):
                break
            async with client.stream('GET',url,headers=core.HEADERS) as r:
                if r.status_code not in (301,302,303,307,308) or 'location' not in r.headers:
                    raise core.BiliError(f'B 站短链接未返回视频跳转（HTTP {r.status_code}）')
                url = urljoin(url, r.headers['location'])
    raise core.BiliError('分享链接未指向支持的 B 站视频')
