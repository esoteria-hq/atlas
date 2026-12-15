// Pure mention query parsing, ranking, Brand v6.6 MentionMenu, and useMentions hook.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EngineContext } from "../../src/renderer/api/engine-context";
import {
  activeMention,
  applyMention,
  type MentionItem,
  type MentionRange,
  rankMentions,
} from "../../src/renderer/app/session/mention-query";
import { MentionMenu } from "../../src/renderer/app/session/MentionMenu";
import { useMentions } from "../../src/renderer/app/session/use-mentions";
import { dayKeyOf } from "../../src/renderer/lib/time";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { engineSkill } from "./fake-skills";

describe("activeMention", () => {
  it("triggers at index 0 and after whitespace, (, or [", () => {
    expect(activeMention("@", 1)).toEqual({ start: 0, end: 1, query: "" });
    expect(activeMention("@goo", 4)).toEqual({ start: 0, end: 4, query: "goo" });
    expect(activeMention("Check @goo", 10)).toEqual({ start: 6, end: 10, query: "goo" });
    expect(activeMention("Check\n@priya", 12)).toEqual({ start: 6, end: 12, query: "priya" });
    expect(activeMention("See (@north", 11)).toEqual({ start: 5, end: 11, query: "north" });
    expect(activeMention("Ref [@brief", 11)).toEqual({ start: 5, end: 11, query: "brief" });
  });

  it("never triggers inside email addresses or non-delimiter characters", () => {
    expect(activeMention("hannah@northwind.io", 19)).toBeNull();
    expect(activeMention("Email hannah@north", 18)).toBeNull();
    expect(activeMention("foo]@bar", 8)).toBeNull();
  });

  it("rejects queries containing newlines, two consecutive spaces, or over 40 chars", () => {
    expect(activeMention("@hello\nworld", 12)).toBeNull();
    expect(activeMention("@hello  world", 13)).toBeNull();
    expect(activeMention(`@${"a".repeat(41)}`, 42)).toBeNull();
    expect(activeMention(`@${"a".repeat(40)}`, 41)).toEqual({
      start: 0,
      end: 41,
      query: "a".repeat(40),
    });
  });

  it("tracks mentions cleanly when the caret is in the middle of text", () => {
    const text = "Send @goo notes to @han tomorrow";
    expect(activeMention(text, 9)).toEqual({ start: 5, end: 9, query: "goo" });
    expect(activeMention(text, 23)).toEqual({ start: 19, end: 23, query: "han" });
    expect(activeMention("@google", 0)).toBeNull();
  });
});

describe("applyMention", () => {
  it("replaces the active range with @label and a single trailing space", () => {
    const range: MentionRange = { start: 0, end: 4, query: "goo" };
    expect(applyMention("@goo", range, "Google")).toEqual({
      text: "@Google ",
      caret: 8,
    });
  });

  it("avoids double spaces when whitespace already follows range.end", () => {
    const text = "Check @han please";
    const range = activeMention(text, 10);
    if (!range) throw new Error("expected an active mention range");
    expect(applyMention(text, range, "Hannah Kowalski")).toEqual({
      text: "Check @Hannah Kowalski please",
      caret: 23,
    });
  });

  it("preserves surrounding punctuation and text after the caret", () => {
    const text = "Review (@q4, today)";
    const range = activeMention(text, 11);
    if (!range) throw new Error("expected an active mention range");
    expect(applyMention(text, range, "Q4 Brief")).toEqual({
      text: "Review (@Q4 Brief , today)",
      caret: 18,
    });
  });
});

describe("rankMentions", () => {
  const sample: MentionItem[] = [
    {
      id: "doc:1",
      group: "doc",
      label: "Weekly HubSpot sync",
      detail: "Morning brief · Today",
      icon: "doc",
    },
    {
      id: "app:hubspot",
      group: "app",
      label: "HubSpot",
      detail: "CRM deals and contacts",
      status: "connect",
      icon: "crm",
      connectorId: "hubspot",
    },
    {
      id: "app:salesforce",
      group: "app",
      label: "Salesforce",
      detail: "CRM accounts",
      status: "connect",
      icon: "crm",
      connectorId: "salesforce",
    },
    {
      id: "app:slack",
      group: "app",
      label: "Slack",
      detail: "Connected workspace",
      status: "connected",
      icon: "chat",
      connectorId: "slack",
    },
    {
      id: "rolodex:1",
      group: "rolodex",
      label: "Hannah Kowalski",
      detail: "VP Sales · Northwind · hannah@northwind.io",
      icon: "people",
    },
  ];

  it("prioritizes exact and prefix label matches over substring and detail matches", () => {
    const ranked = rankMentions(sample, "hub");
    expect(ranked.map((item) => item.id)).toEqual(["app:hubspot", "doc:1"]);
  });

  it("ranks connected apps ahead of unconnected apps at the same match tier", () => {
    const ranked = rankMentions(sample, "s");
    expect(ranked.slice(0, 2).map((item) => item.id)).toEqual(["app:slack", "app:salesforce"]);
  });

  it("matches case-insensitively on detail fields like email domains", () => {
    const ranked = rankMentions(sample, "NORTHWIND");
    expect(ranked.map((item) => item.id)).toEqual(["rolodex:1"]);
  });

  it("caps results at maxTotal and balances across groups when query is empty", () => {
    const many: MentionItem[] = [
      ...Array.from({ length: 8 }, (_, i) => ({
        id: `app:${i}`,
        group: "app" as const,
        label: `App ${i}`,
        detail: "Connector",
        status: (i % 2 === 0 ? "connect" : "connected") as "connect" | "connected",
        icon: "plug" as const,
      })),
      ...Array.from({ length: 6 }, (_, i) => ({
        id: `rol:${i}`,
        group: "rolodex" as const,
        label: `Person ${i}`,
        detail: "Northwind",
        icon: "people" as const,
      })),
      ...Array.from({ length: 6 }, (_, i) => ({
        id: `doc:${i}`,
        group: "doc" as const,
        label: `Doc ${i}`,
        detail: "Today",
        icon: "doc" as const,
      })),
    ];
    const ranked = rankMentions(many, "");
    expect(ranked).toHaveLength(12);
    expect(ranked.some((item) => item.group === "app")).toBe(true);
    expect(ranked.some((item) => item.group === "rolodex")).toBe(true);
    expect(ranked.some((item) => item.group === "doc")).toBe(true);
    const apps = ranked.filter((item) => item.group === "app");
    expect(apps[0]?.status).toBe("connected");
    expect(rankMentions(many, "app", 3)).toHaveLength(3);
  });
});

describe("MentionMenu", () => {
  const menuItems: MentionItem[] = [
    {
      id: "app:slack",
      group: "app",
      label: "Slack",
      detail: "priya@acme.com in Acme",
      status: "connected",
      icon: "chat",
      connectorId: "slack",
    },
    {
      id: "app:hubspot",
      group: "app",
      label: "HubSpot",
      detail: "CRM deals and contacts",
      status: "connect",
      icon: "crm",
      connectorId: "hubspot",
    },
    {
      id: "rolodex:people/hannah-kowalski.md",
      group: "rolodex",
      label: "Hannah Kowalski",
      detail: "VP Sales · Northwind",
      icon: "people",
    },
    {
      id: "doc:brief-fri",
      group: "doc",
      label: "Friday Brief",
      detail: "Morning brief · Today",
      icon: "doc",
    },
  ];

  it("renders nothing when closed", () => {
    render(
      <MentionMenu
        open={false}
        items={menuItems}
        activeIndex={0}
        onHoverIndex={vi.fn()}
        onSelect={vi.fn()}
        query=""
      />,
    );
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("renders group headings for present groups, options, active state, and app status pills", () => {
    render(
      <MentionMenu
        open
        items={menuItems}
        activeIndex={1}
        onHoverIndex={vi.fn()}
        onSelect={vi.fn()}
        query=""
      />,
    );

    const listbox = screen.getByRole("listbox", { name: "Mention suggestions" });
    expect(within(listbox).getByText("Apps")).toBeInTheDocument();
    expect(within(listbox).getByText("Rolodex")).toBeInTheDocument();
    expect(within(listbox).getByText("Documents")).toBeInTheDocument();

    const options = within(listbox).getAllByRole("option");
    expect(options).toHaveLength(4);
    expect(options[0]).toHaveAttribute("aria-selected", "false");
    expect(options[1]).toHaveAttribute("aria-selected", "true");
    expect(options[1]).toHaveClass("bg-paper", "text-ink");
    expect(options[0]).toHaveTextContent("Connected");
    expect(options[1]).toHaveTextContent("Connect");
  });

  it("omits group headings when a group has no items", () => {
    render(
      <MentionMenu
        open
        items={[
          {
            id: "rolodex:people/hannah-kowalski.md",
            group: "rolodex",
            label: "Hannah Kowalski",
            detail: "VP Sales · Northwind",
            icon: "people",
          },
        ]}
        activeIndex={0}
        onHoverIndex={vi.fn()}
        onSelect={vi.fn()}
        query="han"
      />,
    );

    expect(screen.getByText("Rolodex")).toBeInTheDocument();
    expect(screen.queryByText("Apps")).toBeNull();
    expect(screen.queryByText("Documents")).toBeNull();
  });

  it("calls onHoverIndex on hover and onSelect on click", async () => {
    const user = userEvent.setup();
    const onHoverIndex = vi.fn();
    const onSelect = vi.fn();
    render(
      <MentionMenu
        open
        items={menuItems}
        activeIndex={0}
        onHoverIndex={onHoverIndex}
        onSelect={onSelect}
        query=""
      />,
    );

    const hannahOption = screen.getByRole("option", { name: /Hannah Kowalski/ });
    fireEvent.mouseEnter(hannahOption);
    expect(onHoverIndex).toHaveBeenCalledWith(2);

    const briefOption = screen.getByRole("option", { name: /Friday Brief/ });
    await user.click(briefOption);
    expect(onSelect).toHaveBeenCalledWith(menuItems[3]);
  });

  it("renders a quiet empty state when open with a query and zero matches", () => {
    render(
      <MentionMenu
        open
        items={[]}
        activeIndex={0}
        onHoverIndex={vi.fn()}
        onSelect={vi.fn()}
        query="nonexistent"
      />,
    );

    expect(screen.getByRole("listbox", { name: "Mention suggestions" })).toHaveTextContent(
      "No matches for @nonexistent",
    );
    expect(screen.queryAllByRole("option")).toHaveLength(0);
  });
});

function mountMentions(engine: FakeEngine, initialQuery: string, initialOpen: boolean) {
  vi.stubGlobal("WebSocket", engine.WebSocket);
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  const client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  client.start();
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queries}>
      <EngineContext value={client}>{children}</EngineContext>
    </QueryClientProvider>
  );
  const rendered = renderHook(
    ({ query, open }: { query: string; open: boolean }) => useMentions(query, open),
    {
      initialProps: { query: initialQuery, open: initialOpen },
      wrapper,
    },
  );
  return {
    ...rendered,
    cleanup() {
      rendered.unmount();
      client.close();
      Reflect.deleteProperty(window, "atlas");
      vi.unstubAllGlobals();
    },
  };
}

describe("useMentions", () => {
  afterEach(() => {
    Reflect.deleteProperty(window, "atlas");
  });

  it("stays idle and returns no items when closed", () => {
    const engine = new FakeEngine();
    const mounted = mountMentions(engine, "", false);
    try {
      expect(mounted.result.current).toEqual([]);
      expect(engine.requests).toEqual([]);
    } finally {
      mounted.cleanup();
    }
  });

  it("loads offered/connected apps, custom MCPs, presets, Rolodex people/companies, and documents", async () => {
    const engine = new FakeEngine();
    // Google is connected; Slack is not in providers (unoffered).
    engine.providers = ["google"];
    engine.connect("hannah@northwind.io");

    engine.handlers["mcp.catalog"] = (_params, { answer }) =>
      answer({
        presets: [
          {
            id: "linear-mcp",
            service_id: "linear",
            name: "Linear",
            url: "https://mcp.linear.app",
            auth: "oauth",
            category: "engineering",
            business: "engineering",
            about: "Issues and cycles",
            advertised_scopes: [],
            offered: true,
            problem: null,
            checks_meeting_notes: false,
          },
          {
            id: "unoffered-mcp",
            service_id: "asana",
            name: "Asana Hosted",
            url: "https://mcp.asana.com",
            auth: "oauth",
            category: "productivity",
            business: "productivity",
            about: "Tasks",
            advertised_scopes: [],
            offered: false,
            problem: "Not enabled",
            checks_meeting_notes: false,
          },
          {
            id: "figma-mcp",
            service_id: "figma",
            name: "Figma",
            url: "https://mcp.figma.com",
            auth: "oauth",
            category: "design",
            business: "design",
            about: "Design files",
            advertised_scopes: [],
            offered: true,
            problem: null,
            checks_meeting_notes: false,
          },
        ],
      });

    engine.handlers["mcp.list"] = (_params, { answer }) =>
      answer({
        connections: [
          {
            id: "mcp-1",
            name: "Figma",
            url: "https://mcp.figma.com",
            auth: "oauth",
            state: "connected",
            problem: null,
            generation: 1,
            revision: 1,
            tools: [],
            checked_at: 0,
            preset_id: "figma-mcp",
          },
          {
            id: "mcp-2",
            name: "Broken MCP",
            url: "https://broken.example/mcp",
            auth: "bearer",
            state: "needs_reconnect",
            problem: "Token expired",
            generation: 1,
            revision: 1,
            tools: [],
            checked_at: 0,
          },
        ],
      });

    engine.rolodexPages.add(
      pageOf(
        entryOf({
          path: "people/hannah-kowalski.md",
          name: "Hannah Kowalski",
          title: "VP Sales",
          company_name: "Northwind",
          emails: ["hannah@northwind.io"],
        }),
      ),
    );
    engine.rolodexPages.add(
      pageOf(
        entryOf({
          path: "companies/northwind.md",
          name: "Northwind",
          kind: "company",
        }),
      ),
    );

    const today = dayKeyOf(new Date());
    engine.documents.set("brief-1", {
      id: "brief-1",
      kind: "morning",
      title: "Friday Brief",
      for_date: today,
      created_at: Date.now() / 1000,
      task_id: "task-1",
      body: "Morning summary",
    });
    engine.documents.set("canvas-1", {
      id: "canvas-1",
      kind: "document",
      title: "Q4 Territory Canvas",
      for_date: today,
      created_at: Date.now() / 1000 - 60,
      task_id: "task-2",
      page: true,
      body: "Canvas notes",
    });

    const mounted = mountMentions(engine, "", true);
    try {
      await waitFor(() => {
        const ids = mounted.result.current.map((item) => item.id);
        expect(ids).toContain("app:connection-1");
        expect(ids).toContain("mcp:mcp-1");
        expect(ids).toContain("preset:linear-mcp");
        expect(ids).toContain("rolodex:people/hannah-kowalski.md");
        expect(ids).toContain("rolodex:companies/northwind.md");
        expect(ids).toContain("doc:brief-1");
        expect(ids).toContain("doc:canvas-1");
      });

      const items = mounted.result.current;
      // Slack is unoffered, Asana Hosted has offered: false, and Broken MCP is disconnected.
      expect(items.find((item) => item.label === "Slack")).toBeUndefined();
      expect(items.find((item) => item.label === "Asana Hosted")).toBeUndefined();
      expect(items.find((item) => item.label === "Broken MCP")).toBeUndefined();
      // Connected Figma custom MCP deduplicates the figma-mcp offered preset.
      expect(items.filter((item) => item.label === "Figma")).toHaveLength(1);
      expect(items.find((item) => item.label === "Figma")?.status).toBe("connected");
      expect(items.find((item) => item.label === "Google")?.status).toBe("connected");
      expect(items.find((item) => item.label === "Linear")?.status).toBe("connect");

      const hannah = items.find((item) => item.id === "rolodex:people/hannah-kowalski.md");
      expect(hannah).toMatchObject({
        group: "rolodex",
        icon: "people",
        label: "Hannah Kowalski",
        detail: "VP Sales · Northwind · hannah@northwind.io",
      });

      const brief = items.find((item) => item.id === "doc:brief-1");
      expect(brief).toMatchObject({
        group: "doc",
        icon: "doc",
        label: "Friday Brief",
        detail: "Morning brief · Today",
      });

      const canvas = items.find((item) => item.id === "doc:canvas-1");
      expect(canvas).toMatchObject({
        group: "doc",
        icon: "doc",
        label: "Q4 Territory Canvas",
        detail: "Canvas · Today",
      });
    } finally {
      mounted.cleanup();
    }
  });

  it("queries rolodex.pages with search words and never surfaces skills, projects, or wiki files", async () => {
    const engine = new FakeEngine();
    engine.skills.entries = [engineSkill("secret-skill-alpha"), engineSkill("cold-outreach-skill")];
    engine.homeProjects.push("project-top-secret");
    engine.rolodexPages.add(
      pageOf(
        entryOf({
          path: "people/samir-patel.md",
          name: "Samir Patel",
          title: "Founder",
          company_name: "Lumen",
          emails: ["samir@lumen.ai"],
        }),
      ),
    );
    engine.rolodexPages.add(
      pageOf(
        entryOf({
          path: "topics/internal-project.md",
          name: "Internal Project",
          kind: "topic",
        }),
      ),
    );
    engine.documents.set("doc-skill", {
      id: "doc-skill",
      kind: "morning",
      title: "Morning Brief",
      for_date: dayKeyOf(new Date()),
      created_at: Date.now() / 1000,
      task_id: "task-1",
      skill_id: "bundled:secret-skill-alpha",
      body: "Summary",
    });

    const mounted = mountMentions(engine, "samir", true);
    try {
      await waitFor(() =>
        expect(mounted.result.current.map((item) => item.id)).toContain(
          "rolodex:people/samir-patel.md",
        ),
      );
      expect(engine.rolodexPages.asked.some((req) => req.words === "samir")).toBe(true);

      mounted.rerender({ query: "skill", open: true });
      await waitFor(() =>
        expect(engine.rolodexPages.asked.some((req) => req.words === "skill")).toBe(true),
      );
      expect(mounted.result.current).toEqual([]);

      mounted.rerender({ query: "project", open: true });
      await waitFor(() =>
        expect(engine.rolodexPages.asked.some((req) => req.words === "project")).toBe(true),
      );
      expect(mounted.result.current).toEqual([]);

      // Verify forbidden engine methods are never called.
      const methods = engine.requests.map((r) => r.method);
      expect(methods).not.toContain("skill.list");
      expect(methods).not.toContain("artifact.list");
      expect(methods).not.toContain("memory.files");
    } finally {
      mounted.cleanup();
    }
  });

  it("resets back to default Rolodex rows when query clears back to empty", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.add(
      pageOf(
        entryOf({
          path: "people/samir-patel.md",
          name: "Samir Patel",
          title: "Founder",
          company_name: "Lumen",
          emails: ["samir@lumen.ai"],
        }),
      ),
    );
    engine.rolodexPages.add(
      pageOf(
        entryOf({
          path: "companies/northwind.md",
          name: "Northwind Health",
          kind: "company",
        }),
      ),
    );

    const mounted = mountMentions(engine, "samir", true);
    try {
      await waitFor(() =>
        expect(mounted.result.current.map((item) => item.id)).toEqual([
          "rolodex:people/samir-patel.md",
        ]),
      );

      mounted.rerender({ query: "", open: true });
      await waitFor(() =>
        expect(mounted.result.current.map((item) => item.id)).toContain(
          "rolodex:companies/northwind.md",
        ),
      );
      expect(mounted.result.current.map((item) => item.id)).toContain(
        "rolodex:people/samir-patel.md",
      );
    } finally {
      mounted.cleanup();
    }
  });
});
