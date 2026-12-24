"""Unit tests for make_bundle filtering, decoding and output safety."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import make_bundle as mb


class FilterTests(unittest.TestCase):
    def test_build_directories_case_insensitively(self):
        self.assertTrue(mb.should_skip_dir("build"))
        self.assertTrue(mb.should_skip_dir("Build-Release"))
        self.assertTrue(mb.should_skip_dir("CMAKE-BUILD-debug"))
        self.assertFalse(mb.should_skip_dir("build_tools"))

    def test_extension_and_exact_name_allowlist(self):
        self.assertTrue(mb.should_include_file(Path("module.rs")))
        self.assertTrue(mb.should_include_file(Path("module.ts")))
        self.assertTrue(mb.should_include_file(Path("CMakeLists.txt")))
        for name in ("LICENSE", "NOTICE", "COPYING", "AUTHORS"):
            with self.subTest(name=name):
                self.assertTrue(mb.should_include_file(Path(name)))
        self.assertFalse(mb.should_include_file(Path("notes.bin")))

    def test_sensitive_files_are_excluded(self):
        for name in (
            ".env", ".env.local", "credentials.json",
            "id_rsa", "server.pem", "appsettings.json",
            "appsettings.Production.json",
        ):
            with self.subTest(name=name):
                self.assertFalse(mb.should_include_file(Path(name)))

    def test_same_basename_elsewhere_is_not_self_excluded(self):
        running_script = Path(mb.__file__).resolve()
        self.assertFalse(
            mb.should_include_path(running_script, running_script.parent)
        )

        with tempfile.TemporaryDirectory() as tmp:
            other_script = Path(tmp) / "make_bundle.py"
            other_script.write_text("print('other project')", encoding="utf-8")
            self.assertTrue(mb.should_include_path(other_script, Path(tmp)))

            generated_exe = Path(tmp) / "make_bundle.exe"
            self.assertFalse(mb.should_include_path(generated_exe, Path(tmp)))

    def test_directory_and_file_filters_apply_in_git_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "src" / "module.py"
            build_file = root / "Build" / "generated.py"
            secret = root / ".env"
            source.parent.mkdir()
            build_file.parent.mkdir()
            source.write_text("print('ok')", encoding="utf-8")
            build_file.write_text("generated", encoding="utf-8")
            secret.write_text("secret", encoding="utf-8")

            with mock.patch.object(
                mb, "collect_git_files",
                return_value=[source, build_file, secret],
            ):
                excluded = []
                files, source_mode = mb.collect_files(root, excluded)

            self.assertEqual(source_mode, "Git (tracked + non-ignored untracked)")
            self.assertEqual(files, [source])
            self.assertEqual(excluded, [".env", "Build/generated.py"])

    def test_directory_filter_applies_to_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(
                mb.should_include_path(root / "Build-Release" / "module.py", root)
            )
            self.assertTrue(
                mb.should_include_path(root / "src" / "module.py", root)
            )

    def test_exclusions_are_reported_in_filesystem_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            included = root / "module.py"
            secret = root / ".env"
            unsupported = root / "notes.bin"
            included.write_text("print('ok')", encoding="utf-8")
            secret.write_text("secret", encoding="utf-8")
            unsupported.write_bytes(b"binary")

            with mock.patch.object(mb, "collect_git_files", return_value=None), \
                 mock.patch.object(
                     mb, "collect_filesystem_files",
                     return_value=[included, secret, unsupported],
                 ):
                excluded = []
                files, source = mb.collect_files(root, excluded)

            self.assertEqual(source, "Filesystem fallback")
            self.assertEqual(files, [included])
            self.assertEqual(excluded, [".env", "notes.bin"])


class EncodingTests(unittest.TestCase):
    def test_utf8_bom(self):
        self.assertEqual(mb.decode_text(b"\xef\xbb\xbfhello"), "hello")

    def test_utf16_little_and_big_endian(self):
        little = "hello".encode("utf-16")
        big = b"\xfe\xff" + "hello".encode("utf-16-be")
        self.assertEqual(mb.decode_text(little), "hello")
        self.assertEqual(mb.decode_text(big), "hello")
        self.assertFalse(mb.is_binary(little))
        self.assertFalse(mb.is_binary(big))

    def test_utf32_little_and_big_endian(self):
        little = "hello".encode("utf-32")
        big = b"\x00\x00\xfe\xff" + "hello".encode("utf-32-be")
        self.assertEqual(mb.decode_text(little), "hello")
        self.assertEqual(mb.decode_text(big), "hello")
        self.assertFalse(mb.is_binary(little))
        self.assertFalse(mb.is_binary(big))

    def test_binary_detection(self):
        self.assertTrue(mb.is_binary(b"\x00\x01\x02\x03"))
        self.assertFalse(mb.is_binary(b"plain text\nwith lines\t"))

    def test_mixed_line_endings_are_normalized(self):
        self.assertEqual(mb.decode_text(b"first\r\nsecond\rthird\n"), "first\nsecond\nthird\n")


class ReadingAndOutputTests(unittest.TestCase):
    def test_read_text_file_and_size_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "small.txt"
            path.write_text("hello", encoding="utf-8")

            content, status = mb.read_text_file(path, 100)
            self.assertEqual((content, status), ("hello", "included"))

            content, status = mb.read_text_file(path, 2)
            self.assertIsNone(content)
            self.assertEqual(status, "oversized")

    def test_total_content_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "module.py"
            path.write_text("print('hello')", encoding="utf-8")

            with mock.patch.object(mb, "MAX_BUNDLE_SIZE_MB", 0):
                prepared, stats = mb.prepare_files([path], root)

            self.assertEqual(prepared, [])
            self.assertEqual(stats["total_limit"], 1)
            self.assertEqual(stats["included"], 0)

    def test_bundle_is_written_with_completion_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / mb.OUTPUT_FILE
            files = [("module.py", "print('hello')\n")]
            stats = {"included": 1}

            mb.write_bundle(
                root=root,
                output_path=output,
                metadata={"branch": "main", "commit": "abc123"},
                source="Filesystem fallback",
                files=files,
                stats=stats,
            )

            content = output.read_text(encoding="utf-8")
            self.assertIn("=== FILE RECORD ===", content)
            self.assertIn("CONTENT_BYTES:", content)
            self.assertIn("print('hello')", content)
            self.assertTrue(
                content.rstrip().endswith("=== END OF REPOSITORY BUNDLE ===")
            )
            self.assertEqual([p.name for p in root.iterdir()], [mb.OUTPUT_FILE])

    def test_length_prefixed_framing_survives_delimiter_collisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / mb.OUTPUT_FILE
            payload = (
                "before\n"
                "========================================================================\n"
                "FILE: src/example.cpp\n"
                "=== FILE RECORD ===\n"
                "=== END OF REPOSITORY BUNDLE ===\n"
                "after"
            )
            path = "src/example.cpp"
            mb.write_bundle(
                root=root,
                output_path=output,
                metadata={"branch": "main", "commit": "abc123"},
                source="Filesystem fallback",
                files=[(path, payload)],
                stats={"included": 1},
            )

            raw = output.read_bytes()
            marker = b"=== FILE RECORD ===\n"
            start = raw.index(marker) + len(marker)
            path_header_end = raw.index(b"\n", start)
            content_header_end = raw.index(b"\n", path_header_end + 1)
            path_length = int(raw[start:path_header_end].split(b": ", 1)[1])
            content_length = int(raw[path_header_end + 1:content_header_end].split(b": ", 1)[1])
            payload_start = content_header_end + 1
            actual_path = raw[payload_start:payload_start + path_length]
            separator_index = payload_start + path_length
            content_start = separator_index + 1
            actual_content = raw[content_start:content_start + content_length]

            self.assertEqual(actual_path, path.encode("utf-8"))
            self.assertEqual(raw[separator_index:content_start], b"\n")
            self.assertEqual(actual_content, payload.encode("utf-8"))
            self.assertEqual(raw[content_start + content_length:content_start + content_length + 1], b"\n")


if __name__ == "__main__":
    unittest.main()
