"""store/lifecycle.py —— 岗位生命周期追踪（新增 / 在招 / 下架 / 重新上架）。

借鉴 Rrrayy/job-desk：
- 不仅回答「现在在招什么」，还能准确回答「哪些是今天新出现的」「哪些已经下线」「哪些下架后又重挂」。
- 只有在某个来源本轮扫描成功时，才判定该来源缺失的旧岗位为下架（gone），避免网络故障误报下架。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def _lifecycle_path(data_dir: Path) -> Path:
    return data_dir / "leads" / "lifecycle.json"


def read_lifecycle(data_dir: Path) -> dict[str, dict[str, Any]]:
    target = _lifecycle_path(data_dir)
    if not target.exists():
        return {}
    try:
        with target.open("r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def write_lifecycle(data_dir: Path, table: dict[str, dict[str, Any]]) -> None:
    target = _lifecycle_path(data_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(table, f, ensure_ascii=False, indent=2)
    os.replace(tmp, target)


def update_lifecycle(
    data_dir: Path,
    leads: list[dict[str, Any]],
    *,
    now_iso: str,
    succeeded_source_ids: set[str] | None = None,
) -> dict[str, list[str]]:
    """更新生命周期表并返回 {new_keys, gone_keys, reposted_keys}。"""
    table = read_lifecycle(data_dir)
    seen_keys: set[str] = set()
    new_keys: list[str] = []
    reposted_keys: list[str] = []

    for lead in leads:
        key = str(lead.get("key") or "")
        if not key:
            continue
        seen_keys.add(key)
        entry = table.get(key)
        if not entry:
            table[key] = {
                "first_seen": now_iso,
                "last_seen": now_iso,
                "runs": 1,
                "status": "active",
                "source_id": str(lead.get("source_id") or ""),
                "company": str(lead.get("company") or ""),
                "title": str(lead.get("title") or "")[:100],
                "city": str(lead.get("city") or ""),
            }
            new_keys.append(key)
        else:
            if entry.get("status") == "gone":
                reposted_keys.append(key)
                entry["repost_count"] = int(entry.get("repost_count") or 0) + 1
            entry["status"] = "active"
            if entry.get("last_seen") != now_iso:
                entry["last_seen"] = now_iso
                entry["runs"] = int(entry.get("runs") or 1) + 1
            if lead.get("title"):
                entry["title"] = str(lead["title"])[:100]
            if lead.get("city"):
                entry["city"] = str(lead["city"])

    gone_keys: list[str] = []
    if succeeded_source_ids:
        for key, entry in table.items():
            if entry.get("source_id") in succeeded_source_ids and key not in seen_keys:
                if entry.get("status") != "gone":
                    entry["status"] = "gone"
                    entry["gone_at"] = now_iso
                    gone_keys.append(key)

    write_lifecycle(data_dir, table)
    return {
        "new_keys": new_keys,
        "gone_keys": gone_keys,
        "reposted_keys": reposted_keys,
    }
