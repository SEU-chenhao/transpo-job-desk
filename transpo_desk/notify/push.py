"""notify/push.py —— 零依赖多渠道手机推送模块。

支持：Server酱、PushPlus、企业微信自建应用（微信插件直收）、企业微信群机器人、飞书机器人、钉钉机器人、Bark。
安全约束：日志与返回结果中绝不打印密钥、SendKey、access_token 或完整 Webhook URL。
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


def _get_json(url: str, timeout: int = 12) -> tuple[int, dict[str, Any]]:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")
        return resp.status, json.loads(raw)


def _markdown_to_plain(md: str) -> str:
    """将简报 Markdown 转为适合微信「企业微信插件」纯文本阅读的格式。"""
    import re
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", md)
    text = text.replace("**", "").replace("`", "")
    text = re.sub(r"^#+\s*", "", text, flags=re.M)
    text = re.sub(r"^>\s*", "", text, flags=re.M)
    return text.strip()


def configured_channels() -> list[str]:
    channels: list[str] = []
    if os.environ.get("SERVERCHAN_SENDKEY", "").strip():
        channels.append("serverchan")
    if os.environ.get("PUSHPLUS_TOKEN", "").strip():
        channels.append("pushplus")
    if (
        os.environ.get("WECOM_CORP_ID", "").strip()
        and os.environ.get("WECOM_CORP_SECRET", "").strip()
        and os.environ.get("WECOM_AGENT_ID", "").strip()
    ):
        channels.append("wecom_app")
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
    getter=_get_json,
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
            elif ch == "wecom_app":
                corp_id = os.environ["WECOM_CORP_ID"].strip()
                corp_secret = os.environ["WECOM_CORP_SECRET"].strip()
                agent_id = int(os.environ["WECOM_AGENT_ID"].strip())
                to_user = os.environ.get("WECOM_TO_USER", "@all").strip() or "@all"
                qs = urllib.parse.urlencode({"corpid": corp_id, "corpsecret": corp_secret})
                t_status, t_data = getter(f"https://qyapi.weixin.qq.com/cgi-bin/gettoken?{qs}")
                token = str(t_data.get("access_token") or "") if isinstance(t_data, dict) else ""
                if not (200 <= t_status < 300 and token):
                    errcode = t_data.get("errcode") if isinstance(t_data, dict) else t_status
                    results.append({"channel": ch, "ok": False, "error": f"token_err_{errcode}"})
                    continue
                plain = _markdown_to_plain(markdown_body)
                # 企业微信文本消息 UTF-8 上限约 2048 字节，安全截断
                encoded = plain.encode("utf-8")
                if len(encoded) > 1950:
                    plain = encoded[:1950].decode("utf-8", errors="ignore") + "\n...（完整列表请打开在线网页查看）"
                send_url = f"https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={urllib.parse.quote(token)}"
                status, resp_txt = poster(
                    send_url,
                    {
                        "touser": to_user,
                        "msgtype": "text",
                        "agentid": agent_id,
                        "text": {"content": plain},
                        "safe": 0,
                    },
                )
                ok = 200 <= status < 300
                if ok and resp_txt:
                    try:
                        r_json = json.loads(resp_txt)
                        if isinstance(r_json, dict) and r_json.get("errcode", 0) != 0:
                            ok = False
                    except json.JSONDecodeError:
                        pass
                results.append({"channel": ch, "ok": ok, "status": status})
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
