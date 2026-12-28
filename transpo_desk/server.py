"""server.py —— 本地工作台 HTTP 服务（纯标准库 ThreadingHTTPServer，仅监听 127.0.0.1）。"""

from __future__ import annotations

from datetime import date, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
from typing import Any
import urllib.parse
import uuid

from transpo_desk.core.classifier import load_profile
from transpo_desk.core.digest import build_daily_digest
from transpo_desk.core.importer import smart_import
from transpo_desk.core.model import (
    INTERN_KINDS,
    KIND_LABELS,
    STATES,
    STATE_LABELS,
    TRACK_LABELS,
    safe_http_url,
)
from transpo_desk.notify.push import configured_channels, push_all
from transpo_desk.sources.registry import load_sources_config, run_scan
from transpo_desk.store.events import append_event, get_applications
from transpo_desk.store.health import read_health_history, summarize_health
from transpo_desk.store.leads import add_manual_leads, read_all_leads
from transpo_desk.store.lifecycle import read_lifecycle

WEB_DIR = Path(__file__).resolve().parent / "web"


class WorkbenchHandler(BaseHTTPRequestHandler):
    data_dir: Path = Path("data")
    profile_path: Path | None = None
    sources_path: Path | None = None

    def log_message(self, format: str, *args: Any) -> None:
        return  # 安静运行，避免终端刷屏

    def _send_json(self, status: int, payload: Any) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        target = (WEB_DIR / clean).resolve()
        if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "未找到资源"})
            return
        ctype, _ = mimetypes.guess_type(target.name)
        if target.suffix == ".js":
            ctype = "application/javascript"
        elif target.suffix == ".css":
            ctype = "text/css"
        elif target.suffix == ".html":
            ctype = "text/html"
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_body_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > 2 * 1024 * 1024:
            raise ValueError("请求体过大（上限 2MB）")
        raw = self.rfile.read(length).decode("utf-8", errors="ignore")
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("JSON 请求体必须是对象")
        return parsed

    def _latest_new_keys(self) -> set[str]:
        lifecycle = read_lifecycle(self.data_dir)
        today_str = date.today().isoformat()
        return {
            k for k, v in lifecycle.items()
            if str(v.get("first_seen") or "").startswith(today_str)
        }

    def _enriched_jobs(self) -> list[dict[str, Any]]:
        leads = read_all_leads(self.data_dir)
        lifecycle = read_lifecycle(self.data_dir)
        today_str = date.today().isoformat()
        apps = get_applications(self.data_dir)
        tracked_keys = {a.get("lead_key") for a in apps.values() if a.get("lead_key")}

        out: list[dict[str, Any]] = []
        for item in leads:
            k = str(item.get("key") or "")
            meta = lifecycle.get(k) or {}
            row = dict(item)
            row["kind_label"] = KIND_LABELS.get(row.get("kind", ""), row.get("kind", ""))
            row["track_label"] = TRACK_LABELS.get(row.get("track", ""), row.get("track", ""))
            row["lc_status"] = str(meta.get("status") or "active")
            row["first_seen"] = str(meta.get("first_seen") or "")
            row["last_seen"] = str(meta.get("last_seen") or "")
            row["is_new"] = str(meta.get("first_seen") or "").startswith(today_str)
            row["is_tracked"] = k in tracked_keys
            row["url"] = safe_http_url(str(row.get("url") or ""))
            out.append(row)

        # 同时把已下线但在 lifecycle 中留有记录的条目附上（供 status=closed 查询）
        present_keys = {x.get("key") for x in out}
        for k, meta in lifecycle.items():
            if k not in present_keys and meta.get("status") == "gone":
                out.append(
                    {
                        "key": k,
                        "source_id": meta.get("source_id", ""),
                        "source_label": meta.get("source_id", ""),
                        "company": meta.get("company", ""),
                        "title": meta.get("title", ""),
                        "city": meta.get("city", ""),
                        "url": "",
                        "kind": "campus",
                        "kind_label": "已下线",
                        "track": "general",
                        "track_label": "已下线",
                        "score": 0,
                        "matched_tags": [],
                        "lc_status": "gone",
                        "first_seen": meta.get("first_seen", ""),
                        "last_seen": meta.get("last_seen", ""),
                        "is_new": False,
                        "is_tracked": k in tracked_keys,
                    }
                )
        return out

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path in {"/", "/index.html", "/styles.css", "/app.js"}:
            self._send_static(path)
            return

        if path == "/api/overview":
            profile = load_profile(self.profile_path)
            jobs = [j for j in self._enriched_jobs() if j["lc_status"] != "gone"]
            new_jobs = [j for j in jobs if j["is_new"]]
            intern_jobs = [j for j in jobs if j.get("kind") in INTERN_KINDS]
            new_interns = [j for j in new_jobs if j.get("kind") in INTERN_KINDS]
            apps = get_applications(
                self.data_dir,
                silence_days=int(profile.get("silence_days") or 7),
                ddl_warn_days=int(profile.get("ddl_warn_days") or 3),
            )
            stage_counts: dict[str, int] = {}
            for a in apps.values():
                st = a["stage"]
                stage_counts[st] = stage_counts.get(st, 0) + 1
            urgent_ddls = sorted(
                [a for a in apps.values() if a.get("is_ddl_urgent") or a.get("is_ddl_overdue")],
                key=lambda x: x.get("days_until_deadline") if x.get("days_until_deadline") is not None else 999,
            )
            silent_apps = sorted(
                [a for a in apps.values() if a.get("is_silent")],
                key=lambda x: x.get("days_since_update") or 0,
                reverse=True,
            )
            health = summarize_health(self.data_dir)
            top_interns = sorted(intern_jobs, key=lambda x: (1 if x["is_new"] else 0, int(x.get("score") or 0)), reverse=True)[:8]
            self._send_json(
                HTTPStatus.OK,
                {
                    "today": date.today().isoformat(),
                    "profile": {
                        "school": profile.get("school", ""),
                        "major": profile.get("major", ""),
                        "intern_first": bool(profile.get("intern_first", True)),
                    },
                    "stats": {
                        "total_jobs": len(jobs),
                        "intern_jobs": len(intern_jobs),
                        "new_today": len(new_jobs),
                        "new_interns": len(new_interns),
                        "total_apps": len(apps),
                        "urgent_ddls": len(urgent_ddls),
                        "silent_apps": len(silent_apps),
                        "unhealthy_sources": sum(1 for h in health if int(h.get("consecutive_failures") or 0) >= 2),
                    },
                    "stage_counts": stage_counts,
                    "urgent_ddls": urgent_ddls[:6],
                    "silent_apps": silent_apps[:6],
                    "top_interns": top_interns,
                    "health_summary": health,
                    "push_channels": configured_channels(),
                },
            )
            return

        if path == "/api/jobs":
            jobs = self._enriched_jobs()
            track = (qs.get("track") or ["all"])[0]
            kind = (qs.get("kind") or ["all"])[0]
            city = (qs.get("city") or [""])[0].strip()
            status = (qs.get("status") or ["active"])[0]
            only_new = (qs.get("only_new") or ["0"])[0] in {"1", "true"}
            q = (qs.get("q") or [""])[0].strip().lower()

            filtered: list[dict[str, Any]] = []
            for j in jobs:
                if status == "active" and j["lc_status"] == "gone":
                    continue
                if status == "closed" and j["lc_status"] != "gone":
                    continue
                if track != "all" and j.get("track") != track:
                    continue
                if kind == "intern_all" and j.get("kind") not in INTERN_KINDS:
                    continue
                elif kind == "campus_all" and j.get("kind") in INTERN_KINDS:
                    continue
                elif kind not in {"all", "intern_all", "campus_all"} and j.get("kind") != kind:
                    continue
                if city and city not in str(j.get("city") or ""):
                    continue
                if only_new and not j["is_new"]:
                    continue
                if q:
                    blob = f"{j.get('company','')} {j.get('title','')} {j.get('city','')} {j.get('jd','')}".lower()
                    if q not in blob:
                        continue
                filtered.append(j)
            filtered.sort(key=lambda x: (1 if x["is_new"] else 0, int(x.get("score") or 0)), reverse=True)
            self._send_json(HTTPStatus.OK, {"total": len(filtered), "jobs": filtered[:300]})
            return

        if path == "/api/applications":
            profile = load_profile(self.profile_path)
            apps = get_applications(
                self.data_dir,
                silence_days=int(profile.get("silence_days") or 7),
                ddl_warn_days=int(profile.get("ddl_warn_days") or 3),
            )
            items = sorted(apps.values(), key=lambda x: x.get("updated_at") or "", reverse=True)
            self._send_json(
                HTTPStatus.OK,
                {"states": list(STATES), "labels": STATE_LABELS, "applications": items},
            )
            return

        if path == "/api/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "summary": summarize_health(self.data_dir),
                    "history": read_health_history(self.data_dir, limit=20),
                    "push_channels": configured_channels(),
                },
            )
            return

        if path == "/api/watchlist":
            cfg = load_sources_config(self.sources_path)
            self._send_json(HTTPStatus.OK, {"categories": cfg.get("watchlist") or []})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "接口不存在"})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_body_json()
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if path == "/api/scan":
            sources = body.get("sources")
            selected = [str(x) for x in sources] if isinstance(sources, list) and sources else None
            res = run_scan(
                self.data_dir,
                selected_sources=selected,
                profile_path=self.profile_path,
                sources_path=self.sources_path,
                persist=True,
            )
            self._send_json(
                HTTPStatus.OK,
                {
                    "at": res["at"],
                    "total": res["total"],
                    "added": len(res["new_keys"]),
                    "gone": len(res["gone_keys"]),
                    "reposted": len(res["reposted_keys"]),
                    "report": res["report"],
                    "health_summary": res["health_summary"],
                },
            )
            return

        if path == "/api/import":
            raw_text = str(body.get("text") or "").strip()
            dry_run = bool(body.get("dry_run", False))
            use_llm = bool(body.get("use_llm", False))
            if not raw_text:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "请先粘贴公告文字、TSV 表格或 JSON"})
                return
            profile = load_profile(self.profile_path)
            leads = smart_import(raw_text, profile, use_llm=use_llm)
            if not leads:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "未能识别出有效岗位，请检查格式"})
                return
            dict_leads = [x.to_dict() for x in leads]
            if not dry_run:
                now_iso = datetime.now().isoformat(timespec="seconds")
                add_manual_leads(self.data_dir, dict_leads, updated_at=now_iso)
                from transpo_desk.store.lifecycle import update_lifecycle
                update_lifecycle(self.data_dir, dict_leads, now_iso=now_iso, succeeded_source_ids=None)
            for item in dict_leads:
                item["kind_label"] = KIND_LABELS.get(item.get("kind", ""), item.get("kind", ""))
                item["track_label"] = TRACK_LABELS.get(item.get("track", ""), item.get("track", ""))
            self._send_json(
                HTTPStatus.OK,
                {"dry_run": dry_run, "count": len(dict_leads), "leads": dict_leads},
            )
            return

        if path == "/api/applications":
            company = str(body.get("company") or "").strip()
            title = str(body.get("title") or "").strip()
            if not company or not title:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "公司和岗位名不能为空"})
                return
            raw_url = str(body.get("url") or "").strip()
            if raw_url and not safe_http_url(raw_url):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "仅允许 http:// 或 https:// 链接"})
                return
            stage = str(body.get("stage") or "shortlisted")
            if stage not in STATES:
                stage = "shortlisted"
            app_id = uuid.uuid4().hex[:10]
            ev = append_event(
                self.data_dir,
                {
                    "type": "created",
                    "app_id": app_id,
                    "lead_key": str(body.get("lead_key") or ""),
                    "company": company,
                    "title": title,
                    "city": str(body.get("city") or "").strip(),
                    "url": safe_http_url(raw_url),
                    "kind": str(body.get("kind") or "intern"),
                    "track": str(body.get("track") or "general"),
                    "stage": stage,
                    "deadline": str(body.get("deadline") or "").strip(),
                    "note": str(body.get("note") or "").strip(),
                },
            )
            apps = get_applications(self.data_dir)
            self._send_json(HTTPStatus.CREATED, {"app_id": app_id, "event": ev, "application": apps.get(app_id)})
            return

        if path == "/api/applications/event":
            app_id = str(body.get("app_id") or "").strip()
            etype = str(body.get("type") or "").strip()
            if not app_id or etype not in {"stage_change", "correct", "undo", "deadline_set", "note"}:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "无效的投递编号或事件类型"})
                return
            apps_before = get_applications(self.data_dir)
            if app_id not in apps_before:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "投递记录不存在"})
                return
            payload: dict[str, Any] = {"type": etype, "app_id": app_id}
            if etype in {"stage_change", "correct"}:
                to_stage = str(body.get("to_stage") or "").strip()
                if to_stage not in STATES:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"无效状态: {to_stage}"})
                    return
                payload["to_stage"] = to_stage
                if etype == "correct":
                    payload["reason"] = str(body.get("reason") or "手动更正").strip()
            elif etype == "deadline_set":
                payload["deadline"] = str(body.get("deadline") or "").strip()
            elif etype == "note":
                payload["text"] = str(body.get("text") or "").strip()
                if not payload["text"]:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "备注不能为空"})
                    return
            append_event(self.data_dir, payload)
            apps_after = get_applications(self.data_dir)
            self._send_json(HTTPStatus.OK, {"application": apps_after.get(app_id)})
            return

        if path == "/api/digest":
            profile = load_profile(self.profile_path)
            leads = [j for j in self._enriched_jobs() if j["lc_status"] != "gone"]
            only_new = bool(body.get("only_new", False))
            new_keys = self._latest_new_keys() if only_new else None
            apps = get_applications(
                self.data_dir,
                silence_days=int(profile.get("silence_days") or 7),
                ddl_warn_days=int(profile.get("ddl_warn_days") or 3),
            )
            health = summarize_health(self.data_dir)
            title, markdown = build_daily_digest(
                leads,
                new_keys=new_keys,
                apps=apps,
                health_summary=health,
                profile=profile,
            )
            push_results = []
            if body.get("send_push"):
                push_results = push_all(title, markdown, dry_run=bool(body.get("dry_run", False)))
            self._send_json(
                HTTPStatus.OK,
                {
                    "title": title,
                    "markdown": markdown,
                    "push_channels": configured_channels(),
                    "push_results": push_results,
                },
            )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "接口不存在"})


def serve(
    *,
    host: str = "127.0.0.1",
    port: int = 5188,
    data_dir: Path,
    profile_path: Path | None = None,
    sources_path: Path | None = None,
) -> ThreadingHTTPServer:
    handler_cls = type(
        "ConfiguredWorkbenchHandler",
        (WorkbenchHandler,),
        {
            "data_dir": data_dir,
            "profile_path": profile_path,
            "sources_path": sources_path,
        },
    )
    server = ThreadingHTTPServer((host, port), handler_cls)
    return server
