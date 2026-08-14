"""skill 导入测试：SKILL.md 文本 / zip / tar.gz / 冲突 / 安全。

对齐 Anthropic Agent Skills 开放标准：目录 = SKILL.md（name+description
frontmatter）+ 可选 scripts/references/assets；id = frontmatter.name。
"""

import io
import tarfile
import zipfile

import pytest

from src.skills.manager import SkillManager

SKILL_MD_OK = """---
name: demo-skill
description: 演示技能。当用户要求演示时使用。
---

# 演示技能

## 指令
输出 hello world。
"""


def make_manager(tmp_path) -> SkillManager:
    return SkillManager(tmp_path / "skills")


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_import_single_skill_md_text(tmp_path):
    mgr = make_manager(tmp_path)
    result = mgr.import_skill_archive(SKILL_MD_OK.encode(), filename="demo-skill.md")
    assert result["imported"] == ["demo-skill"]
    assert result["errors"] == []
    skill = mgr.get_skill("demo-skill")
    assert skill is not None
    assert skill.id == "demo-skill"
    assert (mgr.skills_dir / "demo-skill" / "SKILL.md").exists()


def test_import_zip_with_skill_folder_and_scripts(tmp_path):
    zip_bytes = _zip_bytes({
        "demo-skill/SKILL.md": SKILL_MD_OK.encode(),
        "demo-skill/scripts/run.py": b"print('hi')",
        "demo-skill/references/ref.md": b"# ref",
    })
    mgr = make_manager(tmp_path)
    result = mgr.import_skill_archive(zip_bytes, filename="demo-skill.zip")
    assert result["imported"] == ["demo-skill"]
    assert (mgr.skills_dir / "demo-skill" / "scripts" / "run.py").exists()
    assert (mgr.skills_dir / "demo-skill" / "references" / "ref.md").exists()
    assert mgr.get_skill("demo-skill") is not None


def test_import_zip_with_multiple_skills(tmp_path):
    other_md = SKILL_MD_OK.replace("demo-skill", "other-skill")
    zip_bytes = _zip_bytes({
        "demo-skill/SKILL.md": SKILL_MD_OK.encode(),
        "other-skill/SKILL.md": other_md.encode(),
    })
    mgr = make_manager(tmp_path)
    result = mgr.import_skill_archive(zip_bytes, filename="bundle.zip")
    assert set(result["imported"]) == {"demo-skill", "other-skill"}


def test_import_zip_nested_root(tmp_path):
    # 压缩包根是包含 skill 目录的父目录（常见分发形态）
    zip_bytes = _zip_bytes({
        "collection/demo-skill/SKILL.md": SKILL_MD_OK.encode(),
    })
    mgr = make_manager(tmp_path)
    result = mgr.import_skill_archive(zip_bytes, filename="collection.zip")
    assert result["imported"] == ["demo-skill"]


def test_import_tar_gz(tmp_path):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        data = SKILL_MD_OK.encode()
        info = tarfile.TarInfo("demo-skill/SKILL.md")
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
    mgr = make_manager(tmp_path)
    result = mgr.import_skill_archive(buf.getvalue(), filename="demo-skill.tar.gz")
    assert result["imported"] == ["demo-skill"]


def test_import_conflict_skips_existing(tmp_path):
    mgr = make_manager(tmp_path)
    mgr.import_skill_archive(SKILL_MD_OK.encode(), filename="a.md")
    result = mgr.import_skill_archive(SKILL_MD_OK.encode(), filename="a.md")
    assert result["conflicts"] == ["demo-skill"]
    assert result["imported"] == []


def test_import_missing_frontmatter_skipped(tmp_path):
    bad_md = "# 没有 frontmatter 的文档".encode("utf-8")
    mgr = make_manager(tmp_path)
    result = mgr.import_skill_archive(bad_md, filename="bad.md")
    assert result["skipped"] or result["errors"]


def test_import_zip_slip_rejected(tmp_path):
    zip_bytes = _zip_bytes({
        "../evil/SKILL.md": SKILL_MD_OK.encode(),
    })
    mgr = make_manager(tmp_path)
    result = mgr.import_skill_archive(zip_bytes, filename="evil.zip")
    assert result["imported"] == []
    assert not (tmp_path / "evil").exists()


def test_import_invalid_zip_returns_error(tmp_path):
    mgr = make_manager(tmp_path)
    result = mgr.import_skill_archive(b"not-a-zip", filename="bad.zip")
    assert result["errors"] and result["imported"] == []


def test_import_empty_archive_no_skill_md(tmp_path):
    mgr = make_manager(tmp_path)
    result = mgr.import_skill_archive(_zip_bytes({"readme.txt": b"hi"}),
                                      filename="empty.zip")
    assert result["errors"] and result["imported"] == []
