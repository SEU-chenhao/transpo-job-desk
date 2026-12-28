"""sources/registry.py —— 数据源注册表与并发扫描编排器。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
from pathlib import Path
import time
from typing import Any

from transpo_desk.core.classifier import classify_and_score, is_domain_relevant, load_profile
from transpo_desk.core.model import JobLead
from transpo_desk.sources import beisen, meituan, moka, ncss, tencent
from transpo_desk.store.health import append_health, summarize_health
from transpo_desk.store.leads import write_auto_leads
from transpo_desk.store.lifecycle import update_lifecycle

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_SOURCES_PATH = ROOT_DIR / "config" / "sources.json"

ADAPTERS = {
    "ncss": ncss.fetch_all,
    "moka": moka.fetch_all,
    "meituan": meituan.fetch_all,
    "tencent": tencent.fetch_all,
    "beisen": beisen.fetch_all,
}


def load_sources_config(path: Path | None = None) -> dict[str, Any]:
    target = path or DEFAULT_SOURCES_PATH
    with target.open("r", encoding="utf-8") as f:
        return json.load(f)


def _run_one(source_id: str, cfg: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    t0 = time.monotonic()
    label = str(cfg.get("label") or source_id)
    fn = ADAPTERS[source_id]
    try:
        res = fn(cfg)
        raw_leads: list[JobLead] = list(res.get("leads") or [])
        kept: list[dict[str, Any]] = []
        filtered = 0
        for lead in raw_leads:
            lead, ok = classify_and_score(lead, profile)
            if not ok:
                filtered += 1
                continue
            # 对杂岗较多的来源（如腾讯泛实习、Moka 标记 filter_relevant 的车企/硬件厂）执行领域相关性过滤
            need_domain_filter = (
                source_id in {"tencent"}
                or bool(lead.raw_meta.get("filter_relevant"))
            )
            if need_domain_filter and not is_domain_relevant(lead, profile):
                filtered += 1
                continue
            kept.append(lead.to_dict())
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        return {
            "id": source_id,
            "label": label,
            "ok": True,
            "leads": kept,
            "count": len(kept),
            "filtered": filtered,
            "ms": elapsed_ms,
            "error": None,
            "warning": res.get("warning"),
        }
    except Exception as exc:
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        return {
            "id": source_id,
            "label": label,
            "ok": False,
            "leads": [],
            "count": 0,
            "filtered": 0,
            "ms": elapsed_ms,
            "error": str(exc)[:240],
            "warning": None,
        }


def run_scan(
    data_dir: Path,
    *,
    selected_sources: list[str] | None = None,
    profile_path: Path | None = None,
    sources_path: Path | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    profile = load_profile(profile_path)
    sources_cfg = load_sources_config(sources_path)
    now_iso = datetime.now().isoformat(timespec="seconds")

    targets: list[tuple[str, dict[str, Any]]] = []
    for sid, fn in ADAPTERS.items():
        if selected_sources and sid not in selected_sources:
            continue
        cfg = sources_cfg.get(sid) or {}
        if not cfg.get("enabled", False) and not selected_sources:
            continue
        targets.append((sid, cfg))

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=min(4, max(1, len(targets)))) as pool:
        futs = {pool.submit(_run_one, sid, cfg, profile): sid for sid, cfg in targets}
        for fut in as_completed(futs):
            results.append(fut.result())

    # 保持稳定顺序
    order = {sid: idx for idx, (sid, _) in enumerate(targets)}
    results.sort(key=lambda r: order.get(r["id"], 99))

    merged: dict[str, dict[str, Any]] = {}
    succeeded_ids: set[str] = set()
    for r in results:
        if r["ok"] and r["count"] > 0:
            succeeded_ids.add(r["id"])
        for lead in r["leads"]:
            merged[lead["key"]] = lead

    all_leads = sorted(merged.values(), key=lambda x: int(x.get("score") or 0), reverse=True)
    report = [
        {k: v for k, v in r.items() if k != "leads"}
        for r in results
    ]

    lifecycle_diff = {"new_keys": [], "gone_keys": [], "reposted_keys": []}
    health_summary: list[dict[str, Any]] = []

    if persist:
        if all_leads or succeeded_ids:
            write_auto_leads(data_dir, all_leads, updated_at=now_iso)
        lifecycle_diff = update_lifecycle(
            data_dir,
            all_leads,
            now_iso=now_iso,
            succeeded_source_ids=succeeded_ids,
        )
        append_health(
            data_dir,
            report,
            at_iso=now_iso,
            scanned=len(all_leads),
            added=len(lifecycle_diff["new_keys"]),
        )
        health_summary = summarize_health(data_dir)

    return {
        "at": now_iso,
        "leads": all_leads,
        "total": len(all_leads),
        "new_keys": lifecycle_diff["new_keys"],
        "gone_keys": lifecycle_diff["gone_keys"],
        "reposted_keys": lifecycle_diff["reposted_keys"],
        "report": report,
        "health_summary": health_summary,
    }
