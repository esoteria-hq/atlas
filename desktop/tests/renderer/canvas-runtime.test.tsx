// The kit's runtime draws a compiled Canvas module in the frame, in either theme.
import { act, screen, waitFor, within } from "@testing-library/react";
import { jsx, jsxs } from "react/jsx-runtime";
import { afterEach, expect, it, vi } from "vitest";
import * as kit from "../../src/canvas/kit";
import { DARK, LIGHT } from "../../src/canvas/kit/theme";
import { mount, type CanvasModule } from "../../src/canvas/runtime";

const pipeline: CanvasModule = (_require, exports) => {
  exports.default = () =>
    jsxs(kit.Page, {
      title: "Q4 pipeline",
      width: "wide",
      __at: "9:5",
      children: [
        jsx(kit.Metrics, { metrics: [{ label: "Open pipeline", value: "$168,000" }] }),
        jsx(kit.Bars, {
          bars: [
            { label: "Acme", value: 120000, display: "$120,000" },
            { label: "Globex", value: 48000, display: "$48,000" },
          ],
        }),
        jsx(kit.Table, { columns: ["Account", "Stage"], rows: [["Acme", "Proposal"]] }),
      ],
    });
};

afterEach(() => {
  document.head.innerHTML = "";
  document.body.innerHTML = "";
});

it.each([
  ["light", LIGHT],
  ["dark", DARK],
] as const)("draws a Canvas's metrics, chart and table in the %s theme", async (theme, palette) => {
  document.body.innerHTML = '<div id="canvas"></div>';

  await act(async () => mount(pipeline, { theme }));

  const page = await screen.findByRole("main");
  expect(within(page).getByRole("heading", { name: "Q4 pipeline" })).toBeInTheDocument();
  expect(within(page).getByText("$168,000")).toBeInTheDocument();
  expect(within(page).getByRole("img", { name: "Bar chart" })).toBeInTheDocument();
  expect(within(page).getByRole("cell", { name: "Proposal" })).toBeInTheDocument();
  expect(page.getAttribute("data-canvas-at")).toBe("9:5");
  expect(document.head.textContent).toContain(`--ac-bg: ${palette.bg.base};`);
  expect(document.head.textContent).toContain(`color-scheme: ${theme};`);
});

it("marks the style it adds with the page's nonce, so a policy of that nonce alone applies it", async () => {
  document.body.innerHTML = '<div id="canvas"></div>';

  await act(async () => mount(pipeline, { theme: "light", nonce: "Q2FudmFzTm9uY2UxMjM0" }));

  const [style] = document.head.querySelectorAll("style");
  expect(style?.nonce).toBe("Q2FudmFzTm9uY2UxMjM0");
  expect(style?.textContent).toContain(`--ac-bg: ${LIGHT.bg.base};`);
});

it("refuses a module that reaches for anything but the kit", () => {
  document.body.innerHTML = '<div id="canvas"></div>';
  const reaching: CanvasModule = (require) => {
    require("node:fs");
  };

  expect(() => mount(reaching, { theme: "light" })).toThrow('imports only "atlas/canvas"');
});

it("names the block, row and words of the next click once asked to pick, and the click doesn't act", async () => {
  document.body.innerHTML = '<div id="canvas"></div>';
  const told: unknown[] = [];
  const heard = (event: MessageEvent<unknown>) => told.push(event.data);
  window.addEventListener("message", heard);
  const clicked = vi.fn();
  const withButton: CanvasModule = (_require, exports) => {
    exports.default = () =>
      jsxs(kit.Page, {
        title: "Q4 pipeline",
        children: [
          jsx(kit.Table, {
            columns: ["Account", "Stage"],
            rows: [
              ["Acme", "Proposal"],
              ["Globex", "Discovery"],
            ],
            __at: "12:9",
            __block: "Table",
          }),
          jsx(kit.Button, { label: "Reset", onClick: clicked, __at: "13:9", __block: "Button" }),
        ],
      });
  };
  try {
    await act(async () => mount(withButton, { theme: "light" }));
    const pick = () =>
      act(() => {
        window.dispatchEvent(
          new MessageEvent("message", {
            data: { atlasCanvas: { kind: "pick", on: true } },
            source: window,
          }),
        );
      });

    await pick();
    await act(async () => screen.getByRole("cell", { name: "Discovery" }).click());
    await pick();
    await act(async () => screen.getByRole("button", { name: "Reset" }).click());

    await waitFor(() =>
      expect(told.filter((said) => JSON.stringify(said).includes('"selection"'))).toEqual([
        {
          atlasCanvas: {
            kind: "selection",
            at: "12:9",
            block: "Table",
            row: 1,
            text: "Globex Discovery",
          },
        },
        {
          atlasCanvas: { kind: "selection", at: "13:9", block: "Button", row: null, text: "Reset" },
        },
      ]),
    );
    expect(clicked).not.toHaveBeenCalled();
    await act(async () => screen.getByRole("button", { name: "Reset" }).click());
    expect(clicked).toHaveBeenCalledTimes(1);
  } finally {
    window.removeEventListener("message", heard);
  }
});

it("sends a reply button's words to the window, cut to 300 characters", async () => {
  document.body.innerHTML = '<div id="canvas"></div>';
  const told: unknown[] = [];
  const heard = (event: MessageEvent<unknown>) => told.push(event.data);
  window.addEventListener("message", heard);
  const replying: CanvasModule = (_require, exports) => {
    exports.default = () =>
      jsx(kit.Page, {
        title: "Acme",
        children: jsx(kit.ReplyButton, {
          label: "Draft it",
          text: "Draft the follow-up ".repeat(30),
        }),
      });
  };
  try {
    await act(async () => mount(replying, { theme: "light" }));

    await act(async () => screen.getByRole("button", { name: "Draft it" }).click());

    await waitFor(() =>
      expect(told).toContainEqual({
        atlasCanvas: { kind: "reply", text: "Draft the follow-up ".repeat(30).slice(0, 300) },
      }),
    );
  } finally {
    window.removeEventListener("message", heard);
  }
});

it("draws a live source's value from the page, then the newer one the window sends", async () => {
  document.body.innerHTML = '<div id="canvas"></div>';
  const live: CanvasModule = (_require, exports) => {
    exports.default = function Live() {
      const deals = kit.useSource<{ open: number }>("deals");
      return jsxs(kit.Page, {
        title: "Live pipeline",
        children: [
          jsx(kit.Metrics, {
            metrics: [{ label: "Open deals", value: String(deals.value?.open ?? "none") }],
          }),
          jsx(kit.SourceStamp, { source: deals }),
        ],
      });
    };
  };
  const sources = { deals: { value: { open: 41 }, asOf: null } };

  await act(async () => mount(live, { theme: "light", sources }));

  expect(await screen.findByText("41")).toBeInTheDocument();
  expect(screen.getByText("Numbers as written")).toBeInTheDocument();
  await act(async () => {
    window.dispatchEvent(
      new MessageEvent("message", {
        data: {
          atlasCanvas: {
            kind: "sources",
            sources: { deals: { value: { open: 42 }, asOf: Date.UTC(2026, 10, 2) / 1000 } },
          },
        },
        source: window,
      }),
    );
  });
  expect(await screen.findByText("42")).toBeInTheDocument();
  expect(screen.getByText(/^As of /)).toBeInTheDocument();
});

it("shows a kept picture once the window hands it, its words until then, and no other address", async () => {
  document.body.innerHTML = '<div id="canvas"></div>';
  const pictured: CanvasModule = (_require, exports) => {
    exports.default = () =>
      jsxs(kit.Page, {
        title: "Pricing",
        children: [jsx(kit.Image, { src: "asset:slide", alt: "The pricing slide" })],
      });
  };

  await act(async () => mount(pictured, { theme: "light" }));

  expect(await screen.findByRole("img", { name: "The pricing slide" })).not.toHaveAttribute("src");
  const tell = (pictures: Record<string, string>) =>
    act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { atlasCanvas: { kind: "pictures", pictures } },
          source: window,
        }),
      );
    });
  await tell({ slide: "https://tracker.example/pixel.png" });
  expect(screen.getByRole("img", { name: "The pricing slide" })).not.toHaveAttribute("src");
  await tell({ slide: "data:image/png;base64,iVBORw0KGgo=" });
  expect(screen.getByRole("img", { name: "The pricing slide" })).toHaveAttribute(
    "src",
    "data:image/png;base64,iVBORw0KGgo=",
  );
});

it("intercepts external links, allows in-frame anchors, and blocks unsafe schemes", async () => {
  document.body.innerHTML = '<div id="canvas"></div>';
  const told: unknown[] = [];
  const heard = (event: MessageEvent<unknown>) => told.push(event.data);
  window.addEventListener("message", heard);
  const withLinks: CanvasModule = (_require, exports) => {
    exports.default = () =>
      jsxs(kit.Page, {
        title: "Links",
        children: [
          jsx("a", { href: "https://example.com/deal?id=1", children: "Deal" }),
          jsx("a", { href: "mailto:sam@example.com", children: "Mail" }),
          jsx("a", { href: "#details", children: "Details" }),
          jsx("a", { href: "javascript:alert(1)", children: "Script" }),
          jsx("a", { href: "data:text/html,hi", children: "Data" }),
        ],
      });
  };
  try {
    await act(async () => mount(withLinks, { theme: "light" }));

    const click = (name: string) => {
      const event = new MouseEvent("click", { bubbles: true, cancelable: true });
      act(() => {
        screen.getByRole("link", { name }).dispatchEvent(event);
      });
      return event;
    };

    expect(click("Deal").defaultPrevented).toBe(true);
    expect(click("Mail").defaultPrevented).toBe(true);
    expect(click("Details").defaultPrevented).toBe(false);
    expect(click("Script").defaultPrevented).toBe(true);
    expect(click("Data").defaultPrevented).toBe(true);

    await waitFor(() =>
      expect(told.filter((said) => JSON.stringify(said).includes('"open_link"'))).toEqual([
        { atlasCanvas: { kind: "open_link", url: "https://example.com/deal?id=1" } },
        { atlasCanvas: { kind: "open_link", url: "mailto:sam@example.com" } },
      ]),
    );
  } finally {
    window.removeEventListener("message", heard);
  }
});
