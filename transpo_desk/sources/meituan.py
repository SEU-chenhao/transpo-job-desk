"""sources/meituan.py —— 美团招聘官网公开 JSON 接口适配器（聚焦实习）。

实测特征（2026-12-28 验证）：
- POST https://zhaopin.meituan.com/api/official/job/getJobList
- 请求体中必须用复数 `keywords` 和嵌套 `page`，且 `jobType` 留空数组；
- 在本地按 `str(item.get("jobType")) == "2"` 精准筛选实习岗。
"""

from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any

from transpo_desk.core.model import JobLead, make_lead_key, safe_http_url
from transpo_desk.sources.net import post_json

SOURCE_ID = "meituan"
ENDPOINT = "https://zhaopin.meituan.com/api/official/job/getJobList"
DETAIL_PREFIX = "https://zhaopin.meituan.com/web/position/detail?jobUnionId="


def parse_list(
    payload: Any,
    *,
    source_label: str = "美团招聘官网（实习通道）",
    intern_only: bool = True,
) -> list[JobLead]:
    items = (payload or {}).get("data", {}).get("list") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise ValueError("美团响应缺少 data.list")
    leads: list[JobLead] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        job_type = str(item.get("jobType") or "")
        if intern_only and job_type != "2":
            continue
        title = str(item.get("name") or "").strip()
        job_id = str(item.get("jobUnionId") or "").strip()
        if not title or not job_id:
            continue
        city_list = item.get("cityList") or []
        cities = [str(c.get("name") or "").strip() for c in city_list if isinstance(c, dict) and c.get("name")]
        city = "/".join(cities[:2])
        refresh_ms = item.get("refreshTime")
        posted = ""
        if isinstance(refresh_ms, (int, float)) and refresh_ms > 1_000_000_000:
            sec = refresh_ms / 1000.0 if refresh_ms > 10_000_000_000 else float(refresh_ms)
            posted = datetime.fromtimestamp(sec, tz=timezone.utc).strftime("%Y-%m-%d")
        dept = str(item.get("departmentName") or "")
        leads.append(
            JobLead(
                key=make_lead_key(SOURCE_ID, "美团", title, city, job_id=job_id),
                source_id=SOURCE_ID,
                source_label=source_label,
                company="美团",
                title=title,
                city=city,
                url=safe_http_url(f"{DETAIL_PREFIX}{job_id}"),
                channel="企业官网",
                kind="intern" if job_type == "2" else "campus",
                track="smart_mobility",
                posted_at=posted,
                jd=str(item.get("jobDuty") or dept or "")[:1200],
                raw_meta={"jobType": job_type, "department": dept},
            )
        )
    return leads


def fetch_all(cfg: dict[str, Any], *, poster=post_json) -> dict[str, Any]:
    label = str(cfg.get("label") or "美团招聘官网（实习通道）")
    keywords = list(cfg.get("keywords") or ["物流实习", "供应链实习", "地图实习", "运筹实习"])
    page_size = min(20, int(cfg.get("page_size") or 20))

    merged: dict[str, JobLead] = {}
    errors: list[str] = []

    for kw in keywords:
        body = {
            "page": {"pageNo": 1, "pageSize": page_size},
            "keywords": kw,
            "cityList": [],
            "department": [],
            "jfJGList": [],
            "jobType": [],
        }
        try:
            payload = poster(ENDPOINT, body, headers={"Referer": "https://zhaopin.meituan.com/web/position"})
            for lead in parse_list(payload, source_label=label, intern_only=True):
                merged[lead.key] = lead
        except Exception as exc:
            errors.append(f"{kw}: {exc}")
        time.sleep(0.15)

    warning = f"部分关键词失败（{len(errors)}）: {errors[0]}" if (errors and merged) else None
    if errors and not merged:
        raise RuntimeError(errors[0])
    return {"leads": list(merged.values()), "warning": warning}
