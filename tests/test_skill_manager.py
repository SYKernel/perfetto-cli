from __future__ import annotations

from pathlib import Path

import pytest

from perfetto_cli.core.skill_manager import (
    _parse_frontmatter,
    discover_skills,
    find_project_root,
    install_skill,
    uninstall_skill,
)


@pytest.fixture
def project_dir(tmp_path: Path) -> Path:
    skills_dir = tmp_path / "skills" / "my-skill"
    skills_dir.mkdir(parents=True)
    skill_md = skills_dir / "SKILL.md"
    skill_md.write_text(
        "---\nname: my-skill\ndescription: A test skill\n---\n\n# My Skill\n"
    )
    return tmp_path


@pytest.fixture
def tool_dir(tmp_path: Path) -> Path:
    tool = tmp_path / "tool_home"
    tool.mkdir()
    return tool


class TestFindProjectRoot:
    def test_finds_root_from_subdirectory(self, project_dir: Path) -> None:
        subdir = project_dir / "src" / "deep"
        subdir.mkdir(parents=True)
        result = find_project_root(subdir)
        assert result == project_dir

    def test_finds_root_from_project_dir(self, project_dir: Path) -> None:
        result = find_project_root(project_dir)
        assert result == project_dir

    def test_returns_none_when_no_skills_dir(self, tmp_path: Path) -> None:
        result = find_project_root(tmp_path)
        assert result is None


class TestDiscoverSkills:
    def test_discovers_skills(self, project_dir: Path) -> None:
        skills = discover_skills(project_dir)
        assert len(skills) == 1
        assert skills[0].name == "my-skill"
        assert skills[0].description == "A test skill"

    def test_returns_empty_for_no_skills_dir(self, tmp_path: Path) -> None:
        skills = discover_skills(tmp_path)
        assert skills == []

    def test_skips_dirs_without_skill_md(self, project_dir: Path) -> None:
        (project_dir / "skills" / "no-skill-md").mkdir()
        skills = discover_skills(project_dir)
        assert len(skills) == 1

    def test_multiline_description(self, project_dir: Path) -> None:
        skill_md = project_dir / "skills" / "my-skill" / "SKILL.md"
        skill_md.write_text(
            "---\nname: my-skill\ndescription: >\n  This is a\n  multiline description\n---\n"
        )
        skills = discover_skills(project_dir)
        assert "multiline" in skills[0].description


class TestInstallSkill:
    def test_install_creates_symlink(
        self, project_dir: Path, tool_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import perfetto_cli.core.skill_manager as sm

        monkeypatch.setitem(sm.TOOLS, "test_tool", tool_dir)

        skill_path = project_dir / "skills" / "my-skill"
        result = install_skill(skill_path, "test_tool")
        assert result == "ok"

        target = tool_dir / "skills" / "my-skill"
        assert target.is_symlink()
        assert target.resolve() == skill_path.resolve()

    def test_install_copy_mode(
        self, project_dir: Path, tool_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import perfetto_cli.core.skill_manager as sm

        monkeypatch.setitem(sm.TOOLS, "test_tool", tool_dir)

        skill_path = project_dir / "skills" / "my-skill"
        result = install_skill(skill_path, "test_tool", copy=True)
        assert result == "ok"

        target = tool_dir / "skills" / "my-skill"
        assert target.is_dir()
        assert not target.is_symlink()
        assert (target / "SKILL.md").exists()

    def test_install_already_exists(
        self, project_dir: Path, tool_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import perfetto_cli.core.skill_manager as sm

        monkeypatch.setitem(sm.TOOLS, "test_tool", tool_dir)

        skill_path = project_dir / "skills" / "my-skill"
        install_skill(skill_path, "test_tool")
        result = install_skill(skill_path, "test_tool")
        assert result == "already_installed"

    def test_install_force_overwrites(
        self, project_dir: Path, tool_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import perfetto_cli.core.skill_manager as sm

        monkeypatch.setitem(sm.TOOLS, "test_tool", tool_dir)

        skill_path = project_dir / "skills" / "my-skill"
        install_skill(skill_path, "test_tool")
        result = install_skill(skill_path, "test_tool", force=True)
        assert result == "ok"


class TestUninstallSkill:
    def test_uninstall_removes_symlink(
        self, project_dir: Path, tool_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import perfetto_cli.core.skill_manager as sm

        monkeypatch.setitem(sm.TOOLS, "test_tool", tool_dir)

        skill_path = project_dir / "skills" / "my-skill"
        install_skill(skill_path, "test_tool")
        result = uninstall_skill("my-skill", "test_tool")
        assert result == "ok"
        assert not (tool_dir / "skills" / "my-skill").exists()

    def test_uninstall_not_installed(
        self, tool_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import perfetto_cli.core.skill_manager as sm

        monkeypatch.setitem(sm.TOOLS, "test_tool", tool_dir)

        result = uninstall_skill("nonexistent", "test_tool")
        assert result == "not_installed"

    def test_uninstall_removes_directory(
        self, project_dir: Path, tool_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import perfetto_cli.core.skill_manager as sm

        monkeypatch.setitem(sm.TOOLS, "test_tool", tool_dir)

        skill_path = project_dir / "skills" / "my-skill"
        install_skill(skill_path, "test_tool", copy=True)
        result = uninstall_skill("my-skill", "test_tool")
        assert result == "ok"
        assert not (tool_dir / "skills" / "my-skill").exists()


class TestParseFrontmatter:
    def test_simple_frontmatter(self, tmp_path: Path) -> None:
        f = tmp_path / "SKILL.md"
        f.write_text("---\nname: test\ndescription: hello world\n---\n")
        name, desc = _parse_frontmatter(f)
        assert name == "test"
        assert desc == "hello world"

    def test_no_frontmatter(self, tmp_path: Path) -> None:
        f = tmp_path / "SKILL.md"
        f.write_text("# No frontmatter here\n")
        name, desc = _parse_frontmatter(f)
        assert name == ""
        assert desc == ""
