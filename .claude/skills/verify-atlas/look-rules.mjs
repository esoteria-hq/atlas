// What `look.mjs` holds every screen to, read from the drawn page itself. Each rule is something a
// user would call broken, never a matter of taste: words cut off with no way to read them, two keys
// on one spot, words too faint to read, a page that scrolls sideways, a window that isn't in front
// of the middle of the page, an orb missing, doubled or out of its place, or screens that don't
// match: two main keys in one place, a page's line in a size of its own, fields side by side at two
// heights. `lookOver` runs inside the page.

export function lookOver({ shell }) {
  const found = [];
  const wide = innerWidth;
  const tall = innerHeight;
  const channel = (v) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4);
  const light = ([r, g, b]) => 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
  // Any CSS colour (color-mix and oklab among them) as red, green, blue and alpha, by drawing it.
  const pen = Object.assign(document.createElement("canvas"), { width: 1, height: 1 }).getContext(
    "2d",
    { willReadFrequently: true },
  );
  const read = new Map();
  const colour = (text) => {
    if (!read.has(text)) {
      pen.clearRect(0, 0, 1, 1);
      pen.fillStyle = text;
      pen.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = pen.getImageData(0, 0, 1, 1).data;
      read.set(text, [r, g, b, a / 255]);
    }
    return read.get(text);
  };
  const dialogs = [...document.querySelectorAll('[role="dialog"],[role="alertdialog"]')].filter(
    (one) => one.getBoundingClientRect().width > 0,
  );
  const top = dialogs.at(-1);
  // Behind an open window the page is dimmed on purpose, so only the window is read.
  const root = top ?? document.body;
  const shown = (e) => {
    const box = e.getBoundingClientRect();
    if (box.width <= 1 || box.height <= 1) return false;
    if (box.bottom <= 0 || box.top >= tall || box.right <= 0 || box.left >= wide) return false;
    return e.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  };
  const name = (e) => {
    const words = e.getAttribute("aria-label") || e.innerText || e.getAttribute("placeholder") || "";
    return `${e.tagName.toLowerCase()} "${words.trim().replace(/\s+/g, " ").slice(0, 60)}"`;
  };
  const say = (rule, e, more = "") => found.push(`${rule}: ${name(e)}${more && ` (${more})`}`);

  if (document.documentElement.scrollWidth > wide) found.push("sideways: the page scrolls sideways");

  for (const e of root.querySelectorAll("*")) {
    if (e.closest("svg,canvas,.sr-only,[data-look-skip]") || !shown(e)) continue;
    if (![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
    const style = getComputedStyle(e);
    const box = e.getBoundingClientRect();
    const told = e.closest("[title],[aria-label]") || e.querySelector("[title]");
    const cut = style.overflowX === "hidden" || style.overflowX === "clip";
    if (cut && style.display !== "inline" && e.scrollWidth > e.clientWidth + 1)
      if (!told) say("cut off", e);
    if (
      style.overflowY === "hidden" &&
      style.webkitLineClamp === "none" &&
      e.scrollHeight > e.clientHeight + 3 &&
      e.clientHeight > 1
    )
      say("cut off below", e);
    // A lane runs off the right on purpose: it is walked (components/walk.tsx, Home's row).
    if (box.right > wide + 1 && !e.closest("[data-walk],.walk-lane,.home-row,.week-strip")) say("off the right edge", e, `${Math.round(box.right)} of ${wide}`);
    if (/\bundefined\b|\bNaN\b|\[object /.test(e.textContent)) say("not words", e);
    // A cover is a picture of a page, its words the page's own, small.
    const pictured = e.closest('[aria-hidden="true"],.leaf-art');
    if (parseFloat(style.fontSize) < 10 && !pictured) say("too small to read", e, style.fontSize);
    if (e.closest('[aria-hidden="true"],:disabled,[aria-disabled="true"],.kc')) continue;
    let ground = null;
    let solid = 1;
    for (let at = e; at && at.nodeType === 1; at = at.parentElement) {
      const drawn = getComputedStyle(at);
      solid *= Number(drawn.opacity);
      const fill = colour(drawn.backgroundColor);
      // What is chosen stands on a lamp laid beside its words (components/lamp.tsx).
      const lamp = !ground && at.querySelector(":scope > [data-lamp]");
      if (lamp) ground = colour(getComputedStyle(lamp).backgroundColor);
      if (!ground && drawn.backgroundImage !== "none") break;
      if (!ground && fill[3] > 0.95) ground = fill;
    }
    if (!ground) continue;
    const ink = colour(style.color);
    const over = ink[3] * solid;
    const mixed = [0, 1, 2].map((i) => ink[i] * over + ground[i] * (1 - over));
    const [hi, lo] = [light(mixed), light(ground)].sort((a, b) => b - a);
    const ratio = (hi + 0.05) / (lo + 0.05);
    if (ratio < 4.45) say("too faint", e, `${ratio.toFixed(2)} to 1`);
  }

  const KEYS = "button,a[href],input,textarea,select,[role=tab],[role=switch],[role=option]";
  const keys = [...root.querySelectorAll(KEYS)].filter(shown);
  for (const key of keys) {
    const labelled = key.getAttribute("aria-labelledby") || key.labels?.length || key.title;
    const words = key.getAttribute("aria-label") || key.textContent || key.placeholder;
    if (!labelled && !words?.trim()) say("no name", key, key.outerHTML.slice(0, 90));
  }
  // What of a key the user can see: its box, less what each scrolled or clipped box round it hides.
  const seen = (key) => {
    const { left, top: above, right, bottom } = key.getBoundingClientRect();
    const box = { left, top: above, right, bottom };
    for (let at = key.parentElement; at && at !== document.body; at = at.parentElement) {
      const style = getComputedStyle(at);
      if (style.overflowX === "visible" && style.overflowY === "visible") continue;
      const edge = at.getBoundingClientRect();
      box.left = Math.max(box.left, edge.left);
      box.top = Math.max(box.top, edge.top);
      box.right = Math.min(box.right, edge.right);
      box.bottom = Math.min(box.bottom, edge.bottom);
    }
    return box;
  };
  // A list scrolls under a pinned bar: a bar over a row isn't two keys on one spot.
  const pinned = (key) => {
    for (let at = key; at; at = at.parentElement)
      if (["sticky", "fixed", "absolute"].includes(getComputedStyle(at).position)) return at;
    return null;
  };
  // Cards on a lane are drawn in piles at its two ends, one behind the other, on purpose (the app's
  // components/pile.css): those are held to where the lane has them, and may not share that.
  const laid = (key) => {
    const item = key.closest("[data-walk-lane]:not([data-flat]) [data-walk-item]:not([data-unpiled])");
    const lane = item?.closest("[data-walk-lane]");
    if (!item || lane.scrollWidth <= lane.clientWidth + 1) return null;
    const box = { item, lane, left: 0, top: 0, wide: item.offsetWidth, tall: item.offsetHeight };
    for (let at = item; at && at !== lane; at = at.offsetParent) {
      box.left += at.offsetLeft;
      box.top += at.offsetTop;
    }
    return box;
  };
  const onlyPiled = (one, two) =>
    !!one &&
    !!two &&
    one.lane === two.lane &&
    one.item !== two.item &&
    (one.left + one.wide <= two.left + 4 ||
      two.left + two.wide <= one.left + 4 ||
      one.top + one.tall <= two.top + 4 ||
      two.top + two.tall <= one.top + 4);
  const spots = keys.map((key) => ({
    key,
    box: seen(key),
    pinned: pinned(key),
    laid: laid(key),
  }));
  for (const [i, one] of spots.entries())
    for (const two of spots.slice(i + 1)) {
      if (one.key.contains(two.key) || two.key.contains(one.key)) continue;
      // A leaf on Home is all one key, and what else can be pressed stands over it.
      if ([one, two].some(({ key }) => key.matches(".home-leaf-key"))) continue;
      const left = Math.max(one.box.left, two.box.left);
      const right = Math.min(one.box.right, two.box.right);
      const above = Math.max(one.box.top, two.box.top);
      const below = Math.min(one.box.bottom, two.box.bottom);
      if (right - left <= 4 || below - above <= 4 || one.pinned !== two.pinned) continue;
      if (onlyPiled(one.laid, two.laid)) continue;
      const hit = document.elementFromPoint((left + right) / 2, (above + below) / 2);
      if (hit && (one.key.contains(hit) || two.key.contains(hit)))
        found.push(`on one spot: ${name(one.key)} and ${name(two.key)}`);
    }

  // What opened last, a window, a menu or a field's month, is over everything else, not behind it.
  const last = [...document.querySelectorAll('[role="dialog"],[role="alertdialog"],[role="menu"]')]
    .filter(shown)
    .at(-1);
  if (last) {
    const box = last.getBoundingClientRect();
    const over = document.elementFromPoint((box.left + box.right) / 2, (box.top + box.bottom) / 2);
    if (!last.contains(over)) say("open behind something", last);
  }
  // Search or ask comes down where Atlas is, not in the middle.
  if (top && !top.matches('[data-look-anchored],[aria-label="Search"]')) {
    const box = top.getBoundingClientRect();
    const middle = Math.abs((box.left + box.right) / 2 - wide / 2);
    if (middle > 2) say("window not in the middle", top, `${Math.round(middle)} px off`);
    if (box.left < 0 || box.right > wide || box.top < 0 || box.bottom > tall)
      say("window runs off the screen", top);
  }
  // One look: what sits side by side is drawn alike, so each page reads as the same app.
  // A chat's cards each keep their own main key; a page or a window has one.
  const place = top ?? document.querySelector("[data-page-column]");
  const mains = [...(place?.querySelectorAll(".btn-primary:not(.btn-icon)") ?? [])].filter(shown);
  if (mains.length > 1)
    found.push(`${mains.length} main keys: ${mains.map((key) => name(key)).join(", ")}`);
  const line = !top && document.querySelector("[data-page-line]");
  if (line && shown(line) && getComputedStyle(line).fontSize !== "13px")
    say("page line in its own size", line, getComputedStyle(line).fontSize);
  const ONE_LINE =
    'input:not([type="checkbox"],[type="radio"],[type="file"],[type="range"]),select,button[data-raw="field"]';
  for (const group of root.querySelectorAll("form,[role=dialog]")) {
    const heights = new Map();
    for (const field of group.querySelectorAll(ONE_LINE)) {
      if (!shown(field) || field.closest("form,[role=dialog]") !== group) continue;
      const tallness = Math.round(field.getBoundingClientRect().height);
      heights.set(tallness, field);
    }
    if (heights.size > 1)
      say("fields of different heights", group, [...heights.keys()].sort().join(" and "));
  }
  // A chat of any length, in a window of any size, keeps the box to write in on the screen.
  const box = !top && document.querySelector("[data-composer]");
  if (box) {
    const at = box.getBoundingClientRect();
    const hit = document.elementFromPoint((at.left + at.right) / 2, (at.top + at.bottom) / 2);
    if (at.bottom > tall + 1 || !box.contains(hit)) found.push("the chat's box is off the screen");
  }
  if (shell) {
    const orbs = [...document.querySelectorAll("[data-page-orb]")].filter((e) => e.offsetWidth > 0);
    if (orbs.length !== 1) found.push(`orb: ${orbs.length} on this page, where one belongs`);
    else if (!orbs[0].closest("[data-orb-seat]")) found.push("orb: out of its box, at rest");
  }
  return [...new Set(found)];
}
