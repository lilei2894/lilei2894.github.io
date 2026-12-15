# 李磊的个人学术主页

基于 [Hugo Blox · Academic CV](https://github.com/HugoBlox/hugo-theme-academic-cv) 模板构建，部署于 GitHub Pages。

## 本地预览

```powershell
hugo server
```

然后访问 http://localhost:1313 。

## 内容修改指南

| 要改什么 | 在哪里改 |
| --- | --- |
| 个人简介、教育经历、工作经历、技能 | `data/authors/me.yaml` |
| 首页板块（研究介绍、论文、项目列表） | `content/_index.md` |
| 论文 | `content/publications/` 下每篇一个文件夹 |
| 项目 | `content/projects/` 下每个项目一个文件夹 |
| 经历页面 | `content/experience.md` |
| 站点名称、描述、社交链接等 | `config/_default/params.yaml` |
| 导航菜单 | `config/_default/menus.yaml` |

修改后提交并推送到 `main` 分支，GitHub Actions 会自动构建并发布。
