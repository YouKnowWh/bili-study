"""Serve the three read-only project tools over authenticated loopback HTTP."""
import os
import secrets
from pathlib import Path

import uvicorn
from mcp.server.fastmcp import FastMCP
from starlette.responses import Response

from server import READ, bili_comments, bili_subtitles, bili_video_info


def app_for(token: str):
    if len(token) < 32 or not token.isascii():
        raise ValueError("Expected a private ASCII service token of at least 32 characters")
    mcp = FastMCP("bili-study", stateless_http=True, json_response=True)
    for tool in (bili_video_info, bili_subtitles, bili_comments):
        mcp.add_tool(tool, annotations=READ)
    app = mcp.streamable_http_app()
    expected = ("Bearer " + token).encode("ascii")

    async def authenticated(scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            if not secrets.compare_digest(headers.get(b"authorization", b""), expected):
                await Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})(scope, receive, send)
                return
        await app(scope, receive, send)

    return authenticated


if __name__ == "__main__":
    token = Path(os.environ["BILI_HTTP_TOKEN_FILE"]).read_text().strip()
    uvicorn.run(app_for(token), host="127.0.0.1", port=8765, access_log=False)
