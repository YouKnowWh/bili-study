"""Origin used exclusively for authenticated requests to the private Site."""
import os
from urllib.parse import urlsplit


def site_origin(value=None):
    url = urlsplit(value or os.environ.get("BILI_SITE_URL", ""))
    if (url.scheme != "https" or not url.hostname or
            not url.hostname.endswith(".chatgpt.site") or url.port not in (None, 443) or
            url.username or url.password or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("请输入私有项目的 https://…chatgpt.site 根地址")
    return "https://" + url.hostname
