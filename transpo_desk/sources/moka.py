"""sources/moka.py —— Moka 招聘 SaaS 公开接口（多租户，出行/物流/智驾官网）。

实测特征（2026-12-28 验证）：
- GET https://api.mokahr.com/api-platform/v1/jobs/<orgId>?mode=campus&limit=<n>&offset=<m>
- `mode=intern` 会返回 403，因此拉 `campus` 池并在本地识别标题中的实习/暑期实习/日常实习；
- 岗位级 URL 依赖无公开接口的 siteId，宁给官方校招主页 `homeUrl`，不拼打不开的假链接；
- 过滤超过 `max_age_days` 天的陈旧未下架岗位。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
import re
import time
from typing import Any

from transpo_desk.core.model import JobLead, make_lead_key, safe_http_url
from transpo_desk.sources.net import get_json

SOURCE_ID = "moka"
API_TEMPLATE = "https://api.mokahr.com/api-platform/v1/jobs/{org_id}?mode=campus&limit={limit}&offset={offset}"


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", str(raw), flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _parse_iso_utc(val: Any) -> datetime | None:
    if not val:
        return None
    raw = str(val).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(raw)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _extract_city(item: dict[str, Any]) -> str:
    locs = item.get("locations")
    if not isinstance(locs, list) or not locs:
        return ""
    parts: list[str] = []
    for loc in locs[:2]:
        if not isinstance(loc, dict):
            continue
        city = str(loc.get("city") or loc.get("province") or loc.get("address") or "").strip()
        if city and city not in parts:
            parts.append(city)
    return "/".join(parts)


def parse_list(
    payload: Any,
    tenant: dict[str, Any],
    *,
    source_label: str = "Moka 官网直连",
    now: datetime | None = None,
    max_age_days: int = 180,
) -> list[JobLead]:
    jobs = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(jobs, list):
        raise ValueError(f"Moka 响应缺少 jobs（orgId={tenant.get('orgId')}）")

    ref_now = now or datetime.now(timezone.utc)
    cutoff = ref_now - timedelta(days=max_age_days)
    company = str(tenant.get("label") or tenant.get("orgId") or "")
    home_url = safe_http_url(str(tenant.get("homeUrl") or ""))
    track = str(tenant.get("track") or "smart_mobility")

    leads: list[JobLead] = []
    for item in jobs:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        job_id = str(item.get("id") or "").strip()
        if not title or not job_id:
            continue
        status = str(item.get("status") or "open").lower()
        if status not in {"open", "active", ""}:
            continue
        updated_dt = _parse_iso_utc(item.get("updatedAt") or item.get("openedAt"))
        if updated_dt and updated_dt < cutoff:
            continue
        opened_dt = _parse_iso_utc(item.get("openedAt"))
        posted_str = opened_dt.strftime("%Y-%m-%d") if opened_dt else (updated_dt.strftime("%Y-%m-%d") if updated_dt else "")

        min_s = item.get("minSalary")
        max_s = item.get("maxSalary")
        salary = ""
        try:
            lo = float(min_s or 0)
            hi = float(max_s or 0)
            if lo > 0:
                salary = f"{lo:g}-{hi:g}K/月" if hi > lo else f"{lo:g}K/月"
        except (TypeError, ValueError):
            pass

        leads.append(
            JobLead(
                key=make_lead_key(SOURCE_ID, company, title, _extract_city(item), job_id=job_id),
                source_id=SOURCE_ID,
                source_label=f"{source_label} · {company}",
                company=company,
                title=title,
                city=_extract_city(item),
                salary=salary,
                url=home_url,
                channel="企业官网",
                kind="campus",
                track=track,
                posted_at=posted_str,
                jd=_strip_html(str(item.get("description") or ""))[:1600],
                raw_meta={"orgId": tenant.get("orgId"), "filter_relevant": bool(tenant.get("filter_relevant"))},
            )
        )
    return leads


def fetch_all(cfg: dict[str, Any], *, getter=get_json) -> dict[str, Any]:
    label = str(cfg.get("label") or "Moka 官网直连")
    tenants = list(cfg.get("tenants") or [])
    page_size = min(100, int(cfg.get("page_size") or 50))
    max_pages = max(1, int(cfg.get("max_pages") or 3))
    max_age_days = int(cfg.get("max_age_days") or 180)

    merged: dict[str, JobLead] = {}
    errors: list[str] = []

    for tenant in tenants:
        if tenant.get("enabled") is False:
            continue
        org_id = str(tenant.get("orgId") or "").strip()
        if not org_id:
            continue
        for page in range(max_pages):
            url = API_TEMPLATE.format(org_id=org_id, limit=page_size, offset=page * page_size)
            try:
                payload = getter(url, headers={"Referer": str(tenant.get("homeUrl") or "https://app.mokahr.com/")})
                batch = parse_list(payload, tenant, source_label=label, max_age_days=max_age_days)
                for lead in batch:
                    merged[lead.key] = lead
                raw_jobs = (payload or {}).get("jobs") or []
                if len(raw_jobs) < page_size:
                    break
            except Exception as exc:
                errors.append(f"{org_id}#p{page}: {exc}")
                break
            time.sleep(0.12)

    warning = f"部分租户失败（{len(errors)}）: {errors[0]}" if (errors and merged) else None
    if errors and not merged:
        raise RuntimeError(errors[0])
    return {"leads": list(merged.values()), "warning": warning}
