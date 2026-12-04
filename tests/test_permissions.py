"""Tests for the jarvis.permissions policy (pure decisions, no files are touched)."""

from pathlib import Path

import pytest

from jarvis.permissions import (
    Decision,
    Profile,
    Status,
    classify_command,
    decide,
    decide_for,
    friday_profile,
    jarvis_profile,
    mentions_forbidden,
)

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


# --- Jarvis's profile ---------------------------------------------------------------

MCP_TOOL = "mcp__jarvis__run_friday"


def _jarvis(tmp_path: Path, auto_writes: bool = True, with_vault: bool = True) -> Profile:
    """Jarvis's profile for this repository with a vault in tmp_path."""
    vault = tmp_path / "vault" if with_vault else None
    return jarvis_profile(ROOT, vault, auto_writes, (MCP_TOOL,))


def _jarvis_decide(profile: Profile, tool_name: str, tool_input: dict[str, str]) -> Decision:
    return decide_for(tool_name, tool_input, profile)


def test_friday_profile_matches_decide() -> None:
    profile = friday_profile(ROOT, True)
    for tool_name, tool_input in (
        ("Read", {"file_path": "jarvis/cli.py"}),
        ("Write", {"file_path": "tasks/a.md", "content": "x"}),
        ("Edit", {"file_path": "jarvis/cli.py"}),
        ("Bash", {"command": "git push"}),
        ("WebSearch", {"query": "x"}),
    ):
        assert decide_for(tool_name, tool_input, profile) == decide(tool_name, tool_input, ROOT, True)


def test_jarvis_reads_jarvis_folder_of_vault_but_not_the_rest(tmp_path: Path) -> None:
    profile = _jarvis(tmp_path)
    vault = tmp_path / "vault"
    assert _jarvis_decide(profile, "Read", {"file_path": str(vault / "Jarvis" / "x.md")}).status is Status.AUTOMATIC
    private = _jarvis_decide(profile, "Read", {"file_path": str(vault / "Prywatne" / "x.md")})
    assert private.status is Status.BLOCKED
    assert private.reason == "poza dozwolonym obszarem"


def test_jarvis_auto_writes_after_yes(tmp_path: Path) -> None:
    profile = _jarvis(tmp_path)
    vault_file = str(tmp_path / "vault" / "Jarvis" / "Research" / "x.md")
    decision = _jarvis_decide(profile, "Write", {"file_path": vault_file, "content": "x"})
    assert decision.status is Status.AUTOMATIC
    assert decision.reason == "zapis w Jarvis/ w Obsidianie w trybie zapisu"
    assert _jarvis_decide(profile, "Write", {"file_path": "tasks/a.md"}).status is Status.AUTOMATIC
    assert _jarvis_decide(profile, "Edit", {"file_path": "notes/a.md"}).status is Status.AUTOMATIC
    code = _jarvis_decide(profile, "Edit", {"file_path": "jarvis/cli.py"})
    assert code.status is Status.NEEDS_APPROVAL
    assert code.reason == "plik poza tasks/, notes/ i Jarvis/ w Obsidianie (kod, konfiguracja lub dokumentacja)"


def test_jarvis_diary_always_needs_approval(tmp_path: Path) -> None:
    profile = _jarvis(tmp_path)
    diary = str(tmp_path / "vault" / "Jarvis" / "Dziennik" / "2026-12-04.md")
    decision = _jarvis_decide(profile, "Edit", {"file_path": diary})
    assert decision.status is Status.NEEDS_APPROVAL
    assert decision.reason == "zapis w Jarvis/Dziennik/ wymaga zatwierdzenia"


def test_jarvis_without_yes_needs_approval_for_every_write(tmp_path: Path) -> None:
    profile = _jarvis(tmp_path, auto_writes=False)
    for file_path in ("tasks/a.md", "notes/a.md", str(tmp_path / "vault" / "Jarvis" / "a.md"), "README.md"):
        decision = _jarvis_decide(profile, "Write", {"file_path": file_path, "content": "x"})
        assert decision.status is Status.NEEDS_APPROVAL, file_path
        assert decision.reason == "automatyczny zapis wyłączony w tej sesji"
    assert _jarvis_decide(profile, "Bash", {"command": "pytest"}).status is Status.NEEDS_APPROVAL


def test_jarvis_commands_and_push(tmp_path: Path) -> None:
    profile = _jarvis(tmp_path)
    command = _jarvis_decide(profile, "Bash", {"command": "pytest -q"})
    assert command.status is Status.NEEDS_APPROVAL
    push = _jarvis_decide(profile, "Bash", {"command": "git push origin main"})
    assert push.status is Status.BLOCKED
    assert push.reason == "Jarvis nigdy nie wykonuje pusha; push wykonuje wyłącznie użytkownik"
    assert _jarvis_decide(profile, "Bash", {"command": "cat .env"}).status is Status.BLOCKED


def test_jarvis_forbidden_zones_in_repo_and_vault(tmp_path: Path) -> None:
    profile = _jarvis(tmp_path)
    vault_jarvis = tmp_path / "vault" / "Jarvis"
    for file_path in (".env", ".git/config", str(vault_jarvis / ".env"), str(vault_jarvis / ".git" / "config")):
        assert _jarvis_decide(profile, "Read", {"file_path": file_path}).status is Status.BLOCKED, file_path
        assert _jarvis_decide(profile, "Write", {"file_path": file_path}).status is Status.BLOCKED, file_path


def test_jarvis_own_tools_are_automatic_and_others_blocked(tmp_path: Path) -> None:
    profile = _jarvis(tmp_path)
    assert _jarvis_decide(profile, MCP_TOOL, {"task_title": "x"}).status is Status.AUTOMATIC
    other = _jarvis_decide(profile, "WebFetch", {"url": "https://example.com"})
    assert other.status is Status.BLOCKED
    assert other.reason == "narzędzie niedostępne dla Jarvisa"


def test_jarvis_without_vault_has_only_the_repository(tmp_path: Path) -> None:
    profile = _jarvis(tmp_path, with_vault=False)
    assert profile.roots == (ROOT.resolve(),)
    vault_file = str(tmp_path / "vault" / "Jarvis" / "a.md")
    decision = _jarvis_decide(profile, "Read", {"file_path": vault_file})
    assert decision.status is Status.BLOCKED
    assert decision.reason == "poza repozytorium"


def test_jarvis_decision_message_names_jarvis(tmp_path: Path) -> None:
    decision = _jarvis_decide(_jarvis(tmp_path), "Bash", {"command": "pytest", "description": "Uruchamiam testy"})
    assert "Opis od Jarvisa: Uruchamiam testy" in decision.message()
