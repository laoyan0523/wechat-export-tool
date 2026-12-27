async function catalog(p, task, start = 1, end = 0, incremental = false) {
  await ensure(state + "/pages");
  const ready = () =>
    p.waitForFunction(
      () =>
        (document.querySelector(".weui-desktop-pagination__num_current") ||
          !document.querySelector(".weui-desktop-pagination")) &&
        document.querySelector(".weui-desktop-mass__content"),
      undefined,
      { timeout: 15000 },
    );
  await ready();
  if (
    !(await p.evaluate(
      (name) =>
        document.body.innerText
          .split("\n")
          .some((line) => line.trim() === name),
      account,
    ))
  )
    throw Error("账号与归档目标不一致");
  const total = await p.evaluate(() =>
    Math.max(
      document.querySelector(".weui-desktop-pagination") ? 0 : 1,
      ...Array.from(
        document.querySelectorAll(".weui-desktop-pagination__num"),
        (n) => Number(n.innerText.trim()) || 0,
      ),
    ),
  );
  if (!Number.isInteger(total) || total < 1) throw Error("无法识别总页数");
  const prev = await read(state + "/scan.json").catch(() => ({}));
  if (!incremental && start > 1) {
    // A new post may have shifted the cursor after an interruption.
    const initial = await read(state + "/pages/1.json").catch(() => []);
    const first = await p.evaluate(
      () => document.querySelector("a.weui-desktop-mass-appmsg__title")?.href,
    );
    if (
      !first ||
      prev.total !== total ||
      first !== initial.find((r) => r.url)?.url
    )
      start = 1;
  }
  if (!incremental && start === 1)
    await save(state + "/scan.json", {
      total,
      done: 0,
      started: new Date().toISOString(),
    });
  let known = new Set();
  if (incremental) {
    if (!prev.complete) throw Error("请先完成全量扫描");
    const records = await read(state + "/catalog.json");
    known = new Set(records.map((x) => x.id));
  }
  let unchanged = 0;
  for (let page = start; page <= Math.min(end || total, total); page++) {
    if ((await no(p)) !== page) {
      const snap = (await p.snapshot({ scope: "full_page" }))
        .split("\n")
        .map((s) => s.trim());
      const ref = (s) => "@" + s.match(/ref=(\d+)/)[1];
      const inp = ref(snap.find((s) => s.startsWith("spinbutton [ref=")));
      const jump = ref(snap[snap.indexOf('text "跳转"') - 1]);
      const old = await p.evaluate(() =>
        document
          .querySelector(".weui-desktop-mass__content")
          ?.innerText.slice(0, 100),
      );
      await p.fill(inp, String(page));
      await p.click(jump);
      try {
        await p.waitForFunction(
          ([expected, first]) => {
            const val = document
              .querySelector(".weui-desktop-mass__content")
              ?.innerText.slice(0, 100);
            return (
              Number(
                document
                  .querySelector(".weui-desktop-pagination__num_current")
                  ?.innerText.trim(),
              ) === expected &&
              val &&
              val !== first
            );
          },
          [page, old],
          { timeout: 18000 },
        );
      } catch (err) {
        if (
          await p.evaluate(() =>
            /扫一扫|安全验证|验证后继续/.test(document.body.innerText),
          )
        )
          return handoff(task, "请在公众号后台完成验证");
        throw Error("翻页失败，第 " + page + " 页");
      }
    }
    const data = await p.evaluate(() => {
      const rows = [
        ...document.querySelectorAll(".weui-desktop-mass__content"),
      ];
      return rows.map((row, slot) => {
        const text = (s) => row.querySelector(s)?.innerText.trim() || "";
        const date =
          text(".weui-desktop-mass__time") ||
          row.innerText.split("\n")[0].trim();
        const status = row.innerText.split("\n")[1]?.trim() || "";
        const titles = [
          ...row.querySelectorAll(".weui-desktop-mass-appmsg__title"),
        ];
        const links = titles.filter(
          (a) =>
            a.innerText.trim() !== "已修改" ||
            a.href?.startsWith("https://mp.weixin.qq.com/s/"),
        );
        const modified = titles.length !== links.length;
        const items = links.map((a, j) => {
          let url = "";
          if (a.href) {
            const u = new URL(a.href, location.href);
            if (
              u.hostname === "mp.weixin.qq.com" &&
              /^\/s(\/|$)/.test(u.pathname)
            ) {
              u.protocol = "https:";
              u.hash = "";
              for (const key of [...u.searchParams.keys()])
                if (!["__biz", "mid", "idx", "sn"].includes(key))
                  u.searchParams.delete(key);
              if (u.pathname !== "/s" || u.searchParams.has("mid"))
                url = u.href;
            }
          }
          const thumb = a
            .closest(".weui-desktop-mass-appmsg")
            ?.querySelector(".weui-desktop-mass-appmsg__thumb");
          const c = thumb
            ? getComputedStyle(thumb).backgroundImage.split('"')[1]
            : "";
          const cover =
            c && new URL(c, location.href).hostname.endsWith(".qpic.cn")
              ? c
              : "";
          return {
            modified,
            kind: url ? "article" : "unavailable",
            title: a.innerText
              .trim()
              .split("\n")[0]
              .replace(/\u00a0/g, " "),
            idx: j + 1,
            group: links.length,
            url,
            cover,
            original: a.innerText.includes("原创"),
          };
        });
        if (!items.length) {
          const body = text(".weui-desktop-mass-text__bd.js_text_el");
          const media = row.querySelector(".weui-desktop-mass-media");
          items.push({
            kind: body ? "text" : "other",
            body,
            title: body
              ? body.slice(0, 32)
              : row.innerText.split("\n")[2]?.slice(0, 90) || "无标题",
            type: media?.className || "",
            idx: 1,
            group: 1,
            url: "",
          });
        }
        return { slot: slot + 1, date, status, items };
      });
    });
    if (!data.length || (await no(p)) !== page)
      throw Error("空页或页码变化 " + page);
    for (const d of data) {
      const now = new Date(Date.now() + 8 * 3600000);
      if (/^(今天|昨天|前天)/.test(d.date)) {
        const off = ["今天", "昨天", "前天"].indexOf(d.date.slice(0, 2));
        const t = new Date(now.getTime() - off * 86400000);
        d.date =
          t.getUTCFullYear() +
          "年" +
          String(t.getUTCMonth() + 1).padStart(2, "0") +
          "月" +
          String(t.getUTCDate()).padStart(2, "0") +
          "日";
      } else if (/^\d+月/.test(d.date)) {
        d.date = now.getUTCFullYear() + "年" + d.date;
      }
    }
    const rows = data.flatMap(({ items, ...group }) =>
      items.map((item) => ({
        ...group,
        ...item,
        page,
        id: digest(
          item.url ||
            [group.date, item.kind, item.body || item.title, item.idx].join(
              "|",
            ),
        ),
      })),
    );
    if (rows.some((x) => !x.date || !x.status)) throw Error("缺少发表信息");
    await save(
      state + "/pages/" + (incremental ? "new-" : "") + page + ".json",
      rows,
    );
    if (!incremental)
      await save(state + "/scan.json", {
        total,
        done: page,
        complete: page === total,
        updated: new Date().toISOString(),
      });
    console.log(
      "PAGE",
      page,
      total,
      data.length,
      rows.length,
      rows
        .filter((x) => x.kind !== "article")
        .map((x) => x.kind)
        .join(","),
    );
    if (incremental) {
      unchanged = rows.every((row) => known.has(row.id)) ? unchanged + 1 : 0;
      if (unchanged >= 2 || page === total) {
        await save(state + "/increment.json", {
          pages: page,
          total,
          updated: new Date().toISOString(),
        });
        return;
      }
    }
  }
}
