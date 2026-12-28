"""store/health.py —— 数据源历史健康度（只追加 JSONL，连续失败检测）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

MAX_ROUNDS = 120


def _health_path(data_dir: Path) -> Path:
    return data_dir / "health.jsonl"


def append_health(
    data_dir: Path,
    report: list[dict[str, Any]],
    *,
    at_iso: str,
    scanned: int = 0,
    added: int = 0,
) -> None:
    if not report:
        return
    target = _health_path(data_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "at": at_iso,
        "scanned": scanned,
        "added": added,
        "sources": [
            {
                "id": str(r.get("id") or ""),
                "label": str(r.get("label") or ""),
                "ok": bool(r.get("ok")),
                "count": int(r.get("count") or 0),
                "filtered": int(r.get("filtered") or 0),
                "ms": int(r.get("ms") or 0),
                "error": r.get("error"),
                "warning": r.get("warning"),
            }
            for r in report
        ],
    }
    with target.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    lines = [ln for ln in target.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(lines) > MAX_ROUNDS:
        target.write_text("\n".join(lines[-MAX_ROUNDS:]) + "\n", encoding="utf-8")


def read_health_history(data_dir: Path, limit: int = 30) -> list[dict[str, Any]]:
    target = _health_path(data_dir)
    if not target.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in target.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records[-limit:] if limit > 0 else records


def summarize_health(data_dir: Path) -> list[dict[str, Any]]:
    """计算每个数据源的最新状态及连续失败次数。"""
    history = read_health_history(data_dir, limit=MAX_ROUNDS)
    if not history:
        return []
    latest_by_id: dict[str, dict[str, Any]] = {}
    all_ids: list[str] = []
    for rec in history:
        for s in rec.get("sources") or []:
            sid = str(s.get("id") or "")
            if not sid:
                continue
            if sid not in all_ids:
                all_ids.append(sid)
            latest_by_id[sid] = {**s, "last_run_at": rec.get("at")}

    summary: list[dict[str, Any]] = []
    for sid in all_ids:
        consec_fail = 0
        last_ok_at = ""
        for rec in reversed(history):
            hit = next((x for x in (rec.get("sources") or []) if x.get("id") == sid), None)
            if not hit:
                continue
            if hit.get("ok"):
                if not last_ok_at:
                    last_ok_at = str(rec.get("at") or "")
                break
            else:
                consec_fail += 1
        # 若最近全是失败，继续找更早的成功时间
        if not last_ok_at:
            for rec in reversed(history):
                hit = next((x for x in (rec.get("sources") or []) if x.get("id") == sid), None)
                if hit and hit.get("ok"):
                    last_ok_at = str(rec.get("at") or "")
                    break
        item = dict(latest_by_id[sid])
        item["consecutive_failures"] = consec_fail
        item["last_ok_at"] = last_ok_at
        summary.append(item)
    return summary
