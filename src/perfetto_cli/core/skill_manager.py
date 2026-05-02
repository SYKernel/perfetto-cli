from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path


TOOL_NAMES: list[str] = [
    "claude",
    "cursor",
    "codex",
    "gemini",
    "opencode",
    "openclaw",
    "hermes",
]

TOOLS: dict[str, Path] = {name: Path.home() / f".{name}" for name in TOOL_NAMES}


@dataclass
class SkillInfo:
    name: str
    description: str
    path: Path


def find_project_root(start: Path | None = None) -> Path | None:
    current = start or Path.cwd()
    while True:
        if (current / "skills").is_dir():
            return current
        parent = current.parent
        if parent == current:
            return None
        current = parent


def discover_skills(project_root: Path) -> list[SkillInfo]:
    skills_dir = project_root / "skills"
    if not skills_dir.is_dir():
        return []

    skills: list[SkillInfo] = []
    for entry in sorted(skills_dir.iterdir()):
        if not entry.is_dir():
            continue
        skill_file = entry / "SKILL.md"
        if not skill_file.exists():
            continue
        name, description = _parse_frontmatter(skill_file)
        skills.append(
            SkillInfo(name=name or entry.name, description=description, path=entry)
        )
    return skills


def detect_tools() -> list[str]:
    return [name for name, base_dir in TOOLS.items() if base_dir.is_dir()]


def _resolve_tool_skills_dir(
    tool: str, scope: str, project_dir: Path | None = None
) -> Path:
    if scope == "project":
        if project_dir is None:
            project_dir = Path.cwd()
        return project_dir / f".{tool}" / "skills"
    return TOOLS[tool] / "skills"


def get_install_status(
    skill_name: str, tool: str, scope: str = "global", project_dir: Path | None = None
) -> bool:
    target = _resolve_tool_skills_dir(tool, scope, project_dir) / skill_name
    return target.exists() or target.is_symlink()


def install_skill(
    skill_path: Path,
    tool: str,
    *,
    force: bool = False,
    copy: bool = False,
    scope: str = "global",
    project_dir: Path | None = None,
) -> str:
    target_dir = _resolve_tool_skills_dir(tool, scope, project_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / skill_path.name

    if target.exists() or target.is_symlink():
        if not force:
            return "already_installed"
        if target.is_symlink() or target.is_file():
            target.unlink()
        else:
            shutil.rmtree(target)

    if copy:
        shutil.copytree(skill_path, target)
    else:
        os.symlink(skill_path.resolve(), target)

    return "ok"


def uninstall_skill(
    skill_name: str,
    tool: str,
    scope: str = "global",
    project_dir: Path | None = None,
) -> str:
    target = _resolve_tool_skills_dir(tool, scope, project_dir) / skill_name
    if not target.exists() and not target.is_symlink():
        return "not_installed"

    if target.is_symlink() or target.is_file():
        target.unlink()
    else:
        shutil.rmtree(target)

    return "ok"


def _parse_frontmatter(path: Path) -> tuple[str, str]:
    content = path.read_text(encoding="utf-8")
    if not content.startswith("---"):
        return ("", "")

    end = content.find("---", 3)
    if end == -1:
        return ("", "")

    frontmatter = content[3:end]
    name = ""
    description = ""

    for line in frontmatter.splitlines():
        stripped = line.strip()
        if stripped.startswith("name:"):
            name = stripped[5:].strip().strip("\"'")
        elif stripped.startswith("description:"):
            desc_value = stripped[12:].strip()
            if desc_value.startswith(">"):
                # Multi-line description, collect following indented lines
                lines: list[str] = []
                for next_line in frontmatter.splitlines()[
                    frontmatter.splitlines().index(line) + 1 :
                ]:
                    if next_line.startswith("  ") or next_line.startswith("\t"):
                        lines.append(next_line.strip())
                    elif next_line.strip() == "":
                        continue
                    else:
                        break
                description = " ".join(lines)
            else:
                description = desc_value.strip("\"'")

    return (name, description)
