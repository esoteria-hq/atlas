// `menu <item id>`: choose an item of the app menu, which is the Mac's alone and out of CDP's
// reach, through the app's verify call (`up --atlas-verify`): the app chooses the item itself.

export async function menuCommand({ state, args, withMain, fail }) {
  const [id] = args;
  if (!id) fail("menu needs <item id> (help-send-logs)");
  await withMain(state, async (page) => {
    const chose = await page.evaluate((item) => window.atlas.verify?.menuItem?.(item) ?? null, id);
    if (chose === null) fail("this run's app has no menu call: down, then up again with --atlas-verify");
    if (!chose) fail(`the app menu has no item ${id}`);
    console.log(`chose ${id}`);
  });
}
