"""Offline catalog, reconciliation and file integrity verification."""

import csv
import io
import re
from collections import Counter
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from bs4 import BeautifulSoup

from render import TEMPLATES, esc, norm, published, render_one, sha
from settings import settings
from store import current, load, save, write


def table(name, header, rows):
    buf = io.StringIO()
    output = csv.writer(buf)
    output.writerow(header)
    for row in rows:
        output.writerow(
            [
                ("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v)
                for v in row
            ]
        )
    write(settings.archive / name, "\ufeff" + buf.getvalue())


def index(items, stats):
    head = (
        (TEMPLATES / "index-head.html")
        .read_text()
        .replace("@@ACCOUNT@@", esc(settings.account))
        .replace("@@STATS@@", stats)
    )
    years = sorted({m["published"][:4] for m in items}, reverse=True)
    parts = [head]
    for year in ["全部", *years]:
        parts.append(f'<button aria-pressed="{str(year == "全部").lower()}">{year}</button>')
    parts.append(
        f'</div><span aria-live="polite" id="count">{len(items)} 篇</span><button type="button" class="sort">最新在前 ↓</button></div><div id="articles">'
    )
    for m in items:
        folder = m["folder"]
        title = esc(m["title"])
        date = m["published"][:10]
        cover = f'<img loading="lazy" src="{folder}/{m["cover"]}" alt="">' if m["cover"] else "文"
        cls = "thumb" if m["cover"] else "thumb emptythumb"
        note = (
            "<em>需复核</em>" if m["issues"] else "<em>含在线组件</em>" if m["components"] else ""
        )
        parts.append(f'''<article data-year="{date[:4]}"><a class="{cls}" tabindex="-1" aria-hidden="true" href="{folder}/article.html">{cover}</a>
<div><div class="line"><time>{date}</time><span>{m["kind"]}</span><span>{m["chars"]:,} 字符</span><span>{m["inline_images"]} 张插图</span>{note}</div>
<h2><a href="{folder}/article.html">{title}</a></h2></div><a href="{folder}/article.md" class="download" download aria-label="下载 Markdown · {title}">Markdown ↓</a>
<span hidden>{esc(m["search"])}</span></article>''')
    parts.append(
        (TEMPLATES / "index-foot.html").read_text().replace("@@ACCOUNT@@", esc(settings.account))
    )
    write(settings.archive / "index.html", "".join(parts))


def build(rebuild=False):
    rows = load(settings.state / "catalog.json")
    if not rows:
        raise ValueError("请先扫描目录")
    rendered = []
    catalog = []
    gaps = []
    statuses = Counter()
    nfiles = Counter()
    years = Counter()
    missing = 0
    for row in rows:
        m = render_one(row, rebuild) if row["kind"] in ("article", "text") else None
        if m:
            m["search"] = current(row)[1]["plain"] if row["url"] else row["body"]
            rendered.append(m)
            nfiles.update(a["type"] for a in m["assets"])
            years[m["published"][:4]] += 1
            note = "、".join(m["issues"] + m["components"])
            status = "需复核" if m["issues"] else "含在线组件" if m["components"] else "已归档"
            if m["issues"]:
                missing += 1
            date, title, author, kind = m["published"], m["title"], m["author"], m["kind"]
            folder = m["folder"] + "/"
            html = folder + "article.html"
            md = folder + "article.md"
            pic = folder + m["cover"] if m["cover"] else ""
            size = m["chars"]
            count = m["inline_images"]
        else:
            status = row["status"] if row["kind"] == "unavailable" else "待处理"
            note = (
                "后台没有可打开的文章链接"
                if row["kind"] == "unavailable"
                else load(settings.state / "errors" / (row["id"] + ".json"), {}).get(
                    "reason", "未取回"
                )
            )
            if status == "待处理":
                missing += 1
            date, title, author, kind = published({}, row), row["title"], "", "仅目录"
            html = md = pic = size = count = ""
        statuses[status] += 1
        catalog.append(
            [
                date,
                title,
                kind,
                status,
                author,
                row["url"],
                size,
                count,
                html,
                md,
                pic,
                row["page"],
                row["slot"],
                row["idx"],
                row["status"],
                note,
                row["id"],
            ]
        )
        if note:
            gaps.append([date, title, status, note, row["url"], html, row["id"]])
    rendered.sort(key=lambda m: m["published"], reverse=True)
    catalog.sort(key=lambda r: r[0], reverse=True)
    table(
        "articles.csv",
        "发表时间 标题 类型 归档状态 作者 公开链接 正文非空白字符数 正文图片 HTML Markdown 封面 扫描页 行 组内序号 微信状态 备注 标识".split(),
        catalog,
    )
    table("gaps.csv", "发表时间 标题 状态 说明 公开链接 HTML 标识".split(), gaps)
    c = Counter(m["kind"] for m in rendered)
    pages = load(settings.state / "scan.json")["total"]
    inc = load(settings.state / "increment.json", {})
    if inc.get("updated", "") > load(settings.state / "scan.json")["updated"]:
        pages = inc["total"]
    num = len(rendered)
    if num:
        index(
            rendered,
            f"{min(years)} — {max(years)}　·　{num} 条本地内容　·　{nfiles['img']:,} 张正文图",
        )
    else:
        index([], "暂无可离线阅读的内容")
    report = f"""# {esc(settings.account)} · 历史内容归档

在本机打开 [index.html](index.html) 搜索标题和正文。目录可按年份筛选。每篇文件夹包含 HTML、Markdown、元数据及本地资源。保留整个目录结构即可迁移。

后台最近显示 {pages} 页。按公开链接或无链接消息标识去重后，保留 {len(rows)} 条目录记录，已生成 {num} 份本地内容。目录包括历史归档，增量运行不删除已存记录，页码按各记录最后一次发现时保存。

| 结果 | 数量 |
| --- | ---: |
"""
    for label, num_items in sorted(statuses.items()):
        report += f"| {label} | {num_items} |\n"
    if num:
        report += "\n按内容分类，" + "，".join(f"{t} {n} 条" for t, n in c.items()) + "。\n"
    report += f"""
保存了 {nfiles["img"]} 张正文图片、{nfiles["cover"]} 张封面和 {nfiles["bg"]} 张背景图，按出现次数统计。文字消息用首句生成目录标题。发布页只显示日期时不补写具体时刻。封面与正文图单独存储。

[完整清单](articles.csv) 包括每条消息的可用状态和相对路径。[例外清单](gaps.csv) 包含未能打开的原文、需复核的内容和依赖微信的组件。音视频、互动卡片保留在线查看入口，未下载媒体流。已删除和无法查看的记录没有可恢复的正文。未采集评论及阅读统计。

## 本地文件按年份分布

| 年份 | 数量 |
| --- | ---: |
"""
    for year in sorted(years, reverse=True):
        report += f"| {year} | {years[year]} |\n"
    special = sum(1 for m in rendered if m["format"] != "Markdown")
    report += f"""
## 校验口径

按可见正文去除空白和零宽字符后比较文字。Markdown 用 Pandoc 的 GFM 模式复核文字和图片路径，其中 {special} 篇在 Markdown 中保留 HTML 以避免表格、列表或特殊字符丢失。正文、图片和封面在本地，文章排版与微信可能有差异。原文与外部链接需要联网。
"""
    write(settings.archive / "report.md", report)
    save(
        settings.state / "summary.json",
        dict(
            count=len(rows),
            rendered=len(rendered),
            statuses=statuses,
            types=c,
            assets=nfiles,
            years=years,
            issues=missing,
        ),
    )
    print("本地内容", num, dict(statuses), dict(nfiles))
    return missing


def archive_file(base, name):
    """Only regular files with a relative path inside this archive can enter a ZIP."""
    rel = Path(name)
    path = base / rel
    if (
        rel.is_absolute()
        or ".." in rel.parts
        or "\\" in name
        or path.resolve() != path
        or not path.is_file()
    ):
        raise ValueError("归档文件不存在或路径无效")
    return path


def verify():
    with archive_file(settings.archive, "articles.csv").open(encoding="utf-8-sig", newline="") as f:
        table_rows = list(csv.DictReader(f))
    records = {r["id"]: r for r in load(settings.state / "catalog.json", [])}
    if set(records) != {r["标识"] for r in table_rows} or len(table_rows) != len(records):
        raise ValueError("清单计数不一致")
    files = {
        archive_file(settings.archive, n)
        for n in ["articles.csv", "index.html", "gaps.csv", "report.md"]
    }
    pages = set()
    issues = []
    pics = 0
    for row in table_rows:
        if not row["HTML"]:
            continue
        entry = records[row["标识"]]
        path = archive_file(settings.archive, row["HTML"])
        home = path.parent
        meta = load(archive_file(home, "meta.json"))
        pages.add(row["HTML"])
        if meta["id"] != entry["id"]:
            raise ValueError("记录错位")
        files.add(home / "meta.json")
        if path.name != "article.html" or set(meta["checksums"]) != {"article.html", "article.md"}:
            raise ValueError("正文文件清单异常")
        for f, check in meta["checksums"].items():
            if sha(archive_file(home, f)) != check:
                raise ValueError("文件校验失败 " + str(home / f))
            files.add(home / f)
        assets = [a["file"] for a in meta["assets"] if a["type"] == "img"]
        body = BeautifulSoup(path.read_text(), "html.parser").article
        if [x.get("src") for x in body.find_all("img")] != assets:
            issues.append((row["标题"], "正文图顺序"))
        source = entry["body"] if entry["kind"] == "text" else current(entry)[1]["plain"]
        if norm(body.get_text()) != norm(source):
            issues.append((row["标题"], "正文字符"))
        for a in meta["assets"]:
            if not re.fullmatch(
                r"assets/(?:cover|figure-\d+|background-\d+)\.[a-z0-9]+", a["file"]
            ):
                raise ValueError("非法图片路径")
            if sha(archive_file(home, a["file"])) != a["sha256"]:
                raise ValueError("图片校验失败 " + a["file"])
            files.add(home / a["file"])
            pics += 1
    index_html = (settings.archive / "index.html").read_text()
    if set(re.findall(r'<h2><a href="([^"]+)"', index_html)) != pages:
        raise ValueError("目录链接缺失")
    for path in files:
        if path.suffix in (".html", ".md", ".json", ".csv"):
            text = path.read_text()
            if re.search(
                r"(?:[?&]|&amp;)(?:access_token|pass_ticket|appmsg_token|token|cookie)=", text, re.I
            ):
                raise ValueError("检测到不应导出的参数 " + str(path))
    print(
        f"核对 {len(records)} 条目录，{len(pages)} 个离线页面，{pics} 个图片文件，{len(issues)} 个差异。"
    )
    if issues:
        raise ValueError(str(issues[:8]))
    return files


def package():
    files = verify()
    target = settings.archive.with_suffix(".zip")
    tmp = target.with_suffix(".zip.part")
    with ZipFile(tmp, "w", compression=ZIP_DEFLATED, compresslevel=4) as z:
        for path in sorted(files):
            z.write(path, path.relative_to(settings.archive.parent))
    with ZipFile(tmp) as z:
        if z.testzip() is not None:
            raise ValueError("压缩包校验失败")
    tmp.replace(target)
    print("已打包", target, target.stat().st_size)
