// Run inside ego-browser nodejs. Only article pages and public image resources.
async function capture(p, item, dest) {
  const isAlbum = await p.evaluate(
    () => !!document.querySelector("#js_image_content"),
  );
  if (isAlbum) {
    // The first painted photo is a placeholder, the actual carousel mounts later.
    await p.waitForFunction(
      () =>
        document.querySelector(".share_media img:not(#img_item_placeholder)") &&
        document.querySelectorAll(".share_media .swiper_item_img").length >=
          Math.max(
            1,
            Number(document.querySelector(".swiper_tips_right")?.innerText) ||
              1,
          ) +
            1,
      undefined,
      { timeout: 30000 },
    );
    const count = await p.evaluate(() =>
      Math.max(
        1,
        Number(document.querySelector(".swiper_tips_right")?.innerText) || 0,
        document.querySelectorAll(".swiper_indicator_item_pc").length,
        document.querySelectorAll(".share_media img:not(#img_item_placeholder)")
          .length,
      ),
    );
    // A long carousel keeps only a moving window of image elements.
    const gallery = [];
    for (let j = 0; j < count; j++) {
      const loaded = await p.evaluate((j) => {
        const x = document
          .querySelectorAll(".share_media:not(#img_list) .swiper_item_img")
          [j]?.querySelector("img");
        return x?.complete && x.naturalWidth > 1;
      }, j);
      if (!loaded && count > 1) {
        await p.snapshot({ scope: "full_page" });
        const target = count > 6 ? Math.max(0, Math.min(j - 2, count - 3)) : j;
        await p.evaluate(
          (j) =>
            document.querySelectorAll(".swiper_indicator_item_pc")[j]?.click(),
          target,
        );
      }
      await p.waitForFunction(
        (j) => {
          const x = document
            .querySelectorAll(".share_media:not(#img_list) .swiper_item_img")
            [j]?.querySelector("img");
          return x?.complete && x.naturalWidth > 1;
        },
        j,
        { timeout: 30000 },
      );
      gallery.push(
        await p.evaluate((j) => {
          const x = document
            .querySelectorAll(".share_media:not(#img_list) .swiper_item_img")
            [j].querySelector("img");
          return {
            src: x.currentSrc || x.src,
            w: x.naturalWidth,
            h: x.naturalHeight,
          };
        }, j),
      );
    }
    item.gallery = gallery;
  }
  const inputs = await p.evaluate(() =>
    [...document.querySelectorAll("#js_content img")]
      .map((x, j) => (x.naturalWidth > 1 ? null : j))
      .filter((i) => i !== null),
  );
  for (const j of inputs) {
    if (
      !(await p.evaluate((j) => {
        const x = document.querySelectorAll("#js_content img")[j];
        if (!x || x.naturalWidth > 1) return false;
        x.scrollIntoView({ block: "center" });
        return true;
      }, j))
    )
      continue;
    try {
      await p.waitForFunction(
        (j) =>
          document.querySelectorAll("#js_content img")[j]?.naturalWidth > 1,
        j,
        { timeout: 1600 },
      );
    } catch {}
  }
  const info = await p.evaluate((gallery) => {
    const text = (selector) =>
      document.querySelector(selector)?.innerText.trim() || "";
    const album = document.querySelector("#js_image_content");
    const video = !!document.querySelector("#js_video_page_title");
    const original = video
      ? document.querySelector("#js_common_share_desc")
      : album
        ? document.querySelector("#js_image_desc") || album
        : document.querySelector("#js_content");
    if (
      !original ||
      (!original.innerText.trim() && !original.querySelector("img"))
    )
      return null;
    const base = original.cloneNode(true);
    const srcs = [...original.querySelectorAll("*")],
      dsts = [...base.querySelectorAll("*")];
    const entries = [];
    const add = (type, urls, w, h) => {
      const num = entries.length;
      entries.push({
        type,
        urls: Array.from(
          new Set(urls.filter((s) => s && /^(https?:|data:image)/i.test(s))),
        ),
        w,
        h,
      });
      return "WXASSET" + num + "END";
    };
    for (let n = 0; n < srcs.length; n++) {
      const a = srcs[n],
        b = dsts[n];
      if (a.closest(".video_iframe, .appmsg_video")) {
        if (a.matches(".video_iframe, .appmsg_video")) b.remove();
        continue;
      }
      if (a.localName === "image" && a.closest("svg")) {
        const src = a.getAttribute("href") || a.getAttribute("xlink:href");
        if (src) {
          const parent = b.closest("svg");
          if (parent) {
            const picture = document.createElement("img");
            picture.setAttribute("src", add("img", [src], 0, 0));
            parent.before(picture);
          }
        }
      }
      if (a.localName === "img") {
        const addr = [
          a.currentSrc,
          a.src,
          a.dataset.src,
          a.dataset.original,
        ].filter(Boolean);
        if (addr.length) {
          if (a.naturalWidth <= 1 && a.dataset.src) addr.unshift(a.dataset.src);
          b.setAttribute(
            "src",
            add("img", addr, a.naturalWidth, a.naturalHeight),
          );
          b.removeAttribute("srcset");
        }
      }
      if (a.localName === "a" && a.href) b.setAttribute("href", a.href);
      if (
        [
          "iframe",
          "video",
          "mpvideo",
          "mp-common-videosnap",
          "mpvoice",
          "audio",
          "mp-common-mpaudio",
        ].includes(a.localName)
      ) {
        b.dataset.offlineMedia = a.localName;
      }
      const bg = getComputedStyle(a).backgroundImage;
      if (
        a.localName !== "img" &&
        bg &&
        bg.includes("url(") &&
        !bg.includes("data:image/svg+xml")
      ) {
        b.style.backgroundImage = bg.replace(
          /url\("([^"]+)"\)/g,
          (m, u) => 'url("' + add("bg", [u], 0, 0) + '")',
        );
      }
    }
    if (album) {
      const block = document.createElement("section");
      for (const photo of gallery) {
        const el = document.createElement("img");
        el.setAttribute("src", add("img", [photo.src], photo.w, photo.h));
        block.append(el);
      }
      base.prepend(block);
    }
    const typ = Array.from(new Set(srcs.map((x) => x.localName)));
    const cover =
      document.querySelector('meta[property="og:image"]')?.content || "";
    let plain = original.innerText;
    for (const el of original.querySelectorAll(
      ".video_iframe, .appmsg_video",
    )) {
      if (el.innerText.trim()) plain = plain.replace(el.innerText, "");
    }
    const inlineVideo = !!original.querySelector(".video_iframe,.appmsg_video");
    return {
      video,
      inlineVideo,
      albumCount: album
        ? Math.max(
            1,
            Number(text(".swiper_tips_right")) || 0,
            document.querySelectorAll(".swiper_indicator_item_pc").length,
          )
        : 0,
      album: !!album,
      title:
        text("#activity-name") ||
        text("#js_image_content h1") ||
        text("#js_video_page_title") ||
        document.title,
      account: text("#js_name") || text("#js_wx_follow_nickname"),
      author: text("#js_author_name") || text("#js_author_name_text"),
      published: text("#publish_time"),
      copyright: text("#copyright_logo"),
      body: base.innerHTML,
      plain,
      rawtext: original.textContent,
      tags: typ,
      entries,
      cover,
      containerStyle: original.getAttribute("style") || "",
      imgs: base.querySelectorAll("img").length,
    };
  }, item.gallery);
  if (info?.album && info.imgs < info.albumCount)
    throw Error("incomplete album");
  if (!info) throw Error("no readable body");
  if (info.account && info.account !== account)
    throw Error("unexpected publisher");
  if (info.album && item.gallery?.length !== info.albumCount)
    throw Error("incomplete album");
  if (info.album && !info.title) info.title = item.title;
  info.listTitle = item.title;
  info.listModified = !!item.modified;
  info.listStatus = item.status;
  info.url = item.url;
  info.page = item.page;
  info.listDate = item.date;
  if (!info.published && info.album) info.published = item.date;
  if (!info.title || !info.published || (!info.plain.trim() && !info.imgs))
    throw Error("missing_metadata");
  if (info.cover || item.cover)
    info.entries.push({
      type: "cover",
      urls: [info.cover, item.cover].filter(Boolean),
      w: 0,
      h: 0,
    });
  const ft = (await p.cdp("Page.getResourceTree")).frameTree;
  const load = async (u, fromPage) => {
    if (u.startsWith("data:image/") && u.includes(";base64,"))
      return Buffer.from(u.split(";base64,")[1], "base64");
    let parsed;
    try {
      parsed = new URL(u);
    } catch {
      return null;
    }
    if (
      !["http:", "https:"].includes(parsed.protocol) ||
      parsed.port ||
      parsed.username ||
      parsed.password
    )
      return null;
    if (
      !/(^|\.)(qpic\.cn|qlogo\.cn|wechat\.com|weixin\.qq\.com|gtimg\.cn)$/.test(
        parsed.hostname,
      )
    )
      return null;
    if (fromPage) {
      try {
        const val = await p.cdp("Page.getResourceContent", {
          frameId: ft.frame.id,
          url: u,
        });
        if (val.base64Encoded && val.content.length > 16)
          return Buffer.from(val.content, "base64");
      } catch {}
      return null;
    }
    try {
      parsed.protocol = "https:";
      const resp = await fetch(parsed.href, {
        signal: AbortSignal.timeout(9000),
        redirect: "error",
      });
      if (resp.ok && resp.headers.get("content-type")?.startsWith("image/"))
        return Buffer.from(await resp.arrayBuffer());
    } catch {}
    return null;
  };
  const valid = (buf) => {
    if (!buf || buf.length < 16) return false;
    if (buf.toString("ascii", 0, 4) === "RIFF")
      return buf.readUInt32LE(4) + 8 === buf.length;
    if (buf[0] === 137 && buf.toString("ascii", 1, 4) === "PNG")
      return buf.subarray(-32).includes("IEND");
    if (buf[0] === 255 && buf[1] === 216)
      return buf.subarray(-256).includes(Buffer.from([255, 217]));
    return (
      /^(GIF|<\?xml|<svg)/.test(buf.toString("utf8", 0, 20)) ||
      buf.toString("ascii", 4, 8) === "ftyp"
    );
  };
  const cache = new Map();
  for (const [num, a] of info.entries.entries()) {
    const urls = a.urls;
    let buf = null;
    for (const pageFirst of [true, false]) {
      for (const u of urls) {
        buf = cache.get(u) || (await load(u, pageFirst));
        if (valid(buf)) {
          cache.set(u, buf);
          a.via = pageFirst ? "browser" : "asset";
          break;
        }
      }
      if (valid(buf)) break;
    }
    if (valid(buf)) {
      await fs.writeFile(dest + "/" + num + ".bin", buf);
      a.bytes = buf.length;
      a.hash = createHash("sha256").update(buf).digest("hex");
    }
  }

  await save(dest + "/page.json", info);
  return info.entries.filter((x) => !x.bytes).length;
}

async function download(task, queue, concurrency) {
  const jobs = await read(state + "/" + queue + ".json");
  if (!jobs.length) {
    console.log("DONE 0");
    return;
  }
  const tabs = await task.tabs();
  const owned = tabs.filter((t) => t.openedBy !== "unknown").map((t) => t.page);
  if (!owned.length) throw Error("请先建立工具自己的标签页");
  const num = Math.min(
    jobs.length,
    concurrency,
    5 - tabs.length + owned.length,
  );
  const pages = owned.slice(0, num);
  while (pages.length < num) pages.push(await task.newPage());
  let stop = false,
    promptPage = null,
    completed = 0,
    failed = 0,
    cursor = 0;
  const errors = state + "/errors";
  await ensure(errors);
  await ensure(state + "/raw");
  async function worker(p) {
    while (!stop && cursor < jobs.length) {
      const item = jobs[cursor++];
      const url = new URL(item.url);
      if (
        url.origin !== "https://mp.weixin.qq.com" ||
        url.username ||
        url.password ||
        !/^\/s(\/|$)/.test(url.pathname) ||
        digest(item.url) !== item.id
      )
        throw Error("invalid article");
      const dir = state + "/raw/" + item.id;
      const rev = String(Date.now());
      let reason = "save_failed";
      try {
        const prev = await read(dir + "/current.json").catch(() => null);
        if (prev?.complete && !item.force) {
          completed++;
          continue;
        }
        reason = "navigation";
        try {
          await p.goto(item.url, { timeout: 22000 });
        } catch (e) {
          if (!String(e.message).includes("navigation committed")) throw e;
          const current = await p.url();
          if (current.split("#")[0] !== item.url.split("#")[0]) throw e;
        }
        if (
          !(await p.evaluate(
            () =>
              document.querySelector("#js_content")?.innerText.trim() &&
              document.querySelector("#publish_time")?.innerText.trim(),
          ))
        ) {
          try {
            await p.waitForFunction(
              () =>
                document.querySelector("#js_content")?.innerText.trim() &&
                document.querySelector("#publish_time")?.innerText.trim(),
              undefined,
              { timeout: 4500 },
            );
          } catch {}
        }
        const check = await p.evaluate(() => {
          const a = document.querySelector("#js_content");
          const msg = document.body.innerText.slice(0, 240);
          if (
            a &&
            (a.innerText.trim() || a.querySelector("img")) &&
            (document.querySelector("#activity-name") ||
              document.querySelector("#js_image_content") ||
              document.querySelector("#js_video_page_title"))
          )
            return "ok";
          if (
            /请完成验证|安全验证|环境异常|验证后继续|去验证|验证码|访问过于频繁|频繁访问|请先登录/.test(
              msg,
            )
          )
            return "verify";
          if (/删除|违规|无法查看|已被屏蔽|已停止访问|已失效/.test(msg))
            return "unavailable";
          return "no_article";
        });
        if (check === "verify") {
          stop = true;
          promptPage = p.label;
          break;
        }
        if (check !== "ok") {
          reason = check;
          throw Error(check);
        }
        if (stop) break;
        reason = "capture";
        const dest = dir + "/" + rev;
        await ensure(dest);
        const missing = await capture(p, item, dest);
        if (!missing || !prev?.complete)
          await save(dir + "/current.json", {
            rev,
            complete: !missing,
            missing,
            metadata: JSON.stringify([
              item.title,
              !!item.modified,
              item.status,
            ]),
          });
        if (!missing)
          await save(errors + "/" + item.id + ".json", {
            reason: "ok",
            at: new Date().toISOString(),
          });
        if (missing) {
          reason = "missing_" + missing;
          throw Error(reason);
        }
        completed++;
        if (completed % 5 === 0)
          console.log("OK", completed, "/", jobs.length, "issues", failed);
      } catch (e) {
        if (/control|closed|user took|handed off/i.test(e.message)) {
          stop = true;
          throw Error("任务控制已变化");
        }
        failed++;
        await save(errors + "/" + item.id + ".json", {
          reason,
          at: new Date().toISOString(),
        });
        console.log("CHECK", item.id, reason);
      }
    }
  }
  await Promise.all(pages.map(worker));
  console.log("BATCH", completed, failed, "of", jobs.length);
  if (promptPage) {
    return handoff(task, "文章页面需要本人验证 " + promptPage);
  }
  for (const p of pages.slice(1)) await p.close();
}
