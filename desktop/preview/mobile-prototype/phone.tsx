import type { IconName } from "../../src/renderer/components/icon";
import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import nightLogo from "../../src/renderer/assets/brand/lockup-small-dark.svg";
import logo from "../../src/renderer/assets/brand/lockup-small-light.svg";
import "./phone.css";
import "./day";
import "./work";
import "./records";
import "./preferences";
import "./follow-up";
import { VoidGround } from "./orb";
import {
  type Design,
  I,
  go,
  key,
  label,
  ask,
  profile,
  blocker,
  sections,
  pages,
  updates,
} from "./parts";
const links: [IconName, string, string][] = [
  ["home", "Home", "home"],
  ["yes", "Needs you", "needs"],
  ["work", "Work", "work"],
  ["chat", "Chats", "chats"],
  ["menu", "More", "more"],
];
function Board({ name, android }: { name: string; android: boolean }) {
  const hero = name === "cover";
  const ids = hero
    ? ["calendar", "home", "review"]
    : name === "night"
      ? ["home", "needs", "chat"]
      : (sections[name] ?? []);
  return (
    <div className={"board " + (hero ? "cover" : "")}>
      <div className="spread boardTitle">
        <div className="flex">
          <img src={hero ? nightLogo : logo} width="122" alt="Atlas" />
          <span>{hero ? "On your phone" : name === "night" ? "Dark mode" : name}</span>
        </div>
        <small>{android ? "Android   /   412 × 892" : "iPhone   /   393 × 852"}</small>
      </div>
      <div className="devices">
        {ids.map((id) => (
          <div key={id}>
            <Phone screen={design(id)} android={android} night={name === "night"} />
            {!hero && <div className="caption">{design(id).title}</div>}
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
  night,
}: {
  screen: Design;
  android: boolean;
  variant?: string;
  night?: boolean;
}) {
  const { id, title, tab, body, back, right, dock, plain } = screen;
  const menu = variant === "Menu" && id === "home";
  const focus = variant === "Focus" && id === "home";
  const nav = !back && !plain && !menu;
  return (
    <VoidGround.Provider value={!!night}>
      <article className={"phone " + (android ? "android" : "") + (night ? " night" : "")}>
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
                {id === "home" ? (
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
        <main key={id} data-screen={id}>
          {focus ? (
            <>
              {label("Stopping Atlas", "needs", "All 6")}
              {blocker}
              {updates}
            </>
          ) : (
            body
          )}
        </main>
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
                  {url === "needs" && id !== "empty" && <i>1</i>}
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
  const [night, setNight] = useState(false);
  const [variant, setVariant] = useState(args.get("variant") || "Tabs");
  const ids = Object.keys(pages);
  const step = (delta: number) =>
    go(ids[(ids.indexOf(screen.id) + delta + ids.length) % ids.length]);
  const board = args.get("board");
  if (board === "cover" || board === "night" || (board && sections[board]?.length === 3))
    return <Board name={board} android={android} />;
  return (
    <div className="stage">
      <Phone screen={screen} android={android} variant={variant} night={night} />
      <div className="tools">
        <button aria-label="Toggle dark mode" onClick={() => setNight(!night)}>
          <I n={night ? "sun" : "moon"} />
        </button>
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
const render = () => root.render(<App route={location.hash.slice(1)} />);
window.onhashchange = render;
render();
