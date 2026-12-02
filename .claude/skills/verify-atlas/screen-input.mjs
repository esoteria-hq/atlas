// Public, credential-free demonstrations through the real noVNC canvas, never a service shortcut.
export async function screenInput(page, args, publicScreen) {
  if (!publicScreen) throw new Error("screen-input requires --public-screen: no sign-in or private data.");
  const pane = page.getByRole("complementary", { name: "Screen", exact: true });
  await pane.getByRole("button", { name: "Hand back", exact: true }).waitFor();
  const canvas = pane.locator("canvas");
  await canvas.waitFor({ state: "visible" });
  if (args[0] === "click") {
    const x = Number(args[1]), y = Number(args[2]);
    if (![x,y].every(v => Number.isFinite(v) && v >= 0 && v <= 1))
      throw new Error("screen-input click needs x y fractions between 0 and 1.");
    const box = await canvas.boundingBox();
    if (!box) throw new Error("The Screen has no visible canvas.");
    await canvas.click({ position: { x: x * (box.width - 1), y: y * (box.height - 1) } });
  } else if (args[0] === "press" && args[1]) {
    await canvas.focus();
    await page.keyboard.press(args[1]);
  } else if (args[0] === "type" && args[1]) {
    await canvas.focus();
    await page.keyboard.type(args[1]);
  } else {
    throw new Error("screen-input needs click x y, press key, or type public-text.");
  }
}
