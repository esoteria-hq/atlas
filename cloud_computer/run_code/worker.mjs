// browser_run_code's worker: one async Playwright function, run on the task's page through an
// allow-list (docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md).
import readline from "node:readline";
import vm from "node:vm";
import { chromium } from "playwright-core";

const say = (message) => process.stdout.write(JSON.stringify(message) + "\n");
// The one answer, then the process ends, once the line has left: an exit before then cuts a line
// past the pipe's 64 KB short. A second answer (the deadline's as the script ends) never goes.
let answered = false;
async function end(done) {
  if (answered) return new Promise(() => {});
  answered = true;
  await new Promise((sent) => process.stdout.write(JSON.stringify({ done }) + "\n", sent));
  process.exit(0);
}
const waiting = new Map();
let asked = 0;
let call = null;
const lines = readline.createInterface({ input: process.stdin });
await new Promise((resolve) => {
  lines.on("line", (line) => {
    if (call === null) {
      call = JSON.parse(line);
      resolve();
      return;
    }
    const reply = JSON.parse(line);
    waiting.get(reply.id)?.(reply);
    waiting.delete(reply.id);
  });
});
const missing = ["pace", "stdio_bytes"].filter((name) => call[name] == null);
if (missing.length)
  throw new Error(`browser_run_code's call has no ${missing.join(" or ")}: the service must send it.`);

const ask = (question) =>
  new Promise((resolve) => {
    const id = ++asked;
    waiting.set(id, resolve);
    say({ ...question, id });
  });

class Refused extends Error {
  constructor(message) {
    super(message);
    this.code = "policy_denied";
  }
}
const deny = (api) =>
  new Refused(`Blocked: ${api}. A script uses Playwright's locator calls only; do it another way.`);
class TookOver extends Error {
  constructor(message) {
    super(message);
    this.code = "took_over";
  }
}
async function stopUnlessStillOurs(doing = "running the script", typed = "", tell = "") {
  if ((await ask({ ask: "still" })).took_over)
    throw new TookOver(
      `The user took over while Atlas was ${doing}${typed}, so it stopped there: read the page ` +
        `again once they hand it back.${tell}`,
    );
}

const deadline = Date.now() + call.seconds * 1000;
const left = () => Math.max(1, deadline - Date.now());
const limited = (options) => {
  const given = options && typeof options === "object" ? { ...options } : {};
  if (typeof given.timeout !== "number" || given.timeout <= 0 || given.timeout > left())
    given.timeout = Math.min(5000, left());
  return given;
};
const ALLOWED_URL = /^(https?:\/\/|about:blank$)/i;
// Playwright passes the element as the first argument, not as `this`.
const presses = new Function(`return (element, key) => (${call.presses}).call(element, key)`)();
const sensitive = new Function(`return (element) => (${call.sensitive}).call(element)`)();

const browser = await chromium.connectOverCDP(call.cdp);
let page = null;
for (const each of browser.contexts().flatMap((context) => context.pages())) {
  const session = await each.context().newCDPSession(each);
  const { targetInfo } = await session.send("Target.getTargetInfo");
  await session.detach();
  if (targetInfo.targetId === call.target) page = each;
}
if (page === null) await end({ error: { code: "page_changed", message: "The page in front closed." }, stdio: [] });

const FACTORIES = ["locator", "getByRole", "getByText", "getByLabel", "getByPlaceholder", "getByAltText", "getByTitle", "getByTestId"];
const MAKES = {
  page: Object.fromEntries([...FACTORIES.map((f) => [f, "locator"]), ["frameLocator", "frameLocator"]]),
  locator: Object.fromEntries([
    ...FACTORIES.map((f) => [f, "locator"]),
    ...["first", "last", "nth", "filter", "and", "or"].map((f) => [f, "locator"]),
    ["frameLocator", "frameLocator"],
  ]),
  frameLocator: Object.fromEntries([
    ...FACTORIES.map((f) => [f, "locator"]),
    ...["first", "last", "nth"].map((f) => [f, "frameLocator"]),
    ["frameLocator", "frameLocator"],
  ]),
};

function unwire(value) {
  if (Array.isArray(value)) return value.map(unwire);
  if (value && typeof value === "object") {
    if ("__chain" in value) return resolve(value.__chain);
    if ("__regex" in value) return new RegExp(String(value.__regex), String(value.flags ?? ""));
    return Object.fromEntries(Object.entries(value).map(([key, each]) => [key, unwire(each)]));
  }
  return value;
}

function resolve(chain) {
  if (!Array.isArray(chain)) throw new Refused("That isn't a locator this call made.");
  let kind = "page";
  let object = page;
  for (const step of chain) {
    const makes = MAKES[kind]?.[step.m];
    if (!makes) throw deny(`${kind}.${step.m}`);
    object = object[step.m](...unwire(step.a ?? []));
    kind = makes;
  }
  return object;
}

async function mayPress(found, doing) {
  const reply = await ask({ ask: "sends", found, doing });
  if (reply.refusal) throw new Refused(reply.refusal);
}
async function notCredential(locator, doing) {
  if ((await locator.evaluate(sensitive, undefined, limited())) === "yes")
    throw new Refused(
      `${doing} a sign-in or payment field: that stays browser_fill, the Secure Form or Take over.`,
    );
}
const keyKind = async (keys) => (await ask({ ask: "key", keys })).kind;
const typedKind = async (text) => (await ask({ ask: "typed", text })).kind;
async function checkLocator(locator, kind, doing) {
  await mayPress(await locator.evaluate(presses, kind === "other" ? "" : kind, limited()), doing);
}
// Playwright can dispatch to a descendant of the locator, including in an open shadow root.
const clickLabels = new Function(`return (root) => {
  const presses = (element) => (${call.presses}).call(element, "");
  const labels = [];
  const pending = [root];
  while (pending.length) {
    const node = pending.pop();
    if (node instanceof Element) {
      labels.push(...JSON.parse(presses(node)));
      if (node.shadowRoot) pending.push(node.shadowRoot);
    }
    for (const child of node.children) pending.push(child);
  }
  return JSON.stringify(labels);
}`)();

const { hold: HOLD, gap: GAP, budget: BUDGET, check_every: CHECK_EVERY } = call.pace;
const ON_KEYBOARD = /^[\x20-\x7e\n\r]$/;
const holdsFocus = new Function(
  `return (element) => element !== null && (${call.holds_focus}).call(element)`,
)();
const DEEPLY_FOCUSED = () => {
  let focused = document.activeElement;
  while (focused && focused.shadowRoot && focused.shadowRoot.activeElement)
    focused = focused.shadowRoot.activeElement;
  return focused;
};
const between =([low, high], scale = 1) => (low + Math.random() * (high - low)) * scale;
const pause = (ms) => new Promise((done) => setTimeout(done, ms));
const TYPED_IN = (element) => {
  if (element.tagName === "TEXTAREA" || element.isContentEditable) return true;
  if (element.tagName !== "INPUT") return false;
  const kind = (element.getAttribute("type") || "text").toLowerCase();
  if (!["text", "search", "url", "tel", "email", "number"].includes(kind)) return false;
  const picker = /datepicker|daterangepicker|datetimepicker/i.test(element.className);
  return !picker && !["data-datepicker", "data-date-format", "data-provide"].some((mark) => element.hasAttribute(mark));
};

async function typeLikeAPerson(text, { lineBreaksAsText = false } = {}) {
  const characters = [...text];
  const budget = Math.min(BUDGET, left());
  const scale = Math.min(1, budget / Math.max(1, characters.length * (HOLD[1] + GAP[1])));
  const ends = Date.now() + budget;
  const field = await page.evaluateHandle(DEEPLY_FOCUSED);
  const still = async (typed) => {
    const count = ` (${typed} of ${characters.length} characters typed)`;
    const told = ` Tell the user ${typed} of ${characters.length} characters went in.`;
    await stopUnlessStillOurs("typing", count, told);
    if (!(await field.evaluate(holdsFocus)))
      throw new Refused(
        `The focus left the field while typing (${typed} of ${characters.length} characters ` +
          "typed, the last few maybe elsewhere), so typing stopped there: read the page again " +
          "before going on.",
      );
  };
  try {
    let unchecked = CHECK_EVERY;
    for (const [number, character] of characters.entries()) {
      if (number) await pause(between(GAP, scale));
      const late = Date.now() >= ends;
      if (late || unchecked >= CHECK_EVERY || character === " ") {
        await still(number);
        unchecked = 0;
      }
      if (late) {
        await page.keyboard.insertText(characters.slice(number).join(""));
        return;
      }
      unchecked += 1;
      const lineBreak = character === "\n" || character === "\r";
      if (ON_KEYBOARD.test(character) && !(lineBreaksAsText && lineBreak))
        await page.keyboard.press(character, { delay: between(HOLD, scale) });
      else await page.keyboard.insertText(character);
    }
  } finally {
    await field.dispose();
  }
}

let resting = null;
function glidePath(start, [x1, y1], [width, height]) {
  const on = ([x, y]) => [Math.min(Math.max(x, 0), width - 1), Math.min(Math.max(y, 0), height - 1)];
  const [x0, y0] = on(start);
  const distance = Math.hypot(x1 - x0, y1 - y0);
  const steps = Math.max(8, Math.min(24, Math.round(distance / 40)));
  const bend = (Math.random() * 0.4 - 0.2) * distance;
  const [cx, cy] = on([
    (x0 + x1) / 2 + (distance ? (-(y1 - y0) / distance) * bend : 0),
    (y0 + y1) / 2 + (distance ? ((x1 - x0) / distance) * bend : 0),
  ]);
  return Array.from({ length: steps }, (_, step) => {
    let t = (step + 1) / steps;
    t = t * t * (3 - 2 * t);
    return [
      (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t ** 2 * x1,
      (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t ** 2 * y1,
    ];
  });
}
async function glideTo(x, y) {
  const angle = Math.random() * 2 * Math.PI, reach = 150 + Math.random() * 250;
  const start = resting ?? [x + Math.cos(angle) * reach, y + Math.sin(angle) * reach];
  const seen = await page.evaluate(() => [visualViewport.width, visualViewport.height]);
  for (const [px, py] of glidePath(start, [x, y], seen).slice(0, -1)) {
    await page.mouse.move(px, py);
    await pause(8 + Math.random() * 10);
  }
  await page.mouse.move(x, y);
  resting = [x, y];
}

async function clickTarget(locator, options, action) {
  if (options?.force) throw deny("forced locator clicks");
  const bounded = limited(options);
  const target = await locator.elementHandle(bounded);
  try {
    await mayPress(await target.evaluate(clickLabels), "Clicking that");
    await target.scrollIntoViewIfNeeded(bounded);
    const box = await target.boundingBox();
    if (box) {
      await glideTo(box.x + box.width / 2, box.y + box.height / 2);
      await mayPress(await target.evaluate(clickLabels), "Clicking that");
    }
    await stopUnlessStillOurs("clicking");
    await action(target, bounded);
  } finally {
    await target.dispose();
  }
}

async function checkFocused(kind, doing) {
  if ((await page.evaluate(`(${call.focused})()`)) === "yes")
    throw new Refused(
      `${doing} into a sign-in or payment field: that stays browser_fill, the Secure Form or Take over.`,
    );
  if (kind === "other") return;
  await mayPress(
    await page.evaluate(`(${call.presses}).call(document.activeElement, ${JSON.stringify(kind)})`),
    doing,
  );
}

const PAGE = {
  async goto(url, options) {
    if (typeof url !== "string" || !ALLOWED_URL.test(url))
      throw deny("page.goto to a URL other than http, https or about:blank");
    await page.goto(url, limited(options));
  },
  async goBack(options) { await page.goBack(limited(options)); },
  async goForward(options) { await page.goForward(limited(options)); },
  async reload(options) { await page.reload(limited(options)); },
  title: async () => page.title(),
  content: async () => page.content(),
  async waitForLoadState(state, options) { await page.waitForLoadState(state, limited(options)); },
  async waitForURL(url, options) {
    if (typeof url !== "string") throw new Refused("waitForURL takes the address as a string here.");
    await page.waitForURL(url, limited(options));
  },
  async waitForTimeout(ms) { await page.waitForTimeout(Math.min(Number(ms) || 0, left())); },
  async bringToFront() { await page.bringToFront(); },
};

const LOCATOR = {
  count: async (l) => l.count(),
  allInnerTexts: async (l) => l.allInnerTexts(),
  allTextContents: async (l) => l.allTextContents(),
  getAttribute: async (l, name, options) => l.getAttribute(name, limited(options)),
  async inputValue(l, options) {
    await notCredential(l, "Reading");
    return l.inputValue(limited(options));
  },
  async waitFor(l, options) { await l.waitFor(limited(options)); },
  async setChecked(l, checked, options) {
    await clickTarget(l, options, (target, bounded) => target.setChecked(Boolean(checked), bounded));
  },
  async fill(l, value, options) {
    await notCredential(l, "Typing into");
    const text = String(value);
    const target = await l.elementHandle(limited(options));
    try {
      if (!text || !(await target.evaluate(TYPED_IN))) {
        await stopUnlessStillOurs("pressing keys");
        await target.fill(text, limited(options));
        return;
      }
      await target.selectText(limited(options));
      await typeLikeAPerson(text, { lineBreaksAsText: true });
    } finally {
      await target.dispose();
    }
  },
  async clear(l, options) {
    await notCredential(l, "Typing into");
    await stopUnlessStillOurs("pressing keys");
    await l.clear(limited(options));
  },
  async press(l, key, options) {
    const target = await l.elementHandle(limited(options));
    try {
      await notCredential(target, "Typing into");
      const kind = await keyKind(String(key));
      await target.focus();
      await checkFocused(kind, `Pressing ${key}`);
      await stopUnlessStillOurs("pressing keys");
      await target.press(String(key), limited(options));
    } finally {
      await target.dispose();
    }
  },
  async selectOption(l, values, options) {
    await stopUnlessStillOurs("choosing an option");
    await l.selectOption(values, limited(options));
  },
  async dragTo(l, other, options) {
    await l.scrollIntoViewIfNeeded(limited(options));
    const box = await l.boundingBox(limited(options));
    if (box) await glideTo(box.x + box.width / 2, box.y + box.height / 2);
    await stopUnlessStillOurs("dragging");
    await l.dragTo(other, limited(options));
  },
};
for (const read of ["textContent", "innerText", "innerHTML", "isVisible", "isHidden", "isEnabled", "isDisabled", "isChecked", "isEditable", "boundingBox", "ariaSnapshot"])
  LOCATOR[read] = async (l, options) => l[read](limited(options));
for (const move of ["hover", "focus", "blur", "scrollIntoViewIfNeeded"])
  LOCATOR[move] = async (l, options) => { await l[move](limited(options)); };
for (const click of ["click", "dblclick", "check", "uncheck"])
  LOCATOR[click] = async (l, options) => {
    await clickTarget(l, options, (target, bounded) => target[click](bounded));
  };
for (const typing of ["pressSequentially", "type"])
  LOCATOR[typing] = async (l, text, options) => {
    await notCredential(l, "Typing into");
    const kind = await typedKind(String(text));
    if (kind !== "other") await checkLocator(l, kind, "Typing that");
    await l.focus(limited(options));
    await typeLikeAPerson(String(text));
  };

const KEYBOARD = {
  async press(key, options) {
    await checkFocused(await keyKind(String(key)), `Pressing ${key}`);
    await stopUnlessStillOurs("pressing keys");
    await page.keyboard.press(String(key), options);
  },
  async down(key) {
    await checkFocused(await keyKind(String(key)), `Pressing ${key}`);
    await stopUnlessStillOurs("pressing keys");
    await page.keyboard.down(String(key));
  },
  async up(key) { await page.keyboard.up(String(key)); },
  async type(text) {
    await checkFocused(await typedKind(String(text)), "Typing that");
    await typeLikeAPerson(String(text));
  },
  async insertText(text) {
    await checkFocused("other", "Typing that");
    await stopUnlessStillOurs("pressing keys");
    await page.keyboard.insertText(String(text));
  },
};

const atPoint = new Function(`return (point) => (${call.at_point})(point)`)();
const pressesAtPoint = new Function(
  `return (point) => { const el = (${call.at_point})(point); if (!el || el.tagName === "FRAME") return null; return (${call.presses}).call(el, ""); }`,
)();
async function pointAt(x, y) {
  const point = JSON.stringify({ x: Number(x), y: Number(y) });
  const found = await page.evaluate(pressesAtPoint, point);
  if (found === null)
    throw new Refused("Clicking there lands in a frame or on nothing: click it by its locator instead.");
  await mayPress(found, "Clicking there");
}
const stillAt = new Function(
  `return ([element, point]) => (${call.at_point})(point) === element`,
)();
async function clickAt(x, y, press) {
  await pointAt(x, y);
  const point = JSON.stringify({ x: Number(x), y: Number(y) });
  const there = await page.evaluateHandle(atPoint, point);
  try {
    await glideTo(Number(x), Number(y));
    if (!(await page.evaluate(stillAt, [there, point])))
      throw new Refused(
        "Something else is at that point once the pointer reached it (a menu opened over it): " +
          "read the page again before clicking.",
      );
  } finally {
    await there.dispose();
  }
  await pointAt(x, y);
  await stopUnlessStillOurs("clicking");
  await press();
}
const MOUSE = {
  async click(x, y, options) { await clickAt(x, y, () => page.mouse.click(Number(x), Number(y), options)); },
  async dblclick(x, y, options) { await clickAt(x, y, () => page.mouse.dblclick(Number(x), Number(y), options)); },
  async move(x, y, options) {
    await page.mouse.move(Number(x), Number(y), options);
    resting = [Number(x), Number(y)];
  },
  async wheel(dx, dy) { await page.mouse.wheel(Number(dx), Number(dy)); },
};

async function bridge(whatJson, method, argsJson) {
  const what = JSON.parse(whatJson);
  const args = unwire(JSON.parse(argsJson));
  let answer;
  if (what.kind === "page") {
    if (!Object.hasOwn(PAGE, method)) throw deny(`page.${method}`);
    answer = await PAGE[method](...args);
  } else if (what.kind === "keyboard" || what.kind === "mouse") {
    const table = what.kind === "keyboard" ? KEYBOARD : MOUSE;
    if (!Object.hasOwn(table, method)) throw deny(`${what.kind}.${method}`);
    answer = await table[method](...args);
  } else if (what.kind === "locator" && method === "all") {
    const count = await resolve(what.chain).count();
    answer = Array.from({ length: count }, (_, n) => ({ __chain: [...what.chain, { m: "nth", a: [n] }] }));
  } else if (what.kind === "locator") {
    if (!Object.hasOwn(LOCATOR, method)) throw deny(`locator.${method}`);
    answer = await LOCATOR[method](resolve(what.chain), ...args);
  } else {
    throw deny(`${what.kind}.${method}`);
  }
  return JSON.stringify({ answer: answer ?? null, url: page.url() });
}

const context = vm.createContext({}, { codeGeneration: { strings: false, wasm: false } });
// Made inside the context, so its objects, promises and errors are the context's own.
const shim = vm.runInContext(
  `(bridge, makes, address) => {
    const out = [];
    let url = address;
    const text = (value) => typeof value === "string" ? value : JSON.stringify(value);
    const log = (stream) => (...said) => { out.push([stream, said.map(text).join(" ")]); };
    const console = { log: log("stdout"), info: log("stdout"), warn: log("stderr"), error: log("stderr") };
    const wire = (value) => JSON.stringify(value, (key, each) =>
      each instanceof RegExp ? { __regex: each.source, flags: each.flags } : each);
    const make = (kind, chain) => new Proxy({}, {
      get(target, name) {
        if (name === "toJSON") return () => ({ __chain: chain });
        if (name === "then" || typeof name !== "string") return undefined;
        if (kind === "page" && (name === "keyboard" || name === "mouse")) return make(name, []);
        // Playwright's page.url() answers at once: the address as the last call left it.
        if (kind === "page" && name === "url") return () => url;
        const next = makes[kind] && Object.prototype.hasOwnProperty.call(makes[kind], name) ? makes[kind][name] : null;
        if (next) return (...args) => make(next, [...chain, { m: name, a: JSON.parse(wire(args)) }]);
        return async (...args) => {
          let answer;
          try { answer = await bridge(JSON.stringify({ kind, chain }), name, wire(args)); }
          catch (failure) {
            const error = new Error(String(failure.message));
            error.code = ["policy_denied", "took_over"].includes(failure.code) ? failure.code : "job_failed";
            throw error;
          }
          const told = JSON.parse(answer);
          url = told.url;
          return wrap(told.answer);
        };
      },
    });
    const wrap = (value) => Array.isArray(value) ? value.map(wrap)
      : value && typeof value === "object" && "__chain" in value ? make("locator", value.__chain) : value;
    return {
      page: make("page", []),
      console,
      said: () => JSON.stringify(out),
      finish: (value) => { const answer = wire(value); return answer === undefined ? "null" : answer; },
    };
  }`,
  context,
)(
  new Proxy(bridge, { get: () => undefined, getPrototypeOf: () => null }),
  vm.runInContext(`(${JSON.stringify(MAKES)})`, context),
  page.url(),
);
context.console = shim.console;

// What the script logged: its first lines, each at most 4000 characters, at most 200 lines and
// STDIO_BYTES in all as the answer line carries them (a control character escaped takes six), so
// the line stays within what the service reads.
const STDIO_LINES = 200;
const STDIO_BYTES = call.stdio_bytes;
function stdio() {
  const kept = [];
  let bytes = 0;
  for (const [stream, said] of JSON.parse(shim.said()).slice(0, STDIO_LINES)) {
    const text = String(said).slice(0, 4000);
    bytes += Buffer.byteLength(JSON.stringify(text));
    if (bytes > STDIO_BYTES) break;
    kept.push({ stream, text });
  }
  return kept;
}
const fail = (code, message) =>
  end({ error: { code, message: String(message).slice(0, 2000) }, stdio: stdio() });

let run;
try {
  run = new vm.Script(`(${call.code})`, { filename: "browser_run_code.js" }).runInContext(context, {
    timeout: 2000,
  });
} catch (error) {
  await fail("invalid_input", `The code isn't one async function: ${error.message}`);
}
if (typeof run !== "function") await fail("invalid_input", "Pass one async function, async (page) => { …; return value; }.");
setTimeout(
  () => fail("timed_out", `The script ran past ${call.seconds} seconds; split it. The steps it finished already ran.`),
  left(),
).unref();
let returned;
try {
  returned = shim.finish(await run(shim.page));
} catch (error) {
  const code = error && ["policy_denied", "took_over"].includes(error.code) ? error.code : "job_failed";
  await fail(code, error && error.message ? error.message : String(error));
}
if (Buffer.byteLength(returned) > call.most) await fail("limit_exceeded", `The result is over ${call.most} bytes; return a shorter receipt.`);
await end({ result: JSON.parse(returned), stdio: stdio() });
