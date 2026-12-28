"""sources/tencent.py —— 腾讯招聘官网公开 JSON 接口适配器（智慧交通/地图/出行/实习）。"""

from __future__ import annotations

import time
from typing import Any
import urllib.parse

from transpo_desk.core.model import JobLead, make_lead_key, safe_http_url
from transpo_desk.sources.net import get_json

SOURCE_ID = "tencent"
ENDPOINT = "https://careers.tencent.com/tencentcareer/api/post/Query"


def parse_list(payload: Any, *, source_label: str = "腾讯招聘官网") -> list[JobLead]:
    data = (payload or {}).get("Data") if isinstance(payload, dict) else None
    posts = data.get("Posts") if isinstance(data, dict) else None
    if not isinstance(posts, list):
        raise ValueError("腾讯招聘响应缺少 Data.Posts")
    leads: list[JobLead] = []
    for item in posts:
        if not isinstance(item, dict):
            continue
        title = str(item.get("RecruitPostName") or "").strip()
        post_id = str(item.get("PostId") or item.get("RecruitPostId") or "").strip()
        if not title or not post_id:
            continue
        city = str(item.get("LocationName") or "").strip()
        bg = str(item.get("BGName") or item.get("CategoryName") or "").strip()
        url = safe_http_url(str(item.get("PostURL") or "https://careers.tencent.com/"))
        date_raw = str(item.get("LastUpdateTime") or "").strip()
        leads.append(
            JobLead(
                key=make_lead_key(SOURCE_ID, "腾讯", title, city, job_id=post_id),
                source_id=SOURCE_ID,
                source_label=source_label,
                company="腾讯",
                title=title,
                city=city,
                url=url,
                channel="企业官网",
                kind="social",
                track="smart_mobility",
                posted_at=date_raw,
                jd=str(item.get("Responsibility") or "")[:1200],
                raw_meta={"bg": bg},
            )
        )
    return leads


def fetch_all(cfg: dict[str, Any], *, getter=get_json) -> dict[str, Any]:
    label = str(cfg.get("label") or "腾讯招聘官网（智慧交通/地图/出行）")
    keywords = list(cfg.get("keywords") or ["交通", "地图", "出行", "自动驾驶", "实习"])
    pages = max(1, int(cfg.get("pages") or 2))
    page_size = min(100, int(cfg.get("page_size") or 50))

    merged: dict[str, JobLead] = {}
    errors: list[str] = []

    for kw in keywords:
        for page_idx in range(1, pages + 1):
            qs = urllib.parse.urlencode(
                {
                    "keyword": kw,
                    "pageIndex": page_idx,
                    "pageSize": page_size,
                    "language": "zh-cn",
                }
            )
            try:
                payload = getter(f"{ENDPOINT}?{qs}", headers={"Referer": "https://careers.tencent.com/"})
                batch = parse_list(payload, source_label=label)
                for lead in batch:
                    merged[lead.key] = lead
                if len(batch) < page_size:
                    break
            except Exception as exc:
                errors.append(f"{kw}#p{page_idx}: {exc}")
                break
            time.sleep(0.15)

    warning = f"部分查询失败（{len(errors)}）: {errors[0]}" if (errors and merged) else None
    if errors and not merged:
        raise RuntimeError(errors[0])
    return {"leads": list(merged.values()), "warning": warning}
