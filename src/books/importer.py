"""书籍数据导入器：从工作区/工作流产物导入为结构化书数据。

支持来源（Markdown）：
- 近纲文件（如 near_outline_new.md）→ outline/near_outline.md
- 章节正文（按 `第XXX章_标题` / `第X章 · 标题` 标题切分）→ chapters/
- 世界观/角色 md（frontmatter 或按标题识别）→ worldview/ characters/
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from .service import BookService, _parse_frontmatter

logger = logging.getLogger(__name__)

_CHAPTER_HEADING = re.compile(r"^第\s*(\d+)\s*章[\s_·\-]*([^\n]{1,60})$")


def import_from_workspace(
    service: BookService,
    book_id: str,
    workspace_dir: Path,
    *,
    title: str | None = None,
    create_book: bool = True,
) -> dict[str, int]:
    """从 workspace 目录导入数据到已存在（或新建）的书。

    识别规则：
    - 含"大纲"/"outline"/"near" 的 md → outline/near_outline.md
    - 按 `第N章_标题` 标题切分的 md（正文）→ chapters/
    - 其余 md → 按 frontmatter 或标题猜测分类（worldview / characters）
    """
    workspace_dir = Path(workspace_dir)
    if not workspace_dir.is_dir():
        raise ValueError(f"工作区目录不存在: {workspace_dir}")

    book = service.get_book(book_id)
    if book is None:
        if not create_book:
            raise ValueError(f"书籍不存在: {book_id}")
        meta = service.create_book(
            title or book_id, description=f"从 {workspace_dir.name} 导入",
        )
        book_id = meta.book_id  # 以实际生成的 id 为准（书名可能被规范化）
        book = meta

    imported = {"outline": 0, "chapters": 0, "worldview": 0, "characters": 0}

    ignored = {"HANDOVER.md", "README.md", "README.MD"}
    for md in sorted(workspace_dir.glob("*.md")):
        if md.name in ignored:
            continue
        name = md.name.lower()
        if "near" in name or "outline" in name or "大纲" in md.name or "卷" in md.name:
            service.update_outline(book_id, "near", md.read_text(encoding="utf-8"))
            imported["outline"] += 1
            continue
        # 章节正文：按标题切分
        count = _import_chapters_md(service, book_id, md)
        if count > 0:
            imported["chapters"] += count
            continue
        # 其余 md：按 frontmatter 分类
        content = md.read_text(encoding="utf-8", errors="replace")
        fm, body = _parse_frontmatter(content)
        if fm.get("name") or "角色" in md.name or "char" in name:
            service.create_character(
                book_id,
                name=str(fm.get("name") or md.stem),
                identity=str(fm.get("identity") or ""),
                content=body,
            )
            imported["characters"] += 1
        else:
            service.create_worldview(
                book_id,
                category=str(fm.get("category") or "未分类"),
                title=str(fm.get("title") or md.stem),
                content=body,
            )
            imported["worldview"] += 1

    logger.info(
        "导入书籍数据完成: book=%s imported=%s", book_id, imported,
    )
    return imported


def _import_chapters_md(service: BookService, book_id: str, md: Path) -> int:
    """按 `第N章_标题` 标题切分章节正文。返回导入章节数。"""
    content = md.read_text(encoding="utf-8", errors="replace")
    lines = content.splitlines()
    sections: list[tuple[int, str, list[str]]] = []
    current: tuple[int, str, list[str]] | None = None
    for line in lines:
        m = _CHAPTER_HEADING.match(line.strip())
        if m:
            number = int(m.group(1))
            title = m.group(2).strip()
            if current:
                sections.append(current)
            current = (number, title, [])
        elif current is not None:
            current[2].append(line)
    if current:
        sections.append(current)

    count = 0
    for number, title, body in sections:
        meta = service.create_chapter(book_id, title, number=number)
        service.update_chapter(book_id, meta.id, {
            "body": "\n".join(body).strip(),
            "outline": "",
        })
        count += 1
    return count
