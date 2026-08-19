"""书籍创作管线：书 ↔ 专属主会话驱动。

每个阶段：用户输入关键内容 → 构造 Workflow-first prompt
→ 书绑定的主会话发现并运行对应 Workflow Task
→ 从书籍共享 Task 工作区读回产物 → 更新管线状态。
全部在后台任务执行，前端轮询状态。

阶段顺序（可跳步）：worldview → characters → volume_outline → near_outline → chapters
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import uuid
from pathlib import Path
from typing import Any, Callable

from .service import BookService, json_to_readable as _json_to_readable

logger = logging.getLogger(__name__)

PIPELINE_STAGES = [
    "worldview", "characters", "story_rules", "style", "master_outline",
    "volume_outline", "near_outline", "chapter_outline", "narrative_assets",
    "chapters", "post_hoc", "polish",
]

# 创建书籍时依次运行的 Workflow。卷纲管线会同时生成卷纲与近纲。
CREATE_STAGE_SEQUENCE = [
    "worldview", "characters", "story_rules", "style", "master_outline",
    "volume_outline", "near_outline",
]

STAGE_LABELS = {
    "worldview": "世界观",
    "characters": "角色",
    "story_rules": "故事宏观规则",
    "style": "写作风格",
    "master_outline": "全书总纲",
    "volume_outline": "卷纲",
    "near_outline": "近纲",
    "chapter_outline": "章纲",
    "narrative_assets": "叙事资产",
    "chapters": "章节",
    "post_hoc": "章节后验",
    "polish": "章节润色",
}

_STAGE_WORKFLOWS = {
    "worldview": "世界观构建管线",
    "characters": "角色创建管线",
    "story_rules": "故事宏观规划",
    "style": "写作风格档案",
    "master_outline": "全书总纲规划管线",
    "volume_outline": "卷纲+近纲规划管线",
    "near_outline": "近纲阶段规划管线",
    "chapter_outline": "章纲故事导演管线",
    "narrative_assets": "叙事资产注册与连续性管线",
    "chapters": "章节生产管线",
    "post_hoc": "章节后验管线",
    "polish": "章节润色管线",
}

_STAGE_WORKFLOW_IDS = {
    "worldview": "bishu-novel-build",
    "characters": "bishu-novel-character",
    "story_rules": "bishu-novel-story-plan",
    "style": "bishu-novel-style",
    "master_outline": "bishu-novel-master-outline",
    "volume_outline": "bishu-novel-volume-outline",
    "near_outline": "bishu-novel-near-outline",
    "chapter_outline": "bishu-novel-chapter-outline",
    "narrative_assets": "bishu-novel-narrative-assets",
    "chapters": "bishu-novel-mvp",
    "post_hoc": "bishu-novel-post-hoc",
    "polish": "bishu-novel-polish",
}

_REVISION_WORKFLOW_ID = "bishu-novel-narrative-revision"

_STAGE_DEPENDENCIES = {
    "characters": (("worldview", "meta/world_foundation.md"),),
    "story_rules": (
        ("worldview", "meta/world_foundation.md"),
        ("characters", "meta/character_profiles.md"),
    ),
    "style": (
        ("worldview", "world/world_bible.json"),
        ("story_rules", "cache/story_plan/story_plan.json"),
    ),
    "master_outline": (
        ("worldview", "world/world_bible.json"),
        ("characters", "meta/character_profiles.md"),
        ("story_rules", "meta/story_plan.md"),
        ("style", "meta/style_profile.md"),
    ),
    "volume_outline": (
        ("master_outline", "outline/master_outline.md"),
        ("story_rules", "meta/story_plan.md"),
    ),
    "near_outline": (
        ("master_outline", "outline/master_outline.md"),
        ("volume_outline", "outline/volume_outline_v2.md"),
    ),
    "chapter_outline": (
        ("master_outline", "outline/master_outline.md"),
        ("volume_outline", "outline/volume_outline_v2.md"),
        ("near_outline", "outline/near_term_outline_v2.md"),
        ("worldview", "meta/world_foundation.md"),
        ("characters", "meta/character_profiles.md"),
        ("story_rules", "meta/story_plan.md"),
    ),
    "narrative_assets": (
        ("chapter_outline", "__dynamic_chapter_outline__"),
    ),
    "chapters": (
        ("master_outline", "outline/master_outline.md"),
        ("volume_outline", "outline/volume_outline_v2.md"),
        ("near_outline", "outline/near_term_outline_v2.md"),
    ),
    "post_hoc": (("chapters", "__latest_chapter__"),),
    "polish": (("chapters", "__latest_chapter__"),),
}


def _book_workspace_ref(book_id: str) -> str:
    """Return a stable ASCII ref accepted by named_shared workspaces."""
    digest = hashlib.sha256(book_id.encode("utf-8")).hexdigest()[:16]
    return f"book-{digest}"


def _stage_prompt(
    stage: str,
    title: str,
    tags: list[str],
    user_input: str,
    *,
    description: str = "",
    workspace_ref: str = "book-workspace",
    latest_chapter: int = 0,
) -> str:
    """Build a Workflow-first instruction without prescribing generated files."""
    workflow_name = _STAGE_WORKFLOWS.get(stage)
    if workflow_name is None:
        raise ValueError(f"未知管线阶段: {stage}")

    genre = "、".join(tags) if tags else "通用网文"
    premise_parts = [f"书名：《{title}》"]
    if description.strip():
        premise_parts.append(f"书籍简介：{description.strip()}")
    premise_parts.append(f"作者本次要求：{user_input.strip() or '未补充'}")
    premise = "\n".join(premise_parts)

    if stage in {"worldview", "characters", "story_rules", "style", "master_outline"}:
        parameter_hint = (
            "将 premise 设为下方的【创作前提】全文，"
            f"genre 设为「{genre}」，language 设为「中文」。"
        )
    elif stage in {"volume_outline", "near_outline"}:
        parameter_hint = (
            "从作者要求中提取 volume_number、estimated_length 和 "
            "words_per_chapter；未明说时分别使用 1、中、2000-2500。"
            f"latest_chapter 使用 {latest_chapter:04d}。"
        )
    elif stage in {"chapter_outline", "narrative_assets", "chapters"}:
        parameter_hint = (
            f"chapter_number 使用 {latest_chapter + 1:04d}，"
            f"prev_chapter 使用 {latest_chapter:04d}，"
            "language 设为「中文」，writer_type 设为「single」，"
            "human_intent 设为作者本次要求。"
        )

    return f"""请使用 Workflow 完成《{title}》的「{STAGE_LABELS[stage]}」任务。

目标 Workflow：{workflow_name}
创作类型：{genre}
【创作前提】
{premise}

执行要求：
1. 先加载 workflow-guide skill，按其 Task 安全顺序操作。
2. 先调用 list_workflows 发现目标，再调用 get_workflow 核对实际 Workflow ID、节点和变量；不要猜测 ID 或参数。
3. 调用 create_and_attach_task 创建任务，workspace_mode 使用 named_shared，
   workspace_ref 使用「{workspace_ref}」，main_takeover 使用 false。
4. {parameter_hint}以 get_workflow 返回的变量定义为准，启动前补齐所有 required 变量。
5. 调用 start_workflow_task 启动，并使用显式的 workflow_id + task_id 跟踪 get_task_status / get_task_result，直到任务结束。
6. 必须以 Workflow 执行结果为准；不要自行代写创作产物，不要绕过 Workflow，不要手动创建或整理产物文件。
7. 完成后只需简要报告 Task 是否成功及 get_task_result 的关键结果。
"""


_CHAPTER_SPLIT = re.compile(r"^第\s*(\d+)\s*章[\s_·\-：:]*([^\n]{1,60})")

# 世界观六维文件名 → 中文标签
_WORLD_DIM_LABELS = {
    "core_laws": "核心法则",
    "existence": "存在体系",
    "information": "信息规则",
    "society": "社会结构",
    "history_culture": "历史文化",
    "space_time": "时空地理",
}


class BookPipeline:
    """书籍创作管线编排器。"""

    def __init__(self, service: BookService, session_manager: Any):
        self.service = service
        self.sm = session_manager
        self._tasks: dict[str, asyncio.Task] = {}
        self._tasks_lock = asyncio.Lock()

    # ----------------------------------------------------------
    # 创建书 + 专属主会话
    # ----------------------------------------------------------

    async def create_book_with_session(
        self, title: str, description: str = "",
        tags: list[str] | None = None,
    ) -> dict:
        """创建书并绑定一个专属主会话（后台发送初始创作指令）。"""
        book = self.service.create_book(title, description, tags)
        result = await self.sm.create_main_session()
        if not result.get("success"):
            self.service.delete_book(book.book_id)
            raise RuntimeError(result.get("message", "创建主会话失败"))
        main_session_id = result["session_id"]
        self.service.update_book(book.book_id, {
            "main_session_id": main_session_id,
            "pipeline_stage": "worldview",
            "pipeline_status": "idle",
        })
        # 初始创作指令（后台）
        self._spawn_initial_prompt(book.book_id, main_session_id)
        logger.info(
            "书籍与创作会话已建立: book=%s session=%s",
            book.book_id, main_session_id,
        )
        return self.service.get_book(book.book_id).to_dict()

    async def bind_session(self, book_id: str) -> dict:
        """为已有书绑定专属主会话（导入的书补上会话后可跑管线）。"""
        book = self.service.get_book(book_id)
        if book is None:
            raise ValueError("书籍不存在")
        if book.main_session_id:
            return {
                "success": True,
                "session_id": book.main_session_id,
                "already": True,
            }
        result = await self.sm.create_main_session()
        if not result.get("success"):
            raise RuntimeError(result.get("message", "创建主会话失败"))
        session_id = result["session_id"]
        self.service.update_book(book_id, {
            "main_session_id": session_id,
            "pipeline_status": "idle",
        })
        self._spawn_initial_prompt(book_id, session_id)
        logger.info("书籍已绑定创作会话: book=%s session=%s", book_id, session_id)
        return {"success": True, "session_id": session_id}

    def _spawn_initial_prompt(self, book_id: str, session_id: str) -> None:
        async def _run():
            try:
                book = self.service.get_book(book_id)
                workspace_ref = _book_workspace_ref(book.book_id)
                prompt = (
                    f"这是小说《{book.title}》的专属创作会话。"
                    f"书籍定位：{('、'.join(book.tags) if book.tags else '通用网文')}。"
                    f"简介：{book.description or '（未填写）'}\n"
                    "后续收到世界观、角色、故事规划、卷纲或章节任务时，"
                    "必须加载 workflow-guide，发现并运行匹配的小说 Workflow，"
                    "不要由主会话自行代写或手动整理产物。"
                    f"本书所有 Workflow Task 统一使用 named_shared 工作区「{workspace_ref}」，"
                    "以便后续管线继承前序结果。本消息只用于建立上下文，无需立即启动任务。"
                )
                await self.sm.send_message_to_session(session_id, prompt)
            except Exception:
                logger.exception("初始创作指令发送失败: book=%s", book_id)

        task = asyncio.create_task(_run())
        self._tasks[book_id] = task

    # ----------------------------------------------------------
    # 运行管线阶段
    # ----------------------------------------------------------

    def run_stage(self, book_id: str, stage: str, user_input: str) -> bool:
        """启动某阶段管线（后台任务）。已在运行则拒绝。"""
        if stage not in PIPELINE_STAGES:
            raise ValueError(f"未知管线阶段: {stage}")
        if book_id in self._tasks and not self._tasks[book_id].done():
            return False

        async def _run():
            try:
                await self._execute_stage(book_id, stage, user_input)
            finally:
                self._tasks.pop(book_id, None)

        self._tasks[book_id] = asyncio.create_task(_run())
        return True

    def run_create(self, book_id: str, inputs: dict[str, str]) -> bool:
        """创建模式：依次运行世界观→角色→故事规划→卷纲+近纲 Workflow。

        inputs 键：worldview / characters / story_rules / outline
        （outline 作为联合卷纲管线的用户输入）。已在运行则拒绝。
        """
        if book_id in self._tasks and not self._tasks[book_id].done():
            return False
        inputs = inputs or {}

        async def _run():
            try:
                for stage in CREATE_STAGE_SEQUENCE:
                    user_input = inputs.get(stage, "") or inputs.get("outline", "")
                    await self._execute_stage(book_id, stage, user_input)
            finally:
                self._tasks.pop(book_id, None)

        self._tasks[book_id] = asyncio.create_task(_run())
        return True

    def run_revision(
        self,
        book_id: str,
        *,
        mode: str,
        stage: str,
        user_request: str,
        target: dict[str, Any] | None = None,
    ) -> bool:
        """启动单卡抽卡或综合修改 Workflow。"""
        if mode not in {"card", "batch"}:
            raise ValueError("修改模式必须是 card 或 batch")
        if stage not in PIPELINE_STAGES:
            raise ValueError(f"未知管线阶段: {stage}")
        if not user_request.strip():
            raise ValueError("修改意见不能为空")
        if book_id in self._tasks and not self._tasks[book_id].done():
            return False

        async def _run():
            try:
                await self._execute_revision(
                    book_id, mode=mode, stage=stage,
                    user_request=user_request, target=target,
                )
            finally:
                self._tasks.pop(book_id, None)

        self._tasks[book_id] = asyncio.create_task(_run())
        return True

    def is_running(self, book_id: str) -> bool:
        task = self._tasks.get(book_id)
        return task is not None and not task.done()

    def cancel(self, book_id: str) -> None:
        """取消该书的管线任务（删除书前调用）。"""
        task = self._tasks.get(book_id)
        if task is not None and not task.done():
            task.cancel()
            self._tasks.pop(book_id, None)

    async def _execute_stage(
        self, book_id: str, stage: str, user_input: str,
    ) -> None:
        book = self.service.get_book(book_id)
        if book is None:
            return
        if not book.main_session_id:
            self.service.update_book(book_id, {
                "pipeline_status": "error",
                "pipeline_error": "书籍尚未绑定创作会话",
            })
            return
        self.service.update_book(book_id, {
            "pipeline_stage": stage,
            "pipeline_status": "running",
            "pipeline_error": "",
        })
        logger.info("管线阶段开始: book=%s stage=%s", book_id, stage)
        try:
            await self._ensure_stage_dependencies(book, stage)
            # 前置阶段会更新书籍状态，恢复当前阶段的运行标记。
            self.service.update_book(book_id, {
                "pipeline_stage": stage,
                "pipeline_status": "running",
                "pipeline_error": "",
            })
            chapters = self.service.list_chapters(book_id)
            latest_chapter = max((item.number for item in chapters), default=0)
            target_number = latest_chapter + 1 if stage in {
                "chapter_outline", "narrative_assets", "chapters",
            } else latest_chapter
            before_outputs: dict[str, tuple[int, int, str]] | None = None
            workflow_manager = getattr(self.sm, "_workflow_manager", None)
            if workflow_manager is not None:
                if stage == "chapters":
                    await self._prepare_chapter_inputs(book)
                    # _prepare_chapter_inputs may execute nested stages and update
                    # the book object. Restore the outer stage and recompute the
                    # current chapter number before launching chapter production.
                    self.service.update_book(book_id, {
                        "pipeline_stage": stage,
                        "pipeline_status": "running",
                        "pipeline_error": "",
                    })
                    refreshed = self.service.get_book(book_id)
                    if refreshed is not None:
                        book = refreshed
                    latest_chapter = max(
                        (item.number for item in self.service.list_chapters(book_id)),
                        default=0,
                    )
                before_outputs = self._stage_fingerprints(book, stage, target_number)
                await self._run_workflow_task(
                    workflow_manager, book, stage, user_input, latest_chapter,
                )
                reply = ""
            else:
                # 仅用于轻量测试/旧运行时兼容；正式运行走上面的直接 Task API。
                prompt = _stage_prompt(
                    stage, book.title, book.tags, user_input,
                    description=book.description,
                    workspace_ref=_book_workspace_ref(book.book_id),
                    latest_chapter=latest_chapter,
                )
                await self.sm.send_message_to_session(book.main_session_id, prompt)
                reply = self._latest_assistant_reply(book.main_session_id)
            logger.info("管线阶段任务已完成: book=%s stage=%s reply_len=%d", book_id, stage, len(reply or ""))
            written = self._read_stage_output(
                book, stage, target_number=target_number,
                before_outputs=before_outputs if workflow_manager is not None else None,
            )
            if not written:
                raise RuntimeError(
                    f"{STAGE_LABELS[stage]} Workflow 已返回，但未找到可读取的管线产物"
                )
            self.service.update_book(book_id, {
                "pipeline_status": "done",
                "pipeline_error": "",
            })
            logger.info("管线阶段完成: book=%s stage=%s", book_id, stage)
        except Exception as exc:  # noqa: BLE001
            logger.exception("管线阶段失败: book=%s stage=%s", book_id, stage)
            self.service.update_book(book_id, {
                "pipeline_status": "error",
                "pipeline_error": str(exc)[:500],
            })

    async def _execute_revision(
        self,
        book_id: str,
        *,
        mode: str,
        stage: str,
        user_request: str,
        target: dict[str, Any] | None,
    ) -> None:
        book = self.service.get_book(book_id)
        if book is None:
            return
        if not book.main_session_id:
            self.service.update_book(book_id, {
                "pipeline_status": "error",
                "pipeline_error": "书籍尚未绑定创作会话",
            })
            return
        self.service.update_book(book_id, {
            "pipeline_stage": stage,
            "pipeline_status": "running",
            "pipeline_error": "",
        })
        try:
            workflow_manager = getattr(self.sm, "_workflow_manager", None)
            if workflow_manager is None:
                raise RuntimeError("当前运行时不支持抽卡修改 Workflow")
            root = self._book_root(book)
            if root is None:
                raise RuntimeError("无法定位书籍共享工作区")
            request_id = f"revreq_{uuid.uuid4().hex}"
            target_payload = target or {}
            target_fingerprint = hashlib.sha256(
                json.dumps(target_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            request_path = root / "cache" / "revision" / "revision_request.json"
            request_path.parent.mkdir(parents=True, exist_ok=True)
            request_path.write_text(json.dumps({
                "request_id": request_id,
                "mode": mode,
                "stage": stage,
                "target_fingerprint": target_fingerprint,
                "target": target_payload,
            }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            previous_result_hash = ""
            result_path = root / "cache" / "revision" / "revision_result.json"
            if result_path is not None and result_path.is_file():
                previous_result_hash = hashlib.sha256(result_path.read_bytes()).hexdigest()
            await self._run_revision_workflow_task(
                workflow_manager, book, mode=mode, stage=stage,
                user_request=user_request, target=target, request_id=request_id,
            )
            root = self._book_root(book)
            result_path = root / "cache" / "revision" / "revision_result.json" if root else None
            if result_path is None or not result_path.is_file():
                raise RuntimeError("修改 Workflow 已完成，但没有生成修订结果")
            current_hash = hashlib.sha256(result_path.read_bytes()).hexdigest()
            if current_hash == previous_result_hash:
                raise RuntimeError("修改 Workflow 没有产生新的修订结果")
            result = json.loads(result_path.read_text(encoding="utf-8"))
            if result.get("request_id") != request_id:
                raise RuntimeError("修订结果不是当前请求生成的结果")
            if not result.get("success") or not result.get("changes"):
                raise RuntimeError("修改计划没有产生可同步的实际变化")
            self._refresh_revision_outputs(book)
            self.service.update_book(book_id, {
                "pipeline_status": "done",
                "pipeline_error": "",
            })
        except Exception as exc:  # noqa: BLE001
            logger.exception("抽卡修改失败: book=%s stage=%s mode=%s", book_id, stage, mode)
            self.service.update_book(book_id, {
                "pipeline_status": "error",
                "pipeline_error": str(exc)[:500],
            })

    async def _run_revision_workflow_task(
        self,
        workflow_manager: Any,
        book: Any,
        *,
        mode: str,
        stage: str,
        user_request: str,
        target: dict[str, Any] | None,
        request_id: str,
    ) -> dict:
        values = {
            "stage": stage,
            "mode": mode,
            "user_request": user_request.strip(),
            "target_context": json.dumps(target or {}, ensure_ascii=False, indent=2),
            "language": "中文",
            "request_id": request_id,
        }
        wf_data = workflow_manager.get_workflow(_REVISION_WORKFLOW_ID) or {}
        definition = wf_data.get("definition") or {}
        if not definition:
            raise RuntimeError("未找到叙事抽卡与综合修改 Workflow，请先更新小说插件")
        known = {item.get("key") for item in definition.get("variables", [])}
        values = {key: value for key, value in values.items() if key in known}
        result = workflow_manager.create_and_attach_task_for_session(
            workflow_id=_REVISION_WORKFLOW_ID,
            session_id=book.main_session_id,
            parameter_values=values,
            workspace_mode="named_shared",
            workspace_ref=_book_workspace_ref(book.book_id),
            main_takeover=False,
        )
        if not result.get("success"):
            raise RuntimeError(result.get("message", "创建修改 Workflow Task 失败"))
        task_id = result["task_id"]
        started = await workflow_manager.start_pre_running_task(_REVISION_WORKFLOW_ID, task_id)
        if not started.get("success"):
            raise RuntimeError(started.get("message", "启动修改 Workflow Task 失败"))
        for _ in range(1800):
            task = workflow_manager._load_task(_REVISION_WORKFLOW_ID, task_id)
            if task is not None and task.status in {"completed", "failed", "stopped", "error"}:
                if task.status != "completed":
                    raise RuntimeError(f"修改 Workflow Task {task.status}")
                return started
            await workflow_manager.wait_for_task_update(_REVISION_WORKFLOW_ID, task_id, 1.0)
        raise RuntimeError("修改 Workflow Task 超过 30 分钟未完成")

    def _refresh_revision_outputs(self, book: Any) -> None:
        """修订可能跨阶段，统一刷新所有存在的书籍管理展示副本。"""
        root = self._book_root(book)
        if root is None:
            raise RuntimeError("无法定位书籍共享工作区")
        self._read_world_from_disk(book, root)
        self._read_characters_from_disk(book, root)
        self._read_outline_from_disk(book, root, "volume_outline")
        self._read_outline_from_disk(book, root, "near_outline")
        self._read_chapters_from_disk(book, root)
        self._sync_documents_from_disk(book, root)

    async def _ensure_stage_dependencies(self, book: Any, stage: str) -> None:
        """按 Workflow 的真实文件依赖自动补跑缺失的前置阶段。"""
        if getattr(self.sm, "_workflow_manager", None) is None:
            return
        # A new chapter must never be produced on top of an unverified previous
        # chapter. The post-hoc receipt contains the body hash and state hashes.
        if stage == "chapters":
            latest = max((item.number for item in self.service.list_chapters(book.book_id)), default=0)
            if latest > 0 and not self._post_hoc_current(book, latest):
                await self._execute_stage(book.book_id, "post_hoc", "")
                refreshed = self.service.get_book(book.book_id)
                if refreshed is None or not self._post_hoc_current(refreshed, latest):
                    detail = refreshed.pipeline_error if refreshed is not None else "书籍不存在"
                    raise RuntimeError(f"第{latest}章后验未通过，无法生成下一章：{detail}")
                book = refreshed
        for dependency_stage, relative_path in _STAGE_DEPENDENCIES.get(stage, ()):
            root = self._book_root(book)
            role_for_dependency = {
                "meta/world_foundation.md": "world_foundation",
                "world/world_bible.json": "world_bible",
                "meta/character_profiles.md": "character_profiles",
                "meta/story_plan.md": "story_rules",
                "meta/style_profile.md": "style_profile",
                "outline/master_outline.md": "master_outline",
                "outline/volume_outline_v2.md": "volume_outline",
                "outline/near_term_outline_v2.md": "near_outline",
            }.get(relative_path)
            if root is not None and role_for_dependency:
                custom = self._role_path(root, role_for_dependency)
                if custom != (root / relative_path).resolve():
                    relative_path = custom.relative_to(root).as_posix()
            if relative_path == "__dynamic_chapter_outline__":
                next_number = max(
                    (item.number for item in self.service.list_chapters(book.book_id)),
                    default=0,
                ) + 1
                relative_path = f"story/{next_number:04d}/chapter_outline.json"
            elif relative_path == "__latest_chapter__":
                latest = max((item.number for item in self.service.list_chapters(book.book_id)), default=0)
                if latest <= 0:
                    raise RuntimeError(f"{STAGE_LABELS[stage]}需要先生成至少一章正文")
                relative_path = f"story/{latest:04d}/chapter.md"
            if root is not None and (root / relative_path).is_file():
                continue
            logger.info(
                "管线缺少前置产物，自动补跑: book=%s stage=%s dependency=%s file=%s",
                book.book_id, stage, dependency_stage, relative_path,
            )
            await self._execute_stage(book.book_id, dependency_stage, "")
            refreshed = self.service.get_book(book.book_id)
            root = self._book_root(refreshed) if refreshed is not None else None
            if root is None or not (root / relative_path).is_file():
                detail = refreshed.pipeline_error if refreshed is not None else "书籍不存在"
                raise RuntimeError(
                    f"{STAGE_LABELS[stage]}缺少前置文件 {relative_path}；"
                    f"自动生成{STAGE_LABELS[dependency_stage]}失败：{detail}"
                )

    async def _prepare_chapter_inputs(self, book: Any) -> None:
        """章节正文前先生成当前章章纲和叙事资产计划。"""
        next_number = max(
            (item.number for item in self.service.list_chapters(book.book_id)),
            default=0,
        ) + 1

        def output(name: str) -> Path | None:
            current = self.service.get_book(book.book_id)
            root = self._book_root(current) if current is not None else None
            return root / "story" / f"{next_number:04d}" / name if root else None

        chapter_outline = output("chapter_outline.json")
        if chapter_outline is None or not chapter_outline.is_file():
            await self._execute_stage(book.book_id, "chapter_outline", "")
        chapter_outline = output("chapter_outline.json")
        if chapter_outline is None or not chapter_outline.is_file():
            raise RuntimeError(f"第{next_number}章章纲管线未生成 chapter_outline.json")
        asset_plan = output("asset_plan.json")
        if asset_plan is None or not asset_plan.is_file():
            await self._execute_stage(book.book_id, "narrative_assets", "")
        asset_plan = output("asset_plan.json")
        if asset_plan is None or not asset_plan.is_file():
            raise RuntimeError(f"第{next_number}章叙事资产管线未生成 asset_plan.json")

    async def _run_workflow_task(
        self, workflow_manager: Any, book: Any, stage: str,
        user_input: str, latest_chapter: int,
    ) -> dict:
        """直接为书籍主会话创建并启动 Workflow Task，确保 UI 有任务卡片。"""
        workflow_id = _STAGE_WORKFLOW_IDS[stage]
        genre = "、".join(book.tags) if book.tags else "通用网文"
        premise = "\n".join(filter(None, (
            f"书名：《{book.title}》",
            f"书籍简介：{book.description.strip()}" if book.description else "",
            f"作者要求：{user_input.strip()}" if user_input.strip() else "",
        )))
        creative_brief = premise + (
            "\n以下创作决策若作者未提供，保持未提供，不要擅自编造；必要时由工作流追问："
            "核心卖点、读者承诺、主角起点、核心欲望、初始困局、金手指使用循环、成长路线与实力上限、"
            "目标篇幅、平台倾向、节奏密度、故事驱动类型。"
        )
        values: dict[str, str] = {"language": "中文"}
        if workflow_id in {"bishu-novel-build", "bishu-novel-character", "bishu-novel-story-plan"}:
            values.update({"premise": premise, "creative_brief": creative_brief, "genre": genre})
        elif workflow_id == "bishu-novel-style":
            values.update({
                "creative_brief": creative_brief,
                "genre": genre,
                "style_direction": user_input.strip() or "以清晰、自然、适合连载阅读为基础，保持作者指定方向。",
                "style_skill_context": user_input.strip(),
            })
        elif workflow_id == "bishu-novel-master-outline":
            values.update({
                "creative_brief": creative_brief,
                "premise": premise,
                "genre": genre,
                "estimated_length": "长",
                "words_per_chapter": "3000-4000",
                "volume_count": "",
            })
        elif workflow_id == "bishu-novel-volume-outline":
            values.update({
                "volume_number": "1",
                "estimated_length": "长",
                "words_per_chapter": "3000-4000",
                "latest_chapter": f"{latest_chapter:04d}",
            })
        elif workflow_id == "bishu-novel-near-outline":
            values.update({
                "volume_number": "1",
                "start_chapter": f"{latest_chapter + 1:04d}",
                "planning_chapters": "12",
                "words_per_chapter": "3000-4000",
            })
        elif workflow_id == "bishu-novel-chapter-outline":
            values.update({
                "chapter_number": f"{latest_chapter + 1:04d}",
                "previous_chapter": f"{latest_chapter:04d}",
                "target_word_count": "3000-4000",
                "human_intent": user_input.strip(),
            })
        elif workflow_id == "bishu-novel-narrative-assets":
            values.update({
                "chapter_number": f"{latest_chapter + 1:04d}",
                "previous_chapter": f"{latest_chapter:04d}",
            })
        elif workflow_id == "bishu-novel-mvp":
            values.update({
                "chapter_number": f"{latest_chapter + 1:04d}",
                "prev_chapter": f"{latest_chapter:04d}",
                "human_intent": user_input.strip(),
            })
        elif workflow_id in {"bishu-novel-post-hoc", "bishu-novel-polish"}:
            values.update({"chapter_number": f"{max(latest_chapter, 1):04d}"})
        # 不同小说 Workflow 的变量集合并不完全相同，提交前按定义过滤，避免
        # 将某阶段的上下文变量误报为 unknown parameter。
        wf_data = workflow_manager.get_workflow(workflow_id) or {}
        definition = wf_data.get("definition") or {}
        variables = definition.get("variables", [])
        known = {item.get("key") for item in variables}
        values = {key: value for key, value in values.items() if key in known}
        missing = [
            str(item.get("key")) for item in variables
            if item.get("required") and not str(values.get(item.get("key"), "")).strip()
            and not str(item.get("default", "")).strip()
        ]
        if missing:
            raise RuntimeError(f"{STAGE_LABELS[stage]}缺少必填参数：{', '.join(missing)}")
        result = workflow_manager.create_and_attach_task_for_session(
            workflow_id=workflow_id,
            session_id=book.main_session_id,
            parameter_values=values,
            workspace_mode="named_shared",
            workspace_ref=_book_workspace_ref(book.book_id),
            main_takeover=False,
        )
        if not result.get("success"):
            raise RuntimeError(result.get("message", "创建 Workflow Task 失败"))
        task_id = result["task_id"]
        started = await workflow_manager.start_pre_running_task(workflow_id, task_id)
        if not started.get("success"):
            raise RuntimeError(started.get("message", "启动 Workflow Task 失败"))
        # 启动 API 是异步调度，等待持久化状态进入终态后再读回产物。
        # 小说管线包含多个串行 LLM 节点，正常运行可能超过十分钟。
        for _ in range(1800):
            task = workflow_manager._load_task(workflow_id, task_id)
            if task is not None and task.status in {"completed", "failed", "stopped", "error"}:
                if task.status != "completed":
                    raise RuntimeError(f"Workflow Task {task.status}")
                return started
            await workflow_manager.wait_for_task_update(workflow_id, task_id, 1.0)
        raise RuntimeError("Workflow Task 超过 30 分钟未完成")

    def _latest_assistant_reply(self, session_id: str) -> str:
        session = self.sm.sessions.get(session_id)
        if session is None:
            return ""
        for msg in reversed(getattr(session, "record", []) or []):
            if msg.get("type") == "assistant":
                return _message_text(msg.get("content"))
        return ""

    # ----------------------------------------------------------
    # 从 Workflow 共享工作区读回
    # ----------------------------------------------------------

    def _session_workspace(self, session_id: str) -> Path | None:
        session = self.sm.sessions.get(session_id)
        if session is None:
            return None
        ws = getattr(session, "workspace_path", None)
        return Path(ws) if ws else None

    def _book_root(self, book) -> Path | None:
        """Resolve the named_shared Workflow root, with legacy path fallback."""
        ws = self._session_workspace(book.main_session_id)
        if ws is None:
            return None
        workspace_ref = _book_workspace_ref(book.book_id)
        candidates = (
            ws.parent / "_main" / book.main_session_id / "shared" / workspace_ref,
            ws / "shared" / workspace_ref,
            ws / "shared" / book.book_id,
        )
        return next((root for root in candidates if root.is_dir()), None)

    def _load_file_roles(self, root: Path) -> dict[str, str]:
        path = root / "meta" / "file_roles.json"
        if not path.is_file():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _role_path(self, root: Path, role: str, chapter: int | None = None) -> Path:
        roles = self._load_file_roles(root)
        aliases = {"story_plan": "story_rules", "style": "style_profile"}
        value = roles.get(role) or roles.get(aliases.get(role, ""))
        defaults = {
            "world_foundation": "meta/world_foundation.md",
            "world_bible": "world/world_bible.json",
            "character_profiles": "meta/character_profiles.md",
            "story_rules": "meta/story_plan.md",
            "style_profile": "meta/style_profile.md",
            "master_outline": "outline/master_outline.md",
            "volume_outline": "outline/volume_outline_v2.md",
            "near_outline": "outline/near_term_outline_v2.md",
            "narrative_assets": "archive/assets.json",
        }
        relative = str(value or defaults.get(role) or "")
        if "{chapter}" in relative and chapter is not None:
            relative = relative.replace("{chapter}", f"{chapter:04d}")
        candidate = (root / relative).resolve()
        try:
            candidate.relative_to(root.resolve())
        except ValueError:
            logger.warning("忽略越界的自定义文件角色路径: role=%s value=%s", role, relative)
            candidate = (root / defaults.get(role, "")).resolve()
        return candidate

    def _stage_fingerprints(self, book: Any, stage: str, target_number: int) -> dict[str, tuple[int, int, str]]:
        root = self._book_root(book)
        if root is None:
            return {}
        paths = self._stage_output_paths(root, stage, target_number)
        result: dict[str, tuple[int, int, str]] = {}
        for path in paths:
            try:
                stat = path.stat()
                result[str(path)] = (stat.st_mtime_ns, stat.st_size, hashlib.sha256(path.read_bytes()).hexdigest())
            except OSError:
                result[str(path)] = (0, 0, "")
        return result

    def _stage_output_paths(self, root: Path, stage: str, target_number: int) -> list[Path]:
        chapter = root / "story" / f"{target_number:04d}"
        if stage == "worldview":
            return (
                list((root / "world").glob("*.json"))
                + list((root / "world" / "modules").glob("*.json"))
                + [self._role_path(root, "world_foundation")]
            )
        if stage == "characters":
            return [self._role_path(root, "character_profiles")]
        if stage == "story_rules":
            return [self._role_path(root, "story_rules"), root / "cache" / "story_plan" / "story_plan.json"]
        if stage == "style":
            return [self._role_path(root, "style_profile")]
        if stage == "master_outline":
            return [self._role_path(root, "master_outline")]
        if stage == "volume_outline":
            return [self._role_path(root, "volume_outline"), root / "outline" / "volume_outline.md"]
        if stage == "near_outline":
            return [self._role_path(root, "near_outline"), root / "outline" / "near_term_outline.md"]
        if stage == "chapter_outline":
            return [chapter / "chapter_outline.json", chapter / "chapter_outline.md"]
        if stage == "narrative_assets":
            return [chapter / "asset_plan.json", self._role_path(root, "narrative_assets")]
        if stage == "chapters":
            return [chapter / "chapter.md", chapter / "body.md"]
        if stage == "post_hoc":
            return [chapter / name for name in (
                "diff_world_resolved.json", "diff_story_confirmed.json", "diff_character.json",
                "asset_reconciliation.json", "asset_snapshot.json", "post_hoc_receipt.json",
                "chapter_fact_sheet.json", "next_chapter_constraints.json",
            )]
        if stage == "polish":
            return [chapter / "chapter.before_polish.md", chapter / "chapter.md", root / "cache" / "pp" / "validation.json"]
        return []

    def _post_hoc_current(self, book: Any, chapter_number: int) -> bool:
        root = self._book_root(book)
        if root is None:
            return False
        chapter = root / "story" / f"{chapter_number:04d}"
        required = self._stage_output_paths(root, "post_hoc", chapter_number)
        if any(not p.is_file() for p in required):
            return False
        try:
            receipt = json.loads((chapter / "post_hoc_receipt.json").read_text(encoding="utf-8"))
            body = (chapter / "chapter.md").read_bytes()
            body_hash = hashlib.sha256(body).hexdigest()
        except (OSError, json.JSONDecodeError):
            return False
        recorded = receipt.get("body_sha256") or receipt.get("chapter_sha256")
        recorded_chapter = receipt.get("chapter_number", receipt.get("chapter", chapter_number))
        return str(recorded or "") == body_hash and str(recorded_chapter).lstrip("0") == str(chapter_number)

    def _read_stage_output(self, book, stage: str, *, target_number: int = 0,
                           before_outputs: dict[str, tuple[int, int, str]] | None = None) -> bool:
        """从 Workflow 工作区读回阶段产物到书数据。"""
        root = self._book_root(book)
        if root is None:
            return False
        try:
            def valid(ok: bool) -> bool:
                if not ok or not before_outputs:
                    return ok
                current = self._stage_fingerprints(book, stage, target_number)
                return current != before_outputs
            if stage == "worldview":
                ok = self._read_world_from_disk(book, root)
                self._sync_documents_from_disk(book, root)
                return valid(ok)
            if stage == "characters":
                ok = self._read_characters_from_disk(book, root)
                self._sync_documents_from_disk(book, root)
                return valid(ok)
            if stage == "story_rules":
                ok = self._role_path(root, "story_rules").is_file()
                self._sync_documents_from_disk(book, root)
                return valid(ok)
            if stage == "style":
                ok = self._role_path(root, "style_profile").is_file()
                self._sync_documents_from_disk(book, root)
                return valid(ok)
            if stage == "master_outline":
                ok = self._role_path(root, "master_outline").is_file()
                self._sync_documents_from_disk(book, root)
                return valid(ok)
            if stage in ("volume_outline", "near_outline"):
                volume = self._read_outline_from_disk(book, root, "volume_outline") if stage == "volume_outline" else False
                near = self._read_outline_from_disk(book, root, "near_outline") if stage == "near_outline" else False
                self._sync_documents_from_disk(book, root)
                return valid(volume or near)
            if stage == "chapter_outline":
                ok = (root / "story" / f"{target_number:04d}" / "chapter_outline.json").is_file()
                self._sync_documents_from_disk(book, root)
                return valid(ok)
            if stage == "narrative_assets":
                ok = (root / "story" / f"{target_number:04d}" / "asset_plan.json").is_file()
                self._sync_documents_from_disk(book, root)
                return valid(ok)
            if stage in {"post_hoc", "polish"}:
                latest = target_number or max((item.number for item in self.service.list_chapters(book.book_id)), default=0)
                chapter_dir = root / "story" / f"{latest:04d}"
                if stage == "polish":
                    ok = (chapter_dir / "chapter.md").is_file() and (chapter_dir / "chapter.before_polish.md").is_file()
                else:
                    ok = all((chapter_dir / name).is_file() for name in (
                        "diff_story_confirmed.json", "diff_world_resolved.json", "diff_character.json",
                        "asset_reconciliation.json", "asset_snapshot.json", "post_hoc_receipt.json",
                        "chapter_fact_sheet.json", "next_chapter_constraints.json",
                    ))
                self._sync_documents_from_disk(book, root)
                return valid(ok)
            if stage == "chapters":
                ok = self._read_chapters_from_disk(book, root)
                self._sync_documents_from_disk(book, root)
                return valid(ok)
        except Exception:  # noqa: BLE001
            logger.exception("从管线路径读回失败: book=%s stage=%s", book.book_id, stage)
        return False

    def _sync_documents_from_disk(self, book, root: Path) -> None:
        """同步管线生成的阅读副本，保留原始 source 作为稳定定位。"""
        candidates: list[Path] = []
        for folder in (root / "meta", root / "outline"):
            if folder.is_dir():
                candidates.extend(folder.glob("*.md"))
        story_dir = root / "story"
        if story_dir.is_dir():
            for chapter_dir in story_dir.iterdir():
                if chapter_dir.is_dir():
                    candidates.extend(
                        md for md in chapter_dir.glob("*.md")
                        if md.name not in {"chapter.md", "body.md"}
                    )
                    candidates.extend(
                        chapter_dir / name for name in (
                            "chapter_outline.json", "asset_plan.json", "asset_candidates.json",
                            "asset_reconciliation.json", "asset_snapshot.json", "post_hoc_receipt.json",
                            "chapter_fact_sheet.json", "next_chapter_constraints.json",
                            "diff_world_resolved.json", "diff_story_confirmed.json", "diff_character.json",
                        ) if (chapter_dir / name).is_file()
                    )
        for path in (
            root / "world" / "world_bible.json",
            root / "archive" / "assets.json",
            root / "archive" / "asset_events.json",
            root / "archive" / "hooks.json",
            root / "archive" / "debts.json",
        ):
            if path.is_file():
                candidates.append(path)
        modules = root / "world" / "modules"
        if modules.is_dir():
            candidates.extend(modules.glob("*.json"))
        labels = {
            "story_plan.md": "故事宏观规则", "style_profile.md": "写作风格",
            "narrative_assets.md": "叙事资产总表", "active_assets.md": "活跃叙事资产",
            "hooks.md": "伏笔索引", "debts.md": "叙事债务",
            "master_outline.md": "全书总纲", "world_foundation.md": "世界观基础",
            "character_profiles.md": "角色档案",
        }
        json_labels = {
            "world_bible.json": "世界观总档", "assets.json": "叙事资产注册表",
            "asset_events.json": "叙事资产事件", "hooks.json": "伏笔注册表",
            "debts.json": "叙事债务注册表", "chapter_outline.json": "章纲结构",
            "asset_plan.json": "本章资产计划", "asset_candidates.json": "资产候选清单",
            "asset_reconciliation.json": "资产回收结果", "asset_snapshot.json": "资产状态快照",
            "post_hoc_receipt.json": "后验回执", "chapter_fact_sheet.json": "章节事实表",
            "next_chapter_constraints.json": "下章约束", "diff_world_resolved.json": "世界状态差异",
            "diff_story_confirmed.json": "故事状态差异", "diff_character.json": "角色状态差异",
        }
        for md in sorted(set(candidates)):
            try:
                if md.suffix.lower() == ".json":
                    content = _json_to_readable(json.loads(md.read_text(encoding="utf-8")))
                else:
                    content = md.read_text(encoding="utf-8", errors="replace")
            except (OSError, json.JSONDecodeError):
                continue
            relative = md.relative_to(root).as_posix()
            basename = md.name
            title = labels.get(basename) or json_labels.get(basename)
            if not title:
                chapter = md.parent.name if md.parent.parent == story_dir else ""
                title = f"第{int(chapter)}章·{md.stem}" if chapter.isdigit() else md.stem
            if md.parent.parent == story_dir:
                category = "章节后验" if basename.startswith("diff_") or basename in {
                    "asset_reconciliation.json", "asset_snapshot.json", "post_hoc_receipt.json",
                    "chapter_fact_sheet.json", "next_chapter_constraints.json",
                } else "章节规划"
            elif md.parent == root / "archive":
                category = "叙事资产"
            elif modules in md.parents or md.parent == root / "world":
                category = "世界观模块"
            else:
                category = "创作资料"
            self.service.upsert_document(book.book_id, title, category, content, relative)

    def _read_world_from_disk(self, book, root: Path) -> bool:
        world_dir = root / "world"
        jsons = sorted(world_dir.rglob("*.json")) if world_dir.is_dir() else []
        custom_bible = self._role_path(root, "world_bible")
        if custom_bible.is_file() and custom_bible not in jsons:
            jsons.append(custom_bible)
        if not jsons:
            return False
        for item in self.service.list_worldview(book.book_id):
            self.service.delete_worldview(book.book_id, item.id)
        for jf in jsons:
            try:
                data = json.loads(jf.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            label = _WORLD_DIM_LABELS.get(jf.stem, jf.stem)
            content = _json_to_readable(data)
            self.service.create_worldview(book.book_id, "世界六维", label, content)
        return True

    def _read_characters_from_disk(self, book, root: Path) -> bool:
        profiles = self._role_path(root, "character_profiles")
        if not profiles.exists():
            return False
        content = profiles.read_text(encoding="utf-8", errors="replace")
        sections = _split_h2(content) or [("角色", content)]
        for item in self.service.list_characters(book.book_id):
            self.service.delete_character(book.book_id, item.id)
        for title, body in sections:
            identity = _extract_field(body, "身份")
            self.service.create_character(book.book_id, title, identity, body)
        return True

    def _read_outline_from_disk(self, book, root: Path, stage: str) -> bool:
        names = (
            ("near_term_outline_v2.md", "near_term_outline.md", "near_outline.md", "near_outline_new.md", "near_outline.json")
            if stage == "near_outline"
            else ("volume_outline_v2.md", "volume_outline.md", "volume_outline_new.md", "volume_outline.json")
        )
        role = "near_outline" if stage == "near_outline" else "volume_outline"
        custom = self._role_path(root, role)
        md = custom if custom.is_file() else next((root / "outline" / name for name in names if (root / "outline" / name).is_file()), None)
        if md is None:
            return False
        kind = "near" if stage == "near_outline" else "volume"
        self.service.update_outline(book.book_id, kind, md.read_text(encoding="utf-8"))
        return True

    def _read_chapters_from_disk(self, book, root: Path) -> bool:
        story_dir = root / "story"
        if not story_dir.is_dir():
            return False
        imported = 0
        for d in sorted(story_dir.iterdir()):
            if not d.is_dir():
                continue
            chapter_md = d / "chapter.md"
            if not chapter_md.exists():
                continue
            text = chapter_md.read_text(encoding="utf-8", errors="replace")
            lines = text.splitlines()
            title = d.name
            number = 0
            body_lines: list[str] = []
            for i, line in enumerate(lines):
                m = _CHAPTER_SPLIT.match(line.strip())
                if m and i == 0:
                    number = int(m.group(1))
                    title = m.group(2).strip()
                    continue
                body_lines.append(line)
            try:
                number = int(d.name)
            except ValueError:
                number = 0
            body, foreshadowing = _split_foreshadowing("\n".join(body_lines).strip())
            outline_path = d / "chapter_outline.md"
            outline = (
                outline_path.read_text(encoding="utf-8", errors="replace").strip()
                if outline_path.is_file() else ""
            )
            updates = {
                "title": title, "body": body,
                "foreshadowing": foreshadowing,
            }
            if outline_path.is_file():
                updates["outline"] = outline
            existing = [c for c in self.service.list_chapters(book.book_id) if c.number == number]
            if existing:
                self.service.update_chapter(book.book_id, existing[0].id, updates)
            else:
                meta = self.service.create_chapter(book.book_id, title, number=number or None)
                self.service.update_chapter(book.book_id, meta.id, updates)
            imported += 1
        return imported > 0

    # ----------------------------------------------------------
    # 回复写入书数据（按阶段解析）
    # ----------------------------------------------------------

    def _write_stage_output(self, book_id: str, stage: str, reply: str) -> None:
        if not reply.strip():
            return
        if stage == "worldview":
            self._write_worldview(book_id, reply)
        elif stage == "characters":
            self._write_characters(book_id, reply)
        elif stage in ("volume_outline", "near_outline"):
            self.service.update_outline(book_id, stage.replace("_outline", ""), reply)
        elif stage == "chapters":
            self._write_chapters(book_id, reply)

    def _write_worldview(self, book_id: str, reply: str) -> None:
        # 按 ## 分节 → 每节一个条目（重跑 = 替换该分类）
        sections = _split_h2(reply)
        if not sections:
            self.service.create_worldview(book_id, "未分类", "世界设定", reply)
            return
        for item in self.service.list_worldview(book_id):
            self.service.delete_worldview(book_id, item.id)
        for title, content in sections:
            self.service.create_worldview(book_id, title, title, content)

    def _write_characters(self, book_id: str, reply: str) -> None:
        sections = _split_h2(reply) or [("角色", reply)]
        for item in self.service.list_characters(book_id):
            self.service.delete_character(book_id, item.id)
        for title, content in sections:
            identity = _extract_field(content, "身份")
            self.service.create_character(book_id, title, identity, content)

    def _write_chapters(self, book_id: str, reply: str) -> None:
        lines = reply.splitlines()
        current: tuple[int, str, list[str]] | None = None
        for line in lines:
            m = _CHAPTER_SPLIT.match(line.strip())
            if m:
                if current:
                    self._save_chapter(book_id, *current)
                current = (int(m.group(1)), m.group(2).strip(), [])
            elif current is not None:
                current[2].append(line)
        if current:
            self._save_chapter(book_id, *current)

    def _save_chapter(self, book_id: str, number: int, title: str, lines: list[str]) -> None:
        text = "\n".join(lines).strip()
        body, foreshadowing = _split_foreshadowing(text)
        existing = [c for c in self.service.list_chapters(book_id) if c.number == number]
        if existing:
            self.service.update_chapter(book_id, existing[0].id, {
                "title": title, "body": body, "foreshadowing": foreshadowing,
            })
        else:
            meta = self.service.create_chapter(book_id, title, number=number)
            self.service.update_chapter(book_id, meta.id, {
                "body": body, "foreshadowing": foreshadowing,
            })


def _message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    parts.append(str(block.get("text", "")))
                elif block.get("text"):
                    parts.append(str(block["text"]))
        return "\n".join(parts)
    return str(content or "")


def _split_h2(content: str) -> list[tuple[str, str]]:
    """按 `## 标题` 分节。"""
    sections: list[tuple[str, str]] = []
    current_title = ""
    current_lines: list[str] = []
    for line in content.splitlines():
        if line.startswith("## "):
            if current_title:
                sections.append((current_title, "\n".join(current_lines).strip()))
            current_title = line[3:].strip()
            current_lines = []
        else:
            current_lines.append(line)
    if current_title:
        sections.append((current_title, "\n".join(current_lines).strip()))
    return sections


def _extract_field(content: str, field: str) -> str:
    for line in content.splitlines():
        line = line.strip()
        if line.startswith(f"{field}：") or line.startswith(f"{field}:"):
            return line[len(field) + 1:].strip()
    return ""


def _split_foreshadowing(text: str) -> tuple[str, str]:
    """拆出正文与伏笔（`伏笔：` 或 `**伏笔：**` 行）。"""
    for line in text.splitlines():
        stripped = line.strip().lstrip("*").strip()
        if stripped.startswith("伏笔：") or stripped.startswith("伏笔:"):
            idx = text.index(line)
            return text[:idx].strip(), line.strip()
    return text, ""
