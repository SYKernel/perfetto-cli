from __future__ import annotations

import sys
from pathlib import Path

import click
from rich.console import Console

from perfetto_cli.core.skill_manager import (
    TOOL_NAMES,
    SkillInfo,
    detect_tools,
    discover_skills,
    find_project_root,
    get_install_status,
    install_skill,
    uninstall_skill,
)
from perfetto_cli.types import ExitCode

console = Console()


def _get_skills_or_exit() -> tuple[list[SkillInfo], list[str]]:
    project_root = find_project_root()
    if project_root is None:
        click.echo("Error: No skills directory found", err=True)
        sys.exit(ExitCode.USER_ERROR)

    skills = discover_skills(project_root)
    if not skills:
        click.echo("Error: No skills found in skills/ directory", err=True)
        sys.exit(ExitCode.USER_ERROR)

    tools = detect_tools()
    if not tools:
        click.echo("Error: No AI coding tools detected", err=True)
        sys.exit(ExitCode.USER_ERROR)

    return skills, tools


def _resolve_skill(skills: list[SkillInfo], name: str) -> SkillInfo | None:
    for s in skills:
        if s.name == name or s.path.name == name:
            return s
    return None


def _select_skills_interactive(skills: list[SkillInfo]) -> list[SkillInfo]:
    click.echo("\nAvailable skills:")
    for i, skill in enumerate(skills, 1):
        desc = (
            skill.description[:50] + "..."
            if len(skill.description) > 50
            else skill.description
        )
        click.echo(f"  [{i}] {skill.path.name} — {desc}")
    click.echo("  [a] All skills")
    click.echo()

    selection = click.prompt(
        "Select skills to install (comma-separated numbers, or 'a' for all)"
    )
    if selection.strip().lower() == "a":
        return skills

    selected: list[SkillInfo] = []
    for part in selection.split(","):
        part = part.strip()
        try:
            idx = int(part) - 1
            if 0 <= idx < len(skills):
                selected.append(skills[idx])
        except ValueError:
            pass

    return selected


def _select_tools_interactive(tools: list[str], prompt: str) -> list[str]:
    click.echo("\nDetected AI coding tools:")
    for i, tool in enumerate(tools, 1):
        click.echo(f"  [{i}] {tool}")
    click.echo()

    selection = click.prompt(prompt, default="all")
    if selection.strip().lower() == "all":
        return tools

    selected: list[str] = []
    for part in selection.split(","):
        part = part.strip()
        try:
            idx = int(part) - 1
            if 0 <= idx < len(tools):
                selected.append(tools[idx])
        except ValueError:
            if part in tools:
                selected.append(part)

    return selected if selected else tools


def _select_scope_interactive() -> str:
    click.echo("\nInstall scope:")
    click.echo("  [1] global  — Install to ~/.<tool>/skills/ (available everywhere)")
    click.echo("  [2] project — Install to ./<tool>/skills/ (current project only)")
    click.echo()

    selection = click.prompt(
        "Select scope", type=click.Choice(["1", "2", "global", "project"]), default="1"
    )
    if selection in ("1", "global"):
        return "global"
    return "project"


def _parse_target(target: str, available_tools: list[str]) -> list[str]:
    if target.lower() == "all":
        return available_tools
    return [t.strip() for t in target.split(",") if t.strip() in available_tools]


@click.group()
def skills() -> None:
    """Manage AI coding tool skills for this project."""
    pass


@skills.command("list")
def list_skills() -> None:
    """List project skills and their installation status."""
    skills_list, tools = _get_skills_or_exit()

    for skill in skills_list:
        console.print(f"\n[bold]Skill:[/bold] {skill.name}")
        if skill.description:
            desc = (
                skill.description[:80] + "..."
                if len(skill.description) > 80
                else skill.description
            )
            console.print(f"[dim]Description:[/dim] {desc}")
        console.print("[dim]Status (global):[/dim]")

        for tool in sorted(tools):
            installed = get_install_status(skill.path.name, tool, scope="global")
            if installed:
                console.print(
                    f"  [green]✓[/green] {tool:<10} ~/.{tool}/skills/{skill.path.name}"
                )
            else:
                console.print(f"  [red]✗[/red] {tool:<10} (not installed)")

        not_detected = sorted(set(TOOL_NAMES) - set(tools))
        for tool in not_detected:
            console.print(f"  [dim]- {tool:<10} (not detected)[/dim]")

        # Show project-level status
        project_dir = Path.cwd()
        project_installed = [
            tool
            for tool in sorted(tools)
            if get_install_status(
                skill.path.name, tool, scope="project", project_dir=project_dir
            )
        ]
        if project_installed:
            console.print("[dim]Status (project):[/dim]")
            for tool in project_installed:
                console.print(
                    f"  [green]✓[/green] {tool:<10} .{tool}/skills/{skill.path.name}"
                )

    console.print()


@skills.command("install")
@click.argument("name", required=False)
@click.option("--all", "install_all", is_flag=True, help="Install all skills")
@click.option("--force", is_flag=True, help="Overwrite existing installations")
@click.option("--copy", is_flag=True, help="Copy files instead of creating symlinks")
@click.option("--target", default=None, help="Target tools (comma-separated or 'all')")
@click.option(
    "--scope",
    type=click.Choice(["global", "project"]),
    default=None,
    help="Install scope: global (~/) or project (./)",
)
def install(
    name: str | None,
    install_all: bool,
    force: bool,
    copy: bool,
    target: str | None,
    scope: str | None,
) -> None:
    """Install a skill to AI coding tools."""
    skills_list, tools = _get_skills_or_exit()

    # Select skills
    if not name and not install_all:
        to_install = _select_skills_interactive(skills_list)
        if not to_install:
            click.echo("No skills selected.")
            return
    elif name and not install_all:
        skill = _resolve_skill(skills_list, name)
        if skill is None:
            click.echo(f"Error: Skill '{name}' not found", err=True)
            click.echo(
                f"Available skills: {', '.join(s.path.name for s in skills_list)}",
                err=True,
            )
            sys.exit(ExitCode.USER_ERROR)
        to_install = [skill]
    else:
        to_install = skills_list

    # Select scope
    if scope is None:
        scope = _select_scope_interactive()

    # Select tools
    if target:
        selected_tools = _parse_target(target, tools)
    else:
        selected_tools = _select_tools_interactive(
            tools, "Select targets (comma-separated numbers, or 'all')"
        )

    if not selected_tools:
        click.echo("Error: No valid tools selected", err=True)
        sys.exit(ExitCode.USER_ERROR)

    project_dir = Path.cwd() if scope == "project" else None
    scope_label = "project" if scope == "project" else "global"

    for skill in to_install:
        console.print(f"\nInstalling [bold]{skill.path.name}[/bold] ({scope_label})...")
        for tool in selected_tools:
            result = install_skill(
                skill.path,
                tool,
                force=force,
                copy=copy,
                scope=scope,
                project_dir=project_dir,
            )
            if result == "ok":
                if scope == "project":
                    console.print(
                        f"  [green]✓[/green] {tool}  → .{tool}/skills/{skill.path.name}"
                    )
                else:
                    console.print(
                        f"  [green]✓[/green] {tool}  → ~/.{tool}/skills/{skill.path.name}"
                    )
            elif result == "already_installed":
                console.print(
                    f"  [yellow]–[/yellow] {tool} (already installed, use --force to overwrite)"
                )

    console.print(
        f"\n[green]Done![/green] Installed to {len(selected_tools)} tool(s) ({scope_label})."
    )


@skills.command("uninstall")
@click.argument("name", required=False)
@click.option("--all", "uninstall_all", is_flag=True, help="Uninstall all skills")
@click.option("--target", default=None, help="Target tools (comma-separated or 'all')")
@click.option(
    "--scope",
    type=click.Choice(["global", "project"]),
    default=None,
    help="Uninstall scope: global (~/) or project (./)",
)
def uninstall(
    name: str | None, uninstall_all: bool, target: str | None, scope: str | None
) -> None:
    """Uninstall a skill from AI coding tools."""
    skills_list, tools = _get_skills_or_exit()

    # Select skills
    if not name and not uninstall_all:
        to_uninstall = _select_skills_interactive(skills_list)
        if not to_uninstall:
            click.echo("No skills selected.")
            return
    elif name and not uninstall_all:
        skill = _resolve_skill(skills_list, name)
        if skill is None:
            click.echo(f"Error: Skill '{name}' not found", err=True)
            click.echo(
                f"Available skills: {', '.join(s.path.name for s in skills_list)}",
                err=True,
            )
            sys.exit(ExitCode.USER_ERROR)
        to_uninstall = [skill]
    else:
        to_uninstall = skills_list

    # Select scope
    if scope is None:
        scope = _select_scope_interactive()

    # Select tools
    if target:
        selected_tools = _parse_target(target, tools)
    else:
        selected_tools = _select_tools_interactive(
            tools,
            "Select targets to uninstall from (comma-separated numbers, or 'all')",
        )

    if not selected_tools:
        click.echo("Error: No valid tools selected", err=True)
        sys.exit(ExitCode.USER_ERROR)

    project_dir = Path.cwd() if scope == "project" else None

    for skill in to_uninstall:
        console.print(f"\nUninstalling [bold]{skill.path.name}[/bold] ({scope})...")
        for tool in selected_tools:
            result = uninstall_skill(
                skill.path.name, tool, scope=scope, project_dir=project_dir
            )
            if result == "ok":
                console.print(f"  [green]✓[/green] {tool}")
            elif result == "not_installed":
                console.print(f"  [dim]–[/dim] {tool} (not installed)")

    console.print("\n[green]Done![/green]")
