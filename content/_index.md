---
# Leave the homepage title empty to use the site title
title: ''
summary: ''
date: 2022-10-24
type: landing

sections:
  # Notion 风格页头：头像 + 大字姓名 + 一句话简介
  - block: notion-header
    content:
      username: me

  # 欢迎语（Notion 标注块）+ 红色高亮寄语
  - block: markdown
    content:
      text: |-
        <div class="notion-callout">
        <p>您好！欢迎来到我的个人主页。</p>
        <p>南京邮电大学马克思主义学院讲师，主要研究方向为<strong>中共近现代史</strong>，着力探索基于现有史料构建量化数据库，实现数据驱动型的史学研究。我对数字史学非常感兴趣，具备编程能力，在数据库产品设计与开发、数据可视化以及大语言模型在历史研究中的应用等方面具备实践经验，对数字史学理论与实践都有一定的思考及探索。我还乐于开放合作，希望可以成为沟通不同学科之间的桥梁，为跨学科合作与研究贡献绵薄之力。</p>
        </div>

        <span class="notion-quote">虽力有未逮，难臻全能，然知也无穷，衷怀敬畏。诚能拓才技而砥心身，穷理义以求至境，得此为趣，乐之不疲。</span>

  # 联系方式（对照 Notion 侧栏）
  - block: markdown
    content:
      title: 联系方式
      text: |-
        <div class="notion-contact">
        📱 +86 15664810621

        📩 li-3stones@163.com

        🗺️ 西安市长安区西长安街620号

        🌐 [li-3stones.site](https://li-3stones.site)
        </div>

        <div class="notion-btn">🛠️ 个人工作室</div>

  # 工作技能
  - block: markdown
    content:
      title: 工作技能
      text: |-
        - 数据库产品开发
        - 基于Python的量化数据分析
        - Web产品设计
        - 面向史学研究的AI大语言模型应用

  # 社交账号 + 装饰图
  - block: markdown
    content:
      title: 社交账号
      text: |-
        <div class="notion-social"><img src="/images/wechat.png" alt="微信" /><span>@li-3stones</span></div>
        <div class="notion-social"><img src="/images/github-icon.png" alt="GitHub" /><a href="https://github.com/lilei2894">@lilei2894</a></div>

        <div class="notion-frame"><img src="/images/monk.jpg" alt="行脚僧" /></div>

  # 项目经历（Notion 画廊视图）。海报新项目暂无卡片图，占位渐变色与 Notion 空卡片一致
  - block: collection
    id: projects
    content:
      title: 项目经历
      filters:
        folders:
          - projects
    design:
      view: article-grid
      fill_image: false
      columns: 2
      show_date: false
      show_read_time: false
      show_read_more: false

  # 科研成果（专题论文）
  - block: collection
    id: papers
    content:
      title: 科研成果
      filters:
        folders:
          - publications
        featured_only: false
    design:
      view: citation
---