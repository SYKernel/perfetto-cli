from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from perfetto_cli.cli import cli


@pytest.fixture
def project_with_skill(tmp_path: Path) -> Path:
    skills_dir = tmp_path / "skills" / "test-skill"
    skills_dir.mkdir(parents=True)
    (skills_dir / "SKILL.md").write_text(
        "---\nname: test-skill\ndescription: A test skill\n---\n\n# Test\n"
    )
    return tmp_path


@pytest.fixture
def mock_tools(tmp_path: Path) -> dict[str, Path]:
    tools = {}
    for name in ["claude", "cursor"]:
        tool_dir = tmp_path / f".{name}"
        tool_dir.mkdir()
        tools[name] = tool_dir
    return tools


MOD = "perfetto_cli.commands.skills"


class TestSkillsList:
    def test_list_shows_skills(
        self, project_with_skill: Path, mock_tools: dict[str, Path]
    ) -> None:
        runner = CliRunner()
        with patch(f"{MOD}.find_project_root", return_value=project_with_skill):
            with patch(f"{MOD}.detect_tools", return_value=list(mock_tools.keys())):
                with patch("perfetto_cli.core.skill_manager.TOOLS", mock_tools):
                    result = runner.invoke(cli, ["skills", "list"])
        assert result.exit_code == 0
        assert "test-skill" in result.output

    def test_list_no_skills_dir(self) -> None:
        runner = CliRunner()
        with patch(f"{MOD}.find_project_root", return_value=None):
            result = runner.invoke(cli, ["skills", "list"])
        assert result.exit_code != 0


class TestSkillsInstall:
    def test_install_with_target(
        self, project_with_skill: Path, mock_tools: dict[str, Path]
    ) -> None:
        runner = CliRunner()
        with patch(f"{MOD}.find_project_root", return_value=project_with_skill):
            with patch(f"{MOD}.detect_tools", return_value=list(mock_tools.keys())):
                with patch("perfetto_cli.core.skill_manager.TOOLS", mock_tools):
                    result = runner.invoke(
                        cli,
                        [
                            "skills",
                            "install",
                            "test-skill",
                            "--target",
                            "claude",
                            "--scope",
                            "global",
                        ],
                    )
        assert result.exit_code == 0
        assert (mock_tools["claude"] / "skills" / "test-skill").exists()

    def test_install_nonexistent_skill(
        self, project_with_skill: Path, mock_tools: dict[str, Path]
    ) -> None:
        runner = CliRunner()
        with patch(f"{MOD}.find_project_root", return_value=project_with_skill):
            with patch(f"{MOD}.detect_tools", return_value=list(mock_tools.keys())):
                with patch("perfetto_cli.core.skill_manager.TOOLS", mock_tools):
                    result = runner.invoke(
                        cli,
                        [
                            "skills",
                            "install",
                            "nonexistent",
                            "--target",
                            "claude",
                            "--scope",
                            "global",
                        ],
                    )
        assert result.exit_code != 0
        assert "not found" in result.output

    def test_install_already_installed(
        self, project_with_skill: Path, mock_tools: dict[str, Path]
    ) -> None:
        runner = CliRunner()
        with patch(f"{MOD}.find_project_root", return_value=project_with_skill):
            with patch(f"{MOD}.detect_tools", return_value=list(mock_tools.keys())):
                with patch("perfetto_cli.core.skill_manager.TOOLS", mock_tools):
                    runner.invoke(
                        cli,
                        [
                            "skills",
                            "install",
                            "test-skill",
                            "--target",
                            "claude",
                            "--scope",
                            "global",
                        ],
                    )
                    result = runner.invoke(
                        cli,
                        [
                            "skills",
                            "install",
                            "test-skill",
                            "--target",
                            "claude",
                            "--scope",
                            "global",
                        ],
                    )
        assert result.exit_code == 0
        assert "already installed" in result.output

    def test_install_force(
        self, project_with_skill: Path, mock_tools: dict[str, Path]
    ) -> None:
        runner = CliRunner()
        with patch(f"{MOD}.find_project_root", return_value=project_with_skill):
            with patch(f"{MOD}.detect_tools", return_value=list(mock_tools.keys())):
                with patch("perfetto_cli.core.skill_manager.TOOLS", mock_tools):
                    runner.invoke(
                        cli,
                        [
                            "skills",
                            "install",
                            "test-skill",
                            "--target",
                            "claude",
                            "--scope",
                            "global",
                        ],
                    )
                    result = runner.invoke(
                        cli,
                        [
                            "skills",
                            "install",
                            "test-skill",
                            "--target",
                            "claude",
                            "--force",
                            "--scope",
                            "global",
                        ],
                    )
        assert result.exit_code == 0

    def test_install_copy_mode(
        self, project_with_skill: Path, mock_tools: dict[str, Path]
    ) -> None:
        runner = CliRunner()
        with patch(f"{MOD}.find_project_root", return_value=project_with_skill):
            with patch(f"{MOD}.detect_tools", return_value=list(mock_tools.keys())):
                with patch("perfetto_cli.core.skill_manager.TOOLS", mock_tools):
                    result = runner.invoke(
                        cli,
                        [
                            "skills",
                            "install",
                            "test-skill",
                            "--target",
                            "claude",
                            "--copy",
                            "--scope",
                            "global",
                        ],
                    )
        assert result.exit_code == 0
        target = mock_tools["claude"] / "skills" / "test-skill"
        assert target.is_dir()
        assert not target.is_symlink()

    def test_install_project_scope(
        self, project_with_skill: Path, mock_tools: dict[str, Path], tmp_path: Path
    ) -> None:
        runner = CliRunner()
        project_dir = tmp_path / "my-project"
        project_dir.mkdir()
        with patch(f"{MOD}.find_project_root", return_value=project_with_skill):
            with patch(f"{MOD}.detect_tools", return_value=list(mock_tools.keys())):
                with patch("perfetto_cli.core.skill_manager.TOOLS", mock_tools):
                    with patch(f"{MOD}.Path") as mock_path:
                        mock_path.cwd.return_value = project_dir
                        result = runner.invoke(
                            cli,
                            [
                                "skills",
                                "install",
                                "test-skill",
                                "--target",
                                "claude",
                                "--scope",
                                "project",
                            ],
                        )
        assert result.exit_code == 0
        assert (project_dir / ".claude" / "skills" / "test-skill").exists()


class TestSkillsUninstall:
    def test_uninstall_installed_skill(
        self, project_with_skill: Path, mock_tools: dict[str, Path]
    ) -> None:
        runner = CliRunner()
        with patch(f"{MOD}.find_project_root", return_value=project_with_skill):
            with patch(f"{MOD}.detect_tools", return_value=list(mock_tools.keys())):
                with patch("perfetto_cli.core.skill_manager.TOOLS", mock_tools):
                    runner.invoke(
                        cli,
                        [
                            "skills",
                            "install",
                            "test-skill",
                            "--target",
                            "claude",
                            "--scope",
                            "global",
                        ],
                    )
                    result = runner.invoke(
                        cli,
                        [
                            "skills",
                            "uninstall",
                            "test-skill",
                            "--target",
                            "claude",
                            "--scope",
                            "global",
                        ],
                    )
        assert result.exit_code == 0
        assert not (mock_tools["claude"] / "skills" / "test-skill").exists()

    def test_uninstall_not_installed(
        self, project_with_skill: Path, mock_tools: dict[str, Path]
    ) -> None:
        runner = CliRunner()
        with patch(f"{MOD}.find_project_root", return_value=project_with_skill):
            with patch(f"{MOD}.detect_tools", return_value=list(mock_tools.keys())):
                with patch("perfetto_cli.core.skill_manager.TOOLS", mock_tools):
                    result = runner.invoke(
                        cli,
                        [
                            "skills",
                            "uninstall",
                            "test-skill",
                            "--target",
                            "claude",
                            "--scope",
                            "global",
                        ],
                    )
        assert result.exit_code == 0
        assert "not installed" in result.output
