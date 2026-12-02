"""Friday's permission policy: what runs automatically, what needs approval, what is blocked.

Zones:
- automatic: reading the repository; in write mode also creating and editing
  files inside tasks/ and notes/;
- needs approval (write mode only): creating or editing any other file in the
  repository (code, configuration, documentation) and every shell command;
- blocked: anything outside the repository, secrets (.env, keys, tokens,
  passwords, .git/, .ssh/ ...), any git push, and every write or command in
  read-only mode.

The policy only decides; jarvis.agent enforces the decision for each tool call.
"""

import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path, PurePath
from typing import Any

READ_TOOLS = ("Read", "Glob", "Grep")
WRITE_TOOLS = ("Write", "Edit")
COMMAND_TOOL = "Bash"
AUTO_WRITE_DIRS = ("tasks", "notes")
FORBIDDEN_DIRS = (".git", ".ssh")
FORBIDDEN_NAME_WORDS = ("secret", "token", "password", "passwd", "credential", "apikey", "api_key")
FORBIDDEN_SUFFIXES = (".pem", ".key")
FORBIDDEN_RELATIVE_FILES = (".claude/settings.local.json",)
TOKEN_SPLIT = re.compile(r"[\s'\"`;&|<>()=,{}\[\]$]+")
# ".env", ".env.local" and glob patterns such as ".env*" - but not ".environment.md".
ENV_FILE = re.compile(r"\.env([.*?].*)?")

# Command categories, most dangerous first: the first match names the command.
CATEGORY_PUSH = "push"
CATEGORY_DELETE = "usuwanie"
CATEGORY_INSTALL = "instalacja"
CATEGORY_COMMIT = "commit"
CATEGORY_TESTS = "testy"
CATEGORY_OTHER = "inne"
COMMAND_CATEGORIES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (CATEGORY_PUSH, re.compile(r"\bgit\b[^\n;&|]*\bpush\b")),
    (CATEGORY_DELETE, re.compile(
        r"(^|[\s;&|(])(rm|rmdir|del|erase|unlink|rd|remove-item|ri)(\s|$)"
        r"|\bgit\s+(rm|clean)\b|\bshutil\.rmtree\b|\bos\.(remove|unlink|rmdir)\b"
    )),
    (CATEGORY_INSTALL, re.compile(
        r"\b(pip3?|uv|poetry|pipx|npm|pnpm|yarn|conda|choco|winget)\s+(install|add)\b"
        r"|\bpython[\d.]*(\.exe)?\s+-m\s+pip\s+install\b|\buv\s+pip\s+install\b"
    )),
    (CATEGORY_COMMIT, re.compile(r"\bgit\b[^\n;&|]*\bcommit\b")),
    (CATEGORY_TESTS, re.compile(r"\bpytest\b|\bpython[\d.]*(\.exe)?\s+-m\s+(pytest|unittest)\b|\btox\b|\bnox\b")),
)


class Status(str, Enum):
    """How a tool call is treated."""

    AUTOMATIC = "automatycznie"
    NEEDS_APPROVAL = "wymaga zatwierdzenia"
    BLOCKED = "zablokowane"


@dataclass(frozen=True)
class Decision:
    """The policy's verdict on one tool call, with everything needed to explain it.

    Attributes:
        status: Automatic, needs approval, or blocked.
        action: What Friday wants to do, e.g. "Edytuj plik".
        target: The file or the command concerned.
        reason: Why the call has this status.
        tool_name: Name of the tool Friday called.
        tool_input: Arguments of the tool call.
        description: Friday's own explanation, if the tool provides one.
        category: Command category for shell commands, otherwise None.
    """

    status: Status
    action: str
    target: str
    reason: str
    tool_name: str
    tool_input: dict[str, Any] = field(default_factory=dict)
    description: str | None = None
    category: str | None = None

    def message(self) -> str:
        """Return a short, human-readable explanation in Polish."""
        label = "Polecenie" if self.tool_name == COMMAND_TOOL else "Plik"
        lines = [f"Co: {self.action}", f"{label}: {self.target}", f"Dlaczego: {self.reason}"]
        if self.description:
            lines.append(f"Opis od Fridaya: {self.description}")
        lines.append(f"Status: {self.status.value}")
        return "\n".join(lines)


def _forbidden_reason(parts: tuple[str, ...]) -> str | None:
    """Return why a path (given as its components) is in a forbidden zone, or None."""
    lowered = [part.lower() for part in parts if part not in ("", ".")]
    if not lowered:
        return None
    for part in lowered:
        if part in FORBIDDEN_DIRS:
            return f"strefa zabroniona ({part}/)"
        if any(word in part for word in FORBIDDEN_NAME_WORDS):
            return f"strefa zabroniona (nazwa „{part}” wskazuje na sekrety)"
    name = lowered[-1]
    if ENV_FILE.fullmatch(name):
        return "strefa zabroniona (.env)"
    if name.startswith("id_rsa"):
        return "strefa zabroniona (klucz SSH)"
    if any(name.endswith(suffix) for suffix in FORBIDDEN_SUFFIXES):
        return f"strefa zabroniona (plik {PurePath(name).suffix})"
    relative = "/".join(lowered)
    if any(relative.endswith(forbidden) for forbidden in FORBIDDEN_RELATIVE_FILES):
        return "strefa zabroniona (lokalne ustawienia Claude Code)"
    return None


def resolve_in_repo(raw_path: str, repo_root: Path) -> Path | None:
    """Resolve a path from a tool call and return it only if it is inside the repository.

    Relative paths are taken from the repository root; ``..`` and symlinks are
    resolved first, so they cannot escape it.

    Args:
        raw_path: Path from the tool call; empty means the repository root.
        repo_root: The repository root.

    Returns:
        The resolved path, or None if it lies outside the repository.
    """
    root = repo_root.resolve()
    path = Path(raw_path) if raw_path else root
    if not path.is_absolute():
        path = root / path
    resolved = path.resolve()
    if resolved == root or resolved.is_relative_to(root):
        return resolved
    return None


def mentions_forbidden(text: str) -> str | None:
    """Return why a command or pattern names a forbidden file explicitly, or None.

    This is a best-effort check on the words of the text; it cannot see
    through obfuscation, which is why every command also needs approval.
    """
    for token in TOKEN_SPLIT.split(text):
        if not token:
            continue
        reason = _forbidden_reason(tuple(re.split(r"[\\/]", token)))
        if reason:
            return reason
    return None


def classify_command(command: str) -> str:
    """Return the category of a shell command: push, usuwanie, instalacja, commit, testy or inne."""
    lowered = command.lower()
    for category, pattern in COMMAND_CATEGORIES:
        if pattern.search(lowered):
            return category
    return CATEGORY_OTHER


def _check_path(
    tool_name: str, tool_input: dict[str, Any], raw_path: str, action: str, repo_root: Path
) -> Path | Decision:
    """Resolve a path; return a blocking decision if it is outside the repo or forbidden."""
    resolved = resolve_in_repo(raw_path, repo_root)
    target = raw_path or "."
    if resolved is None:
        return Decision(Status.BLOCKED, action, target, "poza repozytorium", tool_name, tool_input)
    reason = _forbidden_reason(resolved.relative_to(repo_root.resolve()).parts)
    if reason:
        return Decision(Status.BLOCKED, action, target, reason, tool_name, tool_input)
    return resolved


def decide(
    tool_name: str, tool_input: dict[str, Any], repo_root: Path, allow_write: bool
) -> Decision:
    """Classify one of Friday's tool calls under the permission policy.

    Args:
        tool_name: Name of the tool Friday wants to use.
        tool_input: Arguments of the tool call.
        repo_root: The repository root.
        allow_write: Whether the user enabled write mode for this run.

    Returns:
        The decision: automatic, needs approval, or blocked, with the reason.
    """
    if tool_name in READ_TOOLS:
        key = "file_path" if tool_name == "Read" else "path"
        raw_path = str(tool_input.get(key, "") or "")
        action = {"Read": "Odczytaj plik", "Glob": "Wyszukaj pliki", "Grep": "Przeszukaj treść plików"}[tool_name]
        checked = _check_path(tool_name, tool_input, raw_path, action, repo_root)
        if isinstance(checked, Decision):
            return checked
        pattern = str(tool_input.get("pattern" if tool_name == "Glob" else "glob", "") or "")
        reason = mentions_forbidden(pattern) if pattern else None
        target = raw_path or "."
        if reason:
            return Decision(Status.BLOCKED, action, f"{target} ({pattern})", reason, tool_name, tool_input)
        return Decision(Status.AUTOMATIC, action, target, "odczyt repozytorium", tool_name, tool_input)

    if tool_name in WRITE_TOOLS:
        raw_path = str(tool_input.get("file_path", "") or "")
        action = "Utwórz lub nadpisz plik" if tool_name == "Write" else "Edytuj plik"
        if not allow_write:
            return Decision(Status.BLOCKED, action, raw_path, "tryb tylko do odczytu", tool_name, tool_input)
        resolved = _check_path(tool_name, tool_input, raw_path, action, repo_root)
        if isinstance(resolved, Decision):
            return resolved
        root = repo_root.resolve()
        for name in AUTO_WRITE_DIRS:
            folder = (root / name).resolve()
            if resolved != folder and resolved.is_relative_to(folder):
                return Decision(
                    Status.AUTOMATIC, action, raw_path, f"zapis w {name}/ w trybie zapisu", tool_name, tool_input
                )
        return Decision(
            Status.NEEDS_APPROVAL, action, raw_path,
            "plik poza tasks/ i notes/ (kod, konfiguracja lub dokumentacja)", tool_name, tool_input,
        )

    if tool_name == COMMAND_TOOL:
        command = str(tool_input.get("command", "") or "")
        description = str(tool_input.get("description", "") or "").strip() or None
        category = classify_command(command)
        action = f"Uruchom polecenie ({category})"

        def blocked(reason: str) -> Decision:
            return Decision(Status.BLOCKED, action, command, reason, tool_name, tool_input, description, category)

        if not allow_write:
            return blocked("tryb tylko do odczytu")
        if category == CATEGORY_PUSH:
            return blocked("Friday nigdy nie wykonuje pusha; push należy do użytkownika lub Jarvisa")
        reason = mentions_forbidden(command)
        if reason:
            return blocked(reason)
        return Decision(
            Status.NEEDS_APPROVAL, action, command, f"polecenie systemowe (kategoria: {category})",
            tool_name, tool_input, description, category,
        )

    return Decision(Status.BLOCKED, f"Użyj narzędzia {tool_name}", tool_name,
                    "narzędzie niedostępne dla Fridaya", tool_name, tool_input)
