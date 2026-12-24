
#!/usr/bin/env python3
"""
Repository Bundle Generator
Version: 2.1.0

Creates a deterministic, Git-aware, text-only repository snapshot.

Features:
- Git tracked + non-ignored untracked files
- Filesystem fallback outside Git repositories
- Directory and filename exclusions
- Secret filename protection
- Binary detection
- UTF-8 / UTF-16 BOM support
- Per-file and total content size limits
- Git branch and commit metadata
- Atomic output replacement
- No third-party dependencies
"""

from __future__ import annotations

import fnmatch
import os
import subprocess
import tempfile

from datetime import datetime, timezone
from pathlib import Path


# ============================================================
# CONFIGURATION
# ============================================================

OUTPUT_FILE = "repo_bundle.txt"

MAX_FILE_SIZE_KB = 500
MAX_BUNDLE_SIZE_MB = 25

SKIP_DIRS = {
    ".git", ".vs", ".vscode", ".idea",
    "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".tox",
    ".venv", "venv", "env",
    "bin", "obj", "out", "packages",
    "node_modules", "dist", "target",
    "coverage", ".coverage",
}

SKIP_DIR_PREFIXES = (
    "build",
    "cmake-build-",
)

SKIP_FILES = {
    OUTPUT_FILE,
    ".DS_Store",
    "Thumbs.db",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
}

SKIP_EXACT_NAMES = {
    ".env",
    "credentials",
    "credentials.json",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
    "id_rsa",
    "id_ed25519",
}

SKIP_PATTERNS = (
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.keystore",
    "*.jks",
    "*.secret",
    "*.secrets",
)

INCLUDE_EXTS = {
    # C / C++
    ".c", ".cpp", ".cc", ".cxx",
    ".h", ".hpp", ".hh", ".hxx", ".inl",

    # C# / .NET / Avalonia
    ".cs", ".axaml", ".xaml",
    ".csproj", ".sln", ".slnx", ".slnf",
    ".props", ".targets",

    # Python / Cython
    ".py", ".pyx", ".pxd", ".pyi",

    # Build / Configuration
    ".cmake", ".json", ".yaml", ".yml",
    ".toml", ".xml", ".kdl", ".ini",
    ".cfg", ".conf",

    # Scripts
    ".bat", ".cmd", ".ps1", ".sh",

    # Documentation
    ".md", ".txt", ".rst",

    # Other
    ".editorconfig",
}

INCLUDE_EXACT_NAMES = {
    "CMakeLists.txt",
    "Makefile",
    "Dockerfile",
    ".gitignore",
    ".gitattributes",
    ".gitmodules",
    ".editorconfig",
    "global.json",
    "NuGet.config",
    "Directory.Build.props",
    "Directory.Build.targets",
}


# ============================================================
# GIT UTILITIES
# ============================================================

def run_git(root: Path, *args: str) -> str | None:
    """Run Git and return decoded stdout."""
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            check=True,
            timeout=15,
        )
        return result.stdout.decode(
            "utf-8", errors="replace"
        ).strip()

    except (OSError, subprocess.SubprocessError):
        return None


def get_repository_root(cwd: Path) -> Path:
    """Resolve the current Git repository root."""
    git_root = run_git(
        cwd,
        "rev-parse",
        "--show-toplevel",
    )

    if git_root:
        return Path(git_root).resolve()

    return cwd.resolve()


def get_git_metadata(root: Path) -> dict:
    """Collect repository metadata."""
    commit = run_git(root, "rev-parse", "HEAD")
    branch = run_git(root, "branch", "--show-current")

    return {
        "commit": commit or "Unavailable",
        "branch": branch or "Detached / Unavailable",
        "is_git": commit is not None,
    }


def collect_git_files(root: Path) -> list[Path] | None:
    """
    Collect tracked and non-ignored untracked files.

    Uses raw bytes and NUL delimiters to preserve unusual
    filenames, including filenames containing newlines.
    """
    try:
        result = subprocess.run(
            [
                "git", "-C", str(root),
                "ls-files",
                "--cached",
                "--others",
                "--exclude-standard",
                "-z",
            ],
            capture_output=True,
            check=True,
            timeout=30,
        )

        return [
            root / Path(os.fsdecode(item))
            for item in result.stdout.split(b"\0")
            if item
        ]

    except (OSError, subprocess.SubprocessError):
        return None


# ============================================================
# FILTERING
# ============================================================

def should_skip_dir(name: str) -> bool:
    return (
        name in SKIP_DIRS
        or name.startswith(SKIP_DIR_PREFIXES)
    )


def should_skip_file(name: str) -> bool:
    lower = name.lower()

    # Dynamic self-exclusion.
    if name == Path(__file__).name:
        return True

    if name in SKIP_FILES:
        return True

    if lower in {n.lower() for n in SKIP_EXACT_NAMES}:
        return True

    return any(
        fnmatch.fnmatchcase(lower, pattern.lower())
        for pattern in SKIP_PATTERNS
    )


def should_include_file(path: Path) -> bool:
    if should_skip_file(path.name):
        return False

    if path.name in INCLUDE_EXACT_NAMES:
        return True

    return path.suffix.lower() in INCLUDE_EXTS


def should_include_path(path: Path, root: Path) -> bool:
    """Apply consistent path exclusions in every collection mode."""
    try:
        relative = path.relative_to(root)
    except ValueError:
        return False

    if any(
        should_skip_dir(part)
        for part in relative.parts[:-1]
    ):
        return False

    return should_include_file(path)


# ============================================================
# BINARY DETECTION AND TEXT DECODING
# ============================================================

UTF16_BOMS = (
    b"\xff\xfe",
    b"\xfe\xff",
)

UTF32_BOMS = (
    b"\xff\xfe\x00\x00",
    b"\x00\x00\xfe\xff",
)


def is_binary(data: bytes) -> bool:
    """Detect binary files while allowing BOM-marked Unicode text."""
    if data.startswith(UTF32_BOMS):
        return False

    if data.startswith(UTF16_BOMS):
        return False

    if b"\x00" in data[:8192]:
        return True

    sample = data[:8192]

    if not sample:
        return False

    control_chars = sum(
        byte < 32 and byte not in (7, 8, 9, 10, 12, 13)
        for byte in sample
    )

    return control_chars / len(sample) > 0.05


def decode_text(data: bytes) -> str:
    """Decode BOM-marked Unicode or standard UTF-8 text."""
    if data.startswith(b"\xff\xfe\x00\x00"):
        return data.decode("utf-32", errors="replace")

    if data.startswith(b"\x00\x00\xfe\xff"):
        return data.decode("utf-32", errors="replace")

    if data.startswith(UTF16_BOMS):
        return data.decode("utf-16", errors="replace")

    return data.decode("utf-8-sig", errors="replace")


def read_text_file(path: Path) -> str | None:
    """Read a file safely and reject binary content."""
    try:
        if path.is_symlink():
            return None

        data = path.read_bytes()

        if len(data) > MAX_FILE_SIZE_KB * 1024:
            return None

        if is_binary(data):
            return None

        return decode_text(data)

    except OSError:
        return None


# ============================================================
# FILE DISCOVERY
# ============================================================

def collect_filesystem_files(root: Path) -> list[Path]:
    """Collect files when Git is unavailable."""
    collected = []

    for current_root, dirs, files in os.walk(
        root,
        followlinks=False,
    ):
        current = Path(current_root)

        dirs[:] = sorted(
            d for d in dirs
            if not should_skip_dir(d)
            and not (current / d).is_symlink()
        )

        for filename in sorted(files):
            path = current / filename

            if path.is_symlink():
                continue

            if should_include_path(path, root):
                collected.append(path)

    return collected


def collect_files(root: Path) -> tuple[list[Path], str]:
    """Collect files using Git or filesystem fallback."""
    git_files = collect_git_files(root)

    if git_files is not None:
        source = "Git (tracked + non-ignored untracked)"
        candidates = git_files
    else:
        source = "Filesystem fallback"
        candidates = collect_filesystem_files(root)

    collected = []

    for path in candidates:
        try:
            if path.is_symlink() or not path.is_file():
                continue

            if not should_include_path(path, root):
                continue

            collected.append(path)

        except OSError:
            continue

    collected.sort(
        key=lambda p: p.relative_to(root).as_posix()
    )

    return collected, source


# ============================================================
# CONTENT PROCESSING
# ============================================================

def prepare_files(
    files: list[Path],
    root: Path,
) -> tuple[list[tuple[str, str]], dict[str, int]]:
    """Read files and enforce size limits."""
    prepared = []

    stats = {
        "included": 0,
        "binary": 0,
        "unreadable": 0,
        "oversized": 0,
        "total_limit": 0,
    }

    max_file_bytes = MAX_FILE_SIZE_KB * 1024
    max_total_bytes = MAX_BUNDLE_SIZE_MB * 1024 * 1024

    total_bytes = 0

    for path in files:
        try:
            if path.is_symlink():
                continue

            data = path.read_bytes()

            if len(data) > max_file_bytes:
                stats["oversized"] += 1
                continue

            if is_binary(data):
                stats["binary"] += 1
                continue

            content = decode_text(data)
            encoded_size = len(content.encode("utf-8"))

            if total_bytes + encoded_size > max_total_bytes:
                stats["total_limit"] += 1
                continue

            relative_path = path.relative_to(root).as_posix()

            prepared.append((relative_path, content))

            total_bytes += encoded_size
            stats["included"] += 1

        except (OSError, ValueError):
            stats["unreadable"] += 1

    return prepared, stats


# ============================================================
# BUNDLE GENERATION
# ============================================================

def build_header(
    root: Path,
    metadata: dict,
    source: str,
    stats: dict,
) -> str:
    timestamp = datetime.now(timezone.utc).isoformat()

    return "\n".join([
        "=" * 72,
        "REPOSITORY BUNDLE",
        "=" * 72,
        f"Repository : {root.name}",
        f"Generated  : {timestamp}",
        f"Branch     : {metadata['branch']}",
        f"Commit     : {metadata['commit']}",
        f"Source     : {source}",
        f"Files      : {stats['included']}",
        "=" * 72,
        "",
    ])


def build_tree(files: list[tuple[str, str]]) -> str:
    lines = ["=== REPOSITORY STRUCTURE ==="]

    for relative_path, _ in files:
        lines.append(f"  {relative_path}")

    return "\n".join(lines) + "\n"


def write_bundle(
    root: Path,
    output_path: Path,
    metadata: dict,
    source: str,
    files: list[tuple[str, str]],
    stats: dict,
) -> None:
    """Write bundle atomically."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=output_path.parent,
            prefix=".repo_bundle_",
            suffix=".tmp",
            delete=False,
        ) as out:

            temp_path = Path(out.name)

            out.write(
                build_header(root, metadata, source, stats)
            )

            out.write(build_tree(files))

            for relative_path, content in files:
                out.write("\n")
                out.write("=" * 72 + "\n")
                out.write(f"FILE: {relative_path}\n")
                out.write("=" * 72 + "\n")

                out.write(content)

                if not content.endswith("\n"):
                    out.write("\n")

            out.write("\n=== END OF REPOSITORY BUNDLE ===\n")

        os.replace(temp_path, output_path)

    except Exception:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        raise


# ============================================================
# MAIN
# ============================================================

def create_bundle() -> None:
    # Always operate on the repository from which the
    # utility was invoked, not the script's own directory.
    cwd = Path.cwd().resolve()
    root = get_repository_root(cwd)

    metadata = get_git_metadata(root)

    files, source = collect_files(root)

    prepared, stats = prepare_files(files, root)

    output_path = root / OUTPUT_FILE

    write_bundle(
        root,
        output_path,
        metadata,
        source,
        prepared,
        stats,
    )

    size_kb = output_path.stat().st_size / 1024

    print()
    print("=" * 55)
    print("Repository Bundle Generated Successfully")
    print("=" * 55)
    print(f"Repository : {root.name}")
    print(f"Root       : {root}")
    print(f"Branch     : {metadata['branch']}")
    print(f"Commit     : {metadata['commit']}")
    print(f"Source     : {source}")
    print(f"Included   : {stats['included']}")
    print(f"Binary     : {stats['binary']}")
    print(f"Unreadable : {stats['unreadable']}")
    print(f"Oversized  : {stats['oversized']}")
    print(f"Total limit: {stats['total_limit']}")
    print(f"Output     : {output_path}")
    print(f"Size       : {size_kb:.1f} KB")
    print("=" * 55)


if __name__ == "__main__":
    try:
        create_bundle()
    except Exception as exc:
        raise SystemExit(
            f"Bundle generation failed: {exc}"
        )
