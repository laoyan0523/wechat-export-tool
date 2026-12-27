"""Build the public source ZIP. Never recursively archive a working directory."""

import hashlib
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "wechat-export-tool"
SOURCE_FILES = (
    ".github/workflows/ci.yml",
    ".gitignore",
    "CONTRIBUTING.md",
    "LICENSE",
    "README.md",
    "SECURITY.md",
    "browser/catalog.js",
    "browser/common.js",
    "browser/download.js",
    "browser/start.js",
    "browser/verify.js",
    "demo.py",
    "library.py",
    "localqa.py",
    "render.py",
    "requirements.txt",
    "settings.py",
    "store.py",
    "templates/article.css",
    "templates/index-foot.html",
    "templates/index-head.html",
    "tests/test_archive.py",
    "tests/test_catalog.mjs",
    "tests/test_project.py",
    "tools/package_source.py",
    "wechat",
    "wechat.py",
)

# A last check for mistakes in otherwise publishable files. Review the diff too.
PRIVATE = re.compile(
    r"/(?:Users|home)/[^/\s]+/|/private/(?:var|tmp)/"
    r"|mp\.weixin\.qq\.com/s(?:/[\w-]{12,}|\?[^\s]+)"
    r"|(?:access_token|appmsg_token|pass_ticket|__biz|token|wxuin|wxsid|slave_sid|slave_user)=[\w%+-]{6,}"
    r"|^Cookie:\s*\S+|-----BEGIN [\w ]*PRIVATE KEY-----",
    re.I | re.M,
)


def source_file(root, name):
    path = root / name
    if not path.is_file() or path.resolve() != path or not path.is_relative_to(root):
        raise ValueError(f"缺少源码或检测到链接路径 {name}")
    data = path.read_bytes()
    if b"\0" in data or PRIVATE.search(data.decode("utf-8")):
        raise ValueError(f"含二进制或疑似私有信息，请手动检查 {name}")
    return data


def package(root=ROOT):
    root = root.resolve()
    dist = root / "dist"
    if dist.is_symlink():
        raise ValueError("dist 不能是符号链接")
    dist.mkdir(exist_ok=True)
    target = dist / f"{PROJECT}-source.zip"
    with NamedTemporaryFile(dir=dist, delete=False) as tmp:
        scratch = Path(tmp.name)
    try:
        with ZipFile(scratch, "w") as output:
            for name in SOURCE_FILES:
                entry = ZipInfo(f"{PROJECT}/{name}")
                entry.create_system = 3
                entry.external_attr = (0o100755 if name == "wechat" else 0o100644) << 16
                output.writestr(entry, source_file(root, name), compress_type=ZIP_DEFLATED)
        with ZipFile(scratch) as result:
            if result.testzip() is not None or len(result.namelist()) != len(set(SOURCE_FILES)):
                raise ValueError("源码包校验失败")
        os.replace(scratch, target)
    finally:
        scratch.unlink(missing_ok=True)
    return target


if __name__ == "__main__":
    archive = package()
    print(archive)
    print(f"SHA256  {hashlib.sha256(archive.read_bytes()).hexdigest()}")
