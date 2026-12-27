const fs = await import("node:fs/promises");
const { createHash } = await import("node:crypto");
const digest = (s) => createHash("sha256").update(s).digest("hex").slice(0, 24);
const ensure = (path) => fs.mkdir(path, { recursive: true, mode: 0o700 });
const save = async (path, data) => {
  const tmp = path + ".part";
  await fs.writeFile(tmp, JSON.stringify(data), { mode: 0o600 });
  await fs.rename(tmp, path);
};
const read = async (path) => JSON.parse(await fs.readFile(path, "utf8"));
const account = (await read(state + "/config.json")).account.trim();
const no = async (p) =>
  p.evaluate(() =>
    Number(
      document
        .querySelector(".weui-desktop-pagination__num_current")
        ?.innerText.trim() ||
        (document.querySelector(".weui-desktop-mass__content") &&
        !document.querySelector(".weui-desktop-pagination")
          ? 1
          : 0),
    ),
  );
const handoff = async (task, reason) => {
  console.log("NEEDS_USER", reason);
  await task.handOff();
};
