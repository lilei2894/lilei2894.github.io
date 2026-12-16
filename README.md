# 李磊 · 个人主页

本仓库自动把 [Notion 个人主页](https://3stones.notion.site/8e519d9f565443e6930f4f25f03c881a)
静态化并发布到 `https://lilei2894.github.io/`。

**在 Notion 里编辑内容即可** —— GitHub Actions 每 5 分钟从 Notion 公开接口抓取
整页数据（匿名、无需 token、无需密钥），渲染成静态 HTML 并部署到 GitHub Pages。
同步延迟约 5 分钟。

## 仓库结构

- `build/sync.py`：抓取 + 渲染流水线（Python 标准库实现，含健全性检查；
  抓取失败或内容异常时 job 报错，Pages 保留上一次成功版本）
- `.github/workflows/deploy.yml`：定时（`*/5`）+ 手动 + push 触发
- 发布产物 `dist/` 由 CI 现场生成，不入库

## 备注

- 抓取依赖 Notion 的公开（legacy）接口，与 notion.site 前端使用相同；
  若 Notion 改版导致接口变化，job 会失败并保持旧版本在线
- 早期 HugoBlox 站点保留在 `legacy` 分支中
