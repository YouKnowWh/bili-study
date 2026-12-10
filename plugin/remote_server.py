"""Single-owner MCP endpoint for deployment behind a TLS-terminating proxy."""
import hmac
import os
from urllib.parse import urlsplit


def require_token(app, token):
    if not token.isascii() or len(token) < 32 or any(c.isspace() for c in token):
        raise ValueError("Configure a random, URL-safe BILI_MCP_TOKEN of at least 32 characters.")
    expected = token.encode("ascii")

    async def secured(scope, receive, send):
        if scope["type"] == "http":
            headers = [v for k, v in scope["headers"] if k.lower() == b"authorization"]
            scheme, _, value = headers[0].partition(b" ") if len(headers) == 1 else (b"", b"", b"")
            if scheme.lower() != b"bearer" or not hmac.compare_digest(value, expected):
                await send({"type":"http.response.start","status":401,
                            "headers":[(b"www-authenticate", b'Bearer realm="bili-study"'),
                                       (b"cache-control",b"no-store")]})
                await send({"type":"http.response.body","body":b"Unauthorized"})
                return
        await app(scope, receive, send)
    return secured


def create_app():
    from mcp.server.fastmcp import FastMCP
    from mcp.server.transport_security import TransportSecuritySettings
    import server

    url = urlsplit(os.environ["BILI_MCP_URL"])
    if (url.scheme != "https" or not url.hostname or url.username is not None or
            url.password is not None or url.query or url.fragment or url.path != "/mcp"):
        raise ValueError("BILI_MCP_URL must be the external HTTPS URL ending in /mcp.")
    remote = FastMCP("bili-study", stateless_http=True, json_response=True,
                     instructions=server.mcp.instructions,
                     transport_security=TransportSecuritySettings(
                         allowed_hosts=[url.netloc], allowed_origins=["https://" + url.netloc]))
    # These tools can run with public Bilibili access; the desktop keeps account login.
    for tool in (server.bili_video_info, server.bili_subtitles, server.bili_comments,
                 server.bili_search, server.bili_video_frame, server.bili_transcribe):
        remote.tool(annotations=server.READ)(tool)
    return require_token(remote.streamable_http_app(), os.environ["BILI_MCP_TOKEN"])
