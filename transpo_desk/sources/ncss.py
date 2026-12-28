"""sources/ncss.py —— 国家大学生就业服务平台 (24365) 公开接口适配器。

实测特征（2026-12-28 验证）：
- GET https://job.ncss.cn/student/jobs/jobslist/ajax/?<params>
- 无需登录即可拿到央国企 / 机关事业单位 / 重点行业公开列表；
- `limit` 上限 20，靠 `offset`（从 1 开始）翻页；
- 详情页 JD 需要登录，因此仅提取列表结构化字段并保留官方直达链接；
- 搜索「规划」时可能混入「财富规划师」等金融岗位，交给 classifier 去噪过滤。
"""

from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any
import urllib.parse

from transpo_desk.core.model import JobLead, make_lead_key, safe_http_url
from transpo_desk.sources.net import get_json

SOURCE_ID = "ncss"
BASE_URL = "https://job.ncss.cn/student/jobs/jobslist/ajax/"
DETAIL_PREFIX = "https://job.ncss.cn/student/jobs/"


def _format_salary(low: Any, high: Any) -> str:
    try:
        lo = float(low or 0)
        hi = float(high or 0)
    except (TypeError, ValueError):
        return ""
    if lo <= 0 and hi <= 0:
        return ""
    lo_s = f"{lo:g}"
    hi_s = f"{hi:g}"
    if lo > 0 and hi > 0 and lo != hi:
        return f"{lo_s}-{hi_s}K/月"
    return f"{lo_s if lo > 0 else hi_s}K/月"


def _format_date(val: Any) -> str:
    if not val:
        return ""
    if isinstance(val, (int, float)) and val > 1_000_000_000:
        sec = val / 1000.0 if val > 10_000_000_000 else float(val)
        return datetime.fromtimestamp(sec, tz=timezone.utc).strftime("%Y-%m-%d")
    s = str(val).strip()
    return s[:10] if len(s) >= 10 else s


def parse_list(payload: Any, *, source_label: str = "国家大学生就业服务平台 (24365)") -> list[JobLead]:
    items = (payload or {}).get("data", {}).get("list") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise ValueError("NCSS 响应缺少 data.list")
    leads: list[JobLead] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = str(item.get("jobName") or "").strip()
        company = str(item.get("recName") or "").strip()
        if not title or not company:
            continue
        job_id = str(item.get("jobId") or "").strip()
        city = str(item.get("areaCodeName") or "").strip()
        org_prop = str(item.get("recProperty") or "").strip()
        recruit_type = str(item.get("recruitType") or "").strip()
        default_kind = "intern" if "实习" in (title + recruit_type) else "campus"
        url = safe_http_url(f"{DETAIL_PREFIX}{job_id}/detail.html") if job_id else "https://job.ncss.cn/"
        posted = _format_date(item.get("publishDate") or item.get("updateDate"))
        degree = str(item.get("degreeName") or "").strip()
        leads.append(
            JobLead(
                key=make_lead_key(SOURCE_ID, company, title, city, job_id=job_id),
                source_id=SOURCE_ID,
                source_label=source_label,
                company=company,
                title=title,
                city=city,
                salary=_format_salary(item.get("lowMonthPay"), item.get("highMonthPay")),
                url=url,
                channel="国家大学生就业服务平台",
                kind=default_kind,
                track="planning_soe" if org_prop in {"国有企业", "机关/事业单位/非营利机构", "科研设计单位"} else "general",
                org_property=org_prop,
                posted_at=posted,
                jd=f"学历要求：{degree}" if degree else "",
                raw_meta={"recruitType": recruit_type, "degreeName": degree},
            )
        )
    return leads


def fetch_all(cfg: dict[str, Any], *, getter=get_json) -> dict[str, Any]:
    label = str(cfg.get("label") or "国家大学生就业服务平台 (24365)")
    keywords = list(cfg.get("keywords") or ["交通", "规划", "物流"])
    sweeps = list(cfg.get("sweeps") or [{"property": "国有企业", "pages": 2}])
    page_size = min(20, int(cfg.get("page_size") or 20))

    merged: dict[str, JobLead] = {}
    errors: list[str] = []

    for sw in sweeps:
        prop = str(sw.get("property") or "")
        pages = max(1, int(sw.get("pages") or 1))
        for kw in keywords:
            for offset in range(1, pages + 1):
                qs = urllib.parse.urlencode(
                    {
                        "jobType": "",
                        "areaCode": "",
                        "jobName": kw,
                        "monthPay": "",
                        "industrySectors": "",
                        "property": prop,
                        "categoryCode": "",
                        "memberLevel": "",
                        "recruitType": "",
                        "keyUnits": "",
                        "degreeCode": "",
                        "sourcesName": "",
                        "sourcesType": "",
                        "offset": str(offset),
                        "limit": str(page_size),
                    }
                )
                try:
                    payload = getter(f"{BASE_URL}?{qs}", headers={"Referer": "https://job.ncss.cn/"})
                    batch = parse_list(payload, source_label=label)
                    for lead in batch:
                        merged[lead.key] = lead
                    if len(batch) < page_size:
                        break
                except Exception as exc:
                    errors.append(f"{kw}/{prop or 'all'}#p{offset}: {exc}")
                    break
                time.sleep(0.15)

    warning = f"部分查询失败（{len(errors)}）: {errors[0]}" if (errors and merged) else None
    if errors and not merged:
        raise RuntimeError(errors[0])
    return {"leads": list(merged.values()), "warning": warning}
