"""store/events.py —— 个人投递事件账本（只追加 events.jsonl，与公开岗位池彻底隔离）。"""

from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
from typing import Any
import uuid

from transpo_desk.core.model import fold_events


def _events_path(data_dir: Path) -> Path:
    return data_dir / "events.jsonl"


def read_events(data_dir: Path) -> list[dict[str, Any]]:
    target = _events_path(data_dir)
    if not target.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in target.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def append_event(data_dir: Path, event: dict[str, Any]) -> dict[str, Any]:
    target = _events_path(data_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    record = dict(event)
    record.setdefault("event_id", uuid.uuid4().hex[:10])
    record.setdefault("at", datetime.now().isoformat(timespec="seconds"))
    with target.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def get_applications(
    data_dir: Path,
    *,
    today: date | None = None,
    silence_days: int = 7,
    ddl_warn_days: int = 3,
) -> dict[str, dict[str, Any]]:
    events = read_events(data_dir)
    return fold_events(
        events,
        today=today,
        silence_days=silence_days,
        ddl_warn_days=ddl_warn_days,
    )
