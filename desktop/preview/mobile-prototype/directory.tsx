import { useRef, useState } from "react";
import { go, I, pages, sections } from "./parts";
import { AppearancePicker } from "./appearance";

export function Directory({
  active,
  android,
  switchDevice,
}: {
  active: string;
  android: boolean;
  switchDevice: (value: boolean) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [filter, search] = useState("");
  const [open, show] = useState(false);
  const term = filter.trim().toLowerCase();
  const hits = Object.entries(sections).flatMap(([group, ids]) =>
    ids
      .filter((id) => (group + " " + pages[id]?.title + " " + id).toLowerCase().includes(term))
      .map((id) => ({ group, id })),
  );
  return (
    <>
      <button
        className="openDirectory"
        aria-label="Find a design"
        onClick={() => {
          show(true);
          ref.current?.showModal();
        }}
      >
        <I n="search" />
      </button>
      <dialog
        onClose={() => show(false)}
        ref={ref}
        className="directory"
        aria-label="Phone designs"
      >
        <div className="spread">
          <h2>Phone designs</h2>
          <button className="icon" aria-label="Close" onClick={() => ref.current?.close()}>
            <I n="x" />
          </button>
        </div>
        <div className="spread">
          <select
            aria-label="Preview device"
            value={android ? "Android" : "iPhone"}
            onChange={(e) => switchDevice(e.target.value === "Android")}
          >
            <option>iPhone</option>
            <option>Android</option>
          </select>
          <AppearancePicker />
        </div>
        <label className="search">
          <I n="search" />
          <input
            type="search"
            placeholder="Find a screen or group"
            value={filter}
            onChange={(e) => search(e.target.value)}
          />
        </label>
        <small>{hits.length} designs</small>
        <div className="matches">
          {open &&
            hits.map(({ group, id }) => (
              <button
                key={id}
                className="row"
                onClick={() => {
                  go(id);
                  ref.current?.close();
                }}
              >
                <span className="grow">
                  <small>{group}</small>
                  <b>{pages[id]?.title}</b>
                </span>
                {id === active && <I n="check" />}
              </button>
            ))}
        </div>
      </dialog>
    </>
  );
}
