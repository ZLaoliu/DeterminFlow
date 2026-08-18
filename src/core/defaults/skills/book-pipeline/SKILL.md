---
name: book-pipeline
description: 书籍创作管线规范。当需要为书籍生成、修改世界观、角色、故事宏观规则、卷纲、近纲、章节时使用。定义标准目录结构与文件格式，确保创作产物按规范落盘，禁止乱放文件。
---

# Book Pipeline（书籍创作管线）

## 适用场景

为书籍创建或更新以下任何一类内容时，必须按本规范执行：
世界观 / 角色 / 故事宏观规则 / 卷纲 / 近纲 / 章节。

## 书数据目录结构（唯一允许的落盘位置）

所有创作产物写入**当前工作区**的 `shared/{book_slug}/` 目录下。

`{book_slug}` = 书名的规范化形式（小写字母/数字/连字符；无英文名时用书名原文）。

```
shared/{book_slug}/
├── world/                     世界观六维（每维一个 JSON 文件）
│   ├── core_laws.json         核心法则（本质 / 力量体系 / 公理）
│   ├── existence.json         存在与生命体系
│   ├── information.json       信息与规则体系
│   ├── society.json           社会与势力结构
│   ├── history_culture.json   历史与文明
│   └── space_time.json        时空地理
├── meta/                      Markdown 权威文档（全书唯一事实来源）
│   ├── world_foundation.md    世界观总纲（六维汇总，供后续阶段读取）
│   ├── character_profiles.md  角色档案总表（每个角色一节）
│   ├── story_plan.md          故事宏观规划（含分卷蓝图）
│   ├── style_profile.md       文风规范
│   ├── hooks.md               伏笔列表
│   └── debts.md               叙事债务
├── outline/
│   ├── volume_outline.md      卷纲（卷 → 弧线 → 章）
│   └── near_term_outline.md   近纲（当前卷逐章细纲）
└── story/
    ├── 0001/                  章节目录（4 位序号，从 0001 起）
    │   ├── chapter.md         章节正文
    │   └── single_chapter_guide.md  单章创作指导（可选）
    └── 0002/
```

## 铁律（违反即失败）

1. **只写入上述目录**。禁止把生成的文件散落在 `shared/` 根目录、工作区根目录或任何其他位置。
2. **先读后写**：动笔前先读 `meta/` 与 `world/` 下已有文件，保持设定连续性；只增量修改，禁止凭空覆盖已有设定。
3. **格式严格**：`world/*.json` 必须是合法 JSON；`meta/`、`outline/`、`story/` 使用 Markdown。
4. **完成后汇报路径**：写完所有文件后，回复"已写入"，并列出本次写入/修改的文件路径清单，不要输出大段内容本身。

## 阶段产出规范

### 阶段一：世界观 → world/*.json（六维）

每个维度一个 JSON，结构示例（以 core_laws.json 为例）：

```json
{
  "core_laws": {
    "essence": "世界的本质一句话",
    "power_system": "力量体系说明（境界、来源、代价）",
    "axioms": [
      {"name": "公理名", "statement": "公理内容", "constraints": "限制与代价", "related_terms": ["相关名词"]}
    ],
    "forbidden": "绝对不允许出现的事物"
  }
}
```

六维字段约定：
- `core_laws`：essence / power_system / axioms / forbidden
- `existence`：life_forms / souls / undead / species_relations
- `information`：info_rules / knowledge_sources / secrecy_level / lie_detection
- `society`：factions / economy / laws / classes / conflicts
- `history_culture`：timeline / major_events / cultures / myths
- `space_time`：geography / realms / time_rules / travel

完成六维后，把汇总写入 `meta/world_foundation.md`（用 `## ` 分节组织六维要点）。

### 阶段二：角色 → meta/character_profiles.md

用 `## 角色名` 分节，每节字段（单行"字段名：内容"）：
`身份：` `简介：` `性格：` `金手指或能力：` `目标与动机：` `重要关系：` `成长弧线：` `深层秘密：`

### 阶段三：故事宏观规则 → meta/story_plan.md

用 `## ` 分节组织：叙事基调 / 爽点设计 / 节奏原则 / 主角行为准则 / 世界观限制与代价 / 长期伏笔规划 / 规避雷区。每节规则必须具体可执行。

### 阶段四：卷纲 → outline/volume_outline.md

每卷一个一级标题：`# 第X卷《卷名》`，标题下直接写该卷的七个字段
（每行一条，字段名 + 冒号 + 详细内容）：
- **章节定位**：本卷在全书的叙事位置与作用
- **三幕功能标注**：本卷对应三幕结构中的哪一幕/转折
- **核心冲突**：本卷的主要矛盾
- **本卷关键节点**：3-6 个关键情节节点（第N章发生什么）
- **本卷出场角色**：出场角色及作用
- **卷末落点**：本卷结束时主角/局势的状态
- **风格基调**：本卷的叙事风格

每卷后可用 `## 弧线` 与 `### 第N章 · 章节名` 补充卷内章节规划。

### 阶段五：近纲 → outline/near_term_outline.md

每一卷一个一级标题：`# 第X卷《卷名》`，卷下逐章写细纲：
- 每章一个三级标题：`### 第N章 · 章节名`
- 每章下写该章的细纲字段（每行一条）：
  `- **情节摘要**：` `- **节奏**：` `- **世界时间推进**：` `- **关键冲突**：` `- **章末钩子**：`
- 这是该章的细纲（不是正文），正文在 story/ 目录由阶段六生成

### 阶段六：章节 → story/{序号}/chapter.md

- 序号 = 下一章（已有 0001 则新章用 0002，依次递增）
- 标题行：`第N章_章节名`
- 正文为小说正文（段落式）
- 正文后空一行：`伏笔：` 开头写本章伏笔
- 写完后如必要可更新 `meta/hooks.md`（新增伏笔）与 `meta/debts.md`（新增债务）
