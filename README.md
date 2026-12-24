# Repository Bundle Generator

A lightweight, Git-aware Python utility that creates a consolidated text snapshot of a software repository.

It collects selected source files, configuration files, build scripts, and documentation into a single `repo_bundle.txt` file, making repository inspection, code reviews, architectural analysis, and AI-assisted development easier.

## Features

- **Git-aware collection:** Includes tracked and non-ignored untracked files.
- **Filesystem fallback:** Works outside Git repositories.
- **Repository detection:** Automatically identifies the repository root from the current working directory.
- **Directory filtering:** Excludes generated builds, dependencies, caches, and development environments.
- **File filtering:** Includes selected source code, configuration, scripts, and documentation.
- **Secret protection:** Excludes common credential files and sensitive file extensions.
- **Binary detection:** Skips binary files, including files with misleading text extensions.
- **Unicode support:** Handles UTF-8 and BOM-marked UTF-16/UTF-32 text.
- **Size limits:** Enforces per-file and total content limits.
- **Deterministic ordering:** Sorts collected files by repository-relative path.
- **Git metadata:** Records repository name, branch, commit SHA, and generation timestamp.
- **Atomic output:** Replaces the previous bundle without leaving a partially written output file.
- **Zero dependencies:** Uses only the Python standard library.

## Requirements

- Python 3.10 or later.
- Git installed and available in `PATH` for Git-aware collection.

Git is optional. Without Git, the utility automatically falls back to filesystem-based collection.

## Installation

No installation or third-party dependencies are required.

Clone or copy the utility into a convenient location:

```text
Tools/
├── make_bundle.py
└── README.md
```

## Usage

Run the utility from anywhere inside the target repository:

```powershell
python C:\Tools\make_bundle.py
```

The utility automatically discovers the Git repository root and creates:

```text
your-repository/
└── repo_bundle.txt
```

When executed outside a Git repository, it uses the current working directory as its root.

## Configuration

The main configuration is defined at the beginning of `make_bundle.py`.

| Setting | Default | Description |
|---|---:|---|
| `OUTPUT_FILE` | `repo_bundle.txt` | Generated bundle filename |
| `MAX_FILE_SIZE_KB` | `500` | Maximum individual file size |
| `MAX_BUNDLE_SIZE_MB` | `25` | Maximum total included content size |
| `SKIP_DIRS` | Configured set | Directories excluded from collection |
| `SKIP_DIR_PREFIXES` | Configured prefixes | Directory prefixes excluded |
| `SKIP_FILES` | Configured set | Exact filenames excluded |
| `SKIP_PATTERNS` | Configured patterns | Filename patterns excluded |
| `INCLUDE_EXTS` | Configured set | Allowed file extensions |
| `INCLUDE_EXACT_NAMES` | Configured set | Explicitly included filenames |

Modify these settings to suit the repository being inspected.

## Output Structure

The generated bundle contains three main sections.

### 1. Repository Metadata

Records:
- Repository name
- Generation timestamp
- Git branch
- Git commit SHA
- Collection method
- Number of included files

### 2. Repository Structure

Lists all included files using repository-relative paths.

### 3. File Contents

Each file is included with a clearly identifiable delimiter:

```text
========================================================================
FILE: src/example.cpp
========================================================================

#include <iostream>

int main()
{
    return 0;
}
```

The bundle ends with an explicit completion marker.

## Collection Rules

### Git mode

When running inside a Git repository, collection uses:

```bash
git ls-files --cached --others --exclude-standard -z
```

This includes:
- Tracked files.
- Non-ignored untracked files.

Ignored untracked files are excluded.

Tracked files are still considered even if they match `.gitignore`. Explicit bundle exclusions are applied independently.

### Filesystem mode

When Git is unavailable, the utility recursively scans the current working directory.

It skips configured directories and symbolic links.

### File selection

Only configured extensions and exact filenames are included.

Files exceeding the individual size limit, binary files, and unreadable files are skipped.

## Security Considerations

The utility provides basic protection against accidentally including common sensitive files.

It excludes common credential filenames, private-key extensions, and environment files.

However, filename filtering is not a complete security scanner.

It does not guarantee detection of:
- Credentials embedded inside source code.
- API tokens in configuration files.
- Custom secret filenames.
- Sensitive information stored in otherwise valid documentation.

**Always inspect the generated bundle before sharing it outside your organization or repository team.**

## Limitations

- The output is a text snapshot, not a complete repository archive.
- Only configured file types are collected.
- Git submodule contents are not recursively bundled.
- Files exceeding configured size limits are omitted.
- The total content limit does not include all bundle metadata and formatting overhead.
- Filesystem fallback does not interpret `.gitignore`.
- Concurrent repository modifications during collection may result in a snapshot containing files from different moments.

## Example Output

```text
=======================================================
Repository Bundle Generated Successfully
=======================================================
Repository : ExampleProject
Branch     : main
Commit     : abc123...
Source     : Git (tracked + non-ignored untracked)
Included   : 125
Binary     : 3
Unreadable : 0
Oversized  : 2
Total limit: 0
Output     : repo_bundle.txt
Size       : 842.5 KB
=======================================================
```

## Design Philosophy

The utility deliberately prioritizes simplicity and portability.

It is intended to remain:
- Lightweight.
- Dependency-free.
- Easy to configure.
- Reusable across repositories.
- Suitable for source-code inspection and AI-assisted development.

It is not intended to replace Git, build systems, backup utilities, or security scanners.

---

**Language:** Python  
**Dependencies:** Python Standard Library only  
**Output:** `repo_bundle.txt`
