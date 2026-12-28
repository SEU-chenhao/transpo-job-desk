"""store/leads.py —— 岗位池持久化（原子写入 + 自动抓取与随手收录隔离合并）。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def _leads_dir(data_dir: Path) -> Path:
    return data_dir / "leads"


def _atomic_write_json(target: Path, payload: Any) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, target)


def _read_json(target: Path, fallback: Any) -> Any:
    if not target.exists():
        return fallback
    try:
        with target.open("r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return fallback


def read_auto_leads(data_dir: Path) -> list[dict[str, Any]]:
    data = _read_json(_leads_dir(data_dir) / "latest.json", {"leads": []})
    return list(data.get("leads") or []) if isinstance(data, dict) else []


def write_auto_leads(data_dir: Path, leads: list[dict[str, Any]], *, updated_at: str) -> None:
    _atomic_write_json(
        _leads_dir(data_dir) / "latest.json",
        {"updated_at": updated_at, "count": len(leads), "leads": leads},
    )


def read_manual_leads(data_dir: Path) -> list[dict[str, Any]]:
    data = _read_json(_leads_dir(data_dir) / "manual.json", {"leads": []})
    return list(data.get("leads") or []) if isinstance(data, dict) else []


def add_manual_leads(data_dir: Path, new_leads: list[dict[str, Any]], *, updated_at: str) -> list[dict[str, Any]]:
    existing = read_manual_leads(data_dir)
    merged: dict[str, dict[str, Any]] = {str(x.get("key")): x for x in existing if x.get("key")}
    for item in new_leads:
        k = str(item.get("key") or "")
        if k:
            merged[k] = item
    result = list(merged.values())
    _atomic_write_json(
        _leads_dir(data_dir) / "manual.json",
        {"updated_at": updated_at, "count": len(result), "leads": result},
    )
    return result


def read_all_leads(data_dir: Path) -> list[dict[str, Any]]:
    """合并自动抓取与随手收录岗位，按 key 去重（随手收录优先）。"""
    merged: dict[str, dict[str, Any]] = {}
    for item in read_auto_leads(data_dir):
        k = str(item.get("key") or "")
        if k:
            merged[k] = item
    for item in read_manual_leads(data_dir):
        k = str(item.get("key") or "")
        if k:
            merged[k] = item
    items = list(merged.values())
    items.sort(key=lambda x: int(x.get("score") or 0), reverse=True)
    return items
