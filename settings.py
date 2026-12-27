"""Per-process workspace. One alias owns its catalog, lock and export directory."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def validate_name(value):
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError("请输入后台显示的公众号全名，不能包含换行或控制字符。")
    return value.strip()


class Settings:
    def __init__(self, root=ROOT):
        self.root = root
        self.select("main")

    def select(self, alias, *, demo=False):
        if demo:
            alias = "demo"
        elif alias == "demo" or not re.fullmatch("[a-z0-9][a-z0-9_-]{0,39}", alias):
            raise ValueError(
                "账号别名限 1–40 位小写字母、数字、下划线或短横线，首字符需为字母或数字。demo 已保留。"
            )
        self.alias = alias
        self.state = self.root / ".archive" / alias
        self.archive = self.root / "exports" / alias
        self.account = "纸舟实验室" if demo else ""

    @property
    def config(self):
        return self.state / "config.json"

    def initialize(self, name):
        name = validate_name(name)
        self.state.mkdir(parents=True, exist_ok=True)
        if any(p.name != "lock" for p in self.state.iterdir()) or self.archive.exists():
            raise ValueError(
                "该目录已有配置或历史数据。请保留现有目录，使用新的 WX_ARCHIVE_PROFILE 别名。"
            )
        with self.config.open("x", encoding="utf-8") as fp:
            json.dump({"account": name}, fp, ensure_ascii=False, indent=2)
            fp.write("\n")
        self.account = name

    def read_account(self):
        if not self.config.is_file():
            raise ValueError("尚未配置该账号。请先运行 ./wechat init")
        obj = json.loads(self.config.read_text(encoding="utf-8"))
        if not isinstance(obj, dict):
            raise ValueError("账号配置格式错误。")
        self.account = validate_name(obj.get("account"))


settings = Settings()
