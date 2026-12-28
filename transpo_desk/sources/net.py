"""sources/net.py —— 纯标准库礼貌 HTTP 客户端（超时、5xx 重试一次、限速间隔）。"""

from __future__ import annotations

import json
import ssl
import time
from typing import Any
import urllib.error
import urllib.request

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

_SSL_CTX = ssl.create_default_context()


def _request_raw(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 12,
    retries: int = 1,
) -> tuple[int, str]:
    hdrs = {
        "User-Agent": DEFAULT_UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    if headers:
        hdrs.update(headers)
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
                return resp.status, raw
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code >= 500 and attempt < retries:
                time.sleep(0.8)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_err = e
            if attempt < retries:
                time.sleep(0.8)
                continue
            raise
    if last_err:
        raise last_err
    raise RuntimeError(f"请求失败: {url}")


def get_json(url: str, *, headers: dict[str, str] | None = None, timeout: int = 12) -> Any:
    _, text = _request_raw(url, method="GET", headers=headers, timeout=timeout)
    return json.loads(text)


def post_json(
    url: str,
    body: dict[str, Any],
    *,
    headers: dict[str, str] | None = None,
    timeout: int = 12,
) -> Any:
    hdrs = {"Content-Type": "application/json;charset=UTF-8"}
    if headers:
        hdrs.update(headers)
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    _, text = _request_raw(url, method="POST", data=payload, headers=hdrs, timeout=timeout)
    return json.loads(text)


def get_text(url: str, *, headers: dict[str, str] | None = None, timeout: int = 12) -> str:
    _, text = _request_raw(url, method="GET", headers=headers, timeout=timeout)
    return text
