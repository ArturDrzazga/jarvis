"""Friday's permission policy: what runs automatically, what needs approval, what is blocked.

Zones (Friday's profile):
- automatic: reading the repository; in write mode also creating and editing
  files inside tasks/ and notes/;
- needs approval (write mode only): creating or editing any other file in the
  repository (code, configuration, documentation) and every shell command;
- blocked: anything outside the repository, secrets (.env, keys, tokens,
  passwords, .git/, .ssh/ ...), any git push, and every write or command in
  read-only mode.

Jarvis's profile also covers <vault>/Jarvis/ (see jarvis_profile). The policy
only decides; jarvis.agent enforces the decision for each tool call.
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
VAULT_JARVIS_FOLDER = "Jarvis"
VAULT_DIARY_FOLDER = "Dziennik"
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
        description: The agent's own explanation, if the tool provides one.
        category: Command category for shell commands, otherwise None.
        agent_genitive: The agent's name after "od", e.g. "Fridaya".
    """

    status: Status
    action: str
    target: str
    reason: str
    tool_name: str
    tool_input: dict[str, Any] = field(default_factory=dict)
    description: str | None = None
    category: str | None = None
    agent_genitive: str = "Fridaya"

    def message(self) -> str:
        """Return a short, human-readable explanation in Polish."""
        label = "Polecenie" if self.tool_name == COMMAND_TOOL else "Plik"
        lines = [f"Co: {self.action}", f"{label}: {self.target}", f"Dlaczego: {self.reason}"]
        if self.description:
            lines.append(f"Opis od {self.agent_genitive}: {self.description}")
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


@dataclass(frozen=True)
class Profile:
    """One agent's permission zones.

    Attributes:
        agent: Display name used in messages, e.g. "Friday".
        agent_genitive: The name after "dla"/"od", e.g. "Fridaya".
        roots: Folders the agent may touch; relative paths start at the first
            (the repository).
        auto_dirs: Folders where writes are automatic when auto_writes is on.
        manual_dirs: Folders inside auto_dirs where every write still needs approval.
        zones_label: How the automatic zones are named in messages.
        writes_enabled: Whether Write, Edit and Bash may be used at all.
        auto_writes: Whether writes in auto_dirs skip the approval.
        trusted_tools: The agent's own tools, allowed automatically
            (e.g. Jarvis's MCP tools).
    """

    agent: str
    agent_genitive: str
    roots: tuple[Path, ...]
    auto_dirs: tuple[Path, ...] = ()
    manual_dirs: tuple[Path, ...] = ()
    zones_label: str = "tasks/ i notes/"
    writes_enabled: bool = False
    auto_writes: bool = False
    trusted_tools: tuple[str, ...] = ()


def friday_profile(repo_root: Path, allow_write: bool) -> Profile:
    """Return Friday's profile: the repository only; tasks/ and notes/ automatic in write mode.

    Args:
        repo_root: The repository root.
        allow_write: Whether the user enabled write mode for this run.
    """
    root = repo_root.resolve()
    return Profile(
        agent="Friday",
        agent_genitive="Fridaya",
        roots=(root,),
        auto_dirs=tuple(root / name for name in AUTO_WRITE_DIRS),
        writes_enabled=allow_write,
        auto_writes=allow_write,
    )


def jarvis_profile(
    repo_root: Path, vault: Path | None, auto_writes: bool, trusted_tools: tuple[str, ...] = ()
) -> Profile:
    """Return Jarvis's profile: the repository and <vault>/Jarvis/.

    Writes and commands are always possible after approval. With ``auto_writes``
    (the user's "t" at the start of the session) writes in tasks/, notes/ and
    <vault>/Jarvis/ are automatic, except <vault>/Jarvis/Dziennik/, where every
    write needs approval. Without a vault only the repository is available.

    Args:
        repo_root: The repository root.
        vault: The Obsidian vault root, or None if it is not configured.
        auto_writes: Whether the user enabled automatic writes for this session.
        trusted_tools: Jarvis's own tools, allowed automatically.
    """
    root = repo_root.resolve()
    roots = [root]
    auto_dirs = [root / name for name in AUTO_WRITE_DIRS]
    manual_dirs: list[Path] = []
    zones_label = "tasks/ i notes/"
    if vault is not None:
        jarvis_dir = (vault / VAULT_JARVIS_FOLDER).resolve()
        roots.append(jarvis_dir)
        auto_dirs.append(jarvis_dir)
        manual_dirs.append(jarvis_dir / VAULT_DIARY_FOLDER)
        zones_label = f"tasks/, notes/ i {VAULT_JARVIS_FOLDER}/ w Obsidianie"
    return Profile(
        agent="Jarvis",
        agent_genitive="Jarvisa",
        roots=tuple(roots),
        auto_dirs=tuple(auto_dirs),
        manual_dirs=tuple(manual_dirs),
        zones_label=zones_label,
        writes_enabled=True,
        auto_writes=auto_writes,
        trusted_tools=trusted_tools,
    )


def _inside(path: Path, folder: Path) -> bool:
    """Return True if path lies strictly inside folder."""
    return path != folder and path.is_relative_to(folder)


def _dir_label(folder: Path, profile: Profile) -> str:
    """Name a zone folder in messages: "tasks/" in the repository, "Jarvis/ w Obsidianie" in the vault."""
    if folder.is_relative_to(profile.roots[0]):
        return f"{folder.relative_to(profile.roots[0]).as_posix()}/"
    return f"{folder.name}/ w Obsidianie"


def _check_path(
    tool_name: str, tool_input: dict[str, Any], raw_path: str, action: str, profile: Profile
) -> Path | Decision:
    """Resolve a path; return a blocking decision if it is outside the profile's roots or forbidden.

    Relative paths start at the repository; ``..`` and symlinks are resolved
    first. Forbidden zones are checked relative to the root holding the path.
    """
    target = raw_path or "."
    path = Path(raw_path) if raw_path else profile.roots[0]
    if not path.is_absolute():
        path = profile.roots[0] / path
    resolved = path.resolve()
    root = next((r for r in profile.roots if resolved == r or resolved.is_relative_to(r)), None)
    if root is None:
        reason = "poza repozytorium" if len(profile.roots) == 1 else "poza dozwolonym obszarem"
        return Decision(Status.BLOCKED, action, target, reason, tool_name, tool_input,
                        agent_genitive=profile.agent_genitive)
    reason = _forbidden_reason(resolved.relative_to(root).parts)
    if reason:
        return Decision(Status.BLOCKED, action, target, reason, tool_name, tool_input,
                        agent_genitive=profile.agent_genitive)
    return resolved


def decide_for(tool_name: str, tool_input: dict[str, Any], profile: Profile) -> Decision:
    """Classify one tool call of an agent under its permission profile.

    Args:
        tool_name: Name of the tool the agent wants to use.
        tool_input: Arguments of the tool call.
        profile: The agent's permission zones.

    Returns:
        The decision: automatic, needs approval, or blocked, with the reason.
    """
    genitive = profile.agent_genitive

    def verdict(status: Status, action: str, target: str, reason: str, **extra: Any) -> Decision:
        return Decision(status, action, target, reason, tool_name, tool_input,
                        agent_genitive=genitive, **extra)

    if tool_name in profile.trusted_tools:
        return verdict(Status.AUTOMATIC, f"Użyj narzędzia {tool_name}", tool_name,
                       f"własne narzędzie {genitive}")

    if tool_name in READ_TOOLS:
        key = "file_path" if tool_name == "Read" else "path"
        raw_path = str(tool_input.get(key, "") or "")
        action = {"Read": "Odczytaj plik", "Glob": "Wyszukaj pliki", "Grep": "Przeszukaj treść plików"}[tool_name]
        checked = _check_path(tool_name, tool_input, raw_path, action, profile)
        if isinstance(checked, Decision):
            return checked
        pattern = str(tool_input.get("pattern" if tool_name == "Glob" else "glob", "") or "")
        reason = mentions_forbidden(pattern) if pattern else None
        target = raw_path or "."
        if reason:
            return verdict(Status.BLOCKED, action, f"{target} ({pattern})", reason)
        return verdict(Status.AUTOMATIC, action, target, "odczyt repozytorium")

    if tool_name in WRITE_TOOLS:
        raw_path = str(tool_input.get("file_path", "") or "")
        action = "Utwórz lub nadpisz plik" if tool_name == "Write" else "Edytuj plik"
        if not profile.writes_enabled:
            return verdict(Status.BLOCKED, action, raw_path, "tryb tylko do odczytu")
        resolved = _check_path(tool_name, tool_input, raw_path, action, profile)
        if isinstance(resolved, Decision):
            return resolved
        for folder in profile.manual_dirs:
            if resolved == folder or _inside(resolved, folder):
                label = f"{VAULT_JARVIS_FOLDER}/{folder.name}/"
                return verdict(Status.NEEDS_APPROVAL, action, raw_path, f"zapis w {label} wymaga zatwierdzenia")
        if not profile.auto_writes:
            return verdict(Status.NEEDS_APPROVAL, action, raw_path, "automatyczny zapis wyłączony w tej sesji")
        for folder in profile.auto_dirs:
            if _inside(resolved, folder):
                return verdict(Status.AUTOMATIC, action, raw_path,
                               f"zapis w {_dir_label(folder, profile)} w trybie zapisu")
        return verdict(Status.NEEDS_APPROVAL, action, raw_path,
                       f"plik poza {profile.zones_label} (kod, konfiguracja lub dokumentacja)")

    if tool_name == COMMAND_TOOL:
        command = str(tool_input.get("command", "") or "")
        description = str(tool_input.get("description", "") or "").strip() or None
        category = classify_command(command)
        action = f"Uruchom polecenie ({category})"

        def blocked(reason: str) -> Decision:
            return verdict(Status.BLOCKED, action, command, reason, description=description, category=category)

        if not profile.writes_enabled:
            return blocked("tryb tylko do odczytu")
        if category == CATEGORY_PUSH:
            return blocked(f"{profile.agent} nigdy nie wykonuje pusha; push wykonuje wyłącznie użytkownik")
        reason = mentions_forbidden(command)
        if reason:
            return blocked(reason)
        return verdict(Status.NEEDS_APPROVAL, action, command, f"polecenie systemowe (kategoria: {category})",
                       description=description, category=category)

    return verdict(Status.BLOCKED, f"Użyj narzędzia {tool_name}", tool_name, f"narzędzie niedostępne dla {genitive}")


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
    return decide_for(tool_name, tool_input, friday_profile(repo_root, allow_write))
