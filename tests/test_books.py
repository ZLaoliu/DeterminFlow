"""书籍管理数据层测试。"""
from __future__ import annotations

from pathlib import Path

import pytest

from src.books.importer import import_from_workspace
from src.books.service import BookService, parse_outline_tree

NEAR_OUTLINE = """# 第一卷《破口初开》

## 弧线一 · 建起点（第1-8章）：灵智复苏 → 融入村子

### 第1章 · 醒来
- **情节摘要**：刘序醒转，系统激活。
- **节奏**：铺垫

### 第2章 · 进村打探
- **情节摘要**：入村收集情报。
"""


def make_service(tmp_path) -> BookService:
    return BookService(tmp_path / "books")


def test_create_and_list_book(tmp_path):
    svc = make_service(tmp_path)
    book = svc.create_book("我的修仙书", "简介")
    assert book.book_id == "我的修仙书"
    books = svc.list_books()
    assert len(books) == 1
    assert books[0].title == "我的修仙书"


def test_create_duplicate_title_gets_suffix(tmp_path):
    svc = make_service(tmp_path)
    svc.create_book("同名书")
    book2 = svc.create_book("同名书")
    assert book2.book_id != "同名书"
    assert len(svc.list_books()) == 2


def test_worldview_crud(tmp_path):
    svc = make_service(tmp_path)
    book = svc.create_book("书")
    item = svc.create_worldview("书", "天地规则", "灵气复苏", "天地灵气稀薄后复苏。")
    items = svc.list_worldview("书")
    assert len(items) == 1
    assert items[0].category == "天地规则"
    assert items[0].summary == "天地灵气稀薄后复苏。"
    # 编辑
    updated = svc.update_worldview("书", item.id, {"content": "更新后的设定"})
    assert updated is not None and updated.content == "更新后的设定"
    # 删除
    assert svc.delete_worldview("书", item.id) is True
    assert svc.list_worldview("书") == []


def test_worldview_plain_and_structured_cards_update_independently(tmp_path):
    svc = make_service(tmp_path)
    svc.create_book("书")
    item = svc.create_worldview(
        "书", "世界六维", "核心法则",
        """## 本质
旧的世界本质。
## 公理
- **名称**：天机锁
- **内容**：旧内容
- **代价**：旧代价
""",
    )

    svc.update_worldview("书", item.id, {
        "card_block": 0,
        "card_index": 0,
        "section_content": "新的世界本质。",
    })
    svc.update_worldview("书", item.id, {
        "card_block": 1,
        "card_index": 0,
        "entity_fields": [
            {"label": "名称", "value": "天机锁"},
            {"label": "内容", "value": "新内容"},
            {"label": "代价", "value": "新代价"},
        ],
    })

    updated = svc.list_worldview("书")[0]
    assert "## 本质\n新的世界本质。" in updated.content
    assert "- **内容**：新内容" in updated.content
    assert "- **代价**：新代价" in updated.content


def test_character_crud(tmp_path):
    svc = make_service(tmp_path)
    svc.create_book("书")
    ch = svc.create_character("书", "刘序", "主角", "穿越者，系统宿主。")
    chars = svc.list_characters("书")
    assert len(chars) == 1
    assert chars[0].identity == "主角"
    updated = svc.update_character("书", ch.id, {"identity": "天选之子"})
    assert updated is not None and updated.identity == "天选之子"
    assert svc.delete_character("书", ch.id) is True


def test_character_profile_keeps_hierarchy_and_plain_fields(tmp_path):
    svc = make_service(tmp_path)
    svc.create_book("书")
    svc.create_character(
        "书", "刘序", "主角",
        """### 基础信息
身份：主角
简介：穿越者，系统宿主。

### 角色弧线
成长弧线：从求生到守护村庄。
深层秘密：身份与天机锁有关。

---
""",
    )
    character = svc.list_characters("书")[0]
    assert [section["title"] for section in character.sections] == ["基础信息", "角色弧线"]
    leaves = [
        child for section in character.sections for child in section.get("children", [])
    ]
    assert [leaf["title"] for leaf in leaves] == ["身份", "简介", "成长弧线", "深层秘密"]
    assert leaves[-1]["fields"][0]["value"].startswith("身份与天机锁")
    assert all(section.get("content") != "---" for section in character.sections)


def test_story_plan_sections_translate_and_split_each_field():
    from src.books.service import story_plan_to_sections

    sections = story_plan_to_sections("""# Story Plan
## SURFACE
- essence：异常系统宿主。
- expanded_premise：力量与规则冲突。
### COMMERCIAL TAGS
- 系统流
""")

    root = sections[0]
    assert root["title"] == "故事宏观规则"
    surface = root["children"][0]
    assert surface["title"] == "表层故事"
    assert [item["title"] for item in surface["children"]] == ["核心本质", "扩展前提", "商业标签"]
    assert surface["children"][1]["fields"][0]["value"] == "力量与规则冲突。"


def test_outline_parse_and_update(tmp_path):
    svc = make_service(tmp_path)
    svc.create_book("书")
    assert svc.update_outline("书", "near", NEAR_OUTLINE) is True
    tree = svc.get_outline("书", "near")
    assert len(tree) == 1
    vol = tree[0]
    assert vol.level == "volume" and "第一卷" in vol.title
    assert len(vol.children) == 1
    arc = vol.children[0]
    assert arc.level == "arc" and "弧线一" in arc.title
    assert [c.title for c in arc.children] == ["第1章 · 醒来", "第2章 · 进村打探"]


def test_outline_parse_keeps_all_volumes_and_volume_fields(tmp_path):
    svc = make_service(tmp_path)
    svc.create_book("书")
    outline = """# 第一卷《破口初开》
- **本卷定位**：建立世界与主角的生存目标。
- **三幕功能**：第一幕，完成引爆事件。
- **关键节点**：第1章醒来；第8章进入村庄。
- **本卷出场角色**：刘序、姜晚。
- **卷末状态**：主角获得第一份力量。
- **风格**：轻松中带悬疑。
### 第1章 · 醒来
- **情节摘要**：主角醒来。

# 第二卷《暗潮将起》
- **章节定位**：扩大冲突并揭示势力关系。
- **三幕功能标注**：第二幕中段。
- **本卷关键节点**：宗门冲突。
- **本卷出场角色**：天恒、晏疏。
- **卷末落点**：主角离开故乡。
- **风格基调**：紧张推进。
## 第二卷弧线
### 第9章 · 入城
- **情节摘要**：进入城中。
"""
    svc.update_outline("书", "volume", outline)
    volumes = svc.get_outline("书", "volume")
    assert [volume.title for volume in volumes] == ["第一卷《破口初开》", "第二卷《暗潮将起》"]
    assert volumes[0].fields["章节定位"] == "建立世界与主角的生存目标。"
    assert volumes[0].fields["三幕功能标注"].startswith("第一幕")
    assert volumes[0].fields["本卷关键节点"].startswith("第1章")
    assert any(node.level == "chapter" for node in volumes[0].children)
    assert volumes[1].fields["风格基调"] == "紧张推进。"
    assert volumes[1].children[0].level == "arc"


def test_parse_volume_outline_heading_fields():
    tree = parse_outline_tree("""# 卷1 · 锈蚀黎明（第1-12章）

### 本卷定位
承接开篇并建立主冲突。

### 核心冲突
主角必须在身份暴露前找到真相。

### 本卷关键节点
- 第1章：异变发生
- 第12章：线索反转

### 本卷出场角色
刘序、沈砚

### 风格基调
紧张、克制。
""")

    assert len(tree) == 1
    assert tree[0].fields["章节定位"] == "承接开篇并建立主冲突。"
    assert tree[0].fields["核心冲突"] == "主角必须在身份暴露前找到真相。"
    assert "第12章：线索反转" in tree[0].fields["本卷关键节点"]
    assert tree[0].fields["本卷出场角色"] == "刘序、沈砚"
    assert tree[0].children == []


def test_parse_near_outline_current_arc_as_named_volume():
    tree = parse_outline_tree("""## 当前弧线 · 锈蚀黎明

### 第1章 · 盲盒锈蚀
- **情节摘要**：主角发现第一处异常。
- **节奏**：快速切入
- **世界时间推进**：第一日清晨
""")

    assert len(tree) == 1
    assert tree[0].title == "锈蚀黎明"
    assert tree[0].level == "volume"
    assert tree[0].children[0].fields == {
        "情节摘要": "主角发现第一处异常。",
        "节奏": "快速切入",
        "世界时间推进": "第一日清晨",
    }
def test_outline_json_export_is_readable(tmp_path):
    content = '{"volumes": [{"title": "第一卷", "fields": {"本卷定位": "起点"}, "chapters": [{"title": "第1章", "fields": {"情节摘要": "醒来"}}]}]}'
    volumes = parse_outline_tree(content)
    assert len(volumes) == 1
    assert volumes[0].fields["章节定位"] == "起点"
    assert volumes[0].children[0].level == "chapter"
    assert volumes[0].children[0].fields["情节摘要"] == "醒来"


def test_chapter_crud_and_export(tmp_path):
    svc = make_service(tmp_path)
    svc.create_book("书")
    meta = svc.create_chapter("书", "醒来", number=1)
    svc.update_chapter("书", meta.id, {
        "outline": "主角醒来，系统激活。",
        "body": "眼睛慢慢睁开……",
        "foreshadowing": "黑石、后山矿洞。",
    })
    detail = svc.get_chapter("书", meta.id)
    assert detail is not None
    assert detail.number == 1
    assert "黑石" in detail.foreshadowing
    exported = svc.export_chapter("书", meta.id)
    assert "# 第1章 醒来" in exported
    assert "眼睛慢慢睁开" in exported
    chapters = svc.list_chapters("书")
    assert len(chapters) == 1 and chapters[0].number == 1


def test_import_from_workspace(tmp_path):
    svc = make_service(tmp_path)
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "near_outline_new.md").write_text(NEAR_OUTLINE, encoding="utf-8")
    (ws / "chapter_new.md").write_text(
        "第001章_醒来\n\n正文一\n\n第002章_进村\n\n正文二\n",
        encoding="utf-8",
    )
    (ws / "角色_刘序.md").write_text(
        "---\nname: 刘序\nidentity: 主角\n---\n\n穿越者。",
        encoding="utf-8",
    )
    result = import_from_workspace(svc, "my-book", ws, title="我的书")
    assert result["outline"] == 1
    assert result["chapters"] == 2
    assert result["characters"] == 1
    # 实际书 id 由标题生成（标题为中文则 id 为中文）
    chapters = svc.list_chapters("我的书")
    assert [c.title for c in chapters] == ["醒来", "进村"]
    assert svc.get_chapter("我的书", chapters[0].id).body.strip() == "正文一"


def test_safe_book_id_rejects_invalid(tmp_path):
    svc = make_service(tmp_path)
    assert svc.get_book("../evil") is None
    assert svc.delete_book("../evil") is False


def test_book_recycle_bin_moves_workspace_and_restores(tmp_path):
    svc = make_service(tmp_path)
    book = svc.create_book("回收测试")
    workspace = tmp_path / "workspaces" / "_main" / "session-a" / "shared" / "book-ref"
    (workspace / "meta").mkdir(parents=True)
    (workspace / "meta" / "story_plan.md").write_text("# Story Plan", encoding="utf-8")

    manifest = svc.move_book_to_trash(book.book_id, [workspace])
    assert manifest is not None
    assert svc.get_book(book.book_id) is None
    assert not workspace.exists()
    entries = svc.list_trash()
    assert len(entries) == 1 and entries[0]["title"] == "回收测试"

    restored = svc.restore_from_trash(entries[0]["id"])
    assert restored is not None and restored.title == "回收测试"
    assert workspace.exists()
    assert svc.list_trash() == []


def test_recycled_workspace_is_not_discovered_by_scan(tmp_path, monkeypatch):
    from src.web import books_routes

    monkeypatch.setattr(books_routes, "DATA_DIR", tmp_path)
    svc = BookService(tmp_path / "books")
    book = svc.create_book("扫描隔离")
    workspace = tmp_path / "workspaces" / "_main" / "session-a" / "shared" / "book-ref"
    (workspace / "meta").mkdir(parents=True)
    assert len(books_routes.scan_workspaces(None)) == 1

    svc.move_book_to_trash(book.book_id, [workspace])
    assert books_routes.scan_workspaces(None) == []


def test_book_recycle_bin_permanent_delete(tmp_path):
    svc = make_service(tmp_path)
    book = svc.create_book("彻底删除")
    manifest = svc.move_book_to_trash(book.book_id)
    assert manifest is not None
    assert svc.permanently_delete_trash(manifest["id"]) is True
    assert svc.list_trash() == []
    assert svc.permanently_delete_trash(manifest["id"]) is False


# ---------- 管线 ----------

class FakeSM:
    """会话管理器桩：创建主会话 + 记录消息 + 注入回复。"""

    def __init__(self, reply: str = "", ws_root=None):
        self.sessions: dict[str, object] = {}
        self.sent: list[tuple[str, str]] = []
        self.reply = reply
        self.ws_root = ws_root
        self._seq = 0

    async def create_main_session(self):
        self._seq += 1
        sid = f"main-{self._seq}"
        session = _FakeSession(self.reply)
        if self.ws_root is not None:
            ws = self.ws_root / sid
            ws.mkdir(parents=True, exist_ok=True)
            session.workspace_path = str(ws)
        self.sessions[sid] = session
        return {"success": True, "session_id": sid}

    async def send_message_to_session(self, session_id: str, content: str):
        self.sent.append((session_id, content))
        return {"success": True, "message": "ok", "reply": self.reply[:500]}


class _FakeSession:
    def __init__(self, reply: str = ""):
        self.record = []
        self.reply = reply

    def _add_reply(self, reply: str):
        self.record = [{"type": "assistant", "content": reply}]

    async def send_message(self, content, **kw):
        return self.reply


def test_pipeline_create_book_with_session(tmp_path):
    import asyncio
    from src.books.pipeline import BookPipeline

    async def scenario():
        svc = make_service(tmp_path)
        sm = FakeSM()
        pipe = BookPipeline(svc, sm)
        data = await pipe.create_book_with_session("测试书", "简介", ["玄幻", "爽文"])
        book = svc.get_book("测试书")
        assert book is not None
        assert book.main_session_id == "main-1"
        assert book.tags == ["玄幻", "爽文"]
        await asyncio.sleep(0)
        assert len(sm.sent) == 1
        assert "workflow-guide" in sm.sent[0][1]
        assert "named_shared" in sm.sent[0][1]
        assert "自行代写" in sm.sent[0][1]

    asyncio.run(scenario())


def test_pipeline_run_stage_writes_worldview(tmp_path):
    import asyncio
    from src.books.pipeline import BookPipeline, _book_workspace_ref

    async def scenario():
        svc = make_service(tmp_path)
        reply = "## 天地规则\n灵气复苏，万物竞发。\n\n## 修炼体系\n练气→筑基→金丹。\n"
        sm = FakeSM(reply, tmp_path / "ws")
        pipe = BookPipeline(svc, sm)
        await pipe.create_book_with_session("测试书")
        await asyncio.sleep(0)
        root = (
            tmp_path / "ws" / "_main" / "main-1" / "shared"
            / _book_workspace_ref("测试书")
        )
        (root / "world").mkdir(parents=True)
        (root / "world" / "core_laws.json").write_text(
            '{"core_laws":{"essence":"灵气复苏"}}', encoding="utf-8",
        )
        sm.sessions["main-1"]._add_reply(reply)
        assert pipe.run_stage("测试书", "worldview", "类型：玄幻；金手指：系统") is True
        for _ in range(100):
            if not pipe.is_running("测试书"):
                break
            await asyncio.sleep(0.05)
        items = svc.list_worldview("测试书")
        assert len(items) == 1
        assert items[0].category == "世界六维"
        assert items[0].title == "核心法则"
        assert "灵气复苏" in items[0].content
        book = svc.get_book("测试书")
        assert book.pipeline_status == "done"
        assert book.pipeline_stage == "worldview"
        prompt = sm.sent[-1][1]
        assert "世界观构建管线" in prompt
        assert "list_workflows" in prompt and "get_workflow" in prompt
        assert "create_and_attach_task" in prompt and "start_workflow_task" in prompt
        assert "premise" in prompt and "genre" in prompt and "language" in prompt
        assert "book-pipeline" not in prompt
        assert "shared/" not in prompt
        assert "直接输出设定内容" not in prompt

    asyncio.run(scenario())


def test_pipeline_run_stage_writes_outline_and_chapters(tmp_path):
    import asyncio
    from src.books.pipeline import BookPipeline, _book_workspace_ref

    async def scenario():
        svc = make_service(tmp_path)
        outline = "# 第一卷《破口初开》\n\n## 弧线一\n\n### 第1章 · 醒来\n- 情节摘要：醒来\n"
        chapters = "第1章_醒来\n\n正文一\n\n伏笔：黑石。\n\n第2章_进村\n\n正文二\n"
        sm = FakeSM(outline, tmp_path / "ws")
        pipe = BookPipeline(svc, sm)
        await pipe.create_book_with_session("测试书")
        await asyncio.sleep(0)
        root = (
            tmp_path / "ws" / "_main" / "main-1" / "shared"
            / _book_workspace_ref("测试书")
        )
        (root / "outline").mkdir(parents=True)
        (root / "outline" / "near_term_outline.md").write_text(
            outline, encoding="utf-8",
        )

        sm.sessions["main-1"]._add_reply(outline)
        assert pipe.run_stage("测试书", "near_outline", "接下来10章") is True
        for _ in range(100):
            if not pipe.is_running("测试书"):
                break
            await asyncio.sleep(0.05)
        tree = svc.get_outline("测试书", "near")
        assert len(tree) == 1 and tree[0].level == "volume"

        (root / "story" / "0001").mkdir(parents=True)
        (root / "story" / "0001" / "chapter.md").write_text(
            "第1章_醒来\n\n正文一\n\n伏笔：黑石。", encoding="utf-8",
        )
        (root / "story" / "0001" / "chapter_outline.md").write_text(
            "# 第1章章纲\n\n主角醒来并确认处境。", encoding="utf-8",
        )
        (root / "story" / "0002").mkdir(parents=True)
        (root / "story" / "0002" / "chapter.md").write_text(
            "第2章_进村\n\n正文二", encoding="utf-8",
        )
        sm.sessions["main-1"]._add_reply(chapters)
        assert pipe.run_stage("测试书", "chapters", "第1章 醒来") is True
        for _ in range(100):
            if not pipe.is_running("测试书"):
                break
            await asyncio.sleep(0.05)
        chapters_list = svc.list_chapters("测试书")
        assert len(chapters_list) == 2
        ch = svc.get_chapter("测试书", chapters_list[0].id)
        assert ch.body.strip() == "正文一"
        assert "主角醒来并确认处境" in ch.outline
        assert "黑石" in ch.foreshadowing

    asyncio.run(scenario())


def test_pipeline_bind_session_to_existing_book(tmp_path):
    import asyncio
    from src.books.pipeline import BookPipeline

    async def scenario():
        svc = make_service(tmp_path)
        svc.create_book("已有书", "", ["玄幻"])
        sm = FakeSM()
        pipe = BookPipeline(svc, sm)
        result = await pipe.bind_session("已有书")
        assert result["success"] is True
        assert result["session_id"] == "main-1"
        book = svc.get_book("已有书")
        assert book.main_session_id == "main-1"
        # 二次绑定返回原会话
        result2 = await pipe.bind_session("已有书")
        assert result2["already"] is True

    asyncio.run(scenario())


def test_pipeline_bind_session_to_existing_book(tmp_path):
    import asyncio
    from src.books.pipeline import BookPipeline

    async def scenario():
        svc = make_service(tmp_path)
        svc.create_book("已有书", "", ["玄幻"])
        sm = FakeSM()
        pipe = BookPipeline(svc, sm)
        result = await pipe.bind_session("已有书")
        assert result["success"] is True
        assert result["session_id"] == "main-1"
        book = svc.get_book("已有书")
        assert book.main_session_id == "main-1"
        # 二次绑定返回原会话
        result2 = await pipe.bind_session("已有书")
        assert result2["already"] is True

    asyncio.run(scenario())


# ---------- 管线规范路径读回 / 导入 ----------

class FakeSMWithWs(FakeSM):
    """会话带 workspace_path（模拟真实主会话工作区）。"""

    def __init__(self, ws_root, reply: str = ""):
        super().__init__(reply)
        self.ws_root = ws_root

    async def create_main_session(self):
        self._seq += 1
        sid = f"main-{self._seq}"
        ws = self.ws_root / sid
        ws.mkdir(parents=True, exist_ok=True)
        sess = _FakeSession(self.reply)
        sess.workspace_path = str(ws)
        self.sessions[sid] = sess
        return {"success": True, "session_id": sid}


def test_pipeline_reads_from_standard_paths(tmp_path):
    """Workflow 产物从书籍的 named_shared Task 工作区读回。"""
    import asyncio, json
    from src.books.pipeline import BookPipeline, _book_workspace_ref

    async def scenario():
        svc = make_service(tmp_path)
        sm = FakeSMWithWs(tmp_path / "ws", reply="")
        pipe = BookPipeline(svc, sm)
        await pipe.create_book_with_session("管线书")
        await asyncio.sleep(0)

        book = svc.get_book("管线书")
        assert book.main_session_id == "main-1"
        ws = tmp_path / "ws" / "main-1"
        root = (
            ws.parent / "_main" / "main-1" / "shared"
            / _book_workspace_ref("管线书")
        )
        (root / "world").mkdir(parents=True)
        (root / "world" / "core_laws.json").write_text(
            json.dumps({"core_laws": {"essence": "天机锁", "power_system": "九境"}}, ensure_ascii=False),
            encoding="utf-8",
        )
        sm.sessions["main-1"]._add_reply("已写入")
        assert pipe.run_stage("管线书", "worldview", "玄幻") is True
        for _ in range(100):
            if not pipe.is_running("管线书"):
                break
            await asyncio.sleep(0.05)
        items = svc.list_worldview("管线书")
        assert len(items) == 1
        assert items[0].category == "世界六维"
        assert items[0].title == "核心法则"
        assert "天机锁" in items[0].content

    asyncio.run(scenario())


def test_import_pipeline_book(tmp_path):
    """从管线规范目录（shared/{slug}/）导入完整书数据。"""
    from src.web.books_routes import import_pipeline_book

    svc = make_service(tmp_path)
    svc.create_book("我的书", "", [])
    root = tmp_path / "bookdata"
    (root / "world").mkdir(parents=True)
    (root / "meta").mkdir()
    (root / "outline").mkdir()
    (root / "story" / "0001").mkdir(parents=True)
    (root / "world" / "core_laws.json").write_text('{"core_laws": {"essence": "测试"}}', encoding="utf-8")
    (root / "meta" / "character_profiles.md").write_text(
        "## 刘序\n身份：主角\n简介：穿越者。\n\n## 王婶\n身份：村民\n简介：照顾刘序。",
        encoding="utf-8",
    )
    (root / "outline" / "volume_outline.md").write_text("# 第一卷《开始》\n", encoding="utf-8")
    (root / "outline" / "near_term_outline.md").write_text("# 第一卷\n## 弧线\n", encoding="utf-8")
    (root / "story" / "0001" / "chapter.md").write_text(
        "第1章_醒来\n\n正文内容\n\n伏笔：黑石。", encoding="utf-8",
    )

    result = import_pipeline_book(svc, "我的书", root)
    assert result["worldview"] == 1
    assert result["characters"] == 2
    assert result["outline"] == 2
    assert result["chapters"] == 1
    chars = svc.list_characters("我的书")
    assert {c.name for c in chars} == {"刘序", "王婶"}
    chs = svc.list_chapters("我的书")
    assert len(chs) == 1 and chs[0].number == 1
    ch = svc.get_chapter("我的书", chs[0].id)
    assert "黑石" in ch.foreshadowing
    assert svc.get_outline("我的书", "volume")[0].title == "第一卷《开始》"


def test_scan_workspaces_returns_nested_shared_sources(tmp_path, monkeypatch):
    from src.web import books_routes

    monkeypatch.setattr(books_routes, "DATA_DIR", tmp_path)
    direct = tmp_path / "workspaces" / "session-a" / "shared" / "book-a"
    task = tmp_path / "workspaces" / "_main" / "session-b" / "shared" / "book-b"
    (direct / "world").mkdir(parents=True)
    (task / "meta").mkdir(parents=True)

    candidates = books_routes.scan_workspaces(None)

    assert {item["source"] for item in candidates} == {
        "session-a/shared/book-a",
        "_main/session-b/shared/book-b",
    }


def test_import_workspace_rejects_parent_traversal(tmp_path, monkeypatch):
    from fastapi import HTTPException
    from src.web import books_routes

    monkeypatch.setattr(books_routes, "DATA_DIR", tmp_path)
    with pytest.raises(HTTPException) as exc_info:
        books_routes.import_from_workspace_route(
            {"source": "../outside", "title": "测试"}, None,
        )
    assert exc_info.value.status_code == 400
