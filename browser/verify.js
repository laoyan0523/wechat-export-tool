async function checkLocal(task) {
  const { pathToFileURL } = await import("node:url");
  const root = archiveRoot + "/";
  const queue = await read(state + "/check-pages.json");
  const pages = [task.page("p1"), await task.newPage(), await task.newPage()];
  let ix = 0;
  const result = [];
  async function worker(p) {
    for (;;) {
      const m = queue[ix++];
      if (!m) break;
      if (!/^\d{4}\/\d{4}-\d{2}-\d{2}_[0-9a-f]+$/.test(m.folder))
        throw Error("Invalid path");
      await p.goto(pathToFileURL(root + m.folder + "/article.html").href);
      const data = await p.evaluate(async (paths) => {
        const a = document.querySelector("article");
        const imgs = [...a.querySelectorAll("img")];
        const body = imgs.length;
        for (const name of paths) {
          const i = new Image();
          i.src = name;
          imgs.push(i);
        }
        const errors = [];
        for (const i of imgs) {
          try {
            await i.decode();
            if (!i.naturalWidth) errors.push(i.getAttribute("src"));
          } catch {
            errors.push(i.getAttribute("src"));
          }
        }
        return {
          text: a.innerText.replace(/[\s\u200b\u200c\u200d\ufeff]+/g, ""),
          title: document.querySelector("h1")?.innerText,
          body,
          errors,
          requests: performance
            .getEntriesByType("resource")
            .filter((x) => /^https?:/.test(x.name)).length,
          overflow: document.documentElement.scrollWidth > innerWidth + 1,
        };
      }, m.extra);
      const r = {
        id: m.id,
        text: digest(data.text) === m.hash,
        title: data.title?.trim() === m.title.trim(),
        imgs: data.body === m.n,
        errors: data.errors,
        external: data.requests,
        overflow: data.overflow,
      };
      result.push(r);
      if (result.length % 50 === 0) console.log("checked", result.length);
    }
  }
  await Promise.all(pages.map(worker));
  await save(state + "/local-check.json", result);
  console.log(
    "checked",
    result.length,
    "issues",
    result
      .filter(
        (x) =>
          !x.text ||
          !x.title ||
          !x.imgs ||
          x.errors.length ||
          x.external ||
          x.overflow,
      )
      .map((x) => x.id)
      .slice(0, 15),
  );
  for (const page of pages.slice(1)) await page.close();
}
