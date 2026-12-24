
#!/usr/bin/env python3
"""
Repository Bundle Generator
Version: 1.2.1

Creates a Git-aware, text-only repository snapshot.

Features:
- Git tracked + non-ignored untracked files
- Filesystem fallback
- Consistent directory and filename exclusions
- Sensitive filename filtering
- Binary detection
- UTF-8, UTF-16 and UTF-32 BOM support
- Bounded file reading
- Per-file and total content size limits
- Git branch and commit metadata
- Atomic output replacement
- No third-party dependencies
"""

from __future__ import annotations

import fnmatch
import os
import stat
import subprocess
import tempfile

from datetime import datetime, timezone
from pathlib import Path


# ============================================================
# CONFIGURATION
# ============================================================

VERSION = "1.2.1"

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
    "build", ".venv-pyinstaller",
}

SKIP_DIR_PREFIXES = (
    "build-",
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
    ".netrc",
    ".npmrc",
    ".pypirc",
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
    "credentials.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.keystore",
    "*.jks",
    "*.secret",
    "*.secrets",
    "*.token",
    "appsettings*.json",
    "*.pubxml.user",
)

INCLUDE_EXTS = {
    # C / C++
    ".c", ".cpp", ".cc", ".cxx",
    ".h", ".hpp", ".hh", ".hxx", ".inl",

    # C# / .NET / Avalonia
    ".cs", ".axaml", ".xaml",
    ".csproj", ".sln", ".slnx", ".slnf",
    ".props", ".targets",

    # JavaScript / TypeScript / Web
    ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx",
    ".html", ".css", ".scss", ".vue",

    # Other languages
    ".rs", ".go", ".java", ".kt", ".swift", ".sql",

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
    "LICENSE",
    "NOTICE",
    "COPYING",
    "AUTHORS",
}


# ============================================================
# GIT UTILITIES
# ============================================================

def run_git_bytes(
    root: Path,
    *args: str,
    timeout: int = 15,
) -> bytes | None:
    """Execute Git and return raw stdout bytes."""
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            check=True,
            timeout=timeout,
        )
        return result.stdout

    except (OSError, subprocess.SubprocessError):
        return None


def run_git_text(
    root: Path,
    *args: str,
) -> str | None:
    """Execute Git and decode output without stripping meaningful spaces."""
    output = run_git_bytes(root, *args)

    if output is None:
        return None

    return output.decode(
        "utf-8", errors="replace"
    ).rstrip("\r\n")


def get_repository_root(cwd: Path) -> Path:
    """Resolve the current Git repository root."""
    output = run_git_bytes(
        cwd,
        "rev-parse",
        "--show-toplevel",
    )

    if output:
        return Path(
            os.fsdecode(output.rstrip(b"\r\n"))
        ).resolve()

    return cwd.resolve()


def get_git_metadata(root: Path) -> dict:
    """Collect repository metadata."""
    commit = run_git_text(
        root, "rev-parse", "HEAD"
    )

    branch = run_git_text(
        root,
        "symbolic-ref",
        "--quiet",
        "--short",
        "HEAD",
    )

    return {
        "commit": commit or "Unavailable",
        "branch": branch or "Detached / Unavailable",
        "is_git": commit is not None,
    }


def collect_git_files(root: Path) -> list[Path] | None:
    """
    Collect tracked and non-ignored untracked files.

    Raw bytes and NUL delimiters preserve unusual filenames.
    """
    output = run_git_bytes(
        root,
        "ls-files",
        "--cached",
        "--others",
        "--exclude-standard",
        "-z",
        timeout=30,
    )

    if output is None:
        return None

    return [
        root / Path(os.fsdecode(item))
        for item in output.split(b"\0")
        if item
    ]


# ============================================================
# FILTERING
# ============================================================

def should_skip_dir(name: str) -> bool:
    lower = name.lower()

    return (
        lower in {item.lower() for item in SKIP_DIRS}
        or any(
            lower.startswith(prefix.lower())
            for prefix in SKIP_DIR_PREFIXES
        )
    )


def should_skip_file(name: str) -> bool:
    lower = name.lower()

    if lower == OUTPUT_FILE.lower():
        return True

    if lower in {item.lower() for item in SKIP_FILES}:
        return True

    if lower in {item.lower() for item in SKIP_EXACT_NAMES}:
        return True

    return any(
        fnmatch.fnmatchcase(lower, pattern.lower())
        for pattern in SKIP_PATTERNS
    )


def should_include_file(path: Path) -> bool:
    if should_skip_file(path.name):
        return False

    if path.name.lower() in {
        name.lower() for name in INCLUDE_EXACT_NAMES
    }:
        return True

    return path.suffix.lower() in INCLUDE_EXTS


def should_include_path(path: Path, root: Path) -> bool:
    """Apply identical filtering rules in every collection mode."""
    try:
        relative = path.relative_to(root)
    except ValueError:
        return False

    if any(
        should_skip_dir(part)
        for part in relative.parts[:-1]
    ):
        return False

    # Exclude only this running script, not every file sharing its name.
    try:
        current_script = os.path.normcase(os.path.abspath(__file__))
        candidate = os.path.normcase(os.path.abspath(path))
        if candidate == current_script:
            return False
    except OSError:
        return False

    # Exclude only the generated executable at the repository root.
    if relative.as_posix().casefold() == "make_bundle.exe":
        return False

    return should_include_file(path)


# ============================================================
# BINARY DETECTION AND TEXT DECODING
# ============================================================

UTF32_BOMS = (
    b"\xff\xfe\x00\x00",
    b"\x00\x00\xfe\xff",
)

UTF16_BOMS = (
    b"\xff\xfe",
    b"\xfe\xff",
)


def is_binary(data: bytes) -> bool:
    """Detect binary content while allowing BOM-marked Unicode text."""

    # Check UTF-32 before UTF-16 because UTF-32 LE
    # starts with the UTF-16 LE BOM.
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


def normalize_line_endings(text: str) -> str:
    """Normalize CRLF and CR line endings to LF."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def decode_text(data: bytes) -> str:
    """Decode supported text encodings and normalize line endings."""

    if data.startswith(b"\xff\xfe\x00\x00"):
        text = data.decode("utf-32", errors="replace")
    elif data.startswith(b"\x00\x00\xfe\xff"):
        text = data.decode("utf-32", errors="replace")
    elif data.startswith(UTF16_BOMS):
        text = data.decode("utf-16", errors="replace")
    else:
        text = data.decode("utf-8-sig", errors="replace")

    return normalize_line_endings(text)


# ============================================================
# FILE DISCOVERY
# ============================================================

def collect_filesystem_files(root: Path) -> list[Path]:
    """Collect files when Git is unavailable."""
    collected = []

    def handle_walk_error(error: OSError) -> None:
        pass

    for current_root, dirs, files in os.walk(
        root,
        followlinks=False,
        onerror=handle_walk_error,
    ):
        current = Path(current_root)

        dirs[:] = sorted(
            directory
            for directory in dirs
            if not should_skip_dir(directory)
            and not (current / directory).is_symlink()
        )

        for filename in sorted(files):
            path = current / filename

            if path.is_symlink():
                continue

            collected.append(path)

    return collected


def collect_files(
    root: Path,
    excluded: list[str] | None = None,
) -> tuple[list[Path], str]:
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
                if excluded is not None and path.name != OUTPUT_FILE:
                    excluded.append(path.relative_to(root).as_posix())
                continue

            collected.append(path)

        except OSError:
            continue

    if excluded is not None:
        excluded.sort()

    collected.sort(
        key=lambda p: p.relative_to(root).as_posix()
    )

    return collected, source


# ============================================================
# SAFE FILE READING
# ============================================================

def read_text_file(
    path: Path,
    max_bytes: int,
) -> tuple[str | None, str]:
    """
    Read and decode a regular file once.

    Returns:
        (content, status)

    Status values:
        included, binary, oversized, unreadable, changed
    """
    fd = None

    try:
        if path.is_symlink():
            return None, "unreadable"

        flags = os.O_RDONLY
        flags |= getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)

        fd = os.open(path, flags)

        with os.fdopen(fd, "rb") as stream:
            fd = None

            file_stat = os.fstat(stream.fileno())

            if not stat.S_ISREG(file_stat.st_mode):
                return None, "unreadable"

            if file_stat.st_size > max_bytes:
                return None, "oversized"

            data = stream.read(max_bytes + 1)

            if len(data) > max_bytes:
                return None, "oversized"

            # Detect size or timestamp changes while being read.
            after_stat = os.fstat(stream.fileno())
            if (
                len(data) != file_stat.st_size
                or after_stat.st_size != file_stat.st_size
                or after_stat.st_mtime_ns != file_stat.st_mtime_ns
            ):
                return None, "changed"

            if is_binary(data):
                return None, "binary"

            return decode_text(data), "included"

    except OSError:
        return None, "unreadable"

    finally:
        if fd is not None:
            os.close(fd)


# ============================================================
# CONTENT PROCESSING
# ============================================================

def prepare_files(
    files: list[Path],
    root: Path,
) -> tuple[list[tuple[str, str]], dict[str, int]]:
    """Read files once and enforce all content limits."""

    prepared = []

    stats = {
        "included": 0,
        "binary": 0,
        "unreadable": 0,
        "oversized": 0,
        "changed": 0,
        "total_limit": 0,
        "excluded": 0,
    }

    max_file_bytes = MAX_FILE_SIZE_KB * 1024
    max_total_bytes = MAX_BUNDLE_SIZE_MB * 1024 * 1024

    total_bytes = 0

    for path in files:
        content, status = read_text_file(
            path,
            max_file_bytes,
        )

        if status != "included":
            stats[status] += 1
            continue

        assert content is not None

        encoded_size = len(content.encode("utf-8"))

        if total_bytes + encoded_size > max_total_bytes:
            stats["total_limit"] += 1
            continue

        relative_path = path.relative_to(root).as_posix()

        prepared.append((relative_path, content))

        total_bytes += encoded_size
        stats["included"] += 1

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
        f"Version    : {VERSION}",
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
    import json

    lines = ["=== REPOSITORY STRUCTURE ==="]

    for relative_path, _ in files:
        # JSON quoting keeps unusual filenames (including newlines) on one line.
        lines.append("  " + json.dumps(relative_path, ensure_ascii=True))

    return "\n".join(lines) + "\n"


def write_bundle(
    root: Path,
    output_path: Path,
    metadata: dict,
    source: str,
    files: list[tuple[str, str]],
    stats: dict,
    excluded: list[str] | None = None,
) -> None:
    """Write bundle atomically."""

    output_path.parent.mkdir(parents=True, exist_ok=True)

    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=output_path.parent,
            prefix=".repo_bundle_",
            suffix=".tmp",
            delete=False,
        ) as out:

            temp_path = Path(out.name)

            out.write(build_header(root, metadata, source, stats).encode("utf-8"))
            out.write(build_tree(files).encode("utf-8"))

            if excluded:
                import json
                out.write(b"\n=== EXCLUDED BY FILTERS (not bundled) ===\n")
                for name in sorted(excluded):
                    out.write(("  " + json.dumps(name, ensure_ascii=True) + "\n").encode("utf-8"))

            # Each record is framed by byte lengths, not by content delimiters.
            # Payloads may therefore contain any marker or boundary-looking text.
            for relative_path, content in files:
                path_bytes = relative_path.encode("utf-8")
                content_bytes = content.encode("utf-8")
                record_header = (
                    "=== FILE RECORD ===\n"
                    f"PATH_BYTES: {len(path_bytes)}\n"
                    f"CONTENT_BYTES: {len(content_bytes)}\n"
                )
                out.write(record_header.encode("ascii"))
                out.write(path_bytes)
                out.write(b"\n")
                out.write(content_bytes)
                out.write(b"\n")

            out.write(b"\n=== END OF REPOSITORY BUNDLE ===\n")

            out.flush()
            os.fsync(out.fileno())

        os.replace(temp_path, output_path)

    except Exception:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass

        raise


# ============================================================
# MAIN
# ============================================================

def create_bundle() -> None:

    cwd = Path.cwd().resolve()
    root = get_repository_root(cwd)

    output_name = Path(OUTPUT_FILE)

    if output_name.name != OUTPUT_FILE or output_name.is_absolute():
        raise ValueError(
            "OUTPUT_FILE must be a filename, not a path."
        )

    metadata = get_git_metadata(root)

    excluded: list[str] = []
    files, source = collect_files(root, excluded)

    prepared, stats = prepare_files(files, root)
    stats["excluded"] = len(excluded)

    output_path = root / OUTPUT_FILE

    write_bundle(
        root,
        output_path,
        metadata,
        source,
        prepared,
        stats,
        excluded,
    )

    size_kb = output_path.stat().st_size / 1024

    print()
    print("=" * 58)
    print(f"Repository Bundle Generator v{VERSION}")
    print("=" * 58)
    print(f"Repository : {root.name}")
    print(f"Root       : {root}")
    print(f"Branch     : {metadata['branch']}")
    print(f"Commit     : {metadata['commit']}")
    print(f"Source     : {source}")
    print("-" * 58)
    print(f"Included   : {stats['included']}")
    print(f"Binary     : {stats['binary']}")
    print(f"Unreadable : {stats['unreadable']}")
    print(f"Oversized  : {stats['oversized']}")
    print(f"Changed    : {stats['changed']}")
    print(f"Total limit: {stats['total_limit']}")
    print(f"Excluded   : {stats['excluded']}")
    print("-" * 58)
    print(f"Output     : {output_path}")
    print(f"Size       : {size_kb:.1f} KB")
    print("=" * 58)


if __name__ == "__main__":
    try:
        create_bundle()
    except Exception as exc:
        raise SystemExit(
            f"Bundle generation failed: {exc}"
        )
