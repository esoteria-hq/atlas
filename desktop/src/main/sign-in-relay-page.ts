// The Brand v6.6 HTML shell, stylesheet and CSP policy for the sign-in relay, kept byte-for-byte
// in sync with `atlas/sign_in_return.py` (`PAGE_STYLE`, `LOCKED_DOWN_PAGE_HEADERS`, `Page.html`).
import { createHash } from "node:crypto";

type RelayPageKind = "connected" | "warning" | "error";

interface RelayPageSpec {
  readonly kind: RelayPageKind;
  readonly eyebrow: string;
  readonly heading: string;
  readonly text: string;
  readonly hint: string;
}

/** Exact copy of `atlas.sign_in_return.PAGE_STYLE`, so both relayed pages from a remote Atlas and
 * the relay's own fallback pages pass the same SHA-256 `style-src` hash. */
const STYLE =
  ":root{color-scheme:light dark;--paper:#f3f2f4;--paper-2:#ffffff;--paper-3:#edebf0;" +
  "--well:#f3f2f4;--ink:#121117;--ink-2:#3f3d46;--ink-3:#65626d;" +
  "--hair:rgba(18,17,23,.11);--hair-2:rgba(18,17,23,.065);" +
  "--warn:#b4361f;--warn-soft:rgba(180,54,31,.075);--warn-line:rgba(180,54,31,.22);" +
  "--glow-1:rgba(45,60,230,.065);--glow-2:rgba(91,42,99,.06);--dot:rgba(18,17,23,.075);" +
  "--sheet-sh:0 0 0 1px var(--hair-2),0 1px 2px rgba(18,17,23,.04)," +
  "0 18px 44px -24px rgba(18,17,23,.22);" +
  "--tile-sh:inset 0 1px 0 rgba(255,255,255,.85),0 0 0 1px var(--hair)," +
  "0 2px 6px -2px rgba(18,17,23,.08);" +
  "--btn-ink-bg:#121117;--btn-ink-fg:#ffffff;" +
  "--btn-ink-sh:inset 0 1px 0 rgba(255,255,255,.16),inset 0 -1px 0 rgba(0,0,0,.16)," +
  "0 1px 2px rgba(18,17,23,.2),0 4px 10px -4px rgba(18,17,23,.24);" +
  "--btn-ink-sh-h:inset 0 1px 0 rgba(255,255,255,.22),inset 0 -1px 0 rgba(0,0,0,.14)," +
  "0 2px 4px rgba(18,17,23,.18),0 8px 18px -8px rgba(18,17,23,.34);" +
  "--btn-paper-sh:inset 0 1px 0 #ffffff,inset 0 -1px 0 rgba(18,17,23,.04)," +
  "0 0 0 1px rgba(18,17,23,.14),0 1px 2px rgba(18,17,23,.07),0 3px 8px -4px rgba(18,17,23,.1);" +
  "--btn-paper-sh-h:inset 0 1px 0 #ffffff,inset 0 -1px 0 rgba(18,17,23,.04)," +
  "0 0 0 1px rgba(18,17,23,.2),0 2px 3px rgba(18,17,23,.08),0 8px 16px -8px rgba(18,17,23,.18)}" +
  "@media (prefers-color-scheme:dark){" +
  ":root{--paper:#09090d;--paper-2:#121117;--paper-3:#272531;--well:#0e0e13;" +
  "--ink:#edebf0;--ink-2:#c9c6d0;--ink-3:#a4a1ad;" +
  "--hair:rgba(237,235,240,.13);--hair-2:rgba(237,235,240,.08);" +
  "--warn:#ff5a44;--warn-soft:rgba(255,90,68,.12);--warn-line:rgba(255,90,68,.28);" +
  "--glow-1:rgba(45,60,230,.16);--glow-2:rgba(169,112,182,.13);--dot:rgba(237,235,240,.065);" +
  "--sheet-sh:0 0 0 1px var(--hair),0 24px 60px -24px rgba(0,0,0,.65);" +
  "--tile-sh:inset 0 1px 0 rgba(255,255,255,.07),0 0 0 1px var(--hair)," +
  "0 4px 12px -4px rgba(0,0,0,.45);" +
  "--btn-ink-bg:#edebf0;--btn-ink-fg:#121117;" +
  "--btn-ink-sh:inset 0 1px 0 rgba(255,255,255,.45),inset 0 -1px 0 rgba(0,0,0,.18)," +
  "0 1px 2px rgba(0,0,0,.4),0 4px 12px -4px rgba(0,0,0,.5);" +
  "--btn-ink-sh-h:inset 0 1px 0 rgba(255,255,255,.55),inset 0 -1px 0 rgba(0,0,0,.14)," +
  "0 2px 4px rgba(0,0,0,.4),0 8px 18px -6px rgba(0,0,0,.6);" +
  "--btn-paper-sh:inset 0 1px 0 rgba(255,255,255,.06),0 0 0 1px rgba(237,235,240,.16)," +
  "0 1px 2px rgba(0,0,0,.35);" +
  "--btn-paper-sh-h:inset 0 1px 0 rgba(255,255,255,.1),0 0 0 1px rgba(237,235,240,.26)," +
  "0 4px 12px -4px rgba(0,0,0,.5)}" +
  ".mark circle[fill='#121117']{fill:#edebf0}}" +
  "body{margin:0;min-height:100vh;background:var(--paper);color:var(--ink);" +
  "font:15px/1.55 'Hanken Grotesk',system-ui,-apple-system,'Segoe UI',sans-serif;" +
  "-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}" +
  ".stage{min-height:100vh;box-sizing:border-box;display:flex;flex-direction:column;" +
  "align-items:center;justify-content:center;gap:14px;padding:24px 16px 20px;" +
  "background-image:radial-gradient(640px 420px at 18% 12%,var(--glow-1),transparent 62%)," +
  "radial-gradient(560px 420px at 84% 88%,var(--glow-2),transparent 64%)," +
  "radial-gradient(var(--dot) 1px,transparent 1px);" +
  "background-size:100% 100%,100% 100%,22px 22px}" +
  ".sheet{width:min(410px,calc(100vw - 32px));box-sizing:border-box;padding:24px 24px 20px;" +
  "border-radius:20px;background:var(--paper-2);box-shadow:var(--sheet-sh);" +
  "overflow-wrap:anywhere}" +
  ".bridge{display:flex;align-items:center;justify-content:center;margin:0 0 18px}" +
  ".tile{width:52px;height:52px;border-radius:14px;background:var(--paper);" +
  "box-shadow:var(--tile-sh);display:grid;place-items:center;flex:none}" +
  ".tile .mark{width:28px;height:28px}" +
  ".tile .provider-mark{width:24px;height:24px;color:var(--ink)}" +
  ".mono-mark{font-size:20px;font-weight:600;letter-spacing:-.03em;color:var(--ink);line-height:1}" +
  ".wire{width:28px;height:0;border-top:1.5px solid var(--hair);flex:none}" +
  ".wire.warn{border-top-style:dashed;border-top-color:var(--warn-line)}" +
  ".node{width:26px;height:26px;border-radius:999px;display:grid;place-items:center;flex:none;" +
  "background:var(--paper-3);color:var(--ink);" +
  "box-shadow:0 0 0 1px var(--hair),0 1px 2px rgba(18,17,23,.06)}" +
  ".node.warn,.node.error{background:var(--warn-soft);color:var(--warn);" +
  "box-shadow:0 0 0 1px var(--warn-line)}" +
  ".node-ico{width:14px;height:14px}" +
  ".head{text-align:center}" +
  ".eyebrow{margin:0 0 6px;font-size:11px;font-weight:600;letter-spacing:.07em;" +
  "text-transform:uppercase;color:var(--ink-3)}" +
  ".eyebrow.warn{color:var(--warn)}" +
  "h1{margin:0 0 8px;font-size:26px;line-height:1.15;font-weight:500;letter-spacing:-.028em;" +
  "color:var(--ink);text-wrap:balance}" +
  ".lead{margin:0;font-size:14.5px;line-height:1.55;color:var(--ink-2)}" +
  ".well{margin-top:20px;padding:14px 15px;border-radius:13px;background:var(--well);" +
  "box-shadow:inset 0 0 0 1px var(--hair-2);display:grid;gap:10px}" +
  ".well-row{display:flex;align-items:baseline;justify-content:space-between;gap:12px}" +
  ".well-row.well-chips{flex-direction:column;align-items:stretch;gap:7px}" +
  ".well-row+.well-row{border-top:1px solid var(--hair-2);padding-top:10px}" +
  ".well-k{font-size:11.5px;font-weight:500;color:var(--ink-3);flex:none}" +
  ".well-v{font-size:13.5px;font-weight:500;color:var(--ink);text-align:right;min-width:0;" +
  "overflow-wrap:anywhere}" +
  ".chips{display:flex;flex-wrap:wrap;gap:6px}" +
  ".chip{display:inline-flex;align-items:center;padding:3px 9px;border-radius:999px;" +
  "font-size:12px;font-weight:500;line-height:1.35;background:var(--paper-2);color:var(--ink);" +
  "box-shadow:0 0 0 1px var(--hair)}" +
  ".chip.off{background:var(--warn-soft);color:var(--warn);box-shadow:0 0 0 1px var(--warn-line)}" +
  ".callout{margin-top:14px;padding:12px 14px;border-radius:13px;background:var(--warn-soft);" +
  "box-shadow:inset 0 0 0 1px var(--warn-line);display:grid;gap:8px}" +
  ".callout-t{font-size:13px;font-weight:600;color:var(--warn);letter-spacing:-.01em}" +
  ".callout-p{margin:0;font-size:13px;line-height:1.5;color:var(--ink-2)}" +
  ".mono-table{margin:2px 0 0;display:grid;gap:6px;padding-top:8px;" +
  "border-top:1px solid var(--warn-line)}" +
  ".mono-row{display:flex;align-items:baseline;justify-content:space-between;gap:12px;" +
  "font-size:12px}" +
  ".mono-row dt{color:var(--ink-3);font-weight:500;flex:none}" +
  ".mono-row dd{margin:0;color:var(--ink);" +
  "font-family:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace;" +
  "font-size:11.5px;text-align:right;min-width:0;overflow-wrap:anywhere;user-select:all}" +
  ".copy-url{margin-top:2px;padding-top:8px;border-top:1px solid var(--warn-line);" +
  "display:grid;gap:4px}" +
  ".copy-label{font-size:11px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;" +
  "color:var(--ink-3)}" +
  ".url-link{font-family:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace;" +
  "font-size:11.5px;line-height:1.45;color:var(--ink-2);text-decoration:none;" +
  "overflow-wrap:anywhere;user-select:all}" +
  ".url-link:hover{color:var(--ink);text-decoration:underline}" +
  ".actions{margin-top:16px;display:grid;gap:8px}" +
  ".btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:40px;" +
  "padding:0 18px;border-radius:999px;font-size:14px;font-weight:500;letter-spacing:-.005em;" +
  "text-decoration:none;box-sizing:border-box;width:100%;" +
  "transition:transform .12s cubic-bezier(.2,.7,.2,1)," +
  "box-shadow .24s cubic-bezier(.22,1,.36,1),opacity .16s}" +
  ".btn:focus-visible{outline:2px solid var(--ink);outline-offset:2px}" +
  ".btn:active{transform:translateY(1px)}" +
  ".btn-primary{background:var(--btn-ink-bg);color:var(--btn-ink-fg);box-shadow:var(--btn-ink-sh)}" +
  ".btn-primary:hover{box-shadow:var(--btn-ink-sh-h);opacity:.94}" +
  ".btn-paper{background:var(--paper-2);color:var(--ink);box-shadow:var(--btn-paper-sh)}" +
  ".btn-paper:hover{box-shadow:var(--btn-paper-sh-h)}" +
  ".ext{font-size:13px;opacity:.75}" +
  ".foot-hint{margin:14px 0 0;text-align:center;font-size:12.5px;color:var(--ink-3)}" +
  ".brand-foot{display:inline-flex;align-items:center;gap:7px;font-size:13px;font-weight:500;" +
  "letter-spacing:-.01em;color:var(--ink-3);opacity:.82}" +
  ".brand-foot .mark{width:18px;height:18px}" +
  "@media (prefers-reduced-motion:reduce){.btn{transition:none}}";

/** As the engine's own pages: no script, and no style but the page's own. */
export const RELAY_PAGE_POLICY = [
  "default-src 'none'",
  `style-src 'sha256-${createHash("sha256").update(STYLE).digest("base64")}'`,
  "form-action 'none'",
  "base-uri 'none'",
  "frame-ancestors 'none'",
].join("; ");

const ATLAS_MARK =
  "<svg class='mark' xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1000 1000' aria-hidden" +
  "='true'><circle cx='551.08' cy='61.09' r='31.44' fill='#121117'/><circle cx='475.76' cy=" +
  "'117.83' r='38.15' fill='#121117'/><circle cx='432.77' cy='46.96' r='29.94' fill='#12111" +
  "7'/><circle cx='653.44' cy='114.6' r='31.8' fill='#121117'/><circle cx='333.97' cy='131." +
  "18' r='38.82' fill='#121117'/><circle cx='578.86' cy='47.6' r='24.37' fill='#121117'/><c" +
  "ircle cx='571.81' cy='192.48' r='38.74' fill='#121117'/><circle cx='295.59' cy='89.62' r" +
  "='31.44' fill='#121117'/><circle cx='738.03' cy='114.62' r='24.9' fill='#121117'/><circl" +
  "e cx='358.52' cy='220.03' r='42.01' fill='#121117'/><circle cx='721.19' cy='220.84' r='3" +
  "2.77' fill='#121117'/><circle cx='208.84' cy='175.02' r='36.83' fill='#121117'/><circle " +
  "cx='497.59' cy='294.07' r='36.65' fill='#5B2A63'/><circle cx='826.85' cy='210.23' r='24." +
  "25' fill='#121117'/><circle cx='230.36' cy='277.39' r='40.99' fill='#121117'/><circle cx" +
  "='693.5' cy='367.32' r='45.87' fill='#4D308C'/><circle cx='155.25' cy='195.64' r='30.96'" +
  " fill='#121117'/><circle cx='368.26' cy='367.82' r='44.28' fill='#121117'/><circle cx='8" +
  "41.55' cy='329.58' r='38.79' fill='#3B32A1'/><circle cx='128.11' cy='308.35' r='38.07' f" +
  "ill='#121117'/><circle cx='615.56' cy='452.84' r='48.83' fill='#5B2A63'/><circle cx='230" +
  ".59' cy='417.96' r='42.75' fill='#121117'/><circle cx='770.78' cy='465.06' r='51.41' fil" +
  "l='#3238C8'/><circle cx='77.34' cy='322.92' r='31.67' fill='#121117'/><circle cx='461.63" +
  "' cy='501.73' r='40.8' fill='#5B2A63'/><circle cx='116.51' cy='445.98' r='39.08' fill='#" +
  "121117'/><circle cx='696.1' cy='537.46' r='60.46' fill='#2D3CE6'/><circle cx='285.66' cy" +
  "='549.3' r='41.55' fill='#121117'/><circle cx='852.46' cy='520.24' r='45.78' fill='#5A1F" +
  "22'/><circle cx='51.15' cy='458.57' r='32.35' fill='#121117'/><circle cx='575.76' cy='59" +
  "6.12' r='48.02' fill='#5B2A63'/><circle cx='156.08' cy='579.72' r='38.08' fill='#121117'" +
  "/><circle cx='751.92' cy='592.02' r='54.79' fill='#3F2F90'/><circle cx='372.81' cy='667." +
  "41' r='37.33' fill='#121117'/><circle cx='73.21' cy='594.2' r='32.04' fill='#121117'/><c" +
  "ircle cx='652.84' cy='666.12' r='49.21' fill='#2B3DEC'/><circle cx='232.92' cy='703.29' " +
  "r='34.98' fill='#121117'/><circle cx='827.13' cy='676.88' r='43.18' fill='#5A1F22'/><cir" +
  "cle cx='52.16' cy='601.58' r='24.75' fill='#121117'/><circle cx='474.61' cy='767.55' r='" +
  "36.9' fill='#5B2A63'/><circle cx='137.69' cy='722.48' r='29.99' fill='#121117'/><circle " +
  "cx='711.57' cy='760.51' r='42.4' fill='#4A2964'/><circle cx='331.15' cy='811.49' r='29.7" +
  "2' fill='#121117'/><circle cx='104.12' cy='733.74' r='23.53' fill='#121117'/><circle cx=" +
  "'235.14' cy='836.09' r='25.72' fill='#121117'/></svg>";

const CHECK_ICON =
  "<svg class='node-ico' viewBox='0 0 16 16' fill='none' stroke='currentColor' stroke-width='2' " +
  "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>" +
  "<path d='M3.5 8.5 6.5 11.5 12.5 5'/></svg>";
const WARN_ICON =
  "<svg class='node-ico' viewBox='0 0 16 16' fill='none' stroke='currentColor' stroke-width='2' " +
  "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>" +
  "<path d='M8 4.2v4.3'/><path d='M8 11.6h.01'/></svg>";
const ERROR_ICON =
  "<svg class='node-ico' viewBox='0 0 16 16' fill='none' stroke='currentColor' stroke-width='2' " +
  "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>" +
  "<path d='M5 5l6 6M11 5l-6 6'/></svg>";

function escapeHtml(value: string): string {
  return value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

function visualFor(kind: RelayPageKind): {
  readonly eyebrowClass: string;
  readonly wireClass: string;
  readonly nodeClass: string;
  readonly icon: string;
} {
  switch (kind) {
    case "connected":
      return { eyebrowClass: "eyebrow", wireClass: "wire", nodeClass: "node", icon: CHECK_ICON };
    case "warning":
      return {
        eyebrowClass: "eyebrow warn",
        wireClass: "wire warn",
        nodeClass: "node warn",
        icon: WARN_ICON,
      };
    case "error":
      return {
        eyebrowClass: "eyebrow warn",
        wireClass: "wire warn",
        nodeClass: "node error",
        icon: ERROR_ICON,
      };
  }
}

/** The browser's page when the relay answers itself, in the exact Brand v6.6 structure of
 * `atlas.sign_in_return.Page.html()`. */
export function renderRelayPage(spec: RelayPageSpec): string {
  const visual = visualFor(spec.kind);
  const title = escapeHtml(`${spec.heading} · Atlas`);
  const eyebrow = escapeHtml(spec.eyebrow);
  const heading = escapeHtml(spec.heading);
  const text = escapeHtml(spec.text);
  const hint = escapeHtml(spec.hint);
  return (
    "<!doctype html><html lang='en'><head><meta charset='utf-8'>" +
    `<title>${title}</title>` +
    "<meta name='viewport' content='width=device-width, initial-scale=1'>" +
    "<meta name='color-scheme' content='light dark'>" +
    `<style>${STYLE}</style></head>` +
    "<body><div class='stage'><main class='sheet'>" +
    "<div class='bridge'>" +
    `<div class='tile'>${ATLAS_MARK}</div>` +
    `<span class='${visual.wireClass}' aria-hidden='true'></span>` +
    `<div class='${visual.nodeClass}' aria-hidden='true'>${visual.icon}</div>` +
    "</div>" +
    `<div class='head'><p class='${visual.eyebrowClass}'>${eyebrow}</p>` +
    `<h1>${heading}</h1><p class='lead'>${text}</p></div>` +
    `<p class='foot-hint'>${hint}</p>` +
    "</main>" +
    `<div class='brand-foot' aria-hidden='true'>${ATLAS_MARK}<span>Atlas</span></div>` +
    "</div></body></html>"
  );
}
