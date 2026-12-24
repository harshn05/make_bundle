# Repository Bundle Generator

A lightweight, Git-aware Python utility that creates a consolidated text snapshot of a software repository.

It collects selected source files, configuration files, build scripts, and documentation into a single `repo_bundle.txt` file, making repository inspection, code reviews, architectural analysis, and AI-assisted development easier.

## Features

- **Git-aware collection:** Includes tracked files and non-ignored untracked files.
- **Filesystem fallback:** Works outside Git repositories, using the current working directory.
- **Repository-root detection:** Finds the Git repository root when run from inside a repository.
- **Directory filtering:** Excludes generated builds, dependencies, caches, and development environments in both collection modes.
- **File filtering:** Includes selected source code, configuration, scripts, and documentation.
- **Secret-oriented exclusions:** Skips common credential filenames, application settings JSON files, and sensitive filename patterns.
- **Binary detection:** Skips binary files, including files with misleading text extensions.
- **Unicode decoding:** Supports UTF-8 and BOM-marked UTF-16/UTF-32 (little-endian and big-endian).
- **Per-file limit:** Skips files larger than the configured individual size limit.
- **Total content limit:** Enforces a maximum on the combined UTF-8 encoded content of included files.
- **Change detection:** Reports files whose size or modification timestamp changes while they are being read.
- **Unambiguous framing:** Uses UTF-8 byte lengths for each file path and content payload, so content cannot collide with record markers.
- **Line-ending normalization:** Converts CRLF and CR line endings to LF after decoding.
- **Deterministic ordering:** Sorts collected files by repository-relative path.
- **Git metadata:** Records repository name, branch, commit SHA, and generation timestamp when available.
- **Atomic output:** Writes to a temporary file and replaces the destination only after successful completion.
- **Single-pass file reads:** Reads each candidate file once for classification and decoding.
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

The utility discovers the Git repository root and creates:

```text
your-repository/
└── repo_bundle.txt
```

When executed outside a Git repository, it uses the current working directory as its root.

## Build a Standalone Windows Executable

A Windows batch script is provided to package the utility into a single executable using PyInstaller.

Run from the repository directory:

```cmd
build_exe.cmd
```

The script:

1. Creates an isolated `.venv-pyinstaller` build environment.
2. Installs or updates PyInstaller in that environment.
3. Builds a one-file console executable.
4. Places the result at:

```text
dist/
└── make_bundle.exe
```

No third-party Python packages are required by the application itself. PyInstaller is needed only when building the executable. The build environment and generated files are excluded through `.gitignore`.

You can copy `dist\\make_bundle.exe` into any target repository and run it from there. The executable uses the current working directory to locate the target repository. Git must be installed and available in `PATH` for Git-aware collection; otherwise, filesystem fallback is used.

The provided build script targets Windows. Build the executable on Windows for Windows.

### Automated GitHub Release

Pushing a version tag matching `v*` triggers the GitHub Actions release workflow:

1. Validates that the tag matches the application version.
2. Runs the unit test suite.
3. Builds `make_bundle.exe` on a Windows runner.
4. Runs a smoke test against a temporary sample repository.
5. Publishes a GitHub release and attaches `make_bundle.exe`.

To publish a release manually from a local clone:

```bash
git tag -a v1.2.1 -m "make_bundle 1.2.1"
git push origin v1.2.1
```

The release is published only after the unit tests, Windows build, and smoke test pass.

## Configuration

The main configuration is defined at the beginning of `make_bundle.py`.

| Setting | Default | Description |
|---|---:|---|
| `OUTPUT_FILE` | `repo_bundle.txt` | Generated bundle filename |
| `MAX_FILE_SIZE_KB` | `500` | Maximum individual file size |
| `MAX_BUNDLE_SIZE_MB` | `25` | Maximum combined included file-content size |
| `SKIP_DIRS` | Configured set | Directories excluded from collection |
| `SKIP_DIR_PREFIXES` | Configured prefixes | Directory prefixes excluded |
| `SKIP_FILES` | Configured set | Exact filenames excluded |
| `SKIP_EXACT_NAMES` | Configured set | Exact sensitive filenames excluded |
| `SKIP_PATTERNS` | Configured patterns | Filename patterns excluded |
| `INCLUDE_EXTS` | Configured set | Allowed file extensions |
| `INCLUDE_EXACT_NAMES` | Configured set | Explicitly included filenames |

Modify these settings to suit the repository being inspected. Filename and directory exclusions are applied case-insensitively.

## Output Structure

The generated bundle contains three main sections.

### 1. Repository Metadata

Records available metadata, including:

- Repository name.
- Generation timestamp (UTC).
- Git branch and commit SHA, when available.
- Collection method.
- Collection statistics.

### 2. Repository Structure

Lists included files using repository-relative paths.

### 3. File Contents

Each included file is stored as a length-prefixed record. The record header declares the UTF-8 byte lengths of the relative path and content. The path payload is followed by a single LF separator, then the content payload. A reader consumes the declared path byte count, checks and consumes the separator, and then consumes exactly the declared content byte count. This keeps the path and content visually distinct without relying on content delimiters.

```text
=== FILE RECORD ===
PATH_BYTES: 4
CONTENT_BYTES: 2
a.py
x

```

The path payload is exactly 4 UTF-8 bytes (`a.py`), followed by one LF separator byte. The content payload is exactly 2 UTF-8 bytes (`x\\n`). A reader consumes the path byte count, the separator, and then the content byte count before looking for the next record.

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

Ignored untracked files are excluded by Git. Tracked files are still considered even if they match `.gitignore`; the utility's own exclusions and include rules are applied separately.

Configured directory exclusions are also applied to Git-discovered paths, not just filesystem traversal.

### Filesystem mode

When Git is unavailable or the current directory is not inside a Git repository, the utility recursively scans the current working directory.

It skips configured directories, excluded paths, and symbolic links. Filesystem mode does not interpret Git ignore rules.

### File selection and reading

Only configured extensions and exact filenames are included.

For each candidate file, the utility:

1. Opens the file and checks that it is a regular file.
2. Checks the individual size limit.
3. Reads the file once, with a bounded read.
4. Detects binary content.
5. Decodes supported text encodings.
6. Normalizes CRLF and CR line endings to LF.
7. Checks whether the observed file size or modification timestamp changed during the read.

BOM-marked UTF-8, UTF-16 LE/BE, and UTF-32 LE/BE are supported. UTF-16/UTF-32 text without a byte-order mark is not guaranteed to be detected correctly.

A file whose size or modification timestamp changes while being read is reported as changed and is not included. A same-size modification that does not produce a detectable timestamp change may still go unnoticed.

### Size limits

The individual file limit is checked against the file's byte size.

The total content limit is measured using the UTF-8 encoded size of decoded file contents. It does **not** include repository metadata, file delimiters, tree listings, or other formatting overhead, so the final bundle can be slightly larger than this configured limit.

Files that do not fit within the remaining content budget are skipped. Smaller subsequent files may still be included.

## Security Considerations

The utility provides basic protection against accidentally including common sensitive files.

It excludes common credential filenames, environment files, application settings JSON files, private-key extensions, and configured secret-related filename patterns. Common extensionless metadata files such as `LICENSE`, `NOTICE`, `COPYING`, and `AUTHORS` are explicitly included. Only the generated root-level `make_bundle.exe` is excluded; executable files are not excluded by extension.

However, filename filtering is not a complete security scanner. It does not guarantee detection of:

- Credentials embedded inside source code.
- API tokens in configuration files.
- Custom secret filenames.
- Sensitive information stored in otherwise valid documentation.

**Always inspect the generated bundle before sharing it outside your organization or repository team.**

## Output Safety

The output is written to a temporary file in the destination directory. After the write completes successfully, the temporary file is flushed and replaced into the destination using an atomic rename operation.

This prevents a failed write from leaving a partially written bundle at the destination. It does not make the collected repository contents a transactional snapshot: files may still change between individual reads.

## Limitations

- The output is a text snapshot, not a complete repository archive.
- Only configured file types are collected.
- Git submodule contents are not recursively bundled.
- Files exceeding configured size limits are omitted.
- The total content limit does not include all bundle metadata and formatting overhead.
- Filesystem fallback does not interpret `.gitignore`.
- Secret filtering is based on filenames and patterns, not content scanning.
- BOM-less UTF-16/UTF-32 is not guaranteed to be recognized.
- Concurrent repository modifications can result in a bundle containing files from different moments.
- Same-size file modifications that do not produce a detectable modification-timestamp change may go unnoticed.
- Line-ending normalization means the bundle preserves decoded text, not original newline bytes.

## Example Output

The exact report fields depend on the current implementation. A typical run reports:

```text
=======================================================
Repository Bundle Generator v1.2.1
=======================================================
Repository : ExampleProject
Branch     : main
Commit     : abc123...
Source     : Git (tracked + non-ignored untracked)
Included   : 125
Binary     : 3
Unreadable : 0
Oversized  : 2
Changed    : 0
Total limit: 0
Excluded   : 12
Output     : repo_bundle.txt
Size       : 842.5 KB
=======================================================
```

## Versioning

The project starts its public version history at **1.0.0**.

It follows semantic versioning:

- **MAJOR**: Incompatible changes to usage, configuration, or output behaviour.
- **MINOR**: Backward-compatible features.
- **PATCH**: Backward-compatible fixes and small improvements.

## Tests

```bash
python -m unittest -v
```

## License

MIT. See `LICENSE`.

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

**Version:** 1.2.1  
**Language:** Python  
**Dependencies:** Python Standard Library only  
**Output:** `repo_bundle.txt`
