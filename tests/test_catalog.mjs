// Offline EGO adapter test using plain JS objects. No browser or network.
import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

const source = await Promise.all(
  ["common", "start", "catalog", "download", "verify"].map((name) =>
    readFile(new URL("../browser/" + name + ".js", import.meta.url), "utf8"),
  ),
);
const AsyncFunction = (async () => {}).constructor;
const invoke = new AsyncFunction(
  "state",
  "spaceName",
  "listTaskSpaces",
  "createTaskSpace",
  "document",
  'const location = {href: "https://mp.weixin.qq.com/"};' +
    source.join("\n") +
    "\nif(await openCatalog()) await catalog(selected,task);",
);

async function fixture(t, displayName) {
  const state = await mkdtemp(join(tmpdir(), "wx-test-"));
  t.after(async () => rm(state, { recursive: true, force: true }));
  await writeFile(
    join(state, "config.json"),
    JSON.stringify({ account: "纸舟实验室" }),
  );
  const anchor = {
    innerText: "虚构的标题",
    href: "https://mp.weixin.qq.com/s/demo?from=sample#link",
    closest: () => null,
  };
  const row = {
    innerText: "2025年1月2日\n已发表\n虚构的标题",
    querySelector: () => null,
    querySelectorAll: () => [anchor],
  };
  const document = {
    body: { innerText: "后台\n" + displayName + "\n发表记录" },
    querySelector: (s) => (s === ".weui-desktop-mass__content" ? row : null),
    querySelectorAll: (s) => (s === ".weui-desktop-mass__content" ? [row] : []),
  };
  const page = {
    goto: async (u) => assert.equal(u, "https://mp.weixin.qq.com/"),
    snapshot: async () => 'anchor "发表记录" [ref=2]',
    click: async (ref) => assert.equal(ref, "@2"),
    evaluate: (fn, x) => fn(x),
    waitForFunction: async (fn) => assert.ok(fn()),
  };
  const run = () =>
    invoke(
      state,
      "local-test",
      () => [],
      () => ({ page: () => page }),
      document,
    );
  return { state, run };
}

test("a single page without pagination is committed with a clean link", async (t) => {
  const { state, run } = await fixture(t, "纸舟实验室");
  await run();
  const progress = JSON.parse(await readFile(join(state, "scan.json")));
  const rows = JSON.parse(await readFile(join(state, "pages", "1.json")));
  assert.equal(progress.complete, true);
  assert.equal(progress.total, 1);
  assert.equal(rows.length, 1);
  assert.equal(rows[0].url, "https://mp.weixin.qq.com/s/demo");
  assert.equal(rows[0].kind, "article");
});

test("a substring of a different account name is insufficient", async (t) => {
  const { run } = await fixture(t, "纸舟实验室分部");
  await assert.rejects(run, /请检查所选账号/);
});
