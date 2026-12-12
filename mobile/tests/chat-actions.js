// With a completed, editable chat open, run in Playwright via
// await page.evaluate(readFileSync("mobile/tests/chat-actions.js", "utf8")).
(() => {
  const toolbar = document.querySelector('[aria-label="Chat options"] svg');
  const ink = getComputedStyle(toolbar).stroke;
  const ratings = [];
  for (const [label, limit] of [
    ["Edit message", 15],
    ["Helpful", 16],
    ["Not helpful", 16],
  ]) {
    const buttons = document.querySelectorAll(
      `[role="button"][aria-label="${label}"]`,
    );
    if (!buttons.length) throw new Error(`Missing ${label} action`);
    for (const button of buttons) {
      const target = button.getBoundingClientRect();
      const svg = button.querySelector("svg");
      const icon = svg.getBoundingClientRect();
      if (target.width < 44 || target.height < 44)
        throw new Error(
          `${label} tap area is ${target.width} × ${target.height}`,
        );
      if (icon.width > limit || icon.height > limit)
        throw new Error(
          `${label} icon is ${icon.width} × ${icon.height}, expected at most ${limit}`,
        );
      const selected = button.getAttribute("aria-selected") === "true";
      if (selected) ratings.push(label);
      if ((getComputedStyle(svg).stroke === ink) !== selected)
        throw new Error(
          `${label} should be ${selected ? "emphasized" : "muted"}`,
        );
    }
  }
  return ratings;
})();
