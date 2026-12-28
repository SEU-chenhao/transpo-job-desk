"""core/site_builder.py —— 生成可部署至 GitHub Pages 的响应式静态在线网页。

安全与隐私红线：
- 仅导出公开招聘岗位池（leads）、生命周期元信息（lifecycle）、数据源健康摘要（health）与权威入口清单（watchlist）；
- 严禁读取或导出个人投递账本（events.jsonl）或任何本地私密数据；
- 「我的收藏 / 投递进度」纯存储在访问者自己的浏览器 localStorage 中，不同设备互不泄露。
"""

from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
from typing import Any

from transpo_desk.core.classifier import load_profile
from transpo_desk.core.model import INTERN_KINDS, KIND_LABELS, TRACK_LABELS, safe_http_url
from transpo_desk.sources.registry import load_sources_config
from transpo_desk.store.health import summarize_health
from transpo_desk.store.leads import read_all_leads
from transpo_desk.store.lifecycle import read_lifecycle

_SITE_INDEX_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>交通求职雷达 · Transpo Job Desk</title>
  <link rel="stylesheet" href="./styles.css" />
</head>
<body>
  <header class="topbar">
    <div class="container topbar-inner">
      <div class="brand">
        <span class="brand-logo" aria-hidden="true">🚦</span>
        <div>
          <h1>交通求职雷达</h1>
          <p class="subtitle" id="siteSubtitle">东南大学 · 交通运输规划与管理双轨追踪</p>
        </div>
      </div>
      <div class="updated-pill" id="updatedPill">数据加载中...</div>
    </div>
  </header>

  <main class="container">
    <section class="stats-row" id="statsRow" aria-label="关键统计"></section>

    <nav class="tabs" id="tabs" role="tablist">
      <button class="tab active" data-tab="intern" role="tab">实习优先</button>
      <button class="tab" data-tab="all" role="tab">全部岗位</button>
      <button class="tab" data-tab="saved" role="tab">我的收藏 <span class="tab-count" id="savedCount">0</span></button>
      <button class="tab" data-tab="watchlist" role="tab">权威入口 &amp; 状态</button>
    </nav>

    <!-- 过滤栏（实习优先 / 全部岗位共用） -->
    <section class="filters card" id="filterBar">
      <div class="pill-group" id="trackPills">
        <button class="pill active" data-track="all">全部赛道</button>
        <button class="pill" data-track="planning_soe">规划设计 / 央国企</button>
        <button class="pill" data-track="smart_mobility">智慧交通 / 出行 / 智驾</button>
      </div>
      <div class="filter-inputs">
        <input type="search" id="searchInput" placeholder="搜索公司、岗位或关键词（如 规划 / 仿真 / 地铁）" />
        <input type="text" id="cityInput" placeholder="城市（如 南京 / 上海）" />
        <label class="toggle">
          <input type="checkbox" id="onlyNewToggle" />
          <span>仅今日新增</span>
        </label>
      </div>
      <div class="result-hint" id="resultHint"></div>
    </section>

    <!-- 1 & 2. 岗位列表 -->
    <section id="panelJobs">
      <div id="jobsContainer" class="job-list"></div>
      <div class="load-more-wrap hidden" id="loadMoreWrap">
        <button class="btn btn-outline" id="btnLoadMore">加载更多岗位</button>
      </div>
    </section>

    <!-- 3. 我的收藏（纯浏览器 localStorage） -->
    <section id="panelSaved" class="hidden">
      <div class="card saved-head">
        <div>
          <h3>我的收藏与进度（仅保存在当前设备浏览器）</h3>
          <p class="muted">数据保存在本机 localStorage，不会上传到任何服务器，他人打开本网址看不到你的收藏。</p>
        </div>
        <button class="btn btn-outline btn-sm" id="btnExportSaved">导出 JSON</button>
      </div>
      <div id="savedContainer" class="job-list"></div>
    </section>

    <!-- 4. 权威入口 & 数据源状态 -->
    <section id="panelWatchlist" class="hidden">
      <div class="card">
        <h3>权威入口与交通行业目标单位清单</h3>
        <p class="muted">部分设计院、地铁、交投及东大就业网（91job）需要校内认证或仅发公众号推文，建议定期点击下列官方入口核验。</p>
        <div id="watchlistContainer" class="wl-grid"></div>
      </div>
      <div class="card">
        <h3>数据源运行状态</h3>
        <div class="table-wrap" id="healthContainer"></div>
      </div>
    </section>
  </main>

  <footer class="footer container">
    <p>由开源项目 <a href="https://github.com/SEU-chenhao/transpo-job-desk" target="_blank" rel="noopener noreferrer">transpo-job-desk</a> 自动构建部署 · 仅展示公开免登录官方招聘源与原链接</p>
  </footer>

  <div class="toast hidden" id="toast"></div>
  <script src="./app.js"></script>
</body>
</html>
"""

_SITE_STYLES_CSS = """:root {
  --bg: #f6f4ef;
  --surface: #ffffff;
  --surface-alt: #faf9f5;
  --line: #e4dfd4;
  --text: #1c2623;
  --muted: #606d69;
  --accent: #1d5c4c;
  --accent-soft: #e4f1ed;
  --smart: #1d4ed8;
  --smart-soft: #dbeafe;
  --warn: #b45309;
  --warn-soft: #fef3c7;
  --ok: #15803d;
  --ok-soft: #dcfce7;
  --danger: #b91c1c;
  --danger-soft: #fee2e2;
  --radius: 12px;
  --shadow: 0 2px 10px rgba(24, 34, 30, 0.05);
}

* { box-sizing: border-box; }

body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
}

.container {
  max-width: 1080px;
  margin: 0 auto;
  padding: 0 16px;
}

.topbar {
  background: var(--surface);
  border-bottom: 1px solid var(--line);
  padding: 16px 0;
  position: sticky;
  top: 0;
  z-index: 20;
}

.topbar-inner {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
}

.brand-logo {
  width: 40px;
  height: 40px;
  border-radius: 10px;
  background: var(--accent-soft);
  display: grid;
  place-items: center;
  font-size: 20px;
  flex-shrink: 0;
}

.brand h1 {
  margin: 0;
  font-size: 19px;
  line-height: 1.2;
}

.subtitle {
  margin: 2px 0 0;
  font-size: 12.5px;
  color: var(--muted);
}

.updated-pill {
  font-size: 12px;
  color: var(--accent);
  background: var(--accent-soft);
  padding: 5px 10px;
  border-radius: 999px;
  font-weight: 500;
}

.stats-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 18px 0 14px;
}

.stat {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 12px 14px;
  box-shadow: var(--shadow);
}

.stat-label { font-size: 12px; color: var(--muted); }
.stat-val { font-size: 24px; font-weight: 700; color: var(--accent); margin-top: 2px; }
.stat-val.smart { color: var(--smart); }
.stat-val.warn { color: var(--warn); }

.tabs {
  display: flex;
  gap: 8px;
  overflow-x: auto;
  padding-bottom: 4px;
  margin-bottom: 12px;
  scrollbar-width: none;
}
.tabs::-webkit-scrollbar { display: none; }

.tab {
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--text);
  padding: 8px 14px;
  border-radius: 999px;
  font-size: 13.5px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.tab.active {
  background: var(--accent);
  border-color: var(--accent);
  color: #fff;
}
.tab-count {
  font-size: 11px;
  background: rgba(0, 0, 0, 0.08);
  padding: 1px 6px;
  border-radius: 999px;
}
.tab.active .tab-count { background: rgba(255, 255, 255, 0.25); }

.card {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 14px 16px;
  margin-bottom: 14px;
  box-shadow: var(--shadow);
}
.card h3 { margin: 0 0 6px; font-size: 15px; }
.muted { color: var(--muted); font-size: 13px; margin: 0; }

.filters { display: flex; flex-direction: column; gap: 10px; }
.pill-group { display: flex; gap: 8px; flex-wrap: wrap; }
.pill {
  border: 1px solid var(--line);
  background: var(--surface-alt);
  color: var(--text);
  border-radius: 999px;
  padding: 5px 12px;
  font-size: 12.5px;
  cursor: pointer;
}
.pill.active {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
  font-weight: 600;
}

.filter-inputs {
  display: grid;
  grid-template-columns: 1fr 160px auto;
  gap: 8px;
  align-items: center;
}

input[type="search"], input[type="text"], input[type="date"], select {
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 8px 10px;
  font-size: 13.5px;
  background: #fff;
  color: var(--text);
  width: 100%;
}

.toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  white-space: nowrap;
  cursor: pointer;
}
.result-hint { font-size: 12px; color: var(--muted); }

.job-list { display: flex; flex-direction: column; gap: 10px; }
.job-card {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: 14px 16px;
  box-shadow: var(--shadow);
  display: flex;
  justify-content: space-between;
  gap: 12px;
}
.job-body { flex: 1; min-width: 0; }
.badges { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 6px; }
.badge {
  display: inline-block;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
}
.b-new { background: var(--ok-soft); color: var(--ok); }
.b-intern { background: var(--warn-soft); color: var(--warn); }
.b-plan { background: var(--accent-soft); color: var(--accent); }
.b-smart { background: var(--smart-soft); color: var(--smart); }
.b-plain { background: #efede6; color: #4b5563; font-weight: 500; }

.job-title {
  display: block;
  font-size: 15.5px;
  font-weight: 600;
  color: var(--text);
  text-decoration: none;
  word-break: break-word;
}
.job-title:hover { color: var(--accent); text-decoration: underline; }
.job-meta {
  font-size: 13px;
  color: var(--muted);
  margin-top: 4px;
}
.tag-row { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 8px; }

.job-side {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  justify-content: space-between;
  gap: 8px;
  min-width: 92px;
  flex-shrink: 0;
}
.score {
  font-size: 14px;
  font-weight: 700;
  color: var(--accent);
  background: var(--accent-soft);
  padding: 3px 10px;
  border-radius: 999px;
}

.saved-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.saved-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-top: 10px;
}
.saved-controls select, .saved-controls input[type="date"] {
  width: auto;
  font-size: 12.5px;
  padding: 5px 8px;
}

.btn {
  border: 1px solid transparent;
  border-radius: 8px;
  padding: 7px 12px;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
}
.btn-sm { padding: 5px 10px; font-size: 12px; }
.btn-outline { background: #fff; border-color: var(--line); color: var(--text); }
.btn-outline:hover { background: var(--surface-alt); }
.btn-saved { background: var(--accent-soft); border-color: var(--accent); color: var(--accent); font-weight: 600; }
.btn-danger { background: #fff; border-color: #f3c4c4; color: var(--danger); }

.load-more-wrap { text-align: center; margin: 16px 0; }

.wl-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 12px;
}
.wl-group {
  background: var(--surface-alt);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 12px;
}
.wl-group h4 { margin: 0 0 8px; font-size: 14px; color: var(--accent); }
.wl-item { margin-bottom: 8px; font-size: 13px; }
.wl-item a { color: var(--text); font-weight: 600; text-decoration: none; }
.wl-item a:hover { color: var(--accent); text-decoration: underline; }
.wl-note { color: var(--muted); font-size: 12px; }

.table-wrap { overflow-x: auto; margin-top: 8px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; min-width: 480px; }
th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--line); }
th { color: var(--muted); font-weight: 600; }

.footer {
  padding: 24px 16px 36px;
  text-align: center;
  color: var(--muted);
  font-size: 12.5px;
}
.footer a { color: var(--accent); text-decoration: none; }
.footer a:hover { text-decoration: underline; }

.hidden { display: none !important; }
.empty {
  text-align: center;
  padding: 28px 16px;
  color: var(--muted);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
}

.toast {
  position: fixed;
  left: 50%;
  bottom: 20px;
  transform: translateX(-50%);
  background: #1c2623;
  color: #fff;
  padding: 9px 16px;
  border-radius: 999px;
  font-size: 13px;
  z-index: 50;
}

@media (max-width: 680px) {
  .stats-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .filter-inputs { grid-template-columns: 1fr; }
  .wl-grid { grid-template-columns: 1fr; }
  .job-card { flex-direction: column; }
  .job-side { flex-direction: row; align-items: center; width: 100%; justify-content: space-between; }
}
"""

_SITE_APP_JS = """(function () {
  "use strict";

  const STORAGE_KEY = "transpo_job_desk_saved_v1";
  const INTERN_KINDS = new Set(["daily_intern", "summer_intern", "intern"]);
  const STAGE_OPTIONS = ["想投", "已投递", "笔试/测评", "面试中", "Offer", "已结束"];
  const PAGE_SIZE = 40;

  let siteData = { jobs: [], watchlist: [], health: [], stats: {} };
  let activeTab = "intern";
  let trackFilter = "all";
  let visibleCount = PAGE_SIZE;

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeUrl(url) {
    const raw = String(url ?? "").trim();
    return /^https?:\\/\\//i.test(raw) ? raw : "";
  }

  function toast(msg) {
    const el = document.getElementById("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => el.classList.add("hidden"), 2200);
  }

  function readSaved() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : {};
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch {
      return {};
    }
  }

  function writeSaved(map) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(map));
    } catch {
      toast("浏览器存储空间不足，无法保存");
    }
    updateSavedCount(map);
  }

  function updateSavedCount(map) {
    const count = Object.keys(map || readSaved()).length;
    document.getElementById("savedCount").textContent = String(count);
  }

  function renderStats() {
    const s = siteData.stats || {};
    document.getElementById("statsRow").innerHTML = `
      <div class="stat"><div class="stat-label">今日新增</div><div class="stat-val warn">${esc(s.new_today ?? 0)}</div></div>
      <div class="stat"><div class="stat-label">在招实习</div><div class="stat-val">${esc(s.intern_jobs ?? 0)}</div></div>
      <div class="stat"><div class="stat-label">规划 / 央国企</div><div class="stat-val">${esc(s.planning_soe ?? 0)}</div></div>
      <div class="stat"><div class="stat-label">智慧交通 / 智驾</div><div class="stat-val smart">${esc(s.smart_mobility ?? 0)}</div></div>
    `;
    const prof = siteData.profile || {};
    if (prof.school || prof.major) {
      document.getElementById("siteSubtitle").textContent = `${prof.school || ""} · ${prof.major || ""}双轨追踪`;
    }
    const upd = siteData.generated_at ? siteData.generated_at.replace("T", " ").slice(0, 16) : "暂无";
    document.getElementById("updatedPill").textContent = `更新于 ${upd}`;
  }

  function filteredJobs() {
    const q = document.getElementById("searchInput").value.trim().toLowerCase();
    const city = document.getElementById("cityInput").value.trim().toLowerCase();
    const onlyNew = document.getElementById("onlyNewToggle").checked;

    return (siteData.jobs || []).filter((j) => {
      if (activeTab === "intern" && !INTERN_KINDS.has(j.kind)) return false;
      if (trackFilter !== "all" && j.track !== trackFilter) return false;
      if (onlyNew && !j.is_new) return false;
      if (city && !String(j.city || "").toLowerCase().includes(city)) return false;
      if (q) {
        const hay = `${j.company || ""} ${j.title || ""} ${j.city || ""} ${j.jd || ""} ${(j.matched_tags || []).join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderJobCard(j, savedMap) {
    const url = safeUrl(j.url);
    const isSaved = Boolean(savedMap[j.key]);
    const isIntern = INTERN_KINDS.has(j.kind);
    const trackBadge = j.track === "planning_soe"
      ? `<span class="badge b-plan">规划设计/央国企</span>`
      : j.track === "smart_mobility"
      ? `<span class="badge b-smart">智慧交通/出行/智驾</span>`
      : `<span class="badge b-plain">${esc(j.track_label || "综合")}</span>`;
    const kindBadge = isIntern
      ? `<span class="badge b-intern">${esc(j.kind_label || "实习")}</span>`
      : `<span class="badge b-plain">${esc(j.kind_label || "校招")}</span>`;
    const newBadge = j.is_new ? `<span class="badge b-new">新发现</span>` : "";
    const metaParts = [j.company, j.city || "地点未注明", j.salary, j.posted_at ? `发布 ${j.posted_at}` : "", j.source_label].filter(Boolean);
    const tags = (j.matched_tags || []).slice(0, 6).map((t) => `<span class="badge b-plain">${esc(t)}</span>`).join("");
    const titleHtml = url
      ? `<a class="job-title" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(j.title)}</a>`
      : `<span class="job-title">${esc(j.title)}</span>`;

    return `
      <article class="job-card">
        <div class="job-body">
          <div class="badges">${newBadge}${kindBadge}${trackBadge}</div>
          ${titleHtml}
          <div class="job-meta">${metaParts.map(esc).join(" · ")}</div>
          <div class="tag-row">${tags}</div>
        </div>
        <div class="job-side">
          <span class="score">${esc(j.score ?? 0)} 分</span>
          <button class="btn btn-sm ${isSaved ? "btn-saved" : "btn-outline"}" data-save-key="${esc(j.key)}">
            ${isSaved ? "★ 已收藏" : "☆ 收藏"}
          </button>
        </div>
      </article>
    `;
  }

  function renderJobs() {
    const list = filteredJobs();
    const savedMap = readSaved();
    const container = document.getElementById("jobsContainer");
    document.getElementById("resultHint").textContent = `当前筛选匹配 ${list.length} 条岗位（按新发现与相关度排序）`;

    if (!list.length) {
      container.innerHTML = `<div class="empty">当前筛选条件下暂无岗位，试试放宽关键词或切换到「全部岗位」。</div>`;
      document.getElementById("loadMoreWrap").classList.add("hidden");
      return;
    }

    const slice = list.slice(0, visibleCount);
    container.innerHTML = slice.map((j) => renderJobCard(j, savedMap)).join("");
    const moreWrap = document.getElementById("loadMoreWrap");
    moreWrap.classList.toggle("hidden", list.length <= visibleCount);

    container.querySelectorAll("[data-save-key]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.saveKey;
        const map = readSaved();
        if (map[key]) {
          delete map[key];
          toast("已取消收藏");
        } else {
          const found = (siteData.jobs || []).find((x) => x.key === key);
          if (!found) return;
          map[key] = {
            key: found.key,
            company: found.company,
            title: found.title,
            city: found.city || "",
            url: safeUrl(found.url),
            kind_label: found.kind_label || "",
            track_label: found.track_label || "",
            stage: "想投",
            deadline: found.deadline || "",
            saved_at: new Date().toISOString().slice(0, 10),
          };
          toast("已收藏至本机浏览器");
        }
        writeSaved(map);
        renderJobs();
      });
    });
  }

  function renderSaved() {
    const map = readSaved();
    const items = Object.values(map).sort((a, b) => String(b.saved_at || "").localeCompare(String(a.saved_at || "")));
    const box = document.getElementById("savedContainer");
    if (!items.length) {
      box.innerHTML = `<div class="empty">还没有收藏任何岗位。在「实习优先」或「全部岗位」点「☆ 收藏」即可在这里管理进度与 DDL。</div>`;
      return;
    }

    box.innerHTML = items.map((it) => {
      const url = safeUrl(it.url);
      const opts = STAGE_OPTIONS.map((st) => `<option value="${esc(st)}" ${it.stage === st ? "selected" : ""}>${esc(st)}</option>`).join("");
      return `
        <article class="job-card">
          <div class="job-body">
            <div class="badges">
              <span class="badge b-intern">${esc(it.stage || "想投")}</span>
              ${it.kind_label ? `<span class="badge b-plain">${esc(it.kind_label)}</span>` : ""}
              ${it.track_label ? `<span class="badge b-plain">${esc(it.track_label)}</span>` : ""}
            </div>
            ${url ? `<a class="job-title" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(it.company)} · ${esc(it.title)}</a>` : `<span class="job-title">${esc(it.company)} · ${esc(it.title)}</span>`}
            <div class="job-meta">${esc(it.city || "地点未注明")} · 收藏于 ${esc(it.saved_at || "")}</div>
            <div class="saved-controls">
              <select data-stage-key="${esc(it.key)}">${opts}</select>
              <input type="date" value="${esc(it.deadline || "")}" data-ddl-key="${esc(it.key)}" title="设置网申 DDL" />
              <button class="btn btn-sm btn-danger" data-del-key="${esc(it.key)}">移除</button>
            </div>
          </div>
        </article>
      `;
    }).join("");

    box.querySelectorAll("[data-stage-key]").forEach((sel) => {
      sel.addEventListener("change", () => {
        const m = readSaved();
        if (m[sel.dataset.stageKey]) {
          m[sel.dataset.stageKey].stage = sel.value;
          writeSaved(m);
          renderSaved();
          toast("已更新进度");
        }
      });
    });
    box.querySelectorAll("[data-ddl-key]").forEach((inp) => {
      inp.addEventListener("change", () => {
        const m = readSaved();
        if (m[inp.dataset.ddlKey]) {
          m[inp.dataset.ddlKey].deadline = inp.value;
          writeSaved(m);
          toast("已保存 DDL");
        }
      });
    });
    box.querySelectorAll("[data-del-key]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const m = readSaved();
        delete m[btn.dataset.delKey];
        writeSaved(m);
        renderSaved();
        toast("已移除收藏");
      });
    });
  }

  function renderWatchlistAndHealth() {
    const wlBox = document.getElementById("watchlistContainer");
    const cats = siteData.watchlist || [];
    wlBox.innerHTML = cats.map((cat) => `
      <div class="wl-group">
        <h4>${esc(cat.category)}</h4>
        ${(cat.items || []).map((it) => {
          const u = safeUrl(it.url);
          return `<div class="wl-item">${u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(it.name)} ↗</a>` : esc(it.name)}<div class="wl-note">${esc(it.note || "")}</div></div>`;
        }).join("")}
      </div>
    `).join("");

    const hBox = document.getElementById("healthContainer");
    const health = siteData.health || [];
    if (!health.length) {
      hBox.innerHTML = `<p class="muted">暂无扫描记录。</p>`;
      return;
    }
    hBox.innerHTML = `<table>
      <thead><tr><th>数据源</th><th>状态</th><th>收录数</th><th>过滤噪声</th><th>耗时</th><th>连续失败</th></tr></thead>
      <tbody>
        ${health.map((s) => `
          <tr>
            <td><strong>${esc(s.id)}</strong><div class="muted">${esc(s.label || "")}</div></td>
            <td>${s.ok ? `<span class="badge b-new">正常</span>` : `<span class="badge" style="background:#fee2e2;color:#b91c1c">异常</span>`}</td>
            <td>${esc(s.count ?? 0)}</td>
            <td>${esc(s.filtered ?? 0)}</td>
            <td>${esc(s.ms ?? 0)} ms</td>
            <td>${esc(s.consecutive_failures ?? 0)}</td>
          </tr>`).join("")}
      </tbody>
    </table>`;
  }

  function switchTab(tab) {
    activeTab = tab;
    visibleCount = PAGE_SIZE;
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    const isJobs = tab === "intern" || tab === "all";
    document.getElementById("filterBar").classList.toggle("hidden", !isJobs);
    document.getElementById("panelJobs").classList.toggle("hidden", !isJobs);
    document.getElementById("panelSaved").classList.toggle("hidden", tab !== "saved");
    document.getElementById("panelWatchlist").classList.toggle("hidden", tab !== "watchlist");

    if (isJobs) renderJobs();
    if (tab === "saved") renderSaved();
    if (tab === "watchlist") renderWatchlistAndHealth();
  }

  async function init() {
    updateSavedCount();
    try {
      const res = await fetch("./data.json?t=" + Date.now());
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      siteData = await res.json();
    } catch (err) {
      document.getElementById("updatedPill").textContent = "加载失败";
      document.getElementById("jobsContainer").innerHTML = `<div class="empty">加载 data.json 失败（${esc(err.message)}），请稍后刷新重试。</div>`;
      return;
    }

    renderStats();
    switchTab("intern");
  }

  document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  document.querySelectorAll("#trackPills .pill").forEach((p) => {
    p.addEventListener("click", () => {
      trackFilter = p.dataset.track;
      visibleCount = PAGE_SIZE;
      document.querySelectorAll("#trackPills .pill").forEach((x) => x.classList.toggle("active", x === p));
      renderJobs();
    });
  });
  ["searchInput", "cityInput"].forEach((id) => {
    document.getElementById(id).addEventListener("input", () => { visibleCount = PAGE_SIZE; renderJobs(); });
  });
  document.getElementById("onlyNewToggle").addEventListener("change", () => { visibleCount = PAGE_SIZE; renderJobs(); });
  document.getElementById("btnLoadMore").addEventListener("click", () => { visibleCount += PAGE_SIZE; renderJobs(); });
  document.getElementById("btnExportSaved").addEventListener("click", () => {
    const blob = new Blob([JSON.stringify(Object.values(readSaved()), null, 2)], { type: "application/json;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "transpo-saved-jobs.json";
    a.click();
    URL.revokeObjectURL(a.href);
    toast("已导出 JSON");
  });

  init();
})();
"""


def build_static_site(
    data_dir: Path,
    out_dir: Path,
    *,
    profile_path: Path | None = None,
    sources_path: Path | None = None,
    site_url: str = "",
) -> dict[str, Any]:
    """构建可直接部署到 GitHub Pages 的纯静态在线网页目录。"""
    profile = load_profile(profile_path)
    sources_cfg = load_sources_config(sources_path)
    leads = read_all_leads(data_dir)
    lifecycle = read_lifecycle(data_dir)
    health = summarize_health(data_dir)

    # 判定“新发现”日期基准：取今日（或若今日无首次发现则取最近一次扫描日期）
    today_str = date.today().isoformat()
    enriched: list[dict[str, Any]] = []
    for item in leads:
        key = str(item.get("key") or "")
        meta = lifecycle.get(key) or {}
        if meta.get("status") == "gone":
            continue
        first_seen = str(meta.get("first_seen") or "")
        enriched.append(
            {
                "key": key,
                "source_id": str(item.get("source_id") or ""),
                "source_label": str(item.get("source_label") or item.get("source_id") or ""),
                "company": str(item.get("company") or ""),
                "title": str(item.get("title") or ""),
                "city": str(item.get("city") or ""),
                "salary": str(item.get("salary") or ""),
                "url": safe_http_url(str(item.get("url") or "")),
                "kind": str(item.get("kind") or "campus"),
                "kind_label": KIND_LABELS.get(str(item.get("kind") or ""), str(item.get("kind") or "")),
                "track": str(item.get("track") or "general"),
                "track_label": TRACK_LABELS.get(str(item.get("track") or ""), str(item.get("track") or "")),
                "org_property": str(item.get("org_property") or ""),
                "posted_at": str(item.get("posted_at") or ""),
                "deadline": str(item.get("deadline") or ""),
                "jd": str(item.get("jd") or "")[:360],
                "score": int(item.get("score") or 0),
                "matched_tags": list(item.get("matched_tags") or [])[:8],
                "first_seen": first_seen,
                "last_seen": str(meta.get("last_seen") or ""),
                "is_new": first_seen.startswith(today_str),
            }
        )

    enriched.sort(key=lambda x: (1 if x["is_new"] else 0, int(x.get("score") or 0)), reverse=True)

    stats = {
        "total_jobs": len(enriched),
        "intern_jobs": sum(1 for x in enriched if x["kind"] in INTERN_KINDS),
        "new_today": sum(1 for x in enriched if x["is_new"]),
        "planning_soe": sum(1 for x in enriched if x["track"] == "planning_soe"),
        "smart_mobility": sum(1 for x in enriched if x["track"] == "smart_mobility"),
    }

    payload: dict[str, Any] = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "site_url": safe_http_url(site_url),
        "profile": {
            "school": str(profile.get("school") or "东南大学"),
            "major": str(profile.get("major") or "交通运输规划与管理"),
            "intern_first": bool(profile.get("intern_first", True)),
        },
        "stats": stats,
        "jobs": enriched,
        "watchlist": sources_cfg.get("watchlist") or [],
        "health": health,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")
    (out_dir / "data.json").write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (out_dir / "index.html").write_text(_SITE_INDEX_HTML, encoding="utf-8")
    (out_dir / "styles.css").write_text(_SITE_STYLES_CSS, encoding="utf-8")
    (out_dir / "app.js").write_text(_SITE_APP_JS, encoding="utf-8")

    return {"out_dir": str(out_dir.resolve()), "stats": stats}
