---
# Leave the homepage title empty to use the site title
title: ''
summary: ''
date: 2022-10-24
type: landing

sections:
  - block: resume-biography-3
    content:
      # Choose a user profile to display (a folder name within `content/authors/`)
      username: me
      text: ''
      headings:
        about: '关于我'
        education: '教育经历'
        interests: '兴趣爱好'
    design:
      # Use the new Gradient Mesh which automatically adapts to the selected theme colors
      background:
        gradient_mesh:
          enable: true

      # Name heading sizing to accommodate long or short names
      name:
        size: md # Options: xs, sm, md, lg (default), xl

      # Avatar customization
      avatar:
        size: medium # Options: small (150px), medium (200px, default), large (320px), xl (400px), xxl (500px)
        shape: circle # Options: circle (default), square, rounded
  - block: markdown
    content:
      title: '📚 我的研究'
      subtitle: ''
      text: |-
        主要研究方向为**中共近现代史**，着力探索基于现有史料构建量化数据库，实现数据驱动型的史学研究。

        我在数据库产品设计与开发、数据可视化以及大语言模型在历史研究中的应用等方面具备实践经验，对数字史学理论与实践都有一定的思考及探索。

        我乐于开放合作，希望可以成为沟通不同学科之间的桥梁，为跨学科合作与研究贡献绵薄之力 😃
    design:
      columns: '1'
  - block: collection
    id: papers
    content:
      title: 学术论文
      filters:
        folders:
          - publications
        featured_only: false
    design:
      view: citation
  - block: collection
    id: projects
    content:
      title: 科研项目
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
---
