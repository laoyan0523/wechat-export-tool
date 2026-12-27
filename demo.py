"""Create a fictional one-page catalog and run the normal offline pipeline."""

import hashlib

import library
from settings import settings
from store import commit_catalog, save, write

ILLUSTRATION = b"""<svg xmlns="http://www.w3.org/2000/svg" width="640" height="236" viewBox="0 0 640 236">
<rect width="640" height="236" fill="#e6f4ef"/>
<circle cx="460" cy="65" r="28" fill="#f1b96a"/>
<path d="M0 147 Q80 119 160 147 T320 147 T480 147 T640 147 V236 H0Z" fill="#73b6a6"/>
<path d="M215 126 H425 L379 166 H261Z" fill="#194944"/>
<path d="M319 37 L378 126 H319Z" fill="#f8fff8"/>
<path d="M314 53 V126 H253Z" fill="#fff9dc"/>
</svg>"""


def run():
    if settings.alias != "demo":
        raise ValueError("演示需要独立的 demo 目录。")
    state = settings.state
    rows = [
        dict(
            page=1,
            slot=1,
            kind="article",
            date="2025年04月09日",
            status="已发表",
            title="第一艘纸舟的航行日志",
            url="https://example.invalid/paper-boat",
        ),
        dict(
            page=1,
            slot=2,
            kind="text",
            date="2024年12月14日",
            status="已发表",
            title="冬日手记",
            body="冬日手记\n今天把旧地图折成了一艘小船。",
            url="",
        ),
        dict(
            page=1,
            slot=3,
            kind="unavailable",
            date="2024年03月06日",
            status="无法查看",
            title="已收起的草稿展览",
            url="",
        ),
    ]
    save(state / "pages" / "1.json", rows)
    save(state / "scan.json", dict(total=1, done=1, complete=True, updated="2025-04-10T00:00:00Z"))
    article = commit_catalog()[0]
    folder = state / "raw" / article["id"]
    paragraph = "下午三点，一艘纸舟离开石阶，沿着水面的涟漪驶向对岸。"
    note = "这是一篇虚构的示例文章。回到目录，搜索「涟漪」就能找到它。"
    asset = dict(type="img", bytes=len(ILLUSTRATION), hash=hashlib.sha256(ILLUSTRATION).hexdigest())
    write(folder / "1" / "0.bin", ILLUSTRATION)
    save(
        folder / "1" / "page.json",
        dict(
            title=article["title"],
            url=article["url"],
            account=settings.account,
            author="小舟",
            published="2025年04月09日 15:00",
            body=f'<p>{paragraph}</p><img src="WXASSET0END"><p>{note}</p>',
            plain=paragraph + "\n" + note,
            entries=[asset],
            imgs=1,
        ),
    )
    save(folder / "current.json", dict(rev="1", complete=True))
    issues = library.build(rebuild=True)
    library.package()
    print("虚构示例已生成，请打开", settings.archive / "index.html")
    return int(bool(issues))
