"""书籍管理 API（书架 + 书详情 + 分类数据读写）。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from src.books.service import BookService
from src.config import DATA_DIR

router = APIRouter(prefix="/api/books")


def _get_service(request: Request) -> BookService:
    svc = getattr(request.app.state, "books_service", None)
    if svc is None:
        svc = BookService(DATA_DIR / "books")
        request.app.state.books_service = svc
    return svc


def _require_book(svc: BookService, book_id: str):
    book = svc.get_book(book_id)
    if book is None:
        raise HTTPException(status_code=404, detail=f"书籍不存在: {book_id}")
    return book


def _get_pipeline(request: Request):
    """获取管线编排器（依赖 app.state.session_manager）。"""
    from src.books.pipeline import BookPipeline

    svc = _get_service(request)
    sm = getattr(request.app.state, "session_manager", None)
    if sm is None:
        raise HTTPException(status_code=503, detail="会话管理器未初始化")
    pipeline = getattr(request.app.state, "books_pipeline", None)
    if pipeline is None:
        pipeline = BookPipeline(svc, sm)
        request.app.state.books_pipeline = pipeline
    return pipeline


class BookCreate(BaseModel):
    title: str
    description: str = ""
    tags: list[str] = []
    create_session: bool = True   # 创建书时自动绑定专属主会话


class BookUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    cover: str | None = None


class WorldviewCreate(BaseModel):
    category: str = "未分类"
    title: str
    content: str = ""


class WorldviewUpdate(BaseModel):
    category: str | None = None
    title: str | None = None
    content: str | None = None


class CharacterCreate(BaseModel):
    name: str
    identity: str = ""
    content: str = ""


class CharacterUpdate(BaseModel):
    name: str | None = None
    identity: str | None = None
    content: str | None = None


class ChapterCreate(BaseModel):
    title: str
    number: int | None = None


class ChapterUpdate(BaseModel):
    title: str | None = None
    status: str | None = None
    outline: str | None = None
    body: str | None = None
    foreshadowing: str | None = None


class OutlineUpdate(BaseModel):
    kind: str = "near"
    content: str = ""


class DocumentUpdate(BaseModel):
    content: str = ""


class RevisionRequest(BaseModel):
    mode: str = "card"
    stage: str
    user_request: str
    target: dict[str, Any] | None = None


# ---------- 书 ----------

@router.get("")
def list_books(request: Request):
    svc = _get_service(request)
    return [b.to_dict() for b in svc.list_books()]


@router.get("/trash")
def list_deleted_books(request: Request):
    return _get_service(request).list_trash()


@router.post("/trash/{trash_id}/restore")
def restore_deleted_book(trash_id: str, request: Request):
    try:
        book = _get_service(request).restore_from_trash(trash_id)
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"恢复失败: {exc}") from exc
    if book is None:
        raise HTTPException(status_code=404, detail="回收站书籍不存在")
    return book.to_dict()


@router.delete("/trash/{trash_id}")
def permanently_delete_book(trash_id: str, request: Request):
    if not _get_service(request).permanently_delete_trash(trash_id):
        raise HTTPException(status_code=404, detail="回收站书籍不存在")
    return {"success": True}


@router.post("")
async def create_book(body: BookCreate, request: Request):
    """创建书籍。默认自动绑定专属主会话并发送初始创作指令。"""
    if body.create_session:
        pipeline = _get_pipeline(request)
        return await pipeline.create_book_with_session(
            body.title, body.description, body.tags,
        )
    svc = _get_service(request)
    return svc.create_book(body.title, body.description, body.tags).to_dict()


# ---------- 管线 ----------

@router.post("/{book_id}/pipeline/{stage}")
async def run_pipeline_stage(book_id: str, stage: str, body: dict, request: Request):
    """运行某创作阶段（世界观/角色/卷纲/近纲/章节）。后台执行。

    必须为 async：后台任务依赖正在运行的事件循环（asyncio.create_task），
    同步路由在线程池中无事件循环会抛 no running event loop。
    """
    from src.books.pipeline import PIPELINE_STAGES

    if stage not in PIPELINE_STAGES:
        raise HTTPException(status_code=400, detail=f"未知阶段: {stage}")
    user_input = str((body or {}).get("user_input") or "")
    pipeline = _get_pipeline(request)
    _require_book(pipeline.service, book_id)
    try:
        started = pipeline.run_stage(book_id, stage, user_input)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"started": started, "stage": stage}


@router.post("/{book_id}/pipeline/run-create")
async def run_create_pipeline(book_id: str, body: dict, request: Request):
    """创建模式：一次运行创建阶段序列（世界观→角色→故事规则→卷纲→近纲）。

    body.inputs: {worldview, characters, story_rules, outline}
    """
    pipeline = _get_pipeline(request)
    _require_book(pipeline.service, book_id)
    inputs = (body or {}).get("inputs") or {}
    started = pipeline.run_create(book_id, inputs)
    return {"started": started}


@router.post("/{book_id}/revision")
async def run_book_revision(book_id: str, body: RevisionRequest, request: Request):
    """运行单卡抽卡或跨卡片综合修改。"""
    import json as _json
    from src.books.pipeline import PIPELINE_STAGES

    if body.mode not in {"card", "batch"}:
        raise HTTPException(status_code=400, detail="修改模式必须是 card 或 batch")
    if body.stage not in PIPELINE_STAGES:
        raise HTTPException(status_code=400, detail=f"未知阶段: {body.stage}")
    if not body.user_request.strip():
        raise HTTPException(status_code=400, detail="修改意见不能为空")
    if len(body.user_request) > 20_000:
        raise HTTPException(status_code=400, detail="修改意见过长")
    target_text = _json.dumps(body.target or {}, ensure_ascii=False)
    if len(target_text) > 80_000:
        raise HTTPException(status_code=400, detail="目标卡片上下文过长")
    pipeline = _get_pipeline(request)
    _require_book(pipeline.service, book_id)
    try:
        started = pipeline.run_revision(
            book_id,
            mode=body.mode,
            stage=body.stage,
            user_request=body.user_request,
            target=body.target,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"started": started, "mode": body.mode, "stage": body.stage}


@router.get("/{book_id}/pipeline/status")
def get_pipeline_status(book_id: str, request: Request):
    pipeline = _get_pipeline(request)
    _require_book(pipeline.service, book_id)
    book = pipeline.service.get_book(book_id)
    # 应用退出、旧版本过早超时等情况可能留下 error 状态，但 Workflow
    # 产物已经完整落盘。轮询状态时补做一次幂等读回，让书籍页面自动恢复。
    if book.pipeline_status == "error" and not pipeline.is_running(book_id):
        if pipeline._read_stage_output(book, book.pipeline_stage):
            pipeline.service.update_book(book_id, {
                "pipeline_status": "done",
                "pipeline_error": "",
            })
            book = pipeline.service.get_book(book_id)
    return {
        "running": pipeline.is_running(book_id),
        "stage": book.pipeline_stage,
        "status": book.pipeline_status,
        "error": book.pipeline_error,
    }


# ---------- 工作区扫描 / 导入 ----------

@router.get("/scan")
def scan_workspaces(request: Request):
    """扫描工作区，自动识别书籍数据（管线规范结构：workspaces/**/shared/{slug}/）。

    识别规则：shared 目录下存在 world/ 或 meta/ 或 outline/ 即视为一本书。
    书名优先从 meta/style_profile.md / meta/world_foundation.md 的《书名》提取。
    """
    import re as _re

    ws_root = DATA_DIR / "workspaces"
    candidates: list[dict] = []
    if not ws_root.is_dir():
        return candidates
    from src.books.pipeline import _book_workspace_ref

    linked_workspaces: set[tuple[str, str]] = set()
    if request is not None:
        svc = _get_service(request)
        linked_workspaces = {
            (book.main_session_id, _book_workspace_ref(book.book_id))
            for book in svc.list_books()
            if book.main_session_id
        }
    seen_slugs: set[str] = set()
    # 覆盖两种工作区结构：
    #   workspaces/{session}/shared/{book}          （register_main 新建会话）
    #   workspaces/_main/{session}/shared/{book}    （主任务工作区，既有数据）
    shared_roots: set[Path] = set()
    for pattern in ("*/shared", "*/*/shared"):
        for root in ws_root.glob(pattern):
            if root.is_dir():
                shared_roots.add(root)
    for shared_root in sorted(shared_roots):
        for book_dir in sorted(shared_root.iterdir()):
            if not book_dir.is_dir():
                continue
            slug = book_dir.name
            session_id = shared_root.parent.name
            if (session_id, slug) in linked_workspaces:
                continue
            if slug in seen_slugs:
                continue
            has_world = (book_dir / "world").is_dir()
            has_meta = (book_dir / "meta").is_dir()
            has_outline = (book_dir / "outline").is_dir()
            if not (has_world or has_meta or has_outline):
                continue
            title = _infer_book_title(book_dir) or slug
            seen_slugs.add(slug)
            candidates.append({
                "source": book_dir.relative_to(ws_root).as_posix(),
                "slug": slug,
                "title": title,
                "has_world": has_world,
                "has_meta": has_meta,
                "has_outline": has_outline,
            })
    return candidates


@router.post("/import-from-workspace")
def import_from_workspace_route(body: dict, request: Request):
    """把管线规范数据导入为书。body: {source: "会话目录/书slug", title: 书名}"""
    from src.books.service import BookService

    source = str((body or {}).get("source") or "")
    title = str((body or {}).get("title") or "").strip()
    if not source or not title:
        raise HTTPException(status_code=400, detail="需要 source 与 title")
    parts = [part for part in source.replace("\\", "/").split("/") if part]
    if not parts or any(part in {".", ".."} for part in parts):
        raise HTTPException(status_code=400, detail="书数据路径无效")
    ws_root = (DATA_DIR / "workspaces").resolve()
    book_dir = (ws_root.joinpath(*parts)).resolve()
    try:
        book_dir.relative_to(ws_root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="书数据路径超出工作区") from exc
    if not book_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"书数据目录不存在: {source}")
    svc = _get_service(request)
    target = next(
        (book for book in svc.list_books() if book.book_id == title or book.title == title),
        None,
    )
    if target is None:
        target = svc.create_book(title)
    try:
        result = import_pipeline_book(svc, target.book_id, book_dir)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    book = svc.get_book(target.book_id)
    return {"success": True, "book": book.to_dict() if book else None, "imported": result}


@router.post("/{book_id}/bind-session")
async def bind_session(book_id: str, request: Request):
    """为已有书绑定专属创作会话（导入的书跑管线前调用）。"""
    pipeline = _get_pipeline(request)
    _require_book(pipeline.service, book_id)
    try:
        return await pipeline.bind_session(book_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{book_id}")
def get_book(book_id: str, request: Request):
    svc = _get_service(request)
    return _require_book(svc, book_id).to_dict()


@router.put("/{book_id}")
def update_book(book_id: str, body: BookUpdate, request: Request):
    svc = _get_service(request)
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    book = svc.update_book(book_id, updates)
    if book is None:
        raise HTTPException(status_code=404, detail=f"书籍不存在: {book_id}")
    return book.to_dict()


@router.delete("/{book_id}")
async def delete_book(book_id: str, request: Request):
    """将书籍副本和绑定的管线工作区移入回收站。"""
    svc = _get_service(request)
    book = svc.get_book(book_id)
    if book is None:
        raise HTTPException(status_code=404, detail=f"书籍不存在: {book_id}")
    pipeline = getattr(request.app.state, "books_pipeline", None)
    workspace_roots = []
    if pipeline is not None:
        pipeline.cancel(book_id)
        root = pipeline._book_root(book)
        if root is not None:
            workspace_roots.append(root)
    if not workspace_roots and book.main_session_id:
        # 应用重启后会话对象可能尚未恢复，仍尝试按规范路径找到书籍工作区。
        from src.books.pipeline import _book_workspace_ref
        ref = _book_workspace_ref(book.book_id)
        ws_root = DATA_DIR / "workspaces"
        workspace_roots.extend(path for pattern in (f"*/shared/{ref}", f"*/*/shared/{ref}") for path in ws_root.glob(pattern) if path.is_dir())
    try:
        manifest = svc.move_book_to_trash(book_id, workspace_roots)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"移动到回收站失败: {exc}") from exc
    if manifest is None:
        raise HTTPException(status_code=404, detail=f"书籍不存在: {book_id}")
    return {"success": True, "trash_id": manifest["id"]}


# ---------- 世界观 ----------

@router.get("/{book_id}/worldview")
def list_worldview(book_id: str, request: Request):
    svc = _get_service(request)
    _require_book(svc, book_id)
    return [w.to_dict() for w in svc.list_worldview(book_id)]


@router.post("/{book_id}/worldview")
def create_worldview(book_id: str, body: WorldviewCreate, request: Request):
    svc = _get_service(request)
    _require_book(svc, book_id)
    return svc.create_worldview(book_id, body.category, body.title, body.content).to_dict()


@router.put("/{book_id}/worldview/{item_id}")
def update_worldview(book_id: str, item_id: str, body: WorldviewUpdate, request: Request):
    svc = _get_service(request)
    book = _require_book(svc, book_id)
    pipeline = _get_pipeline(request)
    if pipeline.is_running(book_id):
        raise HTTPException(status_code=409, detail="当前已有管线任务运行，请稍后重试")
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    item = svc.update_worldview(book_id, item_id, updates)
    if item is None:
        raise HTTPException(status_code=404, detail="世界观条目不存在")
    # 世界观权威源是结构化 JSON，不能把可读 Markdown 反解析覆盖回去。
    # 使用修订 Workflow 对目标块做受约束更新并联动相关文件。
    request_text = f"将世界观条目《{item.title}》按以下内容更新，并同步所有相关文件：\n{item.content}"
    if not pipeline.run_revision(
        book.book_id, mode="card", stage="worldview", user_request=request_text,
        target={"source_id": item_id, "logical_role": "worldview", "title": item.title, "content": item.content},
    ):
        raise HTTPException(status_code=409, detail="当前已有管线任务运行，请稍后重试")
    return item.to_dict()


@router.delete("/{book_id}/worldview/{item_id}")
def delete_worldview(book_id: str, item_id: str, request: Request):
    svc = _get_service(request)
    if not svc.delete_worldview(book_id, item_id):
        raise HTTPException(status_code=404, detail="世界观条目不存在")
    return {"success": True}


# ---------- 角色 ----------

@router.get("/{book_id}/characters")
def list_characters(book_id: str, request: Request):
    svc = _get_service(request)
    _require_book(svc, book_id)
    return [c.to_dict() for c in svc.list_characters(book_id)]


@router.post("/{book_id}/characters")
def create_character(book_id: str, body: CharacterCreate, request: Request):
    svc = _get_service(request)
    _require_book(svc, book_id)
    return svc.create_character(
        book_id, body.name, body.identity, body.content,
    ).to_dict()


@router.put("/{book_id}/characters/{char_id}")
def update_character(book_id: str, char_id: str, body: CharacterUpdate, request: Request):
    svc = _get_service(request)
    book = _require_book(svc, book_id)
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    char = svc.update_character(book_id, char_id, updates)
    if char is None:
        raise HTTPException(status_code=404, detail="角色不存在")
    pipeline = _get_pipeline(request)
    root = pipeline._book_root(book)
    if root is not None:
        profiles = pipeline._role_path(root, "character_profiles")
        blocks = []
        for current in svc.list_characters(book_id):
            blocks.append(f"## {current.name}\n\n**身份**：{current.identity}\n\n{current.content}".strip())
        profiles.parent.mkdir(parents=True, exist_ok=True)
        profiles.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    return char.to_dict()


@router.delete("/{book_id}/characters/{char_id}")
def delete_character(book_id: str, char_id: str, request: Request):
    svc = _get_service(request)
    if not svc.delete_character(book_id, char_id):
        raise HTTPException(status_code=404, detail="角色不存在")
    return {"success": True}


# ---------- 大纲 ----------

@router.get("/{book_id}/outline")
def get_outline(book_id: str, request: Request, kind: str = "near"):
    svc = _get_service(request)
    book = _require_book(svc, book_id)
    tree = svc.get_outline(book_id, kind)
    if kind == "near":
        pipeline = _get_pipeline(request)
        root = pipeline._book_root(book)
        _enrich_near_outline(tree, svc.get_outline(book_id, "volume"), root)
    return {
        "kind": kind,
        "tree": [n.to_dict() for n in tree],
        "raw": svc.get_outline_raw(book_id, kind),
        "source": svc.get_outline_source(book_id, kind),
    }


def _enrich_near_outline(near_tree, volume_tree, workspace_root) -> None:
    """用同一 Workflow 的卷纲和 JSON 缓存补齐近纲展示字段。"""
    import json as _json
    import re as _re

    cache: dict = {}
    volume_cache: dict = {}
    def load_json(*relative_names: str) -> dict:
        if workspace_root is None:
            return {}
        for relative in relative_names:
            try:
                value = _json.loads((workspace_root / relative).read_text(encoding="utf-8"))
            except (OSError, _json.JSONDecodeError, TypeError):
                continue
            if isinstance(value, dict):
                return value
        return {}

    cache = load_json(
        "cache/near_outline/near_outline.json",
        "cache/no/near_term.json",
    )
    volume_cache = load_json(
        "cache/volume_outline/volume_outline.json",
        "cache/vo/volume.json",
    )
    # 新管线以 near_outline/volume_outline 包裹正文；旧管线直接把字段放在顶层。
    if isinstance(cache.get("near_outline"), dict):
        cache = cache["near_outline"]
    if isinstance(volume_cache.get("volume_outline"), dict):
        volume_cache = volume_cache["volume_outline"]

    target_index = max(0, int(cache.get("volume_number") or 1) - 1)
    target_volume = volume_tree[target_index] if target_index < len(volume_tree) else None
    generated_chapters: dict[int, dict] = {}
    raw_chapters = list(cache.get("chapters") or [])
    for phase in cache.get("phases") or []:
        if isinstance(phase, dict):
            raw_chapters.extend(phase.get("events") or [])
    for item in raw_chapters:
        if not isinstance(item, dict):
            continue
        number = item.get("number", item.get("chapter"))
        if str(number).isdigit():
            if not item.get("summary") and item.get("result"):
                item = {**item, "summary": item.get("result")}
            generated_chapters[int(number)] = item
    decisions = {
        int(item.get("chapter")): item for item in cache.get("decision_points", [])
        if isinstance(item, dict) and str(item.get("chapter", "")).isdigit()
    }
    generated_numbers = sorted(generated_chapters)
    suspense = str((volume_cache.get("ending") or {}).get("suspense") or "").strip()

    def chapters(node):
        result = []
        for child in node.children:
            if child.level == "chapter":
                result.append(child)
            result.extend(chapters(child))
        return result

    for near_volume in near_tree:
        if target_volume is not None:
            near_volume.title = target_volume.title
            near_volume.fields = {**target_volume.fields, **near_volume.fields}
        chapter_nodes = chapters(near_volume)
        for chapter in chapter_nodes:
            match = _re.search(r"第\s*(\d+)\s*章", chapter.title)
            if not match:
                continue
            number = int(match.group(1))
            generated = generated_chapters.get(number, {})
            if not chapter.fields.get("情节摘要"):
                chapter.fields["情节摘要"] = str(generated.get("summary") or "")
            if not chapter.fields.get("节奏"):
                chapter.fields["节奏"] = str(generated.get("rhythm") or "")
            if not chapter.fields.get("世界时间推进"):
                chapter.fields["世界时间推进"] = str(generated.get("time_advance") or "")
            if not chapter.fields.get("关键冲突"):
                chapter.fields["关键冲突"] = str(generated.get("key_conflict") or generated.get("conflict") or "")
            if not chapter.fields.get("章末钩子"):
                chapter.fields["章末钩子"] = str(generated.get("hook") or "")
            decision = decisions.get(number)
            if decision:
                conflict = f"{decision.get('character', '')}：{decision.get('choice', '')}"
                if decision.get("impact"):
                    conflict += f"；影响：{decision['impact']}"
                if not chapter.fields.get("关键冲突"):
                    chapter.fields["关键冲突"] = conflict.strip("：")
            else:
                if not chapter.fields.get("关键冲突"):
                    chapter.fields["关键冲突"] = str(generated.get("summary") or "")
            next_number = next((item for item in generated_numbers if item > number), None)
            if next_number is not None:
                next_item = generated_chapters[next_number]
                if not chapter.fields.get("章末钩子"):
                    chapter.fields["章末钩子"] = (
                        f"引向第{next_number}章《{next_item.get('title', '')}》：{next_item.get('summary', '')}"
                    )
            elif suspense:
                if not chapter.fields.get("章末钩子"):
                    chapter.fields["章末钩子"] = f"卷末悬念：{suspense}"


@router.put("/{book_id}/outline")
def update_outline(book_id: str, body: OutlineUpdate, request: Request):
    svc = _get_service(request)
    book = _require_book(svc, book_id)
    if body.kind not in {"near", "volume"}:
        raise HTTPException(status_code=400, detail="kind 必须为 near 或 volume")
    ok = svc.update_outline(book_id, body.kind, body.content)
    if not ok:
        raise HTTPException(status_code=404, detail="书籍不存在")
    pipeline = _get_pipeline(request)
    root = pipeline._book_root(book)
    if root is not None:
        target = pipeline._role_path(root, "near_outline" if body.kind == "near" else "volume_outline")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body.content or "", encoding="utf-8")
    return {"success": True, "kind": body.kind}


@router.get("/{book_id}/documents")
def get_documents(book_id: str, request: Request):
    pipeline = _get_pipeline(request)
    book = _require_book(pipeline.service, book_id)
    root = pipeline._book_root(book)
    if root is not None:
        pipeline._sync_documents_from_disk(book, root)
    return {
        "documents": [item.to_dict() for item in pipeline.service.list_documents(book_id)]
    }


@router.put("/{book_id}/documents/{item_id}")
def update_document(book_id: str, item_id: str, body: DocumentUpdate, request: Request):
    svc = _get_service(request)
    book = _require_book(svc, book_id)
    existing = next((item for item in svc.list_documents(book_id) if item.id == item_id), None)
    if existing is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    item = svc.update_document(book_id, item_id, body.content)
    if item is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    # 文档副本编辑后同步回 Workflow 共享工作区，保证后续管线读取到最新内容。
    pipeline = getattr(request.app.state, "books_pipeline", None)
    if pipeline is not None:
        root = pipeline._book_root(book)
        source = existing.source.replace("\\", "/")
        if source == "story_plan.md":
            source = "meta/story_plan.md"
        if root is not None and source:
            target = (root / source).resolve()
            try:
                target.relative_to(root.resolve())
            except ValueError:
                raise HTTPException(status_code=400, detail="文档来源路径无效") from None
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body.content or "", encoding="utf-8")
    return item.to_dict()


# ---------- 章节 ----------

@router.get("/{book_id}/chapters")
def list_chapters(book_id: str, request: Request):
    svc = _get_service(request)
    _require_book(svc, book_id)
    return [c.to_dict() for c in svc.list_chapters(book_id)]


@router.post("/{book_id}/chapters")
def create_chapter(book_id: str, body: ChapterCreate, request: Request):
    svc = _get_service(request)
    _require_book(svc, book_id)
    return svc.create_chapter(book_id, body.title, body.number).to_dict()


@router.get("/{book_id}/chapters/{ch_id}")
def get_chapter(book_id: str, ch_id: str, request: Request):
    svc = _get_service(request)
    chapter = svc.get_chapter(book_id, ch_id)
    if chapter is None:
        raise HTTPException(status_code=404, detail="章节不存在")
    return chapter.to_dict()


@router.put("/{book_id}/chapters/{ch_id}")
def update_chapter(book_id: str, ch_id: str, body: ChapterUpdate, request: Request):
    svc = _get_service(request)
    book = _require_book(svc, book_id)
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    chapter = svc.update_chapter(book_id, ch_id, updates)
    if chapter is None:
        raise HTTPException(status_code=404, detail="章节不存在")
    pipeline = _get_pipeline(request)
    root = pipeline._book_root(book)
    if root is not None:
        chapter_dir = root / "story" / f"{chapter.number:04d}"
        chapter_dir.mkdir(parents=True, exist_ok=True)
        shared_body = chapter.body or ""
        (chapter_dir / "chapter.md").write_text(
            f"# 第{chapter.number}章 {chapter.title}\n\n{shared_body}".rstrip() + "\n",
            encoding="utf-8",
        )
        (chapter_dir / "body.md").write_text(shared_body, encoding="utf-8")
        (chapter_dir / "foreshadowing.md").write_text(chapter.foreshadowing or "", encoding="utf-8")
    return chapter.to_dict()


@router.delete("/{book_id}/chapters/{ch_id}")
def delete_chapter(book_id: str, ch_id: str, request: Request):
    svc = _get_service(request)
    if not svc.delete_chapter(book_id, ch_id):
        raise HTTPException(status_code=404, detail="章节不存在")
    return {"success": True}


@router.get("/{book_id}/chapters/{ch_id}/export")
def export_chapter(book_id: str, ch_id: str, request: Request):
    svc = _get_service(request)
    try:
        text = svc.export_chapter(book_id, ch_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"content": text}


# ---------- 管线结构辅助 ----------

def _infer_book_title(book_dir) -> str:
    """从 meta 文档的《书名》提取书名。"""
    import re as _re

    for name in ("style_profile.md", "world_foundation.md", "story_plan.md"):
        md = book_dir / "meta" / name
        if md.exists():
            m = _re.search(r"《([^》]+)》", md.read_text(encoding="utf-8", errors="ignore")[:500])
            if m:
                return m.group(1)
    return ""


def import_pipeline_book(svc: BookService, title: str, book_dir) -> dict:
    """从管线规范目录（shared/{slug}/）导入书数据。"""
    import json as _json

    imported = {"worldview": 0, "characters": 0, "outline": 0, "chapters": 0}

    # 1. 世界观六维 json（中文标题 + 中文可读内容）
    from src.books.service import json_to_readable

    world_dir = book_dir / "world"
    if world_dir.is_dir():
        for jf in sorted(world_dir.glob("*.json")):
            try:
                data = _json.loads(jf.read_text(encoding="utf-8"))
                content = json_to_readable(data)
            except (OSError, _json.JSONDecodeError):
                continue
            from src.books.pipeline import _WORLD_DIM_LABELS

            label = _WORLD_DIM_LABELS.get(jf.stem, jf.stem)
            svc.create_worldview(title, "世界六维", label, content)
            imported["worldview"] += 1
    # 2. 角色档案
    profiles = book_dir / "meta" / "character_profiles.md"
    if profiles.exists():
        from src.books.pipeline import _split_h2, _extract_field

        content = profiles.read_text(encoding="utf-8", errors="replace")
        for sec_title, sec_body in _split_h2(content) or [("角色", content)]:
            identity = _extract_field(sec_body, "身份")
            svc.create_character(title, sec_title, identity, sec_body)
            imported["characters"] += 1
    # 3. 大纲
    outline_names = {
        "volume": ("volume_outline_v2.md", "volume_outline.md", "volume_outline_new.md", "volume_outline.json"),
        "near": ("near_term_outline_v2.md", "near_outline.md", "near_term_outline.md", "near_outline_new.md", "near_outline.json"),
    }
    for kind, names in outline_names.items():
        md = next((book_dir / "outline" / name for name in names if (book_dir / "outline" / name).is_file()), None)
        if md is not None:
            svc.update_outline(title, kind, md.read_text(encoding="utf-8", errors="replace"))
            imported["outline"] += 1
    # 4. 章节
    story_dir = book_dir / "story"
    if story_dir.is_dir():
        for d in sorted(story_dir.iterdir()):
            if not d.is_dir():
                continue
            chapter_md = d / "chapter.md"
            if not chapter_md.exists():
                continue
            text = chapter_md.read_text(encoding="utf-8", errors="replace")
            lines = text.splitlines()
            number = 0
            title_text = d.name
            body_lines: list[str] = []
            for i, line in enumerate(lines):
                m = _CHAPTER_TITLE_RE.match(line.strip())
                if m and i == 0:
                    number = int(m.group(1))
                    title_text = m.group(2).strip()
                    continue
                body_lines.append(line)
            try:
                number = int(d.name)
            except ValueError:
                number = 0
            body, foreshadowing = _split_chapter_body("\n".join(body_lines).strip())
            meta = svc.create_chapter(title, title_text, number=number or None)
            svc.update_chapter(title, meta.id, {"body": body, "foreshadowing": foreshadowing})
            imported["chapters"] += 1
    return imported


_CHAPTER_TITLE_RE = __import__("re").compile(r"^第\s*(\d+)\s*章[\s_·\-：:]*([^\n]{1,60})")


def _split_chapter_body(text: str):
    for line in text.splitlines():
        stripped = line.strip().lstrip("*").strip()
        if stripped.startswith("伏笔：") or stripped.startswith("伏笔:"):
            idx = text.index(line)
            return text[:idx].strip(), line.strip()
    return text, ""
