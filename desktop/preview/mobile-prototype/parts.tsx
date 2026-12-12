import { Button } from "../../src/renderer/components/ui/button";
import React from "react";
import { Icon, type IconName } from "../../src/renderer/components/icon";
import { ProviderMark } from "../../src/renderer/components/provider-mark";
export type Content = React.ReactNode;
type Target = string | null;
type Options = { back?: string; right?: Content; dock?: Content; plain?: boolean };
export type Design = Options & { id: string; title: string; tab: Target; body: Content };
export const I = ({ n }: { n: IconName }) => <Icon name={n} />;
export const go = (id?: Target) => {
  if (id) location.hash = id;
};
export const key = (n: IconName, id: Target, label = id ?? n) => (
  <button className="icon" aria-label={label} onClick={() => go(id)}>
    <I n={n} />
  </button>
);
export const btn = (text: string, id?: Target, dark = false, icon?: IconName) => (
  <Button variant={dark ? "primary" : "quiet"} onClick={() => go(id)}>
    {icon && <I n={icon} />}
    {text === "Send" && <i className="dot" />}
    {text}
  </Button>
);
export const actions = (...children: Content[]) => (
  <div className="actions">{React.Children.toArray(children)}</div>
);
export const label = (name: string, id?: string, link = "All") => (
  <div className="label">
    {name}
    {id && (
      <button onClick={() => go(id)}>
        {link}
        <I n="right" />
      </button>
    )}
  </div>
);
export const pill = (text: string, icon?: IconName, warn = false) => (
  <span className={"pill " + (warn ? "warn" : "")}>
    {icon && <I n={icon} />}
    {text}
  </span>
);
export const avatar = (name: string) => <span className="avatar">{name}</span>;
export const tile = (icon: IconName) => (
  <span className="tile">
    <I n={icon} />
  </span>
);
export const row = (
  mark: IconName | React.ReactElement | null,
  title: string,
  note?: Content,
  id?: Target,
  end?: Content,
) => (
  <button className="row" onClick={() => go(id)}>
    {typeof mark === "string" ? <I n={mark} /> : mark}
    <span className="grow">
      <b>{title}</b>
      {note && (
        <small className={typeof note === "string" && note.includes("$") ? "amount" : ""}>
          {note}
        </small>
      )}
    </span>
    {end || (id && <I n="chev" />)}
  </button>
);
export const list = (...rows: Content[]) => (
  <div className="group">{React.Children.toArray(rows)}</div>
);
export const tabs = (...items: [string, string?][]) => (
  <div className="tabs">
    {items.map(([name, id], i) => (
      <button key={name} onClick={() => go(id)}>
        <span className={i ? "" : "dark"}>{name}</span>
      </button>
    ))}
  </div>
);
export const ask = (text = "Talk to Atlas, or type", id = "compose") => (
  <div className="ask">
    {key("plus", "attach")}
    <button className="grow" onClick={() => go(id)}>
      {text}
    </button>
    <button className="dark" aria-label="Speak" onClick={() => go("voice")}>
      <I n="mic" />
    </button>
  </div>
);
export const search = (text = "Search or ask") => (
  <button className="search" onClick={() => go("search")}>
    <I n="search" />
    {text}
  </button>
);
export const worth = (value: string, save = false) => (
  <span className={save ? "book saving" : "book"}>
    <i className={"dot " + (save ? "orange" : "")} />
    {save ? "Save" : "Grow"} <b>{value}</b>
  </span>
);
export const profile = (
  <button className="icon" onClick={() => go("settings")}>
    {avatar("HK")}
  </button>
);
export const blocker = (
  <div className="card">
    <div className="spread">
      <small className="flex">
        <I n="slack" />
        Slack · #deals
      </small>
      {pill("Didn’t send", "alert", true)}
    </div>
    <h3>Post the Bennett renewal update</h3>
    <small>Slack needs you to reconnect. Nothing was posted.</small>
    {actions(btn("Not now", "later"), btn("Connect Slack", "slack", true))}
  </div>
);
export const sections: Record<string, string[]> = {};
export const pages: Record<string, Design> = {};
let group: string[];
export function section(title: string) {
  if (sections[title]) throw new Error("Duplicate section " + title);
  group = sections[title] = [];
}
export function page(id: string, title: string, tab: Target, body: Content, options: Options = {}) {
  if (pages[id]) throw new Error("Duplicate screen " + id);
  group.push(id);
  pages[id] = { id, title, tab, body, ...options };
}
export const updates = (
  <>
    {label("Updates · 3", "activity")}
    {row("sun", "Two renewals need you by noon", "Bennett and Park · Morning brief", "brief")}
    {row("doc", "Your pipeline review is ready", "6 slides · Updated 9:12 am", "piece")}
    {row("people", "Claire replied about pricing", "Bennett · 8:42 am", "person")}
  </>
);
export const detail = (
  id: string,
  title: string,
  back: string,
  body: Content,
  dock?: Content,
  right?: Content,
) => page(id, title, null, body, { back, dock, right });
export const intro = (title: string, note?: string) => (
  <div className="intro">
    <h1>{title}</h1>
    {note && <p>{note}</p>}
  </div>
);
export const info = (...fields: [string, string][]) => (
  <div className="info">
    {fields.map(([name, value]) => (
      <React.Fragment key={name}>
        <small>{name}</small>
        <div>{value}</div>
      </React.Fragment>
    ))}
  </div>
);
export const field = (name: string, value: string, lines?: number) => (
  <label className="field">
    <small>{name}</small>
    {lines ? (
      <textarea name={name} rows={lines} defaultValue={value} />
    ) : (
      <input name={name} defaultValue={value} />
    )}
  </label>
);
export const success = (icon: IconName, title: string, sub: string) => (
  <div className="success">
    {tile(icon)}
    <h2>{title}</h2>
    <p>{sub}</p>
  </div>
);
export const person = row(avatar("CB"), "Claire Bennett", "VP Operations · Bennett", "person");
export const renewal = row("crm", "Bennett renewal", "Negotiation · $48,000", "deal");
export const slot = (time: string, title: string, note: string, id: string) => (
  <button className="slot" onClick={() => go(id)}>
    <small>{time}</small>
    <div>
      <b>{title}</b>
      <small className={typeof note === "string" && note.includes("$") ? "amount" : ""}>
        {note}
      </small>
    </div>
  </button>
);
export const toggle = (title: string, on = true, note?: string) =>
  row(
    null,
    title,
    note,
    null,
    <span className={"switch " + (on ? "on" : "")} aria-label={on ? "On" : "Off"} />,
  );
export const provider = (provider: React.ComponentProps<typeof ProviderMark>["provider"]) => (
  <span className="provider">
    <ProviderMark provider={provider} />
  </span>
);
