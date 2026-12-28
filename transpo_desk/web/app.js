(function () {
  "use strict";

  const STAGE_LABEL = {
    inbox: "待筛选",
    shortlisted: "想投",
    applied: "已投递",
    assessment: "笔试/测评",
    interview_1: "一面",
    interview_2: "二面",
    hr_interview: "HR 面",
    offer: "Offer",
    rejected: "已挂",
    withdrawn: "已放弃",
    archived: "已归档",
  };

  let currentTab = "today";
  let currentTlAppId = null;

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
    return /^https?:\/\//i.test(raw) ? raw : "";
  }

  function toast(msg) {
    const el = document.getElementById("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add("hidden"), 2800);
  }

  async function api(path, options) {
    const res = await fetch(path, options);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `请求失败 (${res.status})`);
    }
    return data;
  }

  function switchTab(tab) {
    currentTab = tab;
    document.querySelectorAll(".nav-item").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tab);
    });
    document.querySelectorAll(".panel").forEach((p) => {
      p.classList.toggle("active", p.id === `tab-${tab}`);
    });
    if (tab === "today") loadOverview();
    if (tab === "jobs") loadJobs();
    if (tab === "board") loadBoard();
    if (tab === "import") loadWatchlist();
    if (tab === "health") loadHealth();
  }

  function renderJobCard(j) {
    const url = safeUrl(j.url);
    const trackBadge =
      j.track === "planning_soe"
        ? `<span class="badge badge-plan">规划设计/央国企</span>`
        : j.track === "smart_mobility"
        ? `<span class="badge badge-smart">智慧交通/出行/智驾</span>`
        : `<span class="badge badge-plain">${esc(j.track_label || "综合")}</span>`;
    const isIntern = ["daily_intern", "summer_intern", "intern"].includes(j.kind);
    const kindBadge = isIntern
      ? `<span class="badge badge-intern">${esc(j.kind_label)}</span>`
      : `<span class="badge badge-plain">${esc(j.kind_label)}</span>`;
    const newBadge = j.is_new ? `<span class="badge badge-new">今日新增</span>` : "";
    const goneBadge = j.lc_status === "gone" ? `<span class="badge badge-gone">已下线</span>` : "";
    const tags = (j.matched_tags || []).map((t) => `<span class="badge badge-plain">${esc(t)}</span>`).join("");
    const titleHtml = url
      ? `<a class="job-title" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(j.title)}</a>`
      : `<span class="job-title">${esc(j.title)}</span>`;
    const metaParts = [j.company, j.city || "地点未注明", j.salary, j.deadline ? `DDL: ${j.deadline}` : "", j.source_label].filter(Boolean);

    const trackBtn = j.is_tracked
      ? `<span class="muted">已在看板</span>`
      : `<button class="btn btn-outline btn-sm" data-track-job='${esc(JSON.stringify({
          lead_key: j.key,
          company: j.company,
          title: j.title,
          city: j.city || "",
          url: url,
          kind: j.kind || "intern",
          track: j.track || "general",
          deadline: j.deadline || "",
        }))}'>+ 加入看板</button>`;

    return `
      <div class="job-card">
        <div class="job-main">
          <div class="job-title-row">${newBadge}${goneBadge}${kindBadge}${trackBadge}${titleHtml}</div>
          <div class="job-meta">${metaParts.map(esc).join(" · ")}</div>
          <div class="tag-row">${tags}</div>
        </div>
        <div class="job-side">
          <span class="score-pill">${esc(j.score)} 分</span>
          ${trackBtn}
        </div>
      </div>`;
  }

  function bindTrackButtons(container) {
    container.querySelectorAll("[data-track-job]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const payload = JSON.parse(btn.getAttribute("data-track-job"));
          payload.stage = "shortlisted";
          await api("/api/applications", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          btn.outerHTML = `<span class="muted">已在看板</span>`;
          toast("已加入投递看板（想投）");
        } catch (err) {
          toast(`加入失败：${err.message}`);
        }
      });
    });
  }

  async function loadOverview() {
    try {
      const data = await api("/api/overview");
      const s = data.stats;
      document.getElementById("todayMeta").textContent =
        `${data.today} ｜ ${data.profile.school} · ${data.profile.major}（${data.profile.intern_first ? "实习优先模式" : "校招均衡模式"}）`;
      document.getElementById("statsGrid").innerHTML = `
        <div class="stat-card"><div class="stat-label">今日新增 / 实习</div><div class="stat-value">${esc(s.new_today)} / ${esc(s.new_interns)}</div></div>
        <div class="stat-card"><div class="stat-label">岗位池总量 / 实习</div><div class="stat-value">${esc(s.total_jobs)} / ${esc(s.intern_jobs)}</div></div>
        <div class="stat-card"><div class="stat-label">紧急 DDL / 沉默投递</div><div class="stat-value ${s.urgent_ddls + s.silent_apps > 0 ? "warn" : ""}">${esc(s.urgent_ddls)} / ${esc(s.silent_apps)}</div></div>
        <div class="stat-card"><div class="stat-label">连续异常数据源</div><div class="stat-value ${s.unhealthy_sources > 0 ? "danger" : ""}">${esc(s.unhealthy_sources)}</div></div>
      `;

      const ddlEl = document.getElementById("urgentDdlList");
      ddlEl.innerHTML = data.urgent_ddls.length
        ? data.urgent_ddls.map((a) => {
            const left = a.days_until_deadline;
            const txt = left < 0 ? `逾期 ${Math.abs(left)} 天` : `剩 ${left} 天`;
            return `<div class="compact-item"><span><strong>${esc(a.company)}</strong> · ${esc(a.title)}</span><span class="badge badge-gone">${esc(txt)}（${esc(a.deadline)}）</span></div>`;
          }).join("")
        : `<p class="muted">暂无 3 天内截止的待投岗位。</p>`;

      const silEl = document.getElementById("silentList");
      silEl.innerHTML = data.silent_apps.length
        ? data.silent_apps.map((a) =>
            `<div class="compact-item"><span><strong>${esc(a.company)}</strong> · ${esc(a.title)}</span><span class="badge badge-intern">沉默 ${esc(a.days_since_update)} 天</span></div>`
          ).join("")
        : `<p class="muted">暂无超过 7 天未更新的流程中投递。</p>`;

      const topEl = document.getElementById("topInternList");
      topEl.innerHTML = data.top_interns.length
        ? data.top_interns.map(renderJobCard).join("")
        : `<p class="muted">岗位池为空。点击左下角「立即抓取新岗」或在「随手收录」粘贴公告开始。</p>`;
      bindTrackButtons(topEl);
    } catch (err) {
      toast(`加载总览失败：${err.message}`);
    }
  }

  async function loadJobs() {
    const qs = new URLSearchParams({
      track: document.getElementById("fTrack").value,
      kind: document.getElementById("fKind").value,
      status: document.getElementById("fStatus").value,
      city: document.getElementById("fCity").value.trim(),
      q: document.getElementById("fQuery").value.trim(),
      only_new: document.getElementById("fOnlyNew").checked ? "1" : "0",
    });
    try {
      const data = await api(`/api/jobs?${qs}`);
      document.getElementById("jobCountText").textContent = `共 ${data.total} 条`;
      const box = document.getElementById("jobsList");
      box.innerHTML = data.jobs.length
        ? data.jobs.map(renderJobCard).join("")
        : `<div class="card"><p class="muted">当前筛选条件下无岗位。</p></div>`;
      bindTrackButtons(box);
    } catch (err) {
      toast(`加载岗位池失败：${err.message}`);
    }
  }

  async function loadBoard() {
    try {
      const data = await api("/api/applications");
      const apps = data.applications || [];
      const lanes = [
        { key: "shortlisted", title: "想投 / 待筛选", match: ["inbox", "shortlisted"] },
        { key: "applied", title: "已投递", match: ["applied"] },
        { key: "assessment", title: "笔试 / 测评", match: ["assessment"] },
        { key: "interview", title: "面试中", match: ["interview_1", "interview_2", "hr_interview"] },
        { key: "offer", title: "Offer", match: ["offer"] },
        { key: "closed", title: "已结束 / 归档", match: ["rejected", "withdrawn", "archived"] },
      ];
      const grid = document.getElementById("boardGrid");
      grid.innerHTML = lanes.map((ln) => {
        const items = apps.filter((a) => ln.match.includes(a.stage));
        const cards = items.map((a) => {
          const url = safeUrl(a.url);
          const ddlTag = a.deadline
            ? `<span class="badge ${a.is_ddl_urgent || a.is_ddl_overdue ? "badge-gone" : "badge-plain"}">DDL ${esc(a.deadline)}</span>`
            : "";
          const silTag = a.is_silent ? `<span class="badge badge-intern">沉默 ${esc(a.days_since_update)}天</span>` : "";
          const nextBtns = (a.allowed_next || []).slice(0, 3).map((st) =>
            `<button class="btn btn-outline btn-sm" data-app-move="${esc(a.app_id)}" data-to="${esc(st)}">→ ${esc(STAGE_LABEL[st] || st)}</button>`
          ).join("");
          const undoBtn = a.can_undo
            ? `<button class="btn btn-outline btn-sm" data-app-undo="${esc(a.app_id)}">撤销</button>`
            : "";
          return `
            <div class="app-card">
              <div class="app-title">${url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(a.company)}</a>` : esc(a.company)} · ${esc(a.title)}</div>
              <div class="app-sub">${esc(a.stage_label)} · ${esc(a.city || "未填城市")} ${ddlTag} ${silTag}</div>
              <div class="app-actions">
                ${nextBtns}
                ${undoBtn}
                <button class="btn btn-link" data-app-tl="${esc(a.app_id)}">详情/DDL</button>
              </div>
            </div>`;
        }).join("");
        return `<div class="lane"><div class="lane-head"><span>${esc(ln.title)}</span><span class="badge badge-plain">${items.length}</span></div>${cards || `<p class="muted">暂无</p>`}</div>`;
      }).join("");

      grid.querySelectorAll("[data-app-move]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await api("/api/applications/event", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ app_id: btn.dataset.appMove, type: "stage_change", to_stage: btn.dataset.to }),
          });
          toast("已更新状态");
          loadBoard();
        });
      });
      grid.querySelectorAll("[data-app-undo]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await api("/api/applications/event", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ app_id: btn.dataset.appUndo, type: "undo" }),
          });
          toast("已撤销上一步状态变更");
          loadBoard();
        });
      });
      grid.querySelectorAll("[data-app-tl]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const found = apps.find((x) => x.app_id === btn.dataset.appTl);
          if (found) openTimeline(found);
        });
      });
    } catch (err) {
      toast(`加载看板失败：${err.message}`);
    }
  }

  function openTimeline(app) {
    currentTlAppId = app.app_id;
    document.getElementById("tlTitle").textContent = `${app.company} · ${app.title}`;
    document.getElementById("tlDeadline").value = app.deadline || "";
    document.getElementById("tlNote").value = "";
    document.getElementById("tlEvents").innerHTML = (app.timeline || []).slice().reverse().map((ev) =>
      `<div class="tl-item"><span class="muted">${esc(ev.at)}</span> — ${esc(ev.detail)}</div>`
    ).join("");
    document.getElementById("timelineModal").classList.remove("hidden");
  }

  async function loadWatchlist() {
    try {
      const data = await api("/api/watchlist");
      document.getElementById("watchlistBox").innerHTML = (data.categories || []).map((cat) => `
        <div class="wl-group">
          <h4>${esc(cat.category)}</h4>
          ${(cat.items || []).map((it) => {
            const u = safeUrl(it.url);
            return `<div class="wl-item">${u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(it.name)} ↗</a>` : esc(it.name)}<div class="wl-note">${esc(it.note || "")}</div></div>`;
          }).join("")}
        </div>`).join("");
    } catch (err) {
      toast(`加载入口清单失败：${err.message}`);
    }
  }

  async function loadHealth() {
    try {
      const data = await api("/api/health");
      const box = document.getElementById("healthTableBox");
      if (!data.summary.length) {
        box.innerHTML = `<p class="muted">尚无抓取记录。点击左下角「立即抓取新岗」生成健康历史。</p>`;
      } else {
        box.innerHTML = `<table>
          <thead><tr><th>数据源</th><th>最近状态</th><th>入库数</th><th>过滤噪声</th><th>耗时</th><th>连续失败</th><th>备注/错误</th></tr></thead>
          <tbody>${data.summary.map((s) => `
            <tr>
              <td><strong>${esc(s.id)}</strong><div class="muted">${esc(s.label)}</div></td>
              <td>${s.ok ? `<span class="badge badge-new">正常</span>` : `<span class="badge badge-gone">失败</span>`}</td>
              <td>${esc(s.count)}</td>
              <td>${esc(s.filtered)}</td>
              <td>${esc(s.ms)} ms</td>
              <td>${s.consecutive_failures >= 2 ? `<strong style="color:#b91c1c">${esc(s.consecutive_failures)}</strong>` : esc(s.consecutive_failures)}</td>
              <td class="muted">${esc(s.error || s.warning || "—")}</td>
            </tr>`).join("")}
          </tbody></table>`;
      }
      const ch = data.push_channels || [];
      document.getElementById("pushChannelHint").textContent =
        ch.length ? `已配置推送渠道：${ch.join(" / ")}` : "未配置本地推送环境变量（可在 .env 或 GitHub Secrets 中配置）";
    } catch (err) {
      toast(`加载健康状态失败：${err.message}`);
    }
  }

  async function triggerScan() {
    const btn = document.getElementById("btnScanTop");
    const status = document.getElementById("scanStatus");
    btn.disabled = true;
    btn.textContent = "抓取中...";
    status.textContent = "正在请求公开招聘接口...";
    try {
      const res = await api("/api/scan", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      status.textContent = `上次：${res.at.slice(11, 19)}（新增 ${res.added}）`;
      toast(`抓取完成：共 ${res.total} 条，新增 ${res.added} 条，下架 ${res.gone} 条`);
      switchTab(currentTab);
    } catch (err) {
      status.textContent = "抓取失败";
      toast(`抓取失败：${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = "🔄 立即抓取新岗";
    }
  }

  async function handleImport(dryRun) {
    const text = document.getElementById("importText").value.trim();
    if (!text) return toast("请先粘贴文本内容");
    try {
      const res = await api("/api/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, dry_run: dryRun }),
      });
      const box = document.getElementById("importPreviewBox");
      box.classList.remove("hidden");
      box.innerHTML = (res.leads || []).map((l) =>
        `<div class="compact-item"><span><strong>${esc(l.company)}</strong> · ${esc(l.title)}（${esc(l.city || "未注明")}）</span><span class="badge badge-plan">${esc(l.kind_label)} / ${esc(l.score)}分</span></div>`
      ).join("");
      document.getElementById("importHint").textContent = dryRun
        ? `预览识别到 ${res.count} 条，确认无误后点击「确认入库」。`
        : `已成功入库 ${res.count} 条！`;
      if (!dryRun) {
        toast(`已入库 ${res.count} 条岗位`);
      }
    } catch (err) {
      toast(`导入失败：${err.message}`);
    }
  }

  async function buildDigest(sendPush) {
    try {
      const res = await api("/api/digest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ only_new: false, send_push: Boolean(sendPush), dry_run: false }),
      });
      document.getElementById("digestOutput").textContent = res.markdown;
      if (sendPush) {
        if (!res.push_channels.length) {
          toast("尚未配置推送密钥环境变量（Server酱/飞书等）");
        } else {
          const okCount = (res.push_results || []).filter((r) => r.ok).length;
          toast(`推送完成：${okCount}/${res.push_channels.length} 成功`);
        }
      } else {
        toast("已生成今日简报预览");
      }
    } catch (err) {
      toast(`生成简报失败：${err.message}`);
    }
  }

  // 事件绑定
  document.querySelectorAll(".nav-item").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  document.querySelectorAll("[data-jump]").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.jump)));
  document.getElementById("btnScanTop").addEventListener("click", triggerScan);
  document.getElementById("btnFilterApply").addEventListener("click", loadJobs);
  document.getElementById("fQuery").addEventListener("keydown", (e) => { if (e.key === "Enter") loadJobs(); });
  document.getElementById("btnImportPreview").addEventListener("click", () => handleImport(true));
  document.getElementById("btnImportCommit").addEventListener("click", () => handleImport(false));
  document.getElementById("btnBuildDigest").addEventListener("click", () => buildDigest(false));
  document.getElementById("btnTestPush").addEventListener("click", () => buildDigest(true));
  document.getElementById("btnQuickDigest").addEventListener("click", () => { switchTab("health"); buildDigest(false); });
  document.getElementById("btnCopyDigest").addEventListener("click", async () => {
    const txt = document.getElementById("digestOutput").textContent;
    await navigator.clipboard.writeText(txt).catch(() => {});
    toast("已复制简报 Markdown");
  });

  // 新增投递弹窗
  document.getElementById("btnOpenAddApp").addEventListener("click", () => document.getElementById("addAppModal").classList.remove("hidden"));
  document.getElementById("btnModalCancel").addEventListener("click", () => document.getElementById("addAppModal").classList.add("hidden"));
  document.getElementById("btnModalSave").addEventListener("click", async () => {
    try {
      await api("/api/applications", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          company: document.getElementById("mCompany").value.trim(),
          title: document.getElementById("mTitle").value.trim(),
          city: document.getElementById("mCity").value.trim(),
          deadline: document.getElementById("mDeadline").value,
          url: document.getElementById("mUrl").value.trim(),
          stage: document.getElementById("mStage").value,
        }),
      });
      document.getElementById("addAppModal").classList.add("hidden");
      toast("已添加投递记录");
      loadBoard();
    } catch (err) {
      toast(`保存失败：${err.message}`);
    }
  });

  // 时间线弹窗
  document.getElementById("btnTlClose").addEventListener("click", () => document.getElementById("timelineModal").classList.add("hidden"));
  document.getElementById("btnTlSetDdl").addEventListener("click", async () => {
    if (!currentTlAppId) return;
    const res = await api("/api/applications/event", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ app_id: currentTlAppId, type: "deadline_set", deadline: document.getElementById("tlDeadline").value }),
    });
    toast("已更新 DDL");
    openTimeline(res.application);
    loadBoard();
  });
  document.getElementById("btnTlAddNote").addEventListener("click", async () => {
    if (!currentTlAppId) return;
    const text = document.getElementById("tlNote").value.trim();
    if (!text) return;
    const res = await api("/api/applications/event", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ app_id: currentTlAppId, type: "note", text }),
    });
    toast("已添加备注");
    openTimeline(res.application);
    loadBoard();
  });

  loadOverview();
})();
