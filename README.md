# Transpo Job Desk · 交通求职工作台与每日推送雷达

> 面向 **东南大学及全国交通运输规划与管理 / 交通工程研究生** 的开源、零依赖、本地优先求职工作台 + **在线网页版** + GitHub Actions 每日手机推送雷达。
>
> 🌐 **在线网页版（手机/电脑直接点开看）**：[https://seu-chenhao.github.io/transpo-job-desk/](https://seu-chenhao.github.io/transpo-job-desk/)（每日北京时间 08:30 自动更新，收藏与进度仅存本机浏览器 `localStorage`）

- **双轨覆盖**：同时追踪 **规划设计 / 交投轨交 / 央国企** 与 **智慧交通 / 自动驾驶 / 出行平台 / 物流供应链 / 车企** 两条就业主线。
- **实习优先**：默认高亮并前置 **日常实习 / 暑期实习**，同时兼容 **秋招 / 春招**。
- **零第三方依赖**：纯 Python 3.10+ 标准库实现（无 `pip install`、无 Node.js 构建），Windows 双击即用，GitHub Actions 零服务器定时运行。
- **设计借鉴**：吸取 [`Rrrayy/job-desk`](https://github.com/Rrrayy/job-desk) 的核心工程理念——事件溯源投递状态机（支持撤销与更正）、数据源健康历史（区分偶发波动与连续失败）、岗位生命周期追踪（新增 / 在招 / 下架 / 重挂）、本地可解释打分，以及合规克制的「公开接口 + 随手收录」双入口。

---

## 架构概览

```text
公开接口（每日自动抓）            随手收录（10 秒粘贴）
├─ NCSS (24365) 央国企/规划/交通   ├─ 微信公众号推文
├─ Moka 官网（滴滴/元戎/吉利/申通等） ├─ 东南大学就业信息网公告
├─ 美团招聘官网（实习通道）         └─ 学院群消息 / TSV / JSON
├─ 腾讯招聘官网（智慧交通/地图/出行）
└─ 北森多租户（配置化扩展设计院/国企）
                │
                ▼
     去噪 + 双轨分类 + 实习优先打分（pure Python）
        ├── 生命周期追踪（新增 / 下架 / 重挂）
        ├── 数据源健康度（连续失败告警）
        └── 每日 Markdown 简报 → 手机推送（Server酱/飞书/企微/钉钉/PushPlus/Bark）
                │
                ▼
    本地 Web 工作台（127.0.0.1:5188）
    今日总览 · 岗位池 · 投递看板 & DDL · 随手收录 & 权威入口 · 健康度 & 推送
```

---

## 快速开始（本地工作台）

### 方式一：Windows 一键启动
双击项目根目录的 **`启动工作台.cmd`**，自动打开 `http://127.0.0.1:5188`。

### 方式二：命令行启动

```powershell
# 1. 可选：先在独立演示目录体验示例数据
python -m transpo_desk demo --data-dir demo_data
python -m transpo_desk serve --data-dir demo_data --port 5188 --open-browser

# 2. 正式使用：抓取真实公开岗位并启动工作台
python -m transpo_desk scan
python -m transpo_desk serve --open-browser

# 3. 命令行导入公告 / 生成简报
python -m transpo_desk import --text "【暑期实习】苏交科 交通规划实习生 南京 截止2027-03-15 https://www.jsti.com/"
python -m transpo_desk digest --out today.md
```

> 若你的 Windows 环境中 `python` 不在 PATH，可用绝对路径（例如 `%USERPROFILE%\.local\bin\python3.10.exe`）。

---

## 每日手机推送（GitHub Actions 零服务器部署）

1. 将本项目发布或 Fork 到你的 GitHub 仓库（若要使用 GitHub Pages，在 **Settings → Pages** 将 Source 设为 **GitHub Actions**）。
2. 打开仓库 **Settings → Secrets and variables → Actions → New repository secret**，按需添加**任意一个**推送渠道密钥（参考 `.env.example`）：
   - **企业微信自建应用（推荐，免费官方接口零封号、普通微信内「企业微信插件」直收）**：`WECOM_CORP_ID`、`WECOM_CORP_SECRET`、`WECOM_AGENT_ID`（可选 `WECOM_TO_USER`，默认 `@all`）
   - `SERVERCHAN_SENDKEY`：[Server酱](https://sct.ftqq.com/) 微信直达推送（配置最简）
   - `PUSHPLUS_TOKEN`：[PushPlus](https://www.pushplus.plus/) 微信推送
   - `FEISHU_WEBHOOK`：飞书自定义群机器人 Webhook
   - `WECOM_WEBHOOK`：企业微信群机器人 Webhook
   - `DINGTALK_WEBHOOK`：钉钉群机器人 Webhook
   - `BARK_URL`：iOS Bark 推送地址
3. 启用仓库的 **Actions** 页签。工作流 `.github/workflows/daily-radar.yml` 会在**每天北京时间 08:30**自动扫描公开招聘接口、更新 **GitHub Pages 在线网页**，并只推送**当日新发现**的岗位，同时用 Actions Cache 仅持久化公开的 `state/leads/lifecycle.json` 和 `state/health.jsonl`（**绝对不含个人简历、投递记录或私密数据**）。
4. 也可以在 Actions 页面手动点 **Run workflow** 立即更新网页并测试推送（勾选 `always_full` 可在无新增时强制推送全量精选）。

> **关于 WorkBuddy / 微信 ClawBot 推送**：如果你本地已经在用 WorkBuddy 并绑定了 ClawBot，也可以在 WorkBuddy 中建一个定时任务，直接读取本项目的在线数据 `https://seu-chenhao.github.io/transpo-job-desk/data.json`（或运行本地 `python -m transpo_desk digest`）后通过 ClawBot 发到你的个人微信。切记不要把 `~/.workbuddy/settings.json` 中的 `botToken` 提交到 GitHub。

---

## 自定义你的目标单位与偏好

无需改代码，直接编辑 `config/` 下的 JSON 文件：

- **`config/profile.json`**：调整 `preferred_cities`（默认南京/上海/苏州/杭州/北京/深圳/广州等）、`intern_first`（是否实习优先）、`silence_days`（沉默提醒天数）、`ddl_warn_days`（DDL 预警天数）、关键词与去噪规则。
- **`config/sources.json`**：
  - 在 `moka.tenants` 新增采用 Moka 系统的车企/出行/物流公司 `orgId`；
  - 在 `beisen.tenants` 新增采用北森 `*.zhiye.com` 的设计院/交投/央国企 `subdomain` 与 `portalId`（将 `enabled` 设为 `true`）；
  - 在 `watchlist` 维护你的目标单位与校内入口清单（内置东大就业网、24365、国聘网及 25+ 交通行业代表单位）。

---

## 隐私与合规边界

- **本地数据隔离**：`data/`、`state/`、`.env`、`notes/` 均已写入 `.gitignore`，个人投递记录、备注和随手收录内容默认只留在本机。
- **严守反爬边界**：本项目仅读取**无需登录的公开招聘接口**（详见 [`docs/PLATFORMS.md`](docs/PLATFORMS.md)），不破解验证码、不托管账号 Cookie、不自动群发投递、不抓取微信公众号私域或学校统一身份认证页面。对于这类高价值渠道，统一通过「随手收录」粘贴完成结构化入库。
- **链接安全**：所有外部岗位链接校验 `^https?://` 协议并附带 `rel="noopener noreferrer"`，所有前端渲染字段执行 HTML 转义。

---

## 运行测试

```powershell
python -m unittest discover -s tests -v
```

所有单元测试基于本地离线夹具（`tests/fixtures/`），无需联网即可完成验证。

## 致谢与许可

- 工作台架构思路借鉴自 [`Rrrayy/job-desk`](https://github.com/Rrrayy/job-desk)（MIT）与 [`simonlin1212/Hiring-Radar`](https://github.com/simonlin1212/Hiring-Radar)（MIT）。
- 本项目采用 [MIT License](LICENSE) 开源，欢迎东南大学及全国交通领域同学提 PR 补充靠谱的官方招聘源。
