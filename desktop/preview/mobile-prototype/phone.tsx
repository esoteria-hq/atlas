import type { IconName } from "../../src/renderer/components/icon";
import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import nightLogo from "../../src/renderer/assets/brand/lockup-small-dark.svg";
import logo from "../../src/renderer/assets/brand/lockup-small-light.svg";
import "./phone.css";
import { Layout } from "./capsule";
import { Queue } from "./queue";
import { Directory } from "./directory";
import { Appearance, useAppearance, usePalette, themes, type Theme } from "./appearance";
import "./day";
import "./work";
import "./records";
import "./preferences";
import "./follow-up";
import "./presence";
import "./decisions";
import "./recovery";
import "./context";
import "./records-more";
import "./setup-more";
import "./work-more";
import { CurrentTask } from "./capsule-pages";
import { VoidGround } from "./orb";
import { type Design, I, go, key, ask, profile, sections, pages, updates } from "./parts";
const links: [IconName, string, string][] = [
  ["home", "Home", "home"],
  ["yes", "Needs you", "needs"],
  ["work", "Work", "work"],
  ["chat", "Chats", "chats"],
  ["menu", "More", "more"],
];
function Board({ name, android }: { name: string; android: boolean }) {
  const { palette } = useAppearance();
  const hero = name === "cover";
  const layouts = name === "layouts";
  const ids = layouts
    ? ["Tabs", "Menu", "Focus"]
    : hero
      ? ["calendar", "home", "review"]
      : name === "night"
        ? ["home", "needs", "chat"]
        : (sections[name] ?? []);
  return (
    <div data-group={name} className={"board " + (hero ? "cover" : "")}>
      <div className="spread boardTitle">
        <div className="flex">
          <img src={hero ? nightLogo : logo} width="122" alt="Atlas" />
          <span>
            {layouts
              ? "Home layout studies"
              : hero
                ? "On your phone"
                : name === "night"
                  ? "Dark mode"
                  : name}
          </span>
        </div>
        <small>
          {!hero && palette + "   /   "}
          {android ? "Android   /   412 × 892" : "iPhone   /   393 × 852"}
        </small>
      </div>
      <div className="devices">
        {ids.map((id) => (
          <div key={id}>
            {layouts ? (
              <Phone screen={design("home")} android={android} variant={id} />
            ) : (
              <Phone screen={design(id)} android={android} />
            )}
            {!hero && <div className="caption">{layouts ? id : design(id).title}</div>}
          </div>
        ))}
      </div>
    </div>
  );
}
function Status({ android }: { android: boolean }) {
  return (
    <div className="status">
      9:41
      <svg viewBox="0 0 74 18" fill="currentColor">
        <path d="M1 15v-4h3v4zm5 0V8h3v7zm5 0V5h3v10zm5 0V2h3v13zM24 6Q33-2 42 6l-2 2Q33 2 26 8zm3.5 3.5Q33 4 38.5 9.5l-2 2Q33 8 29.5 11.5zm3.3 3.3q2.2-2 4.4 0L33 15z" />
        {android ? (
          <path d="M46 15 58 3v12zm18 0V4h2V2h4v2h2v11z" />
        ) : (
          <>
            <rect x="47" y="3" width="23" height="12" rx="3.5" stroke="#999" fill="none" />
            <rect x="49" y="5" width="19" height="8" rx="2" />
            <path d="M72 7q3 2 0 4z" />
          </>
        )}
      </svg>
    </div>
  );
}
function Phone({
  screen,
  android,
  variant,
}: {
  screen: Design;
  android: boolean;
  variant?: string;
}) {
  const { id, title, tab, body, back, right, dock, plain } = screen;
  const { palette } = useAppearance();
  const night = palette !== "Light";
  const menu = variant === "Menu" && id === "home";
  const focus = variant === "Focus" && id === "home";
  const nav = !back && !plain && !menu;
  return (
    <VoidGround.Provider value={!!night}>
      <article
        data-theme={palette}
        data-device={android ? "android" : "iphone"}
        className={"phone " + (android ? "android" : "") + (night ? " night" : "")}
      >
        <Status android={android} />
        {!plain && (
          <header>
            {back ? (
              <>
                {key(android ? "left" : "chevl", back, "Back")}
                <h3>
                  {["sales", "marketing", "ops", "make"].includes(id)
                    ? "Work"
                    : ["done", "aside"].includes(id)
                      ? "Needs you"
                      : title}
                </h3>
              </>
            ) : (
              <div className="flex">
                {menu && key("menu", "more")}
                {tab === "home" ? (
                  <img src={night ? nightLogo : logo} width="91" alt="Atlas" />
                ) : (
                  <h1>{title}</h1>
                )}
              </div>
            )}
            <div className="flex">
              {right ??
                (!back && (
                  <>
                    {key("search", "search")}
                    {profile}
                  </>
                ))}
            </div>
          </header>
        )}
        <Layout.Provider value={variant === "Below" || variant === "Inside" ? variant : "Above"}>
          <main key={id} data-screen={id}>
            {["home", "needs", "work", "chats", "more"].includes(id) && <CurrentTask />}
            {focus ? (
              <>
                <Queue />
                {updates}
              </>
            ) : (
              body
            )}
          </main>
        </Layout.Provider>
        {(dock || focus) && (
          <div key={"dock-" + id} className="dock">
            {focus ? ask() : dock}
          </div>
        )}
        {nav && (
          <nav>
            {links.map(([icon, name, url]) => (
              <button key={url} className={tab === url ? "current" : ""} onClick={() => go(url)}>
                <span>
                  <I n={icon} />
                  {url === "needs" &&
                    !["empty", "quiet", "first-day", "routine-model", "catch-up"].includes(id) && (
                      <i>1</i>
                    )}
                </span>
                {name}
              </button>
            ))}
          </nav>
        )}
        <div className="gesture" />
      </article>
    </VoidGround.Provider>
  );
}
function design(id: string) {
  const result = pages[id];
  if (!result) throw new Error(id);
  return result;
}
function App({ route }: { route: string }) {
  const args = new URLSearchParams(location.search);
  const screen = pages[route] || design("home");
  const [android, setAndroid] = useState(args.get("device") === "android");
  const [theme, select] = useState<Theme>(
    themes.find((t) => t.toLowerCase() === args.get("theme")?.toLowerCase()) ?? "Light",
  );
  const board = args.has("gallery")
    ? Object.keys(sections).find((k) => sections[k]?.includes(screen.id))
    : args.get("board");
  const palette = usePalette(board === "night" ? "Dark" : theme);
  const appearance = { theme, palette, select };
  const [variant, setVariant] = useState(args.get("variant") || "Tabs");
  const ids = Object.keys(pages);
  const step = (delta: number) =>
    go(ids[(ids.indexOf(screen.id) + delta + ids.length) % ids.length]);

  if (
    board === "layouts" ||
    board === "cover" ||
    board === "night" ||
    (board && sections[board]?.length === 3)
  )
    return (
      <Appearance.Provider value={appearance}>
        <Board name={board} android={android} />
      </Appearance.Provider>
    );
  return (
    <Appearance.Provider value={appearance}>
      <div className={args.has("review") ? "stage review" : "stage"}>
        <Phone screen={screen} android={android} variant={variant} />
        <div className="tools">
          <Directory active={screen.id} android={android} switchDevice={setAndroid} />
          <select
            aria-label="Appearance"
            value={theme}
            onChange={(e) => select(themes[e.target.selectedIndex] ?? "Light")}
          >
            {themes.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
          <select
            aria-label="Device"
            value={android ? "Android" : "iPhone"}
            onChange={(e) => setAndroid(e.target.value === "Android")}
          >
            <option>iPhone</option>
            <option>Android</option>
          </select>
          <select aria-label="Layout" value={variant} onChange={(e) => setVariant(e.target.value)}>
            <option>Tabs</option>
            <option>Menu</option>
            <option>Focus</option>
            <option>Above</option>
            <option>Inside</option>
            <option>Below</option>
          </select>
          <button aria-label="Previous" onClick={() => step(-1)}>
            <I n="chevl" />
          </button>
          <select aria-label="Screen" value={screen.id} onChange={(e) => go(e.target.value)}>
            {Object.entries(sections).map(([name, items]) => (
              <optgroup key={name} label={name}>
                {items.map((k) => (
                  <option key={k} value={k}>
                    {design(k).title}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
          <button aria-label="Next" onClick={() => step(1)}>
            <I n="chev" />
          </button>
        </div>
      </div>
    </Appearance.Provider>
  );
}
function fit() {
  document.documentElement.style.setProperty(
    "--scale",
    String(Math.min(1, (innerHeight - 115) / 892)),
  );
}
fit();
window.onresize = fit;
const mount = document.querySelector("#root");
if (!mount) throw new Error("Missing root");
const root = createRoot(mount);
const render = () => {
  const route = location.hash === "#models" ? "cfg-models" : location.hash.slice(1);
  root.render(<App route={route} />);
};
window.onhashchange = render;
render();
