import hashlib
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import store
from render import clean, public_href, published
from settings import settings
from store import commit_catalog, load, merge, normalize_page, pending, ready, save


def record(tag, title="同一个标题", slot=1, page=1):
    link = f"https://mp.weixin.qq.com/s/{tag}"
    return dict(
        url=link,
        id=store.digest(link),
        kind="article",
        date="2026年01月03日",
        status="已发表",
        title=title,
        slot=slot,
        page=page,
        modified=False,
        group=1,
        idx=1,
    )


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        var = patch.object(settings, "state", Path(tmp.name))
        var.start()
        self.addCleanup(var.stop)

    def capture(self, row):
        path = settings.state / "raw" / row["id"]
        payload = b"original"
        save(
            path / "1" / "page.json",
            dict(
                url=row["url"],
                body="<p>正文</p>",
                entries=[dict(bytes=len(payload), hash=hashlib.sha256(payload).hexdigest())],
            ),
        )
        asset = path / "1" / "0.bin"
        asset.write_bytes(payload)
        save(path / "current.json", dict(rev="1", complete=True))
        return asset

    def test_interrupt_partial_and_restart(self):
        records = [record(str(i)) for i in range(10)]
        for x in records[:5]:
            self.capture(x)
        # A process can die after writing assets but before updating its revision pointer.
        save(settings.state / "raw" / records[5]["id"] / "2" / "page.json", {"body": "partial"})
        jobs = pending(records, verify=True)
        self.assertEqual([x["id"] for x in jobs], [x["id"] for x in records[5:]])
        for x in jobs:
            self.capture(x)
        self.assertEqual(pending(records, verify=True), [])

    def test_missing_and_same_size_corruption(self):
        row = record("a")
        asset = self.capture(row)
        self.assertTrue(ready(row, True))
        asset.write_bytes(b"modified")
        self.assertEqual(len(pending([row], verify=True)), 1)
        asset.rename(asset.with_suffix(".moved"))
        self.assertFalse(ready(row))

    def test_increment_and_changed_title(self):
        old = [record("a"), record("b")]
        for x in old:
            self.capture(x)
        new = [record("c"), record("a", "不同的标题")]
        rows = merge(new, old, True)
        self.assertEqual(len(rows), 3)
        self.assertEqual([j["id"] for j in pending(rows)], [j["id"] for j in new])

    def test_duplicate_page_is_not_committed(self):
        rows = [record("abc")] * 2
        with self.assertRaises(ValueError):
            merge(rows, [], False)

    def test_multipost_and_edit_badge(self):
        rows = [record("1"), record("2"), dict(record("3"), title="已修改", url="")]
        result = list(normalize_page(rows, 1, date(2026, 1, 3)))
        self.assertEqual([r["idx"] for r in result], [1, 2])
        self.assertTrue(all(r["modified"] and r["group"] == 2 for r in result))

    def test_partial_scan_preserves_catalog(self):
        old = [record("stable")]
        save(settings.state / "catalog.json", old)
        save(settings.state / "scan.json", dict(total=2, done=1, complete=False))
        with self.assertRaises(ValueError):
            commit_catalog()
        self.assertEqual(load(settings.state / "catalog.json"), old)

    def test_incremental_snapshot_has_no_duplicate(self):
        a, b, c = record("a"), record("b"), record("c")
        save(settings.state / "catalog.json", [a, b])
        save(
            settings.state / "increment.json",
            dict(total=1, pages=1, updated="2026-12-27T09:00:00Z"),
        )
        save(settings.state / "pages" / "new-1.json", [c, dict(a, slot=2)])
        first = commit_catalog(True)
        self.assertEqual(len(first), 3)
        self.assertEqual(commit_catalog(True), first)

    def test_relative_date(self):
        r = dict(record("1"), date="昨天 22:37")
        row = list(normalize_page([r], 1, date(2026, 1, 1)))[0]
        self.assertEqual(published({}, row), "2025-12-31")

    def test_sanitize(self):
        src = '<p onclick="f()"><script>doNotKeep()</script>本文<a href="javascript:x">链接</a></p>'
        soup = clean(src, {}, [], set())
        self.assertEqual(soup.get_text(), "本文链接")
        self.assertNotIn("onclick", str(soup))
        self.assertFalse(public_href("https://mp.weixin.qq.com/cgi-bin/home?token=test"))

    def test_unavailable_kept_out_of_queue(self):
        self.assertEqual(
            pending([dict(record("a"), kind="unavailable"), dict(record("b"), kind="text")]), []
        )


if __name__ == "__main__":
    unittest.main()
