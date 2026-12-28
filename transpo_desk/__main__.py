"""__main__.py —— transpo-job-desk 命令行入口。"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from pathlib import Path
import sys
import webbrowser

from transpo_desk.core.classifier import classify_and_score, load_profile
from transpo_desk.core.digest import build_daily_digest
from transpo_desk.core.importer import smart_import
from transpo_desk.core.model import JobLead, make_lead_key
from transpo_desk.core.site_builder import build_static_site
from transpo_desk.notify.push import configured_channels, push_all
from transpo_desk.server import serve
from transpo_desk.sources.registry import run_scan
from transpo_desk.store.events import append_event, get_applications
from transpo_desk.store.health import append_health, summarize_health
from transpo_desk.store.leads import add_manual_leads, read_all_leads, write_auto_leads
from transpo_desk.store.lifecycle import update_lifecycle

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def _seed_demo(data_dir: Path) -> None:
    """生成一套贴近东南大学交通运输规划与管理双轨求职的示例数据（独立目录演示用）。"""
    profile = load_profile()
    today = date.today()
    now_iso = datetime.now().isoformat(timespec="seconds")
    raw_items = [
        JobLead(
            key=make_lead_key("ncss", "苏交科集团股份有限公司", "交通规划工程师（暑期实习）", "南京", "demo-1"),
            source_id="ncss",
            source_label="国家大学生就业服务平台 (24365)",
            company="苏交科集团股份有限公司",
            title="交通规划工程师（暑期实习）",
            city="南京",
            salary="180-220/天",
            url="https://www.jsti.com/",
            channel="国家大学生就业服务平台",
            kind="summer_intern",
            track="planning_soe",
            org_property="国有企业",
            posted_at=today.isoformat(),
            deadline=(today + timedelta(days=2)).isoformat(),
            jd="负责综合交通规划、轨道交通线网评估与客流预测建模，熟悉 TransCAD / GIS / Python 优先，东南大学等交通相关专业硕士优先。",
        ),
        JobLead(
            key=make_lead_key("moka", "滴滴", "出行策略与交通仿真算法实习生（日常实习）", "北京/上海", "demo-2"),
            source_id="moka",
            source_label="Moka 官网直连 · 滴滴",
            company="滴滴",
            title="出行策略与交通仿真算法实习生（日常实习）",
            city="上海/北京",
            salary="300-400/天",
            url="https://app.mokahr.com/campus_apply/didiglobal",
            channel="企业官网",
            kind="daily_intern",
            track="smart_mobility",
            posted_at=today.isoformat(),
            jd="参与城市交通信号配时、网约车供需调度与 SUMO 微观仿真评估，掌握 Python、运筹优化或时空数据挖掘。",
        ),
        JobLead(
            key=make_lead_key("meituan", "美团", "即时配送路径规划运筹实习生", "上海", "demo-3"),
            source_id="meituan",
            source_label="美团招聘官网（实习通道）",
            company="美团",
            title="即时配送路径规划运筹实习生",
            city="上海",
            salary="280-350/天",
            url="https://zhaopin.meituan.com/",
            channel="企业官网",
            kind="intern",
            track="smart_mobility",
            posted_at=today.isoformat(),
            jd="负责无人车/骑手混合配送网络建模、路径规划与调度优化算法研究。",
        ),
        JobLead(
            key=make_lead_key("ncss", "南京地铁集团有限公司", "轨道交通线网规划（2027届秋招）", "南京", "demo-4"),
            source_id="ncss",
            source_label="国家大学生就业服务平台 (24365)",
            company="南京地铁集团有限公司",
            title="轨道交通线网规划（2027届秋招）",
            city="南京",
            salary="12-16K/月",
            url="https://www.njmetro.com.cn/",
            channel="国家大学生就业服务平台",
            kind="campus_autumn",
            track="planning_soe",
            org_property="国有企业",
            posted_at=today.isoformat(),
            deadline=(today + timedelta(days=5)).isoformat(),
            jd="开展轨道交通客流预测、线网规划衔接与枢纽换乘组织方案编制。",
        ),
        JobLead(
            key=make_lead_key("moka", "元戎启行", "自动驾驶规控仿真实习生", "深圳/北京", "demo-5"),
            source_id="moka",
            source_label="Moka 官网直连 · 元戎启行",
            company="元戎启行",
            title="自动驾驶规控仿真实习生",
            city="深圳",
            salary="300-450/天",
            url="https://app.mokahr.com/campus_apply/deeproute",
            channel="企业官网",
            kind="intern",
            track="smart_mobility",
            posted_at=today.isoformat(),
            jd="参与城市场景自动驾驶轨迹规划仿真、交通流背景车建模与指标评测体系建设。",
        ),
        JobLead(
            key=make_lead_key("manual", "深圳市城市交通规划设计研究中心", "智慧交通咨询与数据分析实习生", "深圳/南京", "demo-6"),
            source_id="manual",
            source_label="公告粘贴",
            company="深圳市城市交通规划设计研究中心",
            title="智慧交通咨询与数据分析实习生",
            city="深圳/南京",
            salary="200-260/天",
            url="https://www.sutpc.com/",
            channel="随手收录",
            kind="daily_intern",
            track="planning_soe",
            org_property="科研设计单位",
            posted_at=today.isoformat(),
            deadline=(today + timedelta(days=1)).isoformat(),
            jd="面向东南大学交通学院研究生开放，参与城市交通大模型、车路云一体化与综合交通规划项目。",
        ),
    ]
    scored = []
    for item in raw_items:
        item, _ = classify_and_score(item, profile)
        scored.append(item.to_dict())
    write_auto_leads(data_dir, scored, updated_at=now_iso)
    update_lifecycle(data_dir, scored, now_iso=now_iso, succeeded_source_ids={"ncss", "moka", "meituan"})
    append_health(
        data_dir,
        [
            {"id": "ncss", "label": "国家大学生就业服务平台 (24365)", "ok": True, "count": 2, "filtered": 1, "ms": 420},
            {"id": "moka", "label": "Moka 官网直连（出行/物流/智驾）", "ok": True, "count": 2, "filtered": 3, "ms": 680},
            {"id": "meituan", "label": "美团招聘官网（实习通道）", "ok": True, "count": 1, "filtered": 2, "ms": 310},
            {"id": "tencent", "label": "腾讯招聘官网（智慧交通/地图/出行）", "ok": True, "count": 0, "filtered": 4, "ms": 510},
        ],
        at_iso=now_iso,
        scanned=len(scored),
        added=len(scored),
    )

    # 演示投递台账（含 1 条紧急 DDL 和 1 条沉默提醒）
    old_dt = (datetime.now() - timedelta(days=9)).isoformat(timespec="seconds")
    append_event(
        data_dir,
        {
            "type": "created",
            "app_id": "demo-app-1",
            "lead_key": "manual:demo-6",
            "company": "深城交 (SUTPC)",
            "title": "智慧交通咨询与数据分析实习生",
            "city": "深圳/南京",
            "url": "https://www.sutpc.com/",
            "kind": "daily_intern",
            "track": "planning_soe",
            "stage": "shortlisted",
            "deadline": (today + timedelta(days=1)).isoformat(),
            "at": now_iso,
        },
    )
    append_event(
        data_dir,
        {
            "type": "created",
            "app_id": "demo-app-2",
            "lead_key": "moka:demo-2",
            "company": "滴滴",
            "title": "出行策略与交通仿真算法实习生",
            "city": "上海",
            "url": "https://app.mokahr.com/campus_apply/didiglobal",
            "kind": "daily_intern",
            "track": "smart_mobility",
            "stage": "applied",
            "at": old_dt,
        },
    )


def _cmd_scan(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    selected = [s.strip() for s in args.sources.split(",") if s.strip()] if args.sources else None
    res = run_scan(data_dir, selected_sources=selected, persist=True)
    print(f"[{res['at']}] 扫描完成：共收录 {res['total']} 条，新增 {len(res['new_keys'])} 条，下架 {len(res['gone_keys'])} 条，重挂 {len(res['reposted_keys'])} 条")
    for r in res["report"]:
        mark = "OK" if r["ok"] else "ERR"
        extra = f" | warn: {r['warning']}" if r.get("warning") else ""
        err = f" | err: {r['error']}" if r.get("error") else ""
        print(f"  - [{mark}] {r['id']:<8} {r['count']:>3} 条（过滤 {r['filtered']}，{r['ms']}ms）{extra}{err}")

    if args.push:
        profile = load_profile()
        new_set = set(res["new_keys"])
        apps = None if args.ci else get_applications(data_dir)
        title, md = build_daily_digest(
            res["leads"],
            new_keys=new_set if (not args.always_full and len(new_set) > 0) else (None if args.always_full else new_set),
            apps=apps,
            health_summary=res["health_summary"],
            profile=profile,
        )
        if not new_set and not args.always_full and args.ci:
            print("今日无新增岗位，跳过推送（可用 --always-full 强制推送）。")
            return 0
        channels = configured_channels()
        if not channels:
            print("未配置任何推送渠道环境变量（SERVERCHAN_SENDKEY / FEISHU_WEBHOOK 等），仅打印简报摘要：")
            print(md[:1200])
            return 0
        push_res = push_all(title, md, dry_run=args.dry_run)
        for pr in push_res:
            print(f"  - 推送 [{pr['channel']}] ok={pr['ok']}" + (" (dry-run)" if pr.get("dry_run") else ""))
    return 0


def _cmd_digest(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    profile = load_profile()
    leads = read_all_leads(data_dir)
    apps = get_applications(
        data_dir,
        silence_days=int(profile.get("silence_days") or 7),
        ddl_warn_days=int(profile.get("ddl_warn_days") or 3),
    )
    health = summarize_health(data_dir)
    title, md = build_daily_digest(leads, new_keys=None, apps=apps, health_summary=health, profile=profile)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
        print(f"已写入简报：{out_path}")
    else:
        print(md)
    if args.push:
        for pr in push_all(title, md, dry_run=args.dry_run):
            print(f"推送 [{pr['channel']}] ok={pr['ok']}")
    return 0


def _cmd_import(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    profile = load_profile()
    if args.file:
        raw = Path(args.file).read_text(encoding="utf-8-sig")
    elif args.text:
        raw = args.text
    else:
        raw = sys.stdin.read()
    leads = smart_import(raw, profile, use_llm=args.llm)
    if not leads:
        print("未识别出有效岗位。")
        return 1
    now_iso = datetime.now().isoformat(timespec="seconds")
    dict_leads = [x.to_dict() for x in leads]
    if not args.dry_run:
        add_manual_leads(data_dir, dict_leads, updated_at=now_iso)
        update_lifecycle(data_dir, dict_leads, now_iso=now_iso, succeeded_source_ids=None)
    print(f"识别并{'预览' if args.dry_run else '入库'} {len(dict_leads)} 条：")
    for item in dict_leads:
        print(f"  - [{item['kind']}/{item['track']}] {item['company']} · {item['title']}（{item['city']}，{item['score']}分）")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    srv = serve(host=args.host, port=args.port, data_dir=data_dir)
    url = f"http://{args.host}:{args.port}"
    print(f"交通求职工作台已启动：{url}")
    print(f"数据目录：{data_dir.resolve()}")
    print("按 Ctrl+C 停止服务。")
    if args.open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        srv.server_close()
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    _seed_demo(data_dir)
    print(f"已向 {data_dir.resolve()} 写入交通双轨示例数据（6 条岗位 + 2 条投递记录）。")
    return 0


def _cmd_build_site(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    out_dir = Path(args.out)
    res = build_static_site(data_dir, out_dir, site_url=args.site_url)
    st = res["stats"]
    print(
        f"静态网页已生成：{res['out_dir']}（共 {st['total_jobs']} 条，实习 {st['intern_jobs']} 条，今日新增 {st['new_today']} 条）"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="transpo_desk",
        description="东南大学及交通运输规划与管理双轨求职工作台 & 每日推送雷达（纯 Python 标准库）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="抓取公开招聘源并更新本地岗位池/生命周期/健康度")
    p_scan.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    p_scan.add_argument("--sources", default="", help="逗号分隔指定源，如 ncss,moka,meituan,tencent")
    p_scan.add_argument("--push", action="store_true", help="扫描后推送每日简报到已配置的手机渠道")
    p_scan.add_argument("--ci", action="store_true", help="GitHub Actions 无状态个人数据模式")
    p_scan.add_argument("--always-full", action="store_true", help="即使无新增也推送全量精选")
    p_scan.add_argument("--dry-run", action="store_true", help="演练推送不实际发送")
    p_scan.set_defaults(func=_cmd_scan)

    p_serve = sub.add_parser("serve", help="启动本地 Web 工作台")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=5188)
    p_serve.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    p_serve.add_argument("--open-browser", action="store_true")
    p_serve.set_defaults(func=_cmd_serve)

    p_digest = sub.add_parser("digest", help="生成每日 Markdown 简报")
    p_digest.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    p_digest.add_argument("--out", default="")
    p_digest.add_argument("--push", action="store_true")
    p_digest.add_argument("--dry-run", action="store_true")
    p_digest.set_defaults(func=_cmd_digest)

    p_imp = sub.add_parser("import", help="导入 TSV/CSV/JSON 或公众号/就业网纯文本公告")
    p_imp.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    p_imp.add_argument("--file", default="")
    p_imp.add_argument("--text", default="")
    p_imp.add_argument("--llm", action="store_true")
    p_imp.add_argument("--dry-run", action="store_true")
    p_imp.set_defaults(func=_cmd_import)

    p_demo = sub.add_parser("demo", help="向指定数据目录写入示例数据（便于预览体验）")
    p_demo.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    p_demo.set_defaults(func=_cmd_demo)

    p_site = sub.add_parser("build-site", help="生成可部署到 GitHub Pages 的纯静态在线网页")
    p_site.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    p_site.add_argument("--out", default="_site")
    p_site.add_argument("--site-url", default="")
    p_site.set_defaults(func=_cmd_build_site)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
