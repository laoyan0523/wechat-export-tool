"""Offline checks for a release made in a workspace with private data."""

import io
import json
import tempfile
import unittest
import uuid
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import demo
import library
from settings import ROOT, Settings, settings
from tools.package_source import PROJECT, SOURCE_FILES, package, source_file


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_profiles_do_not_overwrite(self):
        profile = Settings(self.root)
        profile.initialize("  纸舟  ")
        first = profile.config
        with self.assertRaises(ValueError):
            profile.initialize("换名")
        profile.select("second-1")
        with self.assertRaises(ValueError):
            profile.read_account()
        profile.initialize("纸鸢")
        self.assertNotEqual(first, profile.config)
        profile.select("main")
        profile.read_account()
        self.assertEqual(profile.account, "纸舟")
        self.assertEqual(set(json.loads(first.read_text())), {"account"})

    def test_invalid_account_and_alias(self):
        profile = Settings(self.root)
        for alias in ("demo", "", "..", "../main", "/tmp", "a/b", "A", "x" * 41):
            with self.subTest(alias=alias), self.assertRaises(ValueError):
                profile.select(alias)
        for name in ("", "  ", "a\nb", "\x00"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                profile.initialize(name)
        self.assertFalse(profile.config.exists())

    def test_demo_runs_offline_and_isolated(self):
        with patch.dict(settings.__dict__, root=self.root), redirect_stdout(io.StringIO()):
            settings.select("main")
            settings.initialize("测试部")
            before = settings.config.read_bytes()
            main_config = settings.config
            settings.select("main", demo=True)
            with patch("wechat.Ego.run", side_effect=AssertionError("unexpected browser call")):
                for _ in range(2):
                    self.assertEqual(demo.run(), 0)
            self.assertEqual(before, main_config.read_bytes())
            self.assertFalse((self.root / "exports" / "main").exists())
            with ZipFile(self.root / "exports" / "demo.zip") as z:
                self.assertIn("涟漪", z.read("demo/index.html").decode())
                self.assertIn("无法查看", z.read("demo/gaps.csv").decode())
                self.assertEqual(sum(f.endswith("/article.html") for f in z.namelist()), 2)
                self.assertFalse(any("config.json" in f for f in z.namelist()))
            image = next(settings.archive.rglob("figure-01.svg"))
            image.write_bytes(b"broken")
            with self.assertRaises(ValueError):
                library.verify()

    def test_archive_rejects_unsafe_paths(self):
        folder = self.root / "articles"
        folder.mkdir()
        private = self.root / "other.md"
        private.write_text("private")
        (folder / "linked.md").symlink_to(private)
        for path in ("../other.md", str(private), "linked.md"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                library.archive_file(folder, path)

    def test_source_bundle_allowlist_and_reproducibility(self):
        for name in SOURCE_FILES:
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source_file(ROOT, name))
        marker = uuid.uuid4().hex.encode()
        for name in (
            ".archive/main/config.json",
            ".env",
            "exports/main/index.html",
            "tests/session.json",
            "browser/recording.js",
            "backup.zip",
            ".git/config",
        ):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(marker)
        result = package(self.root)
        with ZipFile(result) as z:
            self.assertEqual(set(z.namelist()), {PROJECT + "/" + name for name in SOURCE_FILES})
            self.assertTrue(z.getinfo(PROJECT + "/wechat").external_attr >> 16 & 0o100)
            for name in z.namelist():
                self.assertNotIn(marker, z.read(name))
        self.assertEqual(result.read_bytes(), package(self.root).read_bytes())

    def test_source_rejects_secrets_and_links(self):
        private = self.root / "local.md"
        private.write_text("access_token=" + "abcdef123456")
        (self.root / "README.md").symlink_to(private)
        with self.assertRaises(ValueError):
            source_file(self.root, "local.md")
        private.write_text("innocent")
        with self.assertRaises(ValueError):
            source_file(self.root, "README.md")
