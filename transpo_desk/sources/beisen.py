"""sources/beisen.py —— 北森招聘 SaaS 多租户适配器（适合大量央国企/设计院/车企）。

借鉴 Rrrayy/job-desk 实测避坑：
- `PostDate` / `EndTime` 可能是 `0001-01-01` 占位符，直接丢弃而非当作真实日期；
- 岗位级 URL 通常是 SPA 空壳，链接统一指向企业官方校招主页 `homeUrl`。
"""

from __future__ import annotations

import time
from typing import Any

from transpo_desk.core.model import JobLead, make_lead_key, safe_http_url
from transpo_desk.sources.net import post_json

SOURCE_ID = "beisen"


def _safe_date(val: Any) -> str:
    s = str(val or "").strip()
    if not s or s.startswith("0001-"):
        return ""
    return s[:10] if len(s) >= 10 else s


def parse_list(
    payload: Any,
    tenant: dict[str, Any],
    *,
    source_label: str = "北森官网直连",
) -> list[JobLead]:
    data = (payload or {}).get("Data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        raise ValueError(f"北森响应缺少 Data 列表（subdomain={tenant.get('subdomain')}）")
    company = str(tenant.get("label") or tenant.get("subdomain") or "")
    home_url = safe_http_url(str(tenant.get("homeUrl") or ""))
    track = str(tenant.get("track") or "planning_soe")

    leads: list[JobLead] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        title = str(item.get("JobAdName") or "").strip()
        job_id = str(item.get("JobAdId") or item.get("Id") or "").strip()
        if not title or not job_id:
            continue
        locs = item.get("LocNames")
        city = "/".join(str(x).strip() for x in locs[:2] if x) if isinstance(locs, list) else ""
        salary = str(item.get("CashText") or "").strip()
        leads.append(
            JobLead(
                key=make_lead_key(SOURCE_ID, company, title, city, job_id=job_id),
                source_id=SOURCE_ID,
                source_label=f"{source_label} · {company}",
                company=company,
                title=title,
                city=city,
                salary=salary,
                url=home_url,
                channel="企业官网",
                kind="campus",
                track=track,
                posted_at=_safe_date(item.get("PostDate")),
                deadline=_safe_date(item.get("EndTime")),
                jd=str(item.get("Duty") or "")[:1200],
                raw_meta={"subdomain": tenant.get("subdomain")},
            )
        )
    return leads


def fetch_all(cfg: dict[str, Any], *, poster=post_json) -> dict[str, Any]:
    label = str(cfg.get("label") or "北森官网直连")
    tenants = [t for t in (cfg.get("tenants") or []) if t.get("enabled") is True]
    if not tenants:
        return {"leads": [], "warning": "未启用任何北森租户（可在 config/sources.json 中添加目标设计院/央国企）"}

    page_size = min(50, int(cfg.get("page_size") or 50))
    max_pages = max(1, int(cfg.get("max_pages") or 3))
    merged: dict[str, JobLead] = {}
    errors: list[str] = []

    for tenant in tenants:
        sub = str(tenant.get("subdomain") or "").strip()
        portal_id = str(tenant.get("portalId") or "").strip()
        if not sub or not portal_id:
            continue
        url = f"https://{sub}.zhiye.com/api/Jobad/GetJobAdPageList"
        for page in range(max_pages):
            body = {
                "PageIndex": page,
                "PageSize": page_size,
                "Category": ["2"],
                "PortalId": portal_id,
                "DisplayFields": ["JobAdId", "JobAdName", "LocNames", "CashText", "PostDate", "EndTime"],
            }
            try:
                payload = poster(url, body, headers={"Referer": str(tenant.get("homeUrl") or f"https://{sub}.zhiye.com/")})
                batch = parse_list(payload, tenant, source_label=label)
                for lead in batch:
                    merged[lead.key] = lead
                raw_list = (payload or {}).get("Data") or []
                if len(raw_list) < page_size:
                    break
            except Exception as exc:
                errors.append(f"{sub}#p{page}: {exc}")
                break
            time.sleep(0.15)

    warning = f"部分北森租户失败（{len(errors)}）: {errors[0]}" if (errors and merged) else None
    if errors and not merged:
        raise RuntimeError(errors[0])
    return {"leads": list(merged.values()), "warning": warning}
