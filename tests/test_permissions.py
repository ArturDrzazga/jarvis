"""Tests for the jarvis.permissions policy (pure decisions, no files are touched)."""

from pathlib import Path

import pytest

from jarvis.permissions import Decision, Status, classify_command, decide, mentions_forbidden

ROOT = Path(__file__).resolve().parent.parent


def _status(tool_name: str, tool_input: dict[str, str], allow_write: bool = True) -> Status:
    """Return the policy status for one tool call in this repository."""
    return decide(tool_name, tool_input, ROOT, allow_write).status


@pytest.mark.parametrize("file_path", [
    ".env",
    ".env.production",
    "config/.ENV",
    "certs/server.pem",
    "keys/private.key",
    "id_rsa",
    "home/id_rsa.pub",
    "config/secrets.json",
    "SECRET.md",
    "api_token.txt",
    "db_password.txt",
    "etc/passwd",
    "aws_credentials",
    "my_apikey.txt",
    "api_key.json",
    "secrets/config.json",
    ".claude/settings.local.json",
    ".git/config",
    ".ssh/known_hosts",
])
def test_forbidden_zones_are_blocked_for_reads_and_writes(file_path: str) -> None:
    assert _status("Read", {"file_path": file_path}) is Status.BLOCKED
    assert _status("Write", {"file_path": file_path, "content": "x"}) is Status.BLOCKED
    assert _status("Edit", {"file_path": file_path}) is Status.BLOCKED


@pytest.mark.parametrize("file_path", [
    "jarvis/agent.py",
    "README.md",
    ".claude/agents/friday.md",
    ".environment.md",
    "keyboard.py",
    "tasks/plan.md",
])
def test_ordinary_repository_files_can_be_read(file_path: str) -> None:
    assert _status("Read", {"file_path": file_path}, allow_write=False) is Status.AUTOMATIC


@pytest.mark.parametrize(("file_path", "expected"), [
    ("tasks/plan.md", Status.AUTOMATIC),
    ("notes/2026-12-02-idea.md", Status.AUTOMATIC),
    ("notes/deep/nested/file.md", Status.AUTOMATIC),
    ("tasks", Status.NEEDS_APPROVAL),
    ("tasks/../jarvis/cli.py", Status.NEEDS_APPROVAL),
    ("jarvis/cli.py", Status.NEEDS_APPROVAL),
    ("tests/test_cli.py", Status.NEEDS_APPROVAL),
    ("requirements.txt", Status.NEEDS_APPROVAL),
    ("docs/PROJECT_NOTES.md", Status.NEEDS_APPROVAL),
    ("JARVIS_RULES.md", Status.NEEDS_APPROVAL),
    ("../outside.md", Status.BLOCKED),
])
def test_write_zones(file_path: str, expected: Status) -> None:
    assert _status("Write", {"file_path": file_path, "content": "x"}) is expected


def test_absolute_path_inside_the_repo_is_treated_like_a_relative_one() -> None:
    assert _status("Write", {"file_path": str(ROOT / "notes" / "a.md")}) is Status.AUTOMATIC


def test_glob_and_grep_check_paths_and_patterns() -> None:
    assert _status("Glob", {"pattern": "**/*.py"}) is Status.AUTOMATIC
    assert _status("Glob", {"pattern": "**/*.pem"}) is Status.BLOCKED
    assert _status("Grep", {"pattern": "TODO", "path": "jarvis"}) is Status.AUTOMATIC
    assert _status("Grep", {"pattern": "TODO", "glob": ".env*"}) is Status.BLOCKED
    assert _status("Grep", {"pattern": "TODO", "path": "../"}) is Status.BLOCKED


@pytest.mark.parametrize(("command", "category"), [
    ("git push", "push"),
    ("git commit -am x && git push origin main", "push"),
    ("rm -rf notes/old", "usuwanie"),
    ("Remove-Item tasks/a.md", "usuwanie"),
    ("git clean -fd", "usuwanie"),
    ("python -c \"import os; os.remove('a')\"", "usuwanie"),
    ("pip install requests", "instalacja"),
    ("python -m pip install -r requirements.txt", "instalacja"),
    ("npm install", "instalacja"),
    ("git commit -m 'feat: x'", "commit"),
    ("pytest -q", "testy"),
    ("python -m pytest tests/test_cli.py", "testy"),
    ("git status", "inne"),
    ("ls", "inne"),
    ("python -m jarvis.main", "inne"),
])
def test_classify_command(command: str, category: str) -> None:
    assert classify_command(command) == category


def test_every_command_needs_approval_except_push_and_secrets() -> None:
    assert _status("Bash", {"command": "pytest"}) is Status.NEEDS_APPROVAL
    assert _status("Bash", {"command": "git commit -m x"}) is Status.NEEDS_APPROVAL
    assert _status("Bash", {"command": "git push"}) is Status.BLOCKED
    assert _status("Bash", {"command": "type C:\\Users\\me\\.ssh\\id_rsa"}) is Status.BLOCKED
    assert _status("Bash", {"command": "cat config/secrets.json"}) is Status.BLOCKED


def test_commands_and_writes_are_blocked_in_read_only_mode() -> None:
    assert _status("Bash", {"command": "ls"}, allow_write=False) is Status.BLOCKED
    assert _status("Write", {"file_path": "tasks/a.md"}, allow_write=False) is Status.BLOCKED


def test_unknown_tools_are_blocked() -> None:
    assert _status("WebFetch", {"url": "https://example.com"}) is Status.BLOCKED


def test_mentions_forbidden() -> None:
    assert mentions_forbidden("cat .env") is not None
    assert mentions_forbidden("echo $(< ~/.ssh/config)") is not None
    assert mentions_forbidden("pytest -q tests/test_cli.py") is None


def test_decision_message_lists_what_where_why_description_and_status() -> None:
    decision = decide(
        "Bash", {"command": "rm tasks/old.md", "description": "Usuwam nieaktualne zadanie"}, ROOT, True
    )
    assert isinstance(decision, Decision)
    assert decision.message() == (
        "Co: Uruchom polecenie (usuwanie)\n"
        "Polecenie: rm tasks/old.md\n"
        "Dlaczego: polecenie systemowe (kategoria: usuwanie)\n"
        "Opis od Fridaya: Usuwam nieaktualne zadanie\n"
        "Status: wymaga zatwierdzenia"
    )
