"""Local checkpoints. Files on the same filesystem are published by atomic rename."""

import hashlib
import json
import os
import re
from collections import Counter
from datetime import datetime, timedelta

from settings import settings


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()[:24]


def load(path, default=None):
    if path.exists():
        return json.loads(path.read_text(encoding="utf8"))
    return default


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".part")
    if isinstance(data, bytes):
        tmp.write_bytes(data)
    else:
        tmp.write_text(data, encoding="utf8")
    os.replace(tmp, path)


def save(path, obj):
    write(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def normalize_page(rows, page, asof):
    # Older versions of the MP UI expose edit badges as a second title element.
    groups = {}
    for x in rows:
        if x["page"] != page:
            raise ValueError(f"页码不一致 {page}")
        groups.setdefault(x["slot"], []).append(x)
    if not groups or sorted(groups) != list(range(1, len(groups) + 1)):
        raise ValueError(f"第 {page} 页有空缺")
    for entries in groups.values():
        data = [x for x in entries if x["title"] != "已修改" or x["url"]]
        if not data:
            raise ValueError("需要复核标题")
        for i, raw in enumerate(data, 1):
            x = dict(
                raw,
                idx=i,
                group=len(data),
                modified=bool(raw.get("modified") or len(entries) > len(data)),
            )
            date = x["date"]
            for offset, prefix in enumerate(("今天", "昨天", "前天")):
                if date.startswith(prefix):
                    date = (asof - timedelta(days=offset)).strftime("%Y年%m月%d日")
            if re.match(r"^\d+月", date):
                date = str(asof.year) + "年" + date
            x["date"] = date
            x["id"] = digest(
                x["url"] or "|".join([date, x["kind"], x.get("body") or x["title"], str(i)])
            )
            yield x


def merge(rows, old, update):
    seen = set()
    out = []
    previous = {x["id"]: x for x in old}
    for x in rows:
        if x["id"] in seen:
            raise ValueError(f"清单有重叠，请重新全量扫描。第 {x['page']} 页第 {x['slot']} 条")
        seen.add(x["id"])
        before = previous.get(x["id"])
        if before:
            if any(before.get(k) != x.get(k) for k in ("title", "modified", "status")) and x["url"]:
                x["changed"] = True
            elif before.get("changed"):
                x["changed"] = True
        out.append(x)
    if update:
        out.extend(x for x in old if x["id"] not in seen)
    return out


def commit_catalog(incremental=False):
    state = load(settings.state / ("increment.json" if incremental else "scan.json"))
    if not state or (not incremental and not state.get("complete")):
        raise ValueError("扫描未完成，先续传再生成全量目录")
    prefix = "new-" if incremental else ""
    total = state["pages" if incremental else "total"]
    asof = datetime.fromisoformat(state["updated"].replace("Z", "+00:00")).astimezone().date()
    rows = []
    for number in range(1, total + 1):
        batch = load(settings.state / "pages" / f"{prefix}{number}.json")
        if not batch or (number < state["total"] and len({x["slot"] for x in batch}) != 10):
            raise ValueError(f"请检查第 {number} 页的记录数")
        rows.extend(normalize_page(batch, number, asof))
    path = settings.state / "catalog.json"
    old = load(path, [])
    result = merge(rows, old, incremental)
    if old:
        save(settings.state / "catalog.previous.json", old)
    save(path, result)
    save(
        settings.state / "committed.json", {"updated": state["updated"], "incremental": incremental}
    )
    print(
        "本次扫描",
        total,
        "页，目录",
        len(result),
        "项，新增标识",
        len({r["id"] for r in result} - {r["id"] for r in old}),
    )
    return result


def current(item):
    key = item["id"]
    if not re.fullmatch(r"[a-f0-9]{24}", key):
        raise ValueError("无效归档标识")
    folder = settings.state / "raw" / key
    ptr = load(folder / "current.json", {})
    rev = ptr.get("rev", "")
    if not re.fullmatch(r"pilot|[0-9]+", rev):
        return folder, {}, False
    path = folder / rev
    page = load(path / "page.json", {})
    return path, page, bool(ptr.get("complete"))


def ready(item, verify=False):
    if item["kind"] != "article":
        return True
    try:
        folder, page, complete = current(item)
        if not complete or page.get("url") != item["url"] or not page.get("body"):
            return False
        if page.get("albumCount", 0) > page.get("imgs", 0):
            return False
        error = load(settings.state / "errors" / (item["id"] + ".json"), {})
        if error.get("reason", "ok") != "ok":
            return False
        for k, entry in enumerate(page["entries"]):
            f = folder / f"{k}.bin"
            if f.stat().st_size != entry.get("bytes"):
                return False
            if verify and hashlib.sha256(f.read_bytes()).hexdigest() != entry.get("hash"):
                return False
        return True
    except (OSError, ValueError, KeyError):
        return False


def pending(records, refresh=False, verify=False):
    return [
        dict(item, force=True)
        for item in records
        if item["kind"] == "article" and (item.get("changed") or refresh or not ready(item, verify))
    ]


def status():
    scan = load(settings.state / "scan.json", {})
    rows = load(settings.state / "catalog.json", [])
    jobs = pending(rows)
    print(f"清单 {scan.get('done', 0)}/{scan.get('total', '?')} 页。已记录 {len(rows)} 项。")
    print(dict(Counter(x["kind"] for x in rows)), f"待获取或重试 {len(jobs)} 项。")
