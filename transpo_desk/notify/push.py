"""notify/push.py —— 零依赖多渠道手机推送模块。

支持：Server酱、PushPlus、飞书机器人、企业微信机器人、钉钉机器人、Bark。
安全约束：日志与返回结果中绝不打印密钥、SendKey 或完整 Webhook URL。
"""

from __future__ import annotations

import json
import os
from typing import Any
import urllib.parse
import urllib.request


def _post_json(url: str, payload: dict[str, Any], timeout: int = 12) -> tuple[int, str]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json;charset=UTF-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", errors="ignore")


def configured_channels() -> list[str]:
    channels: list[str] = []
    if os.environ.get("SERVERCHAN_SENDKEY", "").strip():
        channels.append("serverchan")
    if os.environ.get("PUSHPLUS_TOKEN", "").strip():
        channels.append("pushplus")
    if os.environ.get("FEISHU_WEBHOOK", "").strip():
        channels.append("feishu")
    if os.environ.get("WECOM_WEBHOOK", "").strip():
        channels.append("wecom")
    if os.environ.get("DINGTALK_WEBHOOK", "").strip():
        channels.append("dingtalk")
    if os.environ.get("BARK_URL", "").strip():
        channels.append("bark")
    return channels


def push_all(
    title: str,
    markdown_body: str,
    *,
    dry_run: bool = False,
    poster=_post_json,
) -> list[dict[str, Any]]:
    """向所有已配置的推送渠道发送简报，返回脱敏的结果列表。"""
    channels = configured_channels()
    if not channels:
        return []

    results: list[dict[str, Any]] = []
    for ch in channels:
        if dry_run:
            results.append({"channel": ch, "ok": True, "dry_run": True, "detail": f"title_len={len(title)}, body_len={len(markdown_body)}"})
            continue
        try:
            if ch == "serverchan":
                key = os.environ["SERVERCHAN_SENDKEY"].strip()
                status, _ = poster(
                    f"https://sctapi.ftqq.com/{key}.send",
                    {"title": title[:80], "desp": markdown_body},
                )
                results.append({"channel": ch, "ok": 200 <= status < 300, "status": status})
            elif ch == "pushplus":
                token = os.environ["PUSHPLUS_TOKEN"].strip()
                status, _ = poster(
                    "https://www.pushplus.plus/send",
                    {"token": token, "title": title[:80], "content": markdown_body, "template": "markdown"},
                )
                results.append({"channel": ch, "ok": 200 <= status < 300, "status": status})
            elif ch == "feishu":
                webhook = os.environ["FEISHU_WEBHOOK"].strip()
                status, _ = poster(
                    webhook,
                    {
                        "msg_type": "interactive",
                        "card": {
                            "header": {"title": {"tag": "plain_text", "content": title[:80]}},
                            "elements": [{"tag": "markdown", "content": markdown_body[:3800]}],
                        },
                    },
                )
                results.append({"channel": ch, "ok": 200 <= status < 300, "status": status})
            elif ch == "wecom":
                webhook = os.environ["WECOM_WEBHOOK"].strip()
                status, _ = poster(
                    webhook,
                    {"msgtype": "markdown", "markdown": {"content": markdown_body[:3900]}},
                )
                results.append({"channel": ch, "ok": 200 <= status < 300, "status": status})
            elif ch == "dingtalk":
                webhook = os.environ["DINGTALK_WEBHOOK"].strip()
                status, _ = poster(
                    webhook,
                    {"msgtype": "markdown", "markdown": {"title": title[:60], "text": markdown_body[:3900]}},
                )
                results.append({"channel": ch, "ok": 200 <= status < 300, "status": status})
            elif ch == "bark":
                base = os.environ["BARK_URL"].strip().rstrip("/")
                short_body = markdown_body.replace("#", "").replace("*", "")[:500]
                status, _ = poster(
                    f"{base}/{urllib.parse.quote(title[:60])}/{urllib.parse.quote(short_body)}",
                    {"title": title[:60], "body": short_body, "group": "交通求职雷达"},
                )
                results.append({"channel": ch, "ok": 200 <= status < 300, "status": status})
        except Exception as exc:
            results.append({"channel": ch, "ok": False, "error": type(exc).__name__})
    return results
