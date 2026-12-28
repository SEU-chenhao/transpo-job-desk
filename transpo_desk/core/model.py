"""core/model.py —— 领域模型与事件溯源投递状态机（纯函数，零 IO，零第三方依赖）。

借鉴 Rrrayy/job-desk 的核心设计：
- 投递状态不靠覆写字段，而是由只追加的 events.jsonl 折叠（fold）得到；
- 支持合法迁移校验、撤销上一步（undo）、手动更正（correct）与 DDL/沉默提醒。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
import hashlib
import re
from typing import Any

# ---- 岗位类型与赛道枚举 ----

KINDS: tuple[str, ...] = (
    "daily_intern",
    "summer_intern",
    "intern",
    "campus_autumn",
    "campus_spring",
    "campus",
    "social",
)

KIND_LABELS: dict[str, str] = {
    "daily_intern": "日常实习",
    "summer_intern": "暑期实习",
    "intern": "实习",
    "campus_autumn": "秋招",
    "campus_spring": "春招",
    "campus": "校招",
    "social": "社招",
}

INTERN_KINDS = frozenset({"daily_intern", "summer_intern", "intern"})
CAMPUS_KINDS = frozenset({"campus_autumn", "campus_spring", "campus"})

TRACKS: tuple[str, ...] = ("planning_soe", "smart_mobility", "general")

TRACK_LABELS: dict[str, str] = {
    "planning_soe": "规划设计 / 央国企",
    "smart_mobility": "智慧交通 / 出行 / 物流 / 智驾",
    "general": "综合",
}


def normalize_text_for_key(text: str) -> str:
    return re.sub(r"[\s\-_/（）()【】\[\]·,，.。]+", "", str(text or "").strip().lower())


def make_lead_key(source_id: str, company: str, title: str, city: str = "", job_id: str = "") -> str:
    """生成稳定的去重主键。优先使用 source_id + job_id；否则按公司+岗位+城市哈希。"""
    sid = normalize_text_for_key(source_id) or "manual"
    if job_id:
        jid = re.sub(r"\s+", "", str(job_id).strip())
        return f"{sid}:{jid}"
    sig = f"{normalize_text_for_key(company)}|{normalize_text_for_key(title)}|{normalize_text_for_key(city)}"
    digest = hashlib.sha1(sig.encode("utf-8")).hexdigest()[:12]
    return f"{sid}:{digest}"


def safe_http_url(url: str) -> str:
    """仅保留 http/https 链接，阻断 javascript:/data:/mailto: 等伪协议。"""
    raw = str(url or "").strip()
    if not raw:
        return ""
    if re.match(r"^https?://", raw, flags=re.IGNORECASE):
        return raw
    return ""


@dataclass
class JobLead:
    key: str
    source_id: str
    source_label: str
    company: str
    title: str
    city: str = ""
    salary: str = ""
    url: str = ""
    channel: str = ""
    kind: str = "campus"
    track: str = "general"
    org_property: str = ""
    posted_at: str = ""
    deadline: str = ""
    jd: str = ""
    score: int = 0
    matched_tags: list[str] = field(default_factory=list)
    raw_meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "JobLead":
        company = str(data.get("company") or "").strip()
        title = str(data.get("title") or "").strip()
        source_id = str(data.get("source_id") or "manual").strip()
        city = str(data.get("city") or "").strip()
        key = str(data.get("key") or make_lead_key(source_id, company, title, city))
        return cls(
            key=key,
            source_id=source_id,
            source_label=str(data.get("source_label") or source_id),
            company=company,
            title=title,
            city=city,
            salary=str(data.get("salary") or "").strip(),
            url=safe_http_url(str(data.get("url") or "")),
            channel=str(data.get("channel") or "").strip(),
            kind=str(data.get("kind") or "campus") if str(data.get("kind") or "") in KINDS else "campus",
            track=str(data.get("track") or "general") if str(data.get("track") or "") in TRACKS else "general",
            org_property=str(data.get("org_property") or "").strip(),
            posted_at=str(data.get("posted_at") or "").strip(),
            deadline=str(data.get("deadline") or "").strip(),
            jd=str(data.get("jd") or "").strip(),
            score=int(data.get("score") or 0),
            matched_tags=list(data.get("matched_tags") or []),
            raw_meta=dict(data.get("raw_meta") or {}),
        )


# ---- 事件溯源投递状态机 ----

STATES: tuple[str, ...] = (
    "inbox",
    "shortlisted",
    "applied",
    "assessment",
    "interview_1",
    "interview_2",
    "hr_interview",
    "offer",
    "rejected",
    "withdrawn",
    "archived",
)

STATE_LABELS: dict[str, str] = {
    "inbox": "待筛选",
    "shortlisted": "想投",
    "applied": "已投递",
    "assessment": "笔试/测评",
    "interview_1": "一面",
    "interview_2": "二面",
    "hr_interview": "HR 面",
    "offer": "Offer",
    "rejected": "已挂",
    "withdrawn": "已放弃",
    "archived": "已归档",
}

ACTIVE_PROCESS_STATES = frozenset(
    {"applied", "assessment", "interview_1", "interview_2", "hr_interview"}
)
TERMINAL_STATES = frozenset({"offer", "rejected", "withdrawn", "archived"})

_PIPELINE = ("applied", "assessment", "interview_1", "interview_2", "hr_interview", "offer")

ALLOWED_EDGES: dict[str, tuple[str, ...]] = {
    "inbox": ("shortlisted", "applied", "withdrawn", "archived"),
    "shortlisted": ("inbox", "applied", "withdrawn", "archived"),
    "applied": ("assessment", "interview_1", "interview_2", "hr_interview", "rejected", "withdrawn", "archived"),
    "assessment": _PIPELINE[2:] + ("rejected", "withdrawn", "archived"),
    "interview_1": _PIPELINE[3:] + ("rejected", "withdrawn", "archived"),
    "interview_2": _PIPELINE[4:] + ("rejected", "withdrawn", "archived"),
    "hr_interview": ("offer", "rejected", "withdrawn", "archived"),
    "offer": ("archived", "withdrawn"),
    "rejected": ("archived",),
    "withdrawn": ("archived", "shortlisted"),
    "archived": ("shortlisted", "applied"),
}


def can_transition(from_state: str, to_state: str) -> bool:
    if to_state not in STATES:
        return False
    return to_state in ALLOWED_EDGES.get(from_state, ())


def parse_iso_date(value: str) -> date | None:
    if not value:
        return None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(value).strip())
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def parse_iso_dt(value: str) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(raw)
        return dt.replace(tzinfo=None)
    except ValueError:
        d = parse_iso_date(raw)
        if d:
            return datetime(d.year, d.month, d.day)
        return None


def fold_events(
    events: list[dict[str, Any]],
    *,
    today: date | None = None,
    silence_days: int = 7,
    ddl_warn_days: int = 3,
) -> dict[str, dict[str, Any]]:
    """将只追加事件流折叠为每个投递条目的当前状态快照。"""
    ref_today = today or date.today()
    apps: dict[str, dict[str, Any]] = {}

    for ev in events:
        app_id = str(ev.get("app_id") or "").strip()
        if not app_id:
            continue
        etype = str(ev.get("type") or "").strip()
        at = str(ev.get("at") or "").strip()

        if etype == "created":
            if app_id in apps:
                continue
            init_stage = str(ev.get("stage") or "shortlisted")
            if init_stage not in STATES:
                init_stage = "shortlisted"
            apps[app_id] = {
                "app_id": app_id,
                "lead_key": str(ev.get("lead_key") or ""),
                "company": str(ev.get("company") or ""),
                "title": str(ev.get("title") or ""),
                "city": str(ev.get("city") or ""),
                "url": safe_http_url(str(ev.get("url") or "")),
                "kind": str(ev.get("kind") or "intern"),
                "track": str(ev.get("track") or "general"),
                "stage": init_stage,
                "stage_history": [init_stage],
                "deadline": str(ev.get("deadline") or ""),
                "applied_at": at[:10] if init_stage == "applied" else "",
                "created_at": at,
                "updated_at": at,
                "notes": [],
                "timeline": [
                    {
                        "type": "created",
                        "at": at,
                        "stage": init_stage,
                        "detail": f"加入看板（{STATE_LABELS.get(init_stage, init_stage)}）",
                    }
                ],
            }
            if ev.get("note"):
                apps[app_id]["notes"].append({"at": at, "text": str(ev["note"])})
            continue

        app = apps.get(app_id)
        if not app:
            continue

        if etype == "stage_change":
            to_stage = str(ev.get("to_stage") or "")
            if to_stage not in STATES:
                continue
            if not can_transition(app["stage"], to_stage):
                continue
            prev = app["stage"]
            app["stage"] = to_stage
            app["stage_history"].append(to_stage)
            if to_stage == "applied" and not app["applied_at"]:
                app["applied_at"] = at[:10]
            app["updated_at"] = at
            app["timeline"].append(
                {
                    "type": "stage_change",
                    "at": at,
                    "from_stage": prev,
                    "to_stage": to_stage,
                    "detail": f"{STATE_LABELS.get(prev, prev)} → {STATE_LABELS.get(to_stage, to_stage)}",
                }
            )
        elif etype == "correct":
            to_stage = str(ev.get("to_stage") or "")
            if to_stage not in STATES:
                continue
            prev = app["stage"]
            app["stage"] = to_stage
            app["stage_history"].append(to_stage)
            if to_stage == "applied" and not app["applied_at"]:
                app["applied_at"] = at[:10]
            app["updated_at"] = at
            reason = str(ev.get("reason") or "手动更正").strip()
            app["timeline"].append(
                {
                    "type": "correct",
                    "at": at,
                    "from_stage": prev,
                    "to_stage": to_stage,
                    "detail": f"更正：{STATE_LABELS.get(prev, prev)} → {STATE_LABELS.get(to_stage, to_stage)}（{reason}）",
                }
            )
        elif etype == "undo":
            if len(app["stage_history"]) > 1:
                reverted = app["stage_history"].pop()
                restored = app["stage_history"][-1]
                app["stage"] = restored
                app["updated_at"] = at
                app["timeline"].append(
                    {
                        "type": "undo",
                        "at": at,
                        "reverted": reverted,
                        "restored": restored,
                        "detail": f"撤销：{STATE_LABELS.get(reverted, reverted)} → 回到 {STATE_LABELS.get(restored, restored)}",
                    }
                )
        elif etype == "deadline_set":
            ddl = str(ev.get("deadline") or "").strip()
            if ddl and parse_iso_date(ddl) is None:
                continue
            app["deadline"] = ddl
            app["updated_at"] = at
            app["timeline"].append(
                {
                    "type": "deadline_set",
                    "at": at,
                    "deadline": ddl,
                    "detail": f"设置截止日期：{ddl}" if ddl else "清除截止日期",
                }
            )
        elif etype == "note":
            text = str(ev.get("text") or "").strip()
            if text:
                app["notes"].append({"at": at, "text": text})
                app["updated_at"] = at
                app["timeline"].append(
                    {
                        "type": "note",
                        "at": at,
                        "detail": f"备注：{text[:80]}",
                    }
                )

    # 补充派生字段：days_until_deadline, days_since_update, is_silent, is_ddl_urgent
    for app in apps.values():
        app["stage_label"] = STATE_LABELS.get(app["stage"], app["stage"])
        app["kind_label"] = KIND_LABELS.get(app["kind"], app["kind"])
        app["track_label"] = TRACK_LABELS.get(app["track"], app["track"])
        app["allowed_next"] = list(ALLOWED_EDGES.get(app["stage"], ()))
        app["can_undo"] = len(app["stage_history"]) > 1

        ddl_date = parse_iso_date(app["deadline"])
        if ddl_date is not None:
            days_left = (ddl_date - ref_today).days
            app["days_until_deadline"] = days_left
            app["is_ddl_urgent"] = (
                app["stage"] in {"inbox", "shortlisted"}
                and 0 <= days_left <= ddl_warn_days
            )
            app["is_ddl_overdue"] = (
                app["stage"] in {"inbox", "shortlisted"} and days_left < 0
            )
        else:
            app["days_until_deadline"] = None
            app["is_ddl_urgent"] = False
            app["is_ddl_overdue"] = False

        upd_dt = parse_iso_dt(app["updated_at"])
        if upd_dt is not None:
            idle_days = max(0, (ref_today - upd_dt.date()).days)
            app["days_since_update"] = idle_days
            app["is_silent"] = (
                app["stage"] in ACTIVE_PROCESS_STATES and idle_days >= silence_days
            )
        else:
            app["days_since_update"] = 0
            app["is_silent"] = False

    return apps
