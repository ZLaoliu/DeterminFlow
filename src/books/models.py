"""书籍数据模型（书籍管理数据层）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class BookMeta:
    """书元数据（书架条目）。"""
    book_id: str
    title: str
    description: str = ""
    cover: str = ""            # 封面图片路径（相对），空 = 默认白底黑字
    tags: list[str] = field(default_factory=list)   # 书籍标签定位
    main_session_id: str = ""  # 绑定的创作主会话
    pipeline_stage: str = ""   # 当前管线阶段（worldview/characters/volume_outline/near_outline/chapters）
    pipeline_status: str = ""  # idle / running / done / error
    pipeline_error: str = ""
    created_at: str = ""
    updated_at: str = ""
    counts: dict[str, int] = field(default_factory=dict)  # 分类条目数

    def to_dict(self) -> dict[str, Any]:
        return {
            "book_id": self.book_id,
            "title": self.title,
            "description": self.description,
            "cover": self.cover,
            "tags": self.tags,
            "main_session_id": self.main_session_id,
            "pipeline_stage": self.pipeline_stage,
            "pipeline_status": self.pipeline_status,
            "pipeline_error": self.pipeline_error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "counts": self.counts,
        }


@dataclass
class WorldviewItem:
    """世界观条目（可视化卡片）。"""
    id: str                  # 文件级 id（用于定位文件）
    category: str            # 分类（天地规则/势力/功法/地理/种族...）
    title: str
    summary: str = ""        # 摘要（首段/首行）
    content: str = ""        # 完整内容（编辑用，中文文本）
    file_path: str = ""      # 相对文件路径（编辑写回用）
    sections: list[dict] = field(default_factory=list)  # 三级展示：条目/字段块

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "category": self.category,
            "title": self.title,
            "summary": self.summary,
            "content": self.content,
            "file_path": self.file_path,
            "sections": self.sections,
        }


@dataclass
class Character:
    """角色。"""
    id: str
    name: str
    identity: str = ""       # 身份/头衔
    summary: str = ""        # 简介
    content: str = ""        # 完整设定
    file_path: str = ""
    sections: list[dict] = field(default_factory=list)  # 内容拆分的卡片

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "identity": self.identity,
            "summary": self.summary,
            "content": self.content,
            "file_path": self.file_path,
            "sections": self.sections,
        }


@dataclass
class BookDocument:
    """Workflow 生成的可编辑 Markdown 文档。"""
    id: str
    title: str
    category: str = "其他"
    content: str = ""
    source: str = ""
    sections: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "title": self.title, "category": self.category,
            "content": self.content, "source": self.source,
            "sections": self.sections,
        }


@dataclass
class OutlineNode:
    """大纲节点（卷纲/近纲树）。"""
    id: str
    title: str
    level: str = "volume"    # volume / arc / chapter
    summary: str = ""
    fields: dict[str, str] = field(default_factory=dict)  # 字段（章节定位/三幕/核心冲突…）
    children: list["OutlineNode"] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "level": self.level,
            "summary": self.summary,
            "fields": self.fields,
            "children": [c.to_dict() for c in self.children],
        }


@dataclass
class ChapterMeta:
    """章节元数据。"""
    id: str
    title: str                # 如「醒来」
    number: int = 0           # 章节序号
    status: str = "草稿"      # 草稿/已写/待写
    outline: str = ""         # 章纲（情节摘要）
    file_path: str = ""       # 章节目录相对路径

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "number": self.number,
            "status": self.status,
            "outline": self.outline,
            "file_path": self.file_path,
        }


@dataclass
class ChapterDetail(ChapterMeta):
    """章节详情（含正文/伏笔）。"""
    body: str = ""
    foreshadowing: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        data["body"] = self.body
        data["foreshadowing"] = self.foreshadowing
        return data
