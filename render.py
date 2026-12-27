"""Generate portable, static articles from local EGO snapshots. No networking."""

import hashlib
import html
import re
import subprocess
from collections import Counter
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlsplit
from xml.etree import ElementTree

import tinycss2
from bs4 import BeautifulSoup, Comment
from markdownify import MarkdownConverter
from PIL import Image

from settings import ROOT, settings
from store import current, load, save, write

TEMPLATES = ROOT / "templates"
CSS = (TEMPLATES / "article.css").read_text()
VERSION = hashlib.sha256((Path(__file__).read_text() + CSS).encode()).hexdigest()[:12]
TAGS = set(
    "section div p span img ul ol li br strong b em i ins u s del a code pre sub sup h1 h2 h3 h4 h5 h6 blockquote hr figure figcaption table caption tbody thead tfoot tr th td colgroup col header footer small mark center ruby rt".split()
)
STYLES = set(
    "color background-color font-family font-size line-height letter-spacing font-style font-weight text-align text-indent text-decoration border-left margin margin-left margin-top margin-bottom padding padding-left list-style-type vertical-align white-space width".split()
)


def norm(text):
    return re.sub(r"[\s\u200b\u200c\u200d\ufeff]+", "", text)


def esc(text):
    return html.escape(str(text), quote=True)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def published(o, row):
    # Photo posts may give just a month and day. Never invent a time of day.
    val = o.get("published") or row["date"]
    if re.match(r"^\d+月", val):
        val = row["date"][:5] + val
    for fmt in ["%Y年%m月%d日 %H:%M", "%Y年%m月%d日"]:
        try:
            date = datetime.strptime(val, fmt)
            return date.strftime("%Y-%m-%d %H:%M" if ":" in fmt else "%Y-%m-%d")
        except ValueError:
            continue
    return datetime.strptime(row["date"][: row["date"].index("日") + 1], "%Y年%m月%d日").strftime(
        "%Y-%m-%d"
    )


def public_href(raw):
    try:
        u = urlsplit(raw)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
            return ""
        if "/cgi-bin/" in u.path or any(
            k.lower()
            in {
                "token",
                "access_token",
                "pass_ticket",
                "key",
                "uin",
                "appmsg_token",
                "wxtoken",
                "cookie",
            }
            for k, v in parse_qsl(u.query)
        ):
            return ""
        return raw
    except ValueError:
        return ""


def style(src, img, files):
    props = []
    for rule in tinycss2.parse_declaration_list(src, skip_comments=True, skip_whitespace=True):
        if rule.type != "declaration":
            continue
        k = rule.lower_name
        v = tinycss2.serialize(rule.value).strip()
        if k in ("background", "background-image"):
            match = re.fullmatch(r'url\("WXASSET(\d+)END"\)([ 0-9%.,/a-z()-]*)', v)
            if match and (asset := files.get(int(match[1]))):
                tail = match[2]
                if "url" not in tail and "expression" not in tail:
                    props.append(f'{k}:url("{asset["file"]}"){tail}')
            continue
        if (
            "WXASSET" in src
            and not img
            and k in ("width", "height", "background-size", "background-repeat")
            and re.fullmatch(r"[0-9a-z% .-]+", v)
        ):
            props.append(k + ":" + v)
            continue
        if k not in STYLES or not v or (k == "width" and not img):
            continue
        if re.search(r"url|@|expression|javascript|[<>\\{};]", v, re.I):
            continue
        props.append(k + ":" + v)
    return ";".join(props)


def clean(body, files, issues, components):
    soup = BeautifulSoup(body, "html.parser")
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for tag in list(soup.find_all(True)):
        if not tag.name:
            continue
        name = tag.name
        attrs = tag.attrs
        if name in {
            "script",
            "style",
            "noscript",
            "link",
            "meta",
            "mp-style-type",
            "object",
            "embed",
            "svg",
        }:
            if name == "svg" and tag.find(["image", "path", "text"]):
                components.add("矢量组件")
            tag.decompose()
            continue
        if name not in TAGS:
            if name in {
                "video",
                "audio",
                "iframe",
                "mpvideo",
                "mpvoice",
                "mp-common-videosnap",
                "mp-common-mpaudio",
                "mp-common-videoweb",
            }:
                components.add("音视频或外嵌组件")
            elif name.startswith("mp-"):
                components.add("微信卡片")
            tag.unwrap()
            continue
        raw = attrs.get("style", "")
        if (
            "display:none" in raw.replace(" ", "")
            and not norm(tag.get_text())
            and not tag.find("img")
            and name != "img"
        ):
            tag.decompose()
            continue
        tag.attrs = {}
        if css := style(raw, name == "img", files):
            tag["style"] = css
        if name == "img":
            match = re.fullmatch("WXASSET([0-9]+)END", attrs.get("src", ""))
            asset = files.get(int(match[1])) if match else None
            if not asset:
                issues.append("图片无本地文件")
                tag.replace_with("〔图片未保存〕")
                continue
            tag["src"] = asset["file"]
            tag["alt"] = "插图 " + str(asset["order"])
            tag["width"] = str(asset["width"])
            tag["height"] = str(asset["height"])
        if name == "a":
            href = public_href(attrs.get("href", ""))
            if not href:
                tag.unwrap()
                continue
            tag["href"] = href
            tag["rel"] = "noreferrer"
        if name in ("th", "td", "ol"):
            for key in ("rowspan", "colspan", "start"):
                if attrs.get(key, "").isdigit():
                    tag[key] = attrs[key]
    return soup


class Converter(MarkdownConverter):
    convert_section = MarkdownConverter.convert_p
    convert_div = MarkdownConverter.convert_p


def md_matches(md, original, refs):
    # GFM round trip also catches accidental Markdown emphasis/list delimiters.
    proc = subprocess.run(
        ["pandoc", "-f", "gfm", "-t", "html", "--wrap=none"],
        input=md,
        capture_output=True,
        text=True,
        timeout=20,
    )
    if proc.returncode:
        return False
    b = BeautifulSoup(proc.stdout, "html.parser")
    return (
        norm(b.get_text()) == norm(original) and [img.get("src") for img in b.select("img")] == refs
    )


def markdown(soup, original, issues):
    refs = [x["src"] for x in soup.select("img")]
    text = (
        Converter(heading_style="ATX", bullets="-", newline_style="spaces")
        .convert_soup(soup)
        .strip()
    )
    text = re.sub(r"\n(?:[ \t]*\n){2,}", "\n\n", text)
    if md_matches(text, original, refs):
        return text, "Markdown"
    # GFM accepts raw HTML. Keep complex tables, nested spans, etc. losslessly.
    text = str(soup).strip()
    if not md_matches(text, original, refs):
        issues.append("Markdown 需复核")
    return text, "Markdown 内嵌 HTML"


def article(m, body):
    title = esc(m["title"])
    source = (
        f'<a href="{esc(m["url"])}" rel="noreferrer" target="_blank">微信原文 ↗</a>'
        if m["url"]
        else ""
    )
    cover = f'<a href="{m["cover"]}">查看封面</a>' if m["cover"] else ""
    note = ""
    if m["components"]:
        note = (
            '<aside class="note">'
            + esc("、".join(m["components"]))
            + "需在微信原文中查看。</aside>"
        )
    if m["issues"]:
        note += '<aside class="note">' + esc(" · ".join(m["issues"])) + "</aside>"
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';img-src 'self' file:;base-uri 'none';form-action 'none'">
<meta name="referrer" content="no-referrer"><title>{title} · {esc(settings.account)}</title><style>{CSS}</style></head>
<body><main><nav><a href="../../index.html">← 全部文章</a><span>{m["kind"]}</span><a href="article.md" download>Markdown ↓</a></nav>
<header><h1>{title}</h1><div class="by"><b>{esc(m["account"])}</b><span>{esc(m["author"])}</span><time>{m["published"]}</time></div></header>
{note}<article>{body}</article>
<footer><a href="../../index.html">返回目录</a>{cover}{source}</footer>
</main></body></html>"""


def image_info(blob):
    with blob.open("rb") as stream:
        prefix = stream.read(16)
    if not prefix.startswith((b"<?xml", b"<svg")):
        return Image.open(blob)
    # Only permit static vector shapes, never external references, code or styles.
    data = blob.read_bytes()
    if len(data) > 2_000_000 or b"<!" in data or b"<?" in data[6:]:
        raise ValueError("unsupported SVG")
    root = ElementTree.fromstring(data)
    allowed = set(
        "version viewBox cx cy r x y width height d id transform stroke stroke-width stroke-linejoin fill fill-rule".split()
    )
    for node in root.iter():
        if (
            node.tag.split("}")[-1] not in ("svg", "g", "path", "title", "circle", "rect")
            or not set(node.attrib) <= allowed
        ):
            raise ValueError("unsupported SVG node")
        if any("url" in s.lower() or "\\" in s for s in node.attrib.values()):
            raise ValueError("invalid SVG reference")
    return nullcontext(
        SimpleNamespace(
            format="SVG",
            width=int(root.attrib["width"].removesuffix("px")),
            height=int(root.attrib["height"].removesuffix("px")),
            load=lambda: None,
        )
    )


def images(o, src, dest, issues):
    files = {}
    seq = Counter()
    for k, e in enumerate(o["entries"]):
        kind = e["type"]
        seq[kind] += 1
        blob = src / f"{k}.bin"
        try:
            checksum = sha(blob)
            if e.get("hash", checksum) != checksum:
                raise ValueError("bad image")
            with image_info(blob) as im:
                im.load()
                ext = {
                    "JPEG": "jpg",
                    "WEBP": "webp",
                    "PNG": "png",
                    "GIF": "gif",
                    "AVIF": "avif",
                    "BMP": "bmp",
                    "SVG": "svg",
                }[im.format]
                if not im.width or not im.height:
                    raise ValueError("empty image")
                stem = {
                    "cover": "cover",
                    "img": f"figure-{seq[kind]:02d}",
                    "bg": f"background-{seq[kind]:02d}",
                }[kind]
                filename = f"assets/{stem}.{ext}"
                target = dest / filename
                if not target.exists() or sha(target) != checksum:
                    write(target, blob.read_bytes())
                files[k] = dict(
                    type=kind,
                    file=filename,
                    width=im.width,
                    height=im.height,
                    order=seq[kind],
                    bytes=blob.stat().st_size,
                    sha256=checksum,
                )
        except (OSError, ValueError, KeyError, ElementTree.ParseError):
            issues.append(f"{kind} {seq[kind]} 缺失或损坏")
    return files


def render_one(row, rebuild=False):
    key = row["id"]
    plain = row["kind"] == "text"
    if plain:
        src = settings.state
        o = dict(
            body="<p>" + esc(row["body"]).replace("\n", "<br>") + "</p>",
            plain=row["body"],
            entries=[],
            title="文字消息 · " + row["title"][:16] + "…",
            imgs=0,
            account=settings.account,
            author="",
        )
    else:
        src, o, _ = current(row)
        if not o or o.get("url") != row["url"]:
            return None
    date = published(o, row)
    folder = f"{date[:4]}/{date[:10]}_{key[:12]}"
    dest = settings.archive / folder
    signature = VERSION + "-" + ("text" if plain else src.name)
    previous = load(dest / "meta.json", {})
    if not rebuild and previous.get("build") == signature and not previous["issues"]:
        checks = {**previous["checksums"], **{a["file"]: a["sha256"] for a in previous["assets"]}}
        if all((dest / f).is_file() and sha(dest / f) == value for f, value in checks.items()):
            return previous
    issues = []
    components = set()
    files = images(o, src, dest, issues)
    soup = clean(o["body"], files, issues, components)
    if o.get("video") or o.get("inlineVideo"):
        components.add("视频")
    if norm(soup.get_text()) != norm(o["plain"]):
        issues.append("正文差异")
    if len(soup.select("img")) != o["imgs"]:
        issues.append("图数差异")
    if o.get("account") and o["account"] != settings.account:
        issues.append("署名账号不同")
    if not plain and norm(o["title"]) != norm(row["title"]):
        issues.append("标题差异")
    md, mode = markdown(soup, o["plain"], issues)
    # Decorative backgrounds remain in HTML and the asset manifest.
    kind = (
        "文字消息"
        if plain
        else "视频帖"
        if o.get("video")
        else "图片帖"
        if o.get("album")
        else "图文"
    )
    m = dict(
        id=key,
        title=o["title"],
        author=o.get("author", ""),
        account=o.get("account") or settings.account,
        published=date,
        url=row["url"],
        label=o.get("copyright") or None,
        folder=folder,
        kind=kind,
        cover=next((a["file"] for a in files.values() if a["type"] == "cover"), ""),
        inline_images=len(soup.select("img")),
        chars=len(norm(o["plain"])),
        assets=list(files.values()),
        issues=sorted(set(issues)),
        components=sorted(components),
        format=mode,
        build=signature,
    )
    links = f" · [微信原文]({m['url']})" if m["url"] else ""
    meta = " · ".join(x for x in (m["account"], m["author"], date) if x)
    head = f"# {m['title']}\n\n{meta}{links}\n\n"
    if components:
        head += "> " + "、".join(sorted(components)) + "需在微信原文中查看。\n\n"
    write(dest / "article.html", article(m, str(soup)))
    write(dest / "article.md", head + md + "\n")
    m["checksums"] = {f: sha(dest / f) for f in ("article.html", "article.md")}
    save(dest / "meta.json", m)
    return m
