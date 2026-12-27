"""Prepare an offline EGO Lite pass for all rendered articles."""

from render import norm
from settings import settings
from store import current, digest, load, save


def prepare():
    by_id = {x["id"]: x for x in load(settings.state / "catalog.json")}
    tasks = []
    for path in sorted(settings.archive.glob("*/*/meta.json")):
        m = load(path)
        r = by_id.get(m["id"])
        if not r:
            continue
        text = r["body"] if r["kind"] == "text" else current(r)[1]["plain"]
        tasks.append(
            dict(
                id=m["id"],
                title=m["title"],
                folder=m["folder"],
                n=m["inline_images"],
                hash=digest(norm(text)),
                extra=[x["file"] for x in m["assets"] if x["type"] != "img"],
            )
        )
    save(settings.state / "check-pages.json", tasks)


if __name__ == "__main__":
    prepare()
