"""书籍管理服务：书 CRUD + 分类数据读写（Markdown 解析/写回）。

数据目录结构（data/books/{book_id}/）：
    book.json           书元数据（书名/封面/简介）
    worldview/          世界观条目（每文件一个条目，frontmatter: category/title）
    characters/         角色（每文件一个角色，frontmatter: name/identity）
    outline/
        volume_outline.md   卷纲（Markdown 树：卷 → 弧线 → 章）
        near_outline.md     近纲（同上）
    chapters/
        {nnn}_{slug}/       chapter.md（章纲，frontmatter: title/number/status）
                           body.md（正文）  foreshadowing.md（伏笔）
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from .models import (
    BookDocument,
    BookMeta,
    ChapterDetail,
    ChapterMeta,
    Character,
    OutlineNode,
    WorldviewItem,
)

logger = logging.getLogger(__name__)

_SAFE_ID = re.compile(r"^[^./\\]+$")  # 允许中文，仅禁止路径穿越字符


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slugify(text: str) -> str:
    """标题 → 安全文件名（保留中文，仅去除非法字符）。"""
    text = (text or "").strip()
    text = re.sub(r"[\\/:*?\"<>|\s]+", "-", text)
    text = re.sub(r"-+", "-", text).strip("-")
    return text[:80] or "untitled"


def _parse_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    """解析 Markdown frontmatter（--- 块）。无 frontmatter 返回空 dict + 原文。"""
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n?", content, re.DOTALL)
    if not match:
        return {}, content
    try:
        data = yaml.safe_load(match.group(1)) or {}
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    return data, content[match.end():]


def _dump_frontmatter(data: dict[str, Any]) -> str:
    lines = ["---"]
    for key, value in data.items():
        if value is None or value == "":
            continue
        lines.append(f"{key}: {_yaml_quote(value)}")
    lines.append("---")
    return "\n".join(lines)


def _yaml_quote(value: Any) -> str:
    value = str(value)
    if value == "":
        return '""'
    if any(ch in value for ch in ":{}[],&*#?|-<>=!%@`'\"\\\n"):
        return '"' + value.replace('"', '\\"').replace("\n", "\\n") + '"'
    return value


class BookService:
    """书籍数据层服务。"""

    def __init__(self, books_dir: Path):
        self.books_dir = Path(books_dir)
        self.books_dir.mkdir(parents=True, exist_ok=True)
        self.trash_dir = self.books_dir.parent / "books-recycle-bin"

    # ----------------------------------------------------------
    # 书 CRUD
    # ----------------------------------------------------------

    def list_books(self) -> list[BookMeta]:
        books = []
        for book_dir in sorted(self.books_dir.iterdir()):
            if not book_dir.is_dir():
                continue
            meta = self._load_book_meta(book_dir)
            if meta:
                books.append(meta)
        return books

    def create_book(
        self, title: str, description: str = "",
        tags: list[str] | None = None,
    ) -> BookMeta:
        title = (title or "").strip()
        if not title:
            raise ValueError("书名不能为空")
        book_id = _slugify(title)
        book_dir = self.books_dir / book_id
        if book_dir.exists():
            # 同名已存在：追加序号避免覆盖
            base = book_id
            i = 2
            while book_dir.exists():
                book_id = f"{base}-{i}"
                book_dir = self.books_dir / book_id
                i += 1
        for sub in ("worldview", "characters", "documents", "outline", "chapters"):
            (book_dir / sub).mkdir(parents=True, exist_ok=True)
        now = _now_iso()
        meta = BookMeta(
            book_id=book_id, title=title, description=description,
            tags=[str(t).strip() for t in (tags or []) if str(t).strip()],
            created_at=now, updated_at=now,
        )
        self._save_book_meta(book_dir, meta)
        logger.info("创建书籍: %s (%s)", title, book_id)
        return meta

    def get_book(self, book_id: str) -> BookMeta | None:
        if not _SAFE_ID.fullmatch(book_id):
            return None
        book_dir = self.books_dir / book_id
        return self._load_book_meta(book_dir) if book_dir.is_dir() else None

    def update_book(self, book_id: str, updates: dict[str, Any]) -> BookMeta | None:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return None
        meta = self._load_book_meta(book_dir)
        if meta is None:
            return None
        for key in ("title", "description", "cover"):
            if key in updates and updates[key] is not None:
                setattr(meta, key, str(updates[key]).strip())
        if updates.get("tags") is not None:
            meta.tags = [str(t).strip() for t in updates["tags"] if str(t).strip()]
        if updates.get("main_session_id") is not None:
            meta.main_session_id = str(updates["main_session_id"])
        if updates.get("pipeline_stage") is not None:
            meta.pipeline_stage = str(updates["pipeline_stage"])
        if updates.get("pipeline_status") is not None:
            meta.pipeline_status = str(updates["pipeline_status"])
        if updates.get("pipeline_error") is not None:
            meta.pipeline_error = str(updates["pipeline_error"])
        meta.updated_at = _now_iso()
        self._save_book_meta(book_dir, meta)
        return meta

    def delete_book(self, book_id: str) -> bool:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return False
        shutil.rmtree(book_dir)
        logger.info("删除书籍: %s", book_id)
        return True

    def move_book_to_trash(self, book_id: str, extra_paths: list[Path] | None = None) -> dict[str, Any] | None:
        """将书籍副本及其管线工作区移动到回收站，并记录原始路径。"""
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return None
        self.trash_dir.mkdir(parents=True, exist_ok=True)
        entry_id = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"
        entry = self.trash_dir / entry_id
        entry.mkdir()
        manifest: dict[str, Any] = {"id": entry_id, "book_id": book_id, "paths": []}
        try:
            local_target = entry / "book"
            shutil.move(str(book_dir), str(local_target))
            manifest["paths"].append({"kind": "book", "original": str(book_dir)})
            for index, raw_path in enumerate(extra_paths or []):
                path = Path(raw_path)
                if not path.is_dir() or not path.exists():
                    continue
                target = entry / f"workspace-{index}"
                shutil.move(str(path), str(target))
                manifest["paths"].append({"kind": "workspace", "original": str(path)})
            (entry / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8",
            )
            logger.info("书籍已移入回收站: %s (%s)", book_id, entry_id)
            return manifest
        except Exception:
            # 尽力回滚，避免书籍在移动过程中丢失。
            for item in reversed(manifest["paths"]):
                moved = entry / ("book" if item["kind"] == "book" else f"workspace-{manifest['paths'].index(item) - 1}")
                original = Path(item["original"])
                if moved.exists() and not original.exists():
                    original.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(moved), str(original))
            shutil.rmtree(entry, ignore_errors=True)
            raise

    def list_trash(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        if not self.trash_dir.is_dir():
            return result
        for entry in sorted(self.trash_dir.iterdir(), reverse=True):
            manifest_file = entry / "manifest.json"
            if not entry.is_dir() or not manifest_file.is_file():
                continue
            try:
                manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
                meta_file = entry / "book" / "book.json"
                meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else {}
            except (OSError, json.JSONDecodeError):
                continue
            result.append({
                "id": str(manifest.get("id") or entry.name),
                "book_id": str(manifest.get("book_id") or meta.get("book_id") or ""),
                "title": str(meta.get("title") or manifest.get("book_id") or entry.name),
                "deleted_at": entry.name,
            })
        return result

    def restore_from_trash(self, entry_id: str) -> BookMeta | None:
        if not _SAFE_ID.fullmatch(entry_id or ""):
            return None
        entry = self.trash_dir / entry_id
        manifest_file = entry / "manifest.json"
        if not manifest_file.is_file():
            return None
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        paths = manifest.get("paths") or []
        if not paths:
            return None
        destinations = [Path(item["original"]) for item in paths]
        if any(path.exists() for path in destinations):
            raise FileExistsError("恢复目标已存在")
        try:
            for index, item in enumerate(paths):
                source = entry / ("book" if item["kind"] == "book" else f"workspace-{index - 1}")
                destination = Path(item["original"])
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(source), str(destination))
            shutil.rmtree(entry)
        except Exception:
            raise
        return self.get_book(str(manifest.get("book_id") or ""))

    def permanently_delete_trash(self, entry_id: str) -> bool:
        if not _SAFE_ID.fullmatch(entry_id or ""):
            return False
        entry = self.trash_dir / entry_id
        if not entry.is_dir() or not (entry / "manifest.json").is_file():
            return False
        shutil.rmtree(entry)
        logger.info("回收站条目已彻底删除: %s", entry_id)
        return True

    def _book_dir(self, book_id: str) -> Path | None:
        if not _SAFE_ID.fullmatch(book_id or ""):
            return None
        d = self.books_dir / book_id
        return d if d.is_dir() else None

    def _load_book_meta(self, book_dir: Path) -> BookMeta | None:
        meta_file = book_dir / "book.json"
        if not meta_file.exists():
            return None
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        meta = BookMeta(
            book_id=data.get("book_id", book_dir.name),
            title=data.get("title", book_dir.name),
            description=data.get("description", ""),
            cover=data.get("cover", ""),
            tags=data.get("tags", []),
            main_session_id=data.get("main_session_id", ""),
            pipeline_stage=data.get("pipeline_stage", ""),
            pipeline_status=data.get("pipeline_status", ""),
            pipeline_error=data.get("pipeline_error", ""),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
        )
        meta.counts = self._count_items(book_dir)
        return meta

    def _save_book_meta(self, book_dir: Path, meta: BookMeta) -> None:
        book_dir.mkdir(parents=True, exist_ok=True)
        (book_dir / "book.json").write_text(
            json.dumps(meta.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _count_items(self, book_dir: Path) -> dict[str, int]:
        def count(sub: str, suffix: str = "*.md") -> int:
            d = book_dir / sub
            return len(list(d.glob(suffix))) if d.exists() else 0

        chapters = book_dir / "chapters"
        return {
            "worldview": count("worldview"),
            "characters": count("characters"),
            "outline": (
                1 if any((book_dir / "outline" / name).exists() for name in (
                    "volume_outline_v2.md", "volume_outline.md", "volume_outline_new.md",
                )) else 0
            ) + (
                1 if any((book_dir / "outline" / name).exists() for name in (
                    "near_term_outline_v2.md", "near_outline.md", "near_term_outline.md",
                    "near_outline_new.md",
                )) else 0
            ),
            "chapters": len([d for d in chapters.iterdir() if d.is_dir()])
            if chapters.exists() else 0,
        }

    # ----------------------------------------------------------
    # Workflow 文档
    # ----------------------------------------------------------

    def list_documents(self, book_id: str) -> list[BookDocument]:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return []
        result: list[BookDocument] = []
        for md in sorted((book_dir / "documents").glob("*.md")):
            try:
                raw = md.read_text(encoding="utf-8")
            except OSError:
                continue
            fm, body = _parse_frontmatter(raw)
            source = str(fm.get("source") or md.name)
            sections = story_plan_to_sections(body.strip()) if Path(source).name == "story_plan.md" else content_to_sections(body.strip())
            result.append(BookDocument(
                id=md.stem, title=str(fm.get("title") or md.stem),
                category=str(fm.get("category") or "其他"),
                content=body.strip(), source=source,
                sections=sections,
            ))
        return result

    def upsert_document(self, book_id: str, title: str, category: str,
                        content: str, source: str) -> BookDocument | None:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return None
        documents = book_dir / "documents"
        documents.mkdir(parents=True, exist_ok=True)
        item_id = _slugify(source or title)
        md = documents / f"{item_id}.md"
        body = (content or "").strip()
        text = _dump_frontmatter({"title": title, "category": category, "source": source})
        md.write_text(text + ("\n\n" + body if body else "\n"), encoding="utf-8")
        sections = story_plan_to_sections(body) if source == "story_plan.md" else content_to_sections(body)
        return BookDocument(item_id, title, category, body, source, sections)

    def update_document(self, book_id: str, item_id: str, content: str) -> BookDocument | None:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return None
        md = book_dir / "documents" / f"{item_id}.md"
        if not md.exists():
            return None
        fm, _ = _parse_frontmatter(md.read_text(encoding="utf-8"))
        body = (content or "").strip()
        md.write_text(_dump_frontmatter(fm) + ("\n\n" + body if body else "\n"), encoding="utf-8")
        return BookDocument(
            item_id, str(fm.get("title") or item_id), str(fm.get("category") or "其他"),
            body, str(fm.get("source") or ""),
            story_plan_to_sections(body) if Path(str(fm.get("source") or "")).name == "story_plan.md" else content_to_sections(body),
        )

    # ----------------------------------------------------------
    # 世界观
    # ----------------------------------------------------------

    def list_worldview(self, book_id: str) -> list[WorldviewItem]:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return []
        items = []
        for md in sorted((book_dir / "worldview").glob("*.md")):
            try:
                content = md.read_text(encoding="utf-8")
            except OSError:
                continue
            fm, body = _parse_frontmatter(content)
            title = str(fm.get("title") or md.stem)
            items.append(WorldviewItem(
                id=md.stem,
                category=str(fm.get("category") or "未分类"),
                title=title,
                summary=_first_paragraph(body),
                content=body.strip(),
                file_path=f"worldview/{md.name}",
                sections=content_to_sections(body.strip()),
            ))
        return items

    def create_worldview(
        self, book_id: str, category: str, title: str, content: str,
    ) -> WorldviewItem:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            raise ValueError("书籍不存在")
        item_id = _slugify(title)
        md = book_dir / "worldview" / f"{item_id}.md"
        if md.exists():
            item_id = f"{item_id}-{datetime.now().strftime('%H%M%S')}"
            md = book_dir / "worldview" / f"{item_id}.md"
        body = content.strip() if content else ""
        text = _dump_frontmatter({"title": title, "category": category})
        text += "\n\n" + body if body else "\n"
        md.write_text(text, encoding="utf-8")
        return WorldviewItem(
            id=item_id, category=category, title=title,
            summary=_first_paragraph(body), content=body,
            file_path=f"worldview/{md.name}",
        )

    def update_worldview(
        self, book_id: str, item_id: str, updates: dict[str, Any],
    ) -> WorldviewItem | None:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return None
        md = book_dir / "worldview" / f"{item_id}.md"
        if not md.exists():
            return None
        content = md.read_text(encoding="utf-8")
        fm, body = _parse_frontmatter(content)
        new_fm = dict(fm)
        if updates.get("category"):
            new_fm["category"] = updates["category"]
        if updates.get("title"):
            new_fm["title"] = updates["title"]
        new_body = updates.get("content", body)
        if (
            updates.get("card_block") is not None
            and updates.get("entity_fields") is not None
        ):
            sections = content_to_sections(body)
            b = int(updates["card_block"])
            c = int(updates.get("card_index", 0))
            if 0 <= b < len(sections):
                children = sections[b].get("children") or []
                if 0 <= c < len(children):
                    children[c]["fields"] = [
                        {"label": str(f.get("label", "")), "value": str(f.get("value", ""))}
                        for f in updates["entity_fields"]
                    ]
                    new_body = _rebuild_content(sections)
        elif updates.get("card_block") is not None and "section_content" in updates:
            new_body = _replace_card(
                body, int(updates["card_block"]), int(updates.get("card_index", 0)),
                str(updates.get("section_content", "")),
                int(updates.get("field_index", -1)),
            )
        elif updates.get("section_index") is not None and "section_content" in updates:
            new_body = _replace_section(
                body, int(updates["section_index"]), str(updates.get("section_content", "")),
            )
        text = _dump_frontmatter(new_fm)
        text += "\n\n" + new_body.strip() if (new_body or "").strip() else "\n"
        md.write_text(text, encoding="utf-8")
        if updates.get("title") and updates["title"] != (fm.get("title") or md.stem):
            pass  # 标题变更不重命名文件，避免引用失效
        return WorldviewItem(
            id=md.stem,
            category=str(new_fm.get("category") or "未分类"),
            title=str(new_fm.get("title") or md.stem),
            summary=_first_paragraph(new_body),
            content=(new_body or "").strip(),
            file_path=f"worldview/{md.name}",
        )

    def delete_worldview(self, book_id: str, item_id: str) -> bool:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return False
        md = book_dir / "worldview" / f"{item_id}.md"
        if md.exists():
            md.unlink()
            return True
        return False

    # ----------------------------------------------------------
    # 角色
    # ----------------------------------------------------------

    def list_characters(self, book_id: str) -> list[Character]:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return []
        chars = []
        for md in sorted((book_dir / "characters").glob("*.md")):
            try:
                content = md.read_text(encoding="utf-8")
            except OSError:
                continue
            fm, body = _parse_frontmatter(content)
            chars.append(Character(
                id=md.stem,
                name=str(fm.get("name") or md.stem),
                identity=str(fm.get("identity") or ""),
                summary=_first_paragraph(body),
                content=body.strip(),
                file_path=f"characters/{md.name}",
                sections=character_content_to_sections(body.strip()),
            ))
        return chars

    def create_character(
        self, book_id: str, name: str, identity: str = "", content: str = "",
    ) -> Character:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            raise ValueError("书籍不存在")
        char_id = _slugify(name)
        md = book_dir / "characters" / f"{char_id}.md"
        if md.exists():
            char_id = f"{char_id}-{datetime.now().strftime('%H%M%S')}"
            md = book_dir / "characters" / f"{char_id}.md"
        text = _dump_frontmatter({"name": name, "identity": identity})
        text += "\n\n" + content.strip() if content.strip() else "\n"
        md.write_text(text, encoding="utf-8")
        return Character(
            id=char_id, name=name, identity=identity,
            summary=_first_paragraph(content), content=content.strip(),
            file_path=f"characters/{md.name}",
            sections=character_content_to_sections(content.strip()),
        )

    def update_character(
        self, book_id: str, char_id: str, updates: dict[str, Any],
    ) -> Character | None:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return None
        md = book_dir / "characters" / f"{char_id}.md"
        if not md.exists():
            return None
        content = md.read_text(encoding="utf-8")
        fm, body = _parse_frontmatter(content)
        new_fm = dict(fm)
        if updates.get("name"):
            new_fm["name"] = updates["name"]
        if "identity" in updates:
            new_fm["identity"] = updates["identity"]
        new_body = updates.get("content", body)
        text = _dump_frontmatter(new_fm)
        text += "\n\n" + new_body.strip() if (new_body or "").strip() else "\n"
        md.write_text(text, encoding="utf-8")
        return Character(
            id=md.stem,
            name=str(new_fm.get("name") or md.stem),
            identity=str(new_fm.get("identity") or ""),
            summary=_first_paragraph(new_body),
            content=(new_body or "").strip(),
            file_path=f"characters/{md.name}",
            sections=character_content_to_sections((new_body or "").strip()),
        )

    def delete_character(self, book_id: str, char_id: str) -> bool:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return False
        md = book_dir / "characters" / f"{char_id}.md"
        if md.exists():
            md.unlink()
            return True
        return False

    # ----------------------------------------------------------
    # 大纲（卷纲/近纲 Markdown 树）
    # ----------------------------------------------------------

    def get_outline(self, book_id: str, kind: str = "near") -> list[OutlineNode]:
        """解析大纲 md 为树：卷（#）→ 弧线（##）→ 章（### 第X章 · 标题）。"""
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return []
        md_file = _find_outline_file(book_dir, kind)
        if md_file is None:
            return []
        content = md_file.read_text(encoding="utf-8", errors="replace")
        return parse_outline_tree(content)

    def get_outline_raw(self, book_id: str, kind: str = "near") -> str:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return ""
        md_file = _find_outline_file(book_dir, kind)
        return md_file.read_text(encoding="utf-8", errors="replace") if md_file else ""

    def get_outline_source(self, book_id: str, kind: str = "near") -> str:
        """Return the relative source file used for an outline, for diagnostics/UI."""
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return ""
        md_file = _find_outline_file(book_dir, kind)
        if md_file is None:
            return ""
        return str(md_file.relative_to(book_dir)).replace("\\", "/")

    def update_outline(self, book_id: str, kind: str, content: str) -> bool:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return False
        if kind not in {"near", "volume"}:
            return False
        target = _find_outline_file(book_dir, kind)
        if target is None:
            filename = "near_outline.md" if kind == "near" else "volume_outline.md"
            target = book_dir / "outline" / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return True

    # ----------------------------------------------------------
    # 章节
    # ----------------------------------------------------------

    def list_chapters(self, book_id: str) -> list[ChapterMeta]:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return []
        chapters_dir = book_dir / "chapters"
        chapters = []
        for d in sorted(chapters_dir.iterdir()):
            if not d.is_dir():
                continue
            ch = self._load_chapter_meta(d)
            if ch:
                chapters.append(ch)
        chapters.sort(key=lambda c: c.number)
        return chapters

    def _load_chapter_meta(self, ch_dir: Path) -> ChapterMeta | None:
        ch_md = ch_dir / "chapter.md"
        if not ch_md.exists():
            return None
        try:
            content = ch_md.read_text(encoding="utf-8")
        except OSError:
            return None
        fm, body = _parse_frontmatter(content)
        title = str(fm.get("title") or ch_dir.name)
        try:
            number = int(fm.get("number") or 0)
        except (TypeError, ValueError):
            number = 0
        return ChapterMeta(
            id=ch_dir.name,
            title=title,
            number=number,
            status=str(fm.get("status") or "草稿"),
            outline=body.strip(),
            file_path=f"chapters/{ch_dir.name}",
        )

    def get_chapter(self, book_id: str, ch_id: str) -> ChapterDetail | None:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return None
        ch_dir = book_dir / "chapters" / ch_id
        if not ch_dir.is_dir():
            return None
        meta = self._load_chapter_meta(ch_dir)
        if meta is None:
            return None
        body = _read_opt(ch_dir / "body.md")
        foreshadowing = _read_opt(ch_dir / "foreshadowing.md")
        return ChapterDetail(
            id=meta.id, title=meta.title, number=meta.number,
            status=meta.status, outline=meta.outline,
            file_path=meta.file_path,
            body=body, foreshadowing=foreshadowing,
        )

    def create_chapter(
        self, book_id: str, title: str, number: int | None = None,
    ) -> ChapterMeta:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            raise ValueError("书籍不存在")
        if number is None:
            existing = self.list_chapters(book_id)
            number = max([c.number for c in existing] or [0]) + 1
        ch_id = f"{number:03d}_{_slugify(title)}"
        ch_dir = book_dir / "chapters" / ch_id
        ch_dir.mkdir(parents=True, exist_ok=False)
        text = _dump_frontmatter({"title": title, "number": number, "status": "草稿"})
        text += "\n\n"
        (ch_dir / "chapter.md").write_text(text, encoding="utf-8")
        (ch_dir / "body.md").write_text("", encoding="utf-8")
        (ch_dir / "foreshadowing.md").write_text("", encoding="utf-8")
        return ChapterMeta(
            id=ch_id, title=title, number=number, status="草稿",
            file_path=f"chapters/{ch_id}",
        )

    def update_chapter(
        self, book_id: str, ch_id: str, updates: dict[str, Any],
    ) -> ChapterDetail | None:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return None
        ch_dir = book_dir / "chapters" / ch_id
        if not ch_dir.is_dir():
            return None
        ch_md = ch_dir / "chapter.md"
        content = ch_md.read_text(encoding="utf-8")
        fm, _ = _parse_frontmatter(content)
        new_fm = dict(fm)
        if updates.get("title"):
            new_fm["title"] = updates["title"]
        if updates.get("status"):
            new_fm["status"] = updates["status"]
        if "number" in updates and updates["number"] is not None:
            new_fm["number"] = int(updates["number"])
        body = updates.get("outline", "")
        text = _dump_frontmatter(new_fm)
        text += "\n\n" + body.strip() if body.strip() else "\n"
        ch_md.write_text(text, encoding="utf-8")
        if "body" in updates:
            (ch_dir / "body.md").write_text(
                updates["body"] or "", encoding="utf-8",
            )
        if "foreshadowing" in updates:
            (ch_dir / "foreshadowing.md").write_text(
                updates["foreshadowing"] or "", encoding="utf-8",
            )
        return self.get_chapter(book_id, ch_id)

    def export_chapter(self, book_id: str, ch_id: str) -> str:
        """导出章节为完整 Markdown（标题 + 正文 + 伏笔）。"""
        detail = self.get_chapter(book_id, ch_id)
        if detail is None:
            raise ValueError("章节不存在")
        parts = [f"# 第{detail.number}章 {detail.title}", ""]
        if detail.body:
            parts.append(detail.body.strip())
        if detail.foreshadowing.strip():
            parts += ["", "---", "", "## 伏笔", "", detail.foreshadowing.strip()]
        return "\n".join(parts)

    def delete_chapter(self, book_id: str, ch_id: str) -> bool:
        book_dir = self._book_dir(book_id)
        if book_dir is None:
            return False
        ch_dir = book_dir / "chapters" / ch_id
        if ch_dir.is_dir():
            shutil.rmtree(ch_dir)
            return True
        return False


# 世界观六维字段 → 中文标签（json 转中文展示用）
_WORLD_FIELD_LABELS = {
    "essence": "本质", "power_system": "力量体系", "axioms": "公理", "forbidden": "禁忌",
    "life_forms": "生命形态", "souls": "灵魂", "undead": "不死族", "species_relations": "种族关系",
    "info_rules": "信息规则", "knowledge_sources": "知识来源",
    "secrecy_level": "保密层级", "lie_detection": "辨伪规则",
    "factions": "势力", "economy": "经济", "laws": "律法", "classes": "阶层", "conflicts": "冲突",
    "timeline": "时间线", "major_events": "重大事件", "cultures": "文明", "myths": "神话",
    "geography": "地理", "realms": "界域", "time_rules": "时间规则", "travel": "移动方式",
    "name": "名称", "statement": "内容", "constraints": "限制与代价", "related_terms": "相关名词",
    "calendar": "历法", "world_layout": "世界布局", "races": "种族", "nations": "国度",
    "boundaries": "边界", "domains": "领域", "planes": "位面", "dimensions": "维度",
    "currency": "货币", "trade": "贸易", "resources": "资源", "industry": "产业",
    "religion": "宗教", "rituals": "仪式", "taboos": "禁忌习俗", "festivals": "节日",
    "wars": "战争", "alliances": "同盟", "enemies": "敌对势力", "balance": "势力平衡",
    "origins": "起源", "evolution": "演化", "extinction": "灭绝", "migration": "迁徙",
    "institutions": "机构", "magic_system": "术法体系", "cultivation": "修炼体系",
    "artifacts": "奇物", "secrets": "秘密", "prophecies": "预言", "legends": "传说",
    # 实际管线数据中的字段
    "base_of_power": "权力基础", "boundary": "边界", "class_structure": "阶层结构",
    "controlling_force": "控制势力", "core_belief": "核心信念", "core_laws": "核心法则",
    "cost": "代价", "customs": "风俗习惯", "daily_slice": "日常切片", "death": "死亡",
    "disease_and_birth": "疾病与繁衍", "ecology": "生态", "enforcement": "执行机制",
    "environment_texture": "环境质感", "era": "时代", "event": "事件", "existence": "存在体系",
    "feature": "特征", "follower_scope": "追随者范围", "force_relations": "势力关系",
    "forces": "势力", "goals": "目标", "history_culture": "历史文化", "info_barriers": "信息壁垒",
    "info_speed": "信息速度", "information": "信息规则", "key_locations": "关键地点",
    "knowledge_medium": "知识载体", "lasting_impact": "长期影响", "lifespan": "寿命",
    "methods": "手段", "political_system": "政治体系", "population": "人口",
    "power_manifestation": "力量表现", "power_visibility": "权力可见性", "relation": "关系",
    "religions": "宗教", "risk": "风险", "rumor_and_truth": "流言与真相",
    "social_status": "社会地位", "society": "社会结构", "source": "源",
    "space_time": "时空地理", "target": "目标", "tension_point": "张力点", "terrain": "地貌",
    "traits": "特征", "type": "类型", "overview": "概述", "description": "描述",
    "status": "状态", "notes": "备注", "items": "条目", "details": "详情",
}


_STORY_FIELD_LABELS = {
    "Story Plan": "故事宏观规则", "surface": "表层故事", "engine": "冲突引擎",
    "payoff": "情绪回报", "constraints": "创作约束", "issues": "待解决问题",
    "essence": "核心本质", "expanded premise": "扩展前提", "core conflict": "核心冲突",
    "reader promise": "读者承诺", "tone reference": "文风参考", "target readers": "目标读者",
    "commercial tags": "商业标签", "protagonist trap": "主角困境", "conflict engine": "冲突引擎",
    "conflict layers": "冲突层次", "dual story": "双线故事", "external": "外部冲突",
    "internal": "内部冲突", "relational": "关系冲突", "mystery box": "核心谜团",
    "progression loop": "推进循环", "foreground": "前台故事", "background": "后台故事",
    "tension archetypes": "张力原型", "payoff grammar": "爆点语法", "emotional rhythm": "情绪节奏",
    "growth path": "成长路径", "ending flavor": "结局余味",
}


def _story_label(value: str) -> str:
    key = value.strip()
    # 管线定义曾在不同版本中混用空格、下划线和大小写；展示层统一按
    # 规范化键匹配，避免相同字段因为格式差异重新显示成英文。
    normalized = re.sub(r"[_-]+", " ", key).strip().lower()
    labels = {
        re.sub(r"[_-]+", " ", source).strip().lower(): label
        for source, label in _STORY_FIELD_LABELS.items()
    }
    world_labels = {
        re.sub(r"[_-]+", " ", source).strip().lower(): label
        for source, label in _WORLD_FIELD_LABELS.items()
    }
    return labels.get(normalized, world_labels.get(normalized, key))


def story_plan_to_sections(content: str) -> list[dict]:
    """将故事宏观规则按每个字段拆成独立中文可编辑卡片。"""
    if not content or not content.strip():
        return []
    roots: list[dict] = []
    stack: list[tuple[int, dict]] = []
    current_leaf: dict | None = None

    def group(level: int, title: str) -> dict:
        nonlocal current_leaf
        while stack and stack[-1][0] >= level:
            stack.pop()
        node = {"title": _story_label(title), "content": "", "children": []}
        if stack:
            stack[-1][1]["children"].append(node)
        else:
            roots.append(node)
        stack.append((level, node))
        current_leaf = None
        return node

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line == "---":
            continue
        heading = _HEADING_LINE.match(line)
        if heading:
            group(len(heading.group(1)), heading.group(2))
            continue
        field = _match_field(line)
        if field:
            label, value = field
            leaf = {
                "title": _story_label(label),
                "content": value.strip(),
                "fields": [{"label": _story_label(label), "value": value.strip()}],
                "children": [],
            }
            parent = stack[-1][1] if stack else None
            if parent is not None:
                parent["children"].append(leaf)
            else:
                roots.append(leaf)
            current_leaf = leaf
            continue
        if current_leaf is not None:
            current_leaf["content"] = f"{current_leaf['content']}\n{line}".strip()
            current_leaf["fields"][0]["value"] = current_leaf["content"]
        elif stack:
            node = stack[-1][1]
            node["content"] = f"{node['content']}\n{line}".strip()
    return roots


def json_to_readable(data) -> str:
    """把世界观的 JSON 数据转为中文可读 Markdown（编辑/展示用，不暴露 json 格式）。"""
    if data is None:
        return ""
    # 顶层通常是维度键（core_laws 等），直接渲染其内容
    if isinstance(data, dict) and len(data) == 1:
        inner = next(iter(data.values()))
        if isinstance(inner, (dict, list)):
            data = inner

    def render(value, depth):
        lines: list[str] = []
        if isinstance(value, dict):
            for key, val in value.items():
                label = _WORLD_FIELD_LABELS.get(key, key)
                if isinstance(val, (dict, list)) and val:
                    lines.append(f"{'#' * (2 + min(depth, 4))} {label}")
                    sub = render(val, depth + 1).strip()
                    if sub:
                        lines.append(sub)
                else:
                    text = str(val).strip()
                    if text:
                        # 顶层（维度内层）的标量字段独立成块，避免被并入相邻块
                        if depth == 0:
                            lines.append(f"## {label}")
                            lines.append(text)
                        else:
                            lines.append(f"- **{label}**：{text}")
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, (dict, list)):
                    lines.append(render(item, depth + 1).strip())
                else:
                    text = str(item).strip()
                    if text:
                        lines.append(f"- {text}")
        else:
            lines.append(str(value))
        return "\n".join(lines)

    return render(data, 0).strip()


_H4_LINE = re.compile(r"^####\s+(.+)$")
_H3_LINE = re.compile(r"^###\s+(.+)$")
_HEADING_LINE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


def _find_outline_file(book_dir: Path, kind: str) -> Path | None:
    """Locate an outline without assuming the producer used one exact filename.

    The book-pipeline skill writes Markdown, while older workspaces used ``*_new``
    names and a few early exports used JSON.  Prefer the canonical file but keep
    those existing books readable.
    """
    names = (
        (
            "near_term_outline_v2.md", "near_outline.md", "near_term_outline.md",
            "near_outline_new.md", "near_outline.json",
        )
        if kind == "near"
        else (
            "volume_outline_v2.md", "volume_outline.md", "volume_outline_new.md",
            "volume_outline.json",
        )
    )
    for name in names:
        candidate = book_dir / "outline" / name
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def _match_field(line: str) -> tuple[str, str] | None:
    """Match Markdown and plain ``字段：内容`` outline/character fields."""
    stripped = line.strip()
    match = _FIELD_LINE.match(stripped)
    if match:
        return match.group(1).strip(), match.group(2).strip()
    bullet = re.match(r"^-\s*([^*：:\n][^：:\n]{0,39})[：:]\s*(.*)$", stripped)
    if bullet:
        return bullet.group(1).strip(), bullet.group(2).strip()
    # Character profiles in the skill use plain ``身份：主角`` lines.
    plain = re.match(r"^(?![-*])([^：:\n]{1,40})[：:]\s*(.*)$", stripped)
    if plain:
        return plain.group(1).strip(), plain.group(2).strip()
    return None


def content_to_sections(content: str) -> list[dict]:
    """递归解析内容为展示块/卡片（全局通用，世界观/角色/大纲等）。

    规则（自下而上拆到最末级）：
    - `## 标题` → 块（三级标题），其下内容再拆 children 卡片
    - `#### 标题` / `### 标题` → 独立卡片
    - `- **字段名**：值` 行 → 独立卡片（字段名映射为中文）
    - 普通文本 → 并入最近的卡片/块
    返回：[{title, content, children: [{title, content}]}]
    """
    if not content or not content.strip():
        return []

    def _finalize_card(card):
        return {
            "title": card["title"],
            "content": "\n".join(card["lines"]).strip(),
        }

    def _split_cards(text: str) -> list[dict]:
        """按"实体块"分组：一组相邻字段行 = 一个实体（如 时代/事件/长期影响 同属一件事）。

        规则：
        - `- **字段名**：值` 行加入当前实体块（有序）
        - 字段名重复出现（本块内已见）→ 视为新实体的开始（如多个事件/宗教/种族/势力）
        - `#### / ### 标题` → 独立实体块
        - 普通文本并入当前块
        实体标题 = 优先取 名称/事件/时代 字段值，否则取首个字段值。
        """
        cards: list[dict] = []
        current: dict | None = None   # {lines, seen}
        seen: set[str] = set()

        def _flush():
            nonlocal current, seen
            if current is None:
                return
            lines = current["lines"]
            title = current.get("title") or _entity_title(lines)
            cards.append({
                "title": title,
                "content": "\n".join(lines).strip(),
                "fields": _entity_fields(lines),
            })
            current = None
            seen = set()

        for line in text.splitlines():
            stripped = line.strip()
            m4 = _H4_LINE.match(stripped)
            m3 = _H3_LINE.match(stripped)
            fm = _match_field(stripped)
            if m4 or m3:
                if current is None:
                    current = {"lines": [line], "title": (m4 or m3).group(1).strip()}
                    seen = set()
                else:
                    # 实体块内的 #### / ### 子标题 → 作为字段并入（如 #### 目标）
                    current["lines"].append(line)
            elif fm:
                key = fm[0]
                if key in seen and current is not None:
                    _flush()
                    current = {"lines": []}
                    seen = set()
                if current is None:
                    current = {"lines": []}
                seen.add(key)
                current["lines"].append(line)
            elif current is not None and stripped:
                current["lines"].append(line)
            elif current is None and stripped:
                current = {"lines": [line]}
                seen = set()
        _flush()
        return [c for c in cards if c["content"]]

    # 1. 按 ## 分块
    sections: list[dict] = []
    current_title = ""
    current_lines: list[str] = []
    for line in content.splitlines():
        m = _H2_RE.match(line.strip())
        if m:
            if current_title:
                sections.append({
                    "title": current_title,
                    "content": "\n".join(current_lines).strip(),
                    "children": _split_cards("\n".join(current_lines)),
                })
            current_title = m.group(1).strip()
            current_lines = []
        else:
            current_lines.append(line)
    if current_title:
        sections.append({
            "title": current_title,
            "content": "\n".join(current_lines).strip(),
            "children": _split_cards("\n".join(current_lines)),
        })
    if sections:
        # 块内 children 为空时，块本身作为卡片展示
        return [s for s in sections if s["content"] or s["children"]]

    # 2. 无 ## ：直接拆最末级卡片
    return _split_cards(content)


def character_content_to_sections(content: str) -> list[dict]:
    """Parse a character profile into heading groups and editable leaf cards.

    Character profiles are intentionally more document-like than worldview JSON:
    the skill uses plain ``字段：内容`` lines and may add ``###``/``####``
    headings for grouped details.  Keeping those levels in the API lets the UI
    show the whole profile in reading order while making only the leaf details
    editable.
    """
    if not content or not content.strip():
        return []

    roots: list[dict] = []
    stack: list[tuple[int, dict]] = []
    loose_lines: list[str] = []

    def add_group(level: int, title: str) -> dict:
        node = {"title": title, "content": "", "children": []}
        while stack and stack[-1][0] >= level:
            stack.pop()
        if stack:
            stack[-1][1].setdefault("children", []).append(node)
        else:
            roots.append(node)
        stack.append((level, node))
        return node

    def add_leaf(label: str, value: str) -> None:
        leaf = {
            "title": _WORLD_FIELD_LABELS.get(label, label),
            "content": value,
            "fields": [{"label": _WORLD_FIELD_LABELS.get(label, label), "value": value}],
        }
        if stack:
            stack[-1][1].setdefault("children", []).append(leaf)
        else:
            roots.append(leaf)

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if line == "---":
            continue
        heading = _HEADING_LINE.match(line)
        if heading:
            add_group(len(heading.group(1)), heading.group(2))
            continue
        field = _match_field(raw_line)
        if field:
            add_leaf(*field)
            continue
        if line:
            if stack:
                node = stack[-1][1]
                node["content"] = f"{node.get('content', '').strip()}\n{line}".strip()
            else:
                loose_lines.append(line)

    # Text without a preceding field remains visible instead of disappearing.
    if loose_lines:
        roots.insert(0, {"title": "概述", "content": "\n".join(loose_lines), "children": []})

    def clean(node: dict) -> dict | None:
        children = [clean(c) for c in node.get("children", [])]
        node["children"] = [c for c in children if c]
        if node["children"] or node.get("content", "").strip() or node.get("fields"):
            return node
        return None

    return [node for item in roots if (node := clean(item))]


_H2_RE = re.compile(r"^##\s+(.+)$")


def _entity_fields(lines: list[str]) -> list[dict]:
    """从实体块的行中提取有序字段列表 [{label, value}]。

    支持 `- **字段**：值` 与 `## 子标题`（如目标/手段）两种字段形态；
    字段值可跨多行（后续非字段行并入当前值）。
    """
    fields: list[dict] = []
    current: dict | None = None
    value_lines: list[str] = []

    def _flush():
        nonlocal current, value_lines
        if current is None:
            return
        current["value"] = "\n".join(value_lines).strip()
        fields.append(current)
        current = None
        value_lines = []

    for line in lines:
        stripped = line.strip()
        fm = _match_field(stripped)
        m2 = _H2_RE.match(stripped)
        m3 = _H3_LINE.match(stripped)
        m4 = _H4_LINE.match(stripped)
        if fm:
            _flush()
            key = fm[0]
            current = {"label": _WORLD_FIELD_LABELS.get(key, key), "value": ""}
            value_lines = [fm[1]]
        elif m2 or m3 or m4:
            _flush()
            sub = (m2 or m3 or m4)
            key = sub.group(1).strip()
            current = {"label": _WORLD_FIELD_LABELS.get(key, key), "value": ""}
            value_lines = []
        elif current is not None and stripped:
            value_lines.append(stripped)
    _flush()
    return fields


def _entity_title(lines: list[str]) -> str:
    """实体标题：仅名称类字段使用值，普通字段使用标签。"""
    fields = _entity_fields(lines)
    if not fields:
        return "内容"
    for key in ("名称", "事件", "时代", "源"):
        for f in fields:
            if f["label"] == key and f["value"]:
                return f["value"]
    return fields[0]["label"]


def _rebuild_content(sections: list[dict]) -> str:
    """把 sections（实体块结构）序列化回 content。"""
    out: list[str] = []
    for sec in sections:
        if sec.get("children"):
            out.append(f"## {sec['title']}")
            for c in sec["children"]:
                fields = c.get("fields") or []
                if fields:
                    for f in fields:
                        out.append(f"- **{f['label']}**：{f['value']}")
                elif c.get("content"):
                    out.append(c["content"])
        else:
            out.append(sec.get("content") or "")
    return "\n".join(out)


def _replace_card(content: str, block_index: int, card_index: int, new_content: str, field_index: int = -1) -> str:
    """替换 content 中第 block 个块（## ）内第 card_index 张卡片的内容。

    block_index=-1 表示顶层卡片（无 ## 块结构）。
    """
    sections = content_to_sections(content)
    if not sections:
        return content
    if block_index >= 0 and block_index < len(sections):
        sec = sections[block_index]
        children = sec.get("children") or []
        if card_index >= 0 and card_index < len(children):
            entity = children[card_index]
            fields = entity.get("fields") or []
            if field_index >= 0 and field_index < len(fields):
                fields[field_index]["value"] = new_content
                return _rebuild_content(sections)
            entity["content"] = new_content
            return _rebuild_content(sections)
        # 整块编辑
        sec["content"] = new_content
        return _rebuild_content(sections)
    if card_index >= 0 and card_index < len(sections):
        sections[card_index]["content"] = new_content
        return _rebuild_content(sections)
    return content


def _replace_section(content: str, index: int, new_content: str) -> str:
    """替换 content 中第 index 个 section 块的内容（保持原格式）。"""
    sections = content_to_sections(content)
    if not sections or index >= len(sections):
        return content
    target = sections[index]["title"]
    lines = content.splitlines()
    if any(l.startswith("## ") for l in lines):
        # 条目/块结构：替换该 ## 标题下的内容
        out: list[str] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            if line.startswith("## ") and line[3:].strip() == target:
                out.append(f"## {target}")
                i += 1
                while i < len(lines) and not lines[i].startswith("## "):
                    i += 1
                out.extend(new_content.splitlines())
                continue
            out.append(line)
            i += 1
        return "\n".join(out).rstrip()
    # 字段行结构：替换 `- **字段名**：值` 行
    for i, line in enumerate(lines):
        m = _FIELD_LINE.match(line.strip())
        if m and m.group(1).strip() == target:
            lines[i] = f"- **{target}**：{new_content}"
            return "\n".join(lines)
    return content


_FIELD_LINE = re.compile(r"^(?:-\s*)?\*\*([^*]+)\*\*[：:]\s*(.*)$")


_OUTLINE_FIELD_ALIASES = {
    "卷定位": "章节定位", "本卷定位": "章节定位", "叙事定位": "章节定位",
    "三幕功能": "三幕功能标注", "三幕标注": "三幕功能标注",
    "关键节点": "本卷关键节点", "本卷节点": "本卷关键节点",
    "出场角色": "本卷出场角色", "角色出场": "本卷出场角色",
    "卷末状态": "卷末落点", "本卷落点": "卷末落点",
    "风格": "风格基调", "叙事风格": "风格基调",
    "position": "章节定位", "chapter_position": "章节定位", "volume_position": "章节定位",
    "three_act_function": "三幕功能标注", "act_function": "三幕功能标注",
    "core_conflict": "核心冲突", "key_nodes": "本卷关键节点", "key_events": "本卷关键节点",
    "appearing_characters": "本卷出场角色", "characters": "本卷出场角色",
    "ending": "卷末落点", "end_state": "卷末落点", "tone": "风格基调", "style": "风格基调",
    "summary": "情节摘要", "rhythm": "节奏", "time_advance": "世界时间推进",
    "key_conflict": "关键冲突", "end_hook": "章末钩子", "chapter_hook": "章末钩子",
}


def _outline_field_key(key: str) -> str:
    key = key.strip()
    return _OUTLINE_FIELD_ALIASES.get(key, key)


def _outline_value_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        items = [_outline_value_text(item) for item in value]
        return "\n".join(f"{index}. {item}" for index, item in enumerate(items, 1) if item)
    if isinstance(value, dict):
        parts = []
        for key, item in value.items():
            text = _outline_value_text(item)
            if text:
                parts.append(f"{_outline_field_key(str(key))}：{text}")
        return "\n".join(parts)
    return str(value).strip()


def _outline_node_from_json(value: Any, level: str = "volume") -> OutlineNode | None:
    """Best-effort conversion for early JSON outline exports."""
    if not isinstance(value, dict):
        return None
    title = str(
        value.get("title") or value.get("name") or value.get("卷名")
        or value.get("卷标题") or value.get("volume_title") or value.get("章节名") or "未命名"
    ).strip()
    node = OutlineNode(id=_slugify(title), title=title, level=level)
    raw_fields = value.get("fields") if isinstance(value.get("fields"), dict) else value
    skip = {"title", "name", "卷名", "章节名", "arcs", "volumes", "chapters", "children", "弧线", "章节"}
    if isinstance(raw_fields, dict):
        for key, item in raw_fields.items():
            if key in skip:
                continue
            text = _outline_value_text(item)
            if text:
                node.fields[_outline_field_key(str(key))] = text
    chapter_children = value.get("chapters") or value.get("章节")
    raw_children = (
        value.get("children") or value.get("arcs") or value.get("弧线")
        or chapter_children or []
    )
    if isinstance(raw_children, dict):
        raw_children = list(raw_children.values())
    if isinstance(raw_children, list):
        child_level = "chapter" if chapter_children else ("arc" if level == "volume" else "chapter")
        for child in raw_children:
            parsed = _outline_node_from_json(child, child_level)
            if parsed:
                node.children.append(parsed)
    return node


def _parse_outline_json(content: str) -> list[OutlineNode]:
    try:
        data = json.loads(content)
    except (TypeError, json.JSONDecodeError):
        return []
    if isinstance(data, dict):
        if any(key in data for key in ("title", "name", "卷名", "卷标题", "volume_title")):
            raw = [data]
        else:
            raw = (
                data.get("volumes") or data.get("volume_outlines") or data.get("卷")
                or data.get("卷纲") or data.get("分卷蓝图") or data.get("outline") or data.get("大纲") or data
            )
            raw = list(raw.values()) if isinstance(raw, dict) else raw
    else:
        raw = data
    if not isinstance(raw, list):
        return []
    return [node for item in raw if (node := _outline_node_from_json(item, "volume"))]


def parse_outline_tree(content: str) -> list[OutlineNode]:
    """Parse Markdown/JSON outlines into a complete volume → arc → chapter tree.

    A heading stack is used instead of assuming every chapter has an arc.  This
    preserves all volumes and fields even when an outline contains direct
    volume chapters, extra heading levels, or mixed legacy formatting.
    """
    if not content or not content.strip():
        return []
    if content.lstrip().startswith(("{", "[")):
        parsed = _parse_outline_json(content)
        if parsed:
            return parsed

    volumes: list[OutlineNode] = []
    stack: list[tuple[int, OutlineNode]] = []
    current_field: tuple[OutlineNode, str] | None = None
    heading_field_mode = False

    def looks_like_volume(title: str) -> bool:
        normalized = title.strip()
        if any(marker in normalized for marker in ("弧线", "主线", "支线")):
            return False
        return bool(re.match(r"^(?:第\s*[一二三四五六七八九十百千万零〇0-9]+\s*卷|卷\s*[一二三四五六七八九十百千万零〇0-9]+)", normalized))

    def add_node(hash_level: int, title: str) -> None:
        nonlocal current_field, heading_field_mode
        field_key = _outline_field_key(title)
        volume_field_names = {
            "章节定位", "三幕功能标注", "核心冲突", "本卷关键节点",
            "本卷出场角色", "卷末落点", "风格基调",
        }
        if field_key in volume_field_names:
            volume = next((item for _, item in reversed(stack) if item.level == "volume"), None)
            if volume is not None:
                volume.fields[field_key] = ""
                current_field = (volume, field_key)
                heading_field_mode = True
                return
        if hash_level == 1 and not looks_like_volume(title) and any(
            marker in title for marker in ("卷纲", "分卷", "大纲")
        ):
            stack.clear()
            current_field = None
            heading_field_mode = False
            return
        # Canonical files use #/##/###.  If an older file starts at ## with a
        # volume title, infer that semantic level from the title.
        current_arc = re.match(r"^当前弧线\s*[·:：-]\s*(.+)$", title)
        if current_arc:
            title = current_arc.group(1).strip()
            semantic = "volume"
        elif hash_level == 1 or looks_like_volume(title):
            semantic = "volume"
        elif hash_level == 2 or any(marker in title for marker in ("弧线", "主线", "支线")):
            semantic = "arc"
        else:
            semantic = "chapter"
        while stack and stack[-1][0] >= hash_level:
            stack.pop()
        node = OutlineNode(id=_slugify(title), title=title, level=semantic)
        if semantic == "volume":
            volumes.append(node)
        elif stack:
            stack[-1][1].children.append(node)
        else:
            # Orphan legacy arcs/chapters are still shown under a synthetic
            # volume instead of being silently dropped.
            if not volumes:
                synthetic = OutlineNode(id="未命名卷", title="未命名卷", level="volume")
                volumes.append(synthetic)
            volumes[-1].children.append(node)
        stack.append((hash_level, node))
        current_field = None
        heading_field_mode = False

    for raw_line in content.splitlines():
        line = raw_line.rstrip()
        heading = _HEADING_LINE.match(line.strip())
        if heading:
            add_node(len(heading.group(1)), heading.group(2).strip())
            continue
        if line.strip() and current_field and heading_field_mode:
            node, key = current_field
            node.fields[key] = f"{node.fields[key]}\n{line.strip()}".strip()
            continue
        field = _match_field(line)
        if field and stack:
            node = stack[-1][1]
            key = _outline_field_key(field[0])
            node.fields[key] = field[1]
            current_field = (node, key)
            heading_field_mode = False
        elif line.strip() and current_field:
            node, key = current_field
            node.fields[key] = f"{node.fields[key]}\n{line.strip()}".strip()
    return volumes


def _first_paragraph(body: str) -> str:
    for line in (body or "").splitlines():
        line = line.strip().lstrip("#").strip()
        if line and not line.startswith("-") and not line.startswith("|"):
            return line[:200]
    return ""


def _read_opt(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""
