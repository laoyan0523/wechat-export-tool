// The task space is reserved for this local archive. Never inspect other tabs.
const NAME = spaceName;
const entry = (await listTaskSpaces()).find((s) => s.name === NAME);
const task = !entry
  ? await createTaskSpace(NAME)
  : entry.ownership === "user"
    ? await claimTaskSpace(NAME)
    : entry.ownership === "agentDelegatedToUser"
      ? await takeOverTaskSpace(NAME)
      : await useTaskSpace(NAME);
const selected =
  entry?.ownership === "agentDelegatedToUser"
    ? task.userPage()
    : task.page("p1");
async function openCatalog() {
  const p = selected;
  if (entry?.ownership !== "agentDelegatedToUser")
    await p.goto("https://mp.weixin.qq.com/");
  const menu = async () => {
    const lines = (await p.snapshot({ scope: "full_page" })).split("\n");
    return lines
      .find((s) => s.includes('anchor "发表记录"'))
      ?.match(/ref=(\d+)/)?.[1];
  };
  const ref = await menu();
  if (!ref) {
    if (
      await p.evaluate(() =>
        /扫码|登录|验证|扫一扫/.test(document.body.innerText),
      )
    ) {
      await handoff(task, "请扫码登录本人公众号，完成后再次运行同一命令");
      return false;
    }
    throw Error("未找到发表记录，请检查当前账号");
  }
  if (
    !(await p.evaluate(
      (name) =>
        document.body.innerText
          .split("\n")
          .some((line) => line.trim() === name),
      account,
    ))
  )
    throw Error("请检查所选账号");
  await p.click("@" + ref);
  return true;
}
