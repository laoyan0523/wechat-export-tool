#!/usr/bin/env python3
"""Local archive CLI. All web activity runs in the EGO Lite task space."""

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys

import library
import localqa
from settings import ROOT, settings
from store import commit_catalog, current, digest, load, pending, save, status


class Attention(Exception):
    """Browser was handed off. Do not take control again until the next invocation."""


class Ego:
    def __init__(self):
        self.active = False

    def run(self, modules, call):
        if not self.active:
            guide = subprocess.check_output(
                ["ego-browser", "skill"], text=True, stderr=subprocess.STDOUT
            )
            if "end of guide" not in guide:
                raise RuntimeError("请检查 EGO Lite 安装及版本")
        start = (
            (ROOT / "browser/start.js").read_text()
            if not self.active
            else "const task=await useTaskSpace(spaceName);"
        )
        paths = dict(
            state=str(settings.state),
            archiveRoot=str(settings.archive),
            spaceName="WeChat Archive " + digest(str(settings.state))[:12],
        )
        code = [
            "const { state, archiveRoot, spaceName } = " + json.dumps(paths) + ";",
            (ROOT / "browser/common.js").read_text(),
            start,
        ]
        code.extend((ROOT / "browser" / (f + ".js")).read_text() for f in modules)
        code.append(call)
        self.active = True
        output = []
        handoff = False
        with subprocess.Popen(
            ["ego-browser", "nodejs", "-e", "\n".join(code)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as proc:
            for line in proc.stdout:
                # Never forward browser histories, request query strings or credentials.
                line = line.rstrip()
                if re.fullmatch(r"(?:PAGE|BATCH|CHECK|OK|checked|DONE) [a-z0-9/, _]+", line):
                    print(line, flush=True)
                handoff |= "NEEDS_USER" in line or " user_control:" in line
                output.append(line)
                if len(output) > 20:
                    output.pop(0)
            rc = proc.wait()
        if handoff:
            raise Attention("请在 EGO Lite 完成扫码或页面验证，完成后重新运行刚才的命令。")
        if rc:
            for message in (
                "请检查所选账号",
                "账号与归档目标不一致",
                "未找到发表记录",
                "翻页失败",
                "无法识别总页数",
                "任务控制已变化",
            ):
                if any(message in line for line in output):
                    raise RuntimeError(message + "。请检查 EGO Lite 和账号配置。")
            raise RuntimeError(f"EGO Lite 退出码 {rc}。请在本机检查登录状态与后台页面。")

    def finish(self):
        if self.active:
            self.run([], "await task.finish({keep:[]});")
            self.active = False


def scan(ego, update=False, restart=False):
    prev = load(settings.state / "scan.json", {})
    start = 1
    if not restart and not update and not prev.get("complete"):
        start = max(prev.get("done", 0), 1)  # repeat last page to cover an interrupted write
    ego.run(
        ["catalog"],
        f"if(await openCatalog()) await catalog(selected,task,{start},0,{json.dumps(update)});",
    )
    return commit_catalog(update)


def retrieve(ego, rows, args):
    # A crash after saving a fetched revision but before writing the catalog must
    # not trigger a second download of that same revision.
    settle(rows)
    jobs = pending(rows, refresh=args.refresh, verify=True)
    if args.limit is not None:
        jobs = jobs[: args.limit]
    print(f"计划下载 {len(jobs)} 条，已校验的本地文件将复用。", flush=True)
    for start in range(0, len(jobs), 40):
        batch = jobs[start : start + 40]
        save(settings.state / "jobs.json", batch)
        ego.run(["download"], f'await download(task,"jobs",{args.workers});')
        settle(rows)
        print(f"进度 {min(start + 40, len(jobs))}/{len(jobs)}", flush=True)


def settle(rows):
    changed = False
    for row in rows:
        if row.get("changed"):
            _, body, complete = current(row)
            if complete and (row["title"], row["status"], bool(row.get("modified"))) == (
                body.get("listTitle"),
                body.get("listStatus"),
                body.get("listModified"),
            ):
                row.pop("changed")
                changed = True
    if changed:
        save(settings.state / "catalog.json", rows)


def execute(args):
    ego = Ego()
    cmd = args.command
    if cmd == "status":
        status()
        return 0
    if cmd == "verify":
        library.verify()
        return 0
    if cmd == "pack":
        library.package()
        return 0
    if cmd == "check-browser":
        library.verify()
        localqa.prepare()
        ego.run(["verify"], "await checkLocal(task);")
        results = load(settings.state / "local-check.json")
        issues = [
            x
            for x in results
            if not all([x["title"], x["text"], x["imgs"]]) or x["errors"] or x["external"]
        ]
        ego.finish()
        print("浏览器内容异常", len(issues), "横向溢出", sum(x["overflow"] for x in results))
        return int(bool(issues))
    rows = load(settings.state / "catalog.json", [])
    progress = load(settings.state / "scan.json", {})
    # Complete a scan if the process stopped between the final page and catalog commit.
    if cmd in ("update", "resume") and progress.get("complete"):
        inc = load(settings.state / "increment.json", {})
        committed = load(settings.state / "committed.json", {})
        latest = max(progress.get("updated", ""), inc.get("updated", ""))
        if latest > committed.get("updated", ""):
            rows = commit_catalog(inc.get("updated") == latest)
    if cmd in ("scan", "full"):
        rows = scan(ego, restart=cmd == "full")
    elif cmd in ("update", "resume"):
        if not progress.get("complete") or not rows:
            rows = scan(ego)
        elif cmd == "update":
            rows = scan(ego, update=True)
    if cmd == "scan":
        status()
        ego.finish()
        return 0
    if cmd != "build":
        retrieve(ego, rows, args)
    issues = library.build(args.rebuild)
    waiting = len(pending(rows))
    if args.zip:
        library.package()
    ego.finish()
    print("需复核或待处理", issues, "待重试下载", waiting)
    return int(bool(issues or waiting))


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description="WeChat Export Tool · 公众号历史文章本地归档")
    cli.add_argument(
        "command",
        choices=[
            "init",
            "demo",
            "full",
            "scan",
            "resume",
            "update",
            "status",
            "build",
            "verify",
            "check-browser",
            "pack",
        ],
        help="设置公众号 / 离线示例 / 全量扫描并补齐 / 只扫描 / 续传 / 增量 / 状态 / 离线构建 / 校验 / 浏览器校验 / 打包",
    )
    cli.add_argument(
        "--workers", type=int, choices=[1, 2, 3], default=2, help="并行的 EGO 标签页数量"
    )
    cli.add_argument("--limit", type=int, help="本轮最多下载多少条")
    cli.add_argument("--refresh", action="store_true", help="重新读取已有文章，检查静默修改")
    cli.add_argument("--rebuild", action="store_true", help="从本地素材重建全部文件")
    cli.add_argument("--zip", action="store_true", help="同时更新压缩包")
    args = cli.parse_args()
    if args.limit is not None and args.limit < 0:
        cli.error("limit 应大于或等于 0")
    try:
        settings.select(os.getenv("WX_ARCHIVE_PROFILE", "main"), demo=args.command == "demo")
        settings.state.mkdir(parents=True, exist_ok=True)
    except (ValueError, OSError) as exc:
        cli.error(str(exc))
    with (settings.state / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("已有归档任务正在执行。", file=sys.stderr)
            return 1
        try:
            if args.command == "init":
                if settings.config.exists():
                    raise ValueError(
                        "该账号已初始化。如需备份其他账号，请设置新的 WX_ARCHIVE_PROFILE。"
                    )
                settings.initialize(input("请输入公众号后台显示的完整名称（无需密码）\n> "))
                print("本地配置已保存，可运行 ./wechat full --limit 10")
                return 0
            if args.command == "demo":
                from demo import run

                return run()
            settings.read_account()
            return execute(args)
        except Attention as e:
            print(e, file=sys.stderr)
            return 2
        except KeyboardInterrupt:
            print("已中止。重新运行 resume 会复用已保存的记录。", file=sys.stderr)
            return 130
        except (OSError, EOFError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
            print(e, file=sys.stderr)
            return 1


if __name__ == "__main__":
    sys.exit(main())
