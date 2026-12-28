# 贡献指南

欢迎东南大学及全国交通运输规划与管理、交通工程、智能交通与物流领域的同学共同维护这个双轨求职工作台！

## 1. 零代码补充靠谱单位（最推荐）

- **Moka 租户**：编辑 `config/sources.json` 中的 `moka.tenants`，新增前请先验证：
  `https://api.mokahr.com/api-platform/v1/jobs/<orgId>?mode=campus&limit=3` 能返回有效 `jobs` 数组。
- **北森租户**：编辑 `config/sources.json` 中的 `beisen.tenants`，填入实测可用的 `subdomain`、`portalId`、`homeUrl` 与 `track`（`planning_soe` / `smart_mobility`），并将 `enabled` 设为 `true`。
- **权威入口清单**：编辑 `config/sources.json` 中的 `watchlist`，补充各地交通规划设计院、交投、地铁集团、铁路/民航或智驾出行企业官网。

## 2. 新增数据源适配器

1. 在 `transpo_desk/sources/` 下新建适配器模块，提供 `parse_list(...)` 纯函数与 `fetch_all(cfg)` 函数；
2. 在 `transpo_desk/sources/registry.py` 注册到 `ADAPTERS`；
3. 在 `tests/fixtures/` 保存脱敏 JSON 夹具并在 `tests/test_sources.py` 添加离线单元测试；
4. 在 `docs/PLATFORMS.md` 记录实测日期、端点可用性与已知限制。

## 3. 提交前自检

```powershell
python -m unittest discover -s tests -v
```

请勿提交 `data/`、`state/`、`.env`、任何个人投递记录或 API 密钥。
