// A user adds a hosted MCP through Connectors and selects tools before saving it.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { McpPresetView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

it("inspects a hosted MCP and saves the selected tools", async () => {
  const engine = new FakeEngine();
  engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections: [] });
  engine.handlers["mcp.start"] = ({ name, url, auth }, { answer }) => {
    expect({ name, url, auth }).toEqual({
      name: "Company CRM",
      url: "https://tools.example/mcp",
      auth: "anonymous",
    });
    answer({
      attempt_id: "setup-1",
      ready: true,
      authorization_url: null,
      sign_in_host: null,
      tools: [
        {
          name: "find_contact",
          description: "Find contacts",
          input_schema: {},
          digest: "one",
          enabled: true,
        },
      ],
    });
  };
  let selected: string[] | null = null;
  engine.handlers["mcp.connect"] = ({ selected_tools }, { answer }) => {
    selected = selected_tools;
    answer({
      connection: {
        id: "conn-1",
        name: "Company CRM",
        url: "https://tools.example/mcp",
        auth: "anonymous",
        state: "connected",
        problem: null,
        generation: 1,
        revision: 1,
        checked_at: 0,
        tools: [
          {
            name: "find_contact",
            description: "Find contacts",
            input_schema: {},
            digest: "one",
            enabled: true,
          },
        ],
      },
    });
  };
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  expect(screen.queryByRole("button", { name: "Advanced" })).toBeNull();
  await user.click(await screen.findByRole("button", { name: "Add a custom connector" }));
  const drawer = screen.getByRole("dialog", { name: "Add a custom connector" });
  await user.type(within(drawer).getByLabelText("Connection name"), "Company CRM");
  await user.type(within(drawer).getByLabelText("Server URL"), "https://tools.example/mcp");
  await user.click(within(drawer).getByRole("button", { name: "Inspect tools" }));
  expect(await within(drawer).findByRole("checkbox", { name: /find_contact/ })).toBeChecked();
  await user.click(within(drawer).getByRole("button", { name: /^Connect$/ }));
  expect(selected).toEqual(["find_contact"]);
});

it("keeps a pasted Bearer token in the protected setup flow", async () => {
  const engine = new FakeEngine();
  let token: string | null | undefined;
  engine.handlers["mcp.start"] = (params, { answer }) => {
    token = params.token;
    expect(params.auth).toBe("bearer");
    answer({
      attempt_id: "setup-token",
      ready: true,
      authorization_url: null,
      sign_in_host: null,
      tools: [],
    });
  };
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  expect(screen.queryByRole("button", { name: "Advanced" })).toBeNull();
  await user.click(await screen.findByRole("button", { name: "Add a custom connector" }));
  const drawer = screen.getByRole("dialog", { name: "Add a custom connector" });
  await user.type(within(drawer).getByLabelText("Connection name"), "Private CRM");
  await user.type(within(drawer).getByLabelText("Server URL"), "https://tools.example/mcp");
  await user.selectOptions(within(drawer).getByLabelText("Authentication"), "bearer");
  const field = within(drawer).getByLabelText("Bearer token");
  expect(field).toHaveAttribute("type", "password");
  await user.type(field, "private-test-token");
  await user.click(within(drawer).getByRole("button", { name: "Inspect tools" }));
  expect(token).toBe("private-test-token");
});

it("opens the provider sign-in and waits for tool inspection before Connect", async () => {
  const engine = new FakeEngine();
  engine.handlers["mcp.start"] = (_, { answer }) =>
    answer({
      attempt_id: "oauth-setup",
      ready: false,
      authorization_url: "https://login.example/authorize?state=test",
      sign_in_host: "login.example",
      tools: [],
    });
  engine.handlers["mcp.status"] = (_, { answer }) =>
    answer({
      attempt_id: "oauth-setup",
      ready: true,
      authorization_url: null,
      sign_in_host: null,
      tools: [
        {
          name: "find_contact",
          description: "Find contacts",
          input_schema: {},
          digest: "one",
          enabled: true,
        },
      ],
    });
  const { user, openSignIn } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  expect(screen.queryByRole("button", { name: "Advanced" })).toBeNull();
  await user.click(await screen.findByRole("button", { name: "Add a custom connector" }));
  const drawer = screen.getByRole("dialog", { name: "Add a custom connector" });
  await user.type(within(drawer).getByLabelText("Connection name"), "Company CRM");
  await user.type(within(drawer).getByLabelText("Server URL"), "https://tools.example/mcp");
  await user.selectOptions(within(drawer).getByLabelText("Authentication"), "oauth");
  await user.click(within(drawer).getByRole("button", { name: "Connect" }));
  expect(await within(drawer).findByRole("checkbox", { name: /find_contact/ })).toBeChecked();
  expect(openSignIn).toHaveBeenCalledWith("https://login.example/authorize?state=test", {
    provider: "custom_mcp",
    host: "login.example",
  });
});

it("manages a custom connection and removes it without delayed disconnect", async () => {
  const engine = new FakeEngine();
  let saved = {
    id: "conn-1",
    name: "Company CRM",
    url: "https://tools.example/mcp",
    auth: "anonymous" as const,
    state: "connected",
    problem: null,
    generation: 1,
    revision: 1,
    checked_at: 0,
    tools: [
      {
        name: "find_contact",
        description: "Find contacts",
        input_schema: {},
        digest: "one",
        enabled: true,
      },
    ],
  };
  let removed = false;
  engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections: removed ? [] : [saved] });
  engine.handlers["mcp.update"] = ({ name }, { answer }) => {
    saved = { ...saved, name: name ?? saved.name };
    answer({ connection: saved });
  };
  engine.handlers["mcp.remove"] = ({ connection_id }, { answer }) => {
    expect(connection_id).toBe("conn-1");
    removed = true;
    answer({});
  };
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  expect(screen.queryByText(/Nothing is connected yet/)).not.toBeInTheDocument();
  await user.click(await screen.findByRole("button", { name: "Manage Company CRM" }));
  const drawer = screen.getByRole("dialog", { name: "Company CRM" });
  await user.clear(within(drawer).getByLabelText("Connection name"));
  await user.type(within(drawer).getByLabelText("Connection name"), "Sandbox CRM");
  await user.click(within(drawer).getByRole("button", { name: "Save name" }));
  await screen.findByRole("dialog", { name: "Sandbox CRM" });
  const manage = () => within(screen.getByRole("dialog", { name: "Sandbox CRM" }));
  const confirm = () => within(screen.getByRole("dialog", { name: "Disconnect Sandbox CRM?" }));
  await user.click(manage().getByRole("button", { name: "Disconnect" }));
  expect(removed).toBe(false);
  await user.click(confirm().getByRole("button", { name: "Keep it connected" }));
  expect(removed).toBe(false);
  await user.click(manage().getByRole("button", { name: "Disconnect" }));
  await user.click(confirm().getByRole("button", { name: "Disconnect" }));
  await waitFor(() => expect(removed).toBe(true));
});

it("another account of a connection needs a name of its own", async () => {
  const engine = new FakeEngine();
  const saved = {
    id: "conn-1",
    name: "Company CRM",
    url: "https://tools.example/mcp",
    auth: "anonymous" as const,
    state: "connected",
    problem: null,
    generation: 1,
    revision: 1,
    checked_at: 0,
    tools: [],
  };
  engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections: [saved] });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  await user.click(await screen.findByRole("button", { name: "Manage Company CRM" }));
  await user.click(
    within(screen.getByRole("dialog", { name: "Company CRM" })).getByRole("button", {
      name: "Add account",
    }),
  );
  const setup = within(await screen.findByRole("dialog", { name: "Add another account" }));
  const name = setup.getByLabelText(/name/i);
  expect(name).toHaveValue("");
  await user.type(name, "company crm");
  expect(
    setup.getByText(
      "You have a connection named “Company CRM” already. Give this one its own name.",
    ),
  ).toBeInTheDocument();
  expect(setup.getByRole("button", { name: "Inspect tools" })).toBeDisabled();
  await user.clear(name);
  await user.type(name, "Company CRM (EU)");
  expect(setup.getByRole("button", { name: "Inspect tools" })).toBeEnabled();
});

it("lets the user restart failed browser sign-in without leaving setup stuck", async () => {
  const engine = new FakeEngine();
  engine.handlers["mcp.start"] = (_, { answer }) =>
    answer({
      attempt_id: "failed-oauth",
      ready: false,
      tools: [],
      authorization_url: "https://login.example/authorize",
      sign_in_host: "login.example",
    });
  engine.handlers["mcp.status"] = (_, { answer }) =>
    answer({
      attempt_id: "failed-oauth",
      ready: false,
      tools: [],
      problem: "Sign-in was refused. Start again.",
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  expect(screen.queryByRole("button", { name: "Advanced" })).toBeNull();
  await user.click(await screen.findByRole("button", { name: "Add a custom connector" }));
  const drawer = screen.getByRole("dialog", { name: "Add a custom connector" });
  await user.type(within(drawer).getByLabelText("Connection name"), "Company CRM");
  await user.type(within(drawer).getByLabelText("Server URL"), "https://tools.example/mcp");
  await user.selectOptions(within(drawer).getByLabelText("Authentication"), "oauth");
  await user.click(within(drawer).getByRole("button", { name: "Connect" }));
  expect(await within(drawer).findByRole("alert")).toHaveTextContent("Sign-in was refused");
  expect(within(drawer).getByRole("button", { name: "Connect" })).toBeEnabled();
  expect(within(drawer).getByLabelText("Server URL")).toBeVisible();
});

const hosted = (id: string, name: string, notes: boolean): McpPresetView => ({
  id,
  service_id: id,
  name,
  url: `https://mcp.${id}.example/mcp`,
  auth: "oauth",
  category: "productivity",
  business: "productivity",
  about: `${name} tools.`,
  advertised_scopes: [],
  offered: true,
  problem: null,
  checks_meeting_notes: notes,
});
const NOTES =
  "After an outside meeting Atlas didn't record, it checks Granola for your notes so it can write the meeting up.";

it("says Atlas checks a meeting-notes app after meetings, and other apps start nothing", async () => {
  const engine = new FakeEngine();
  engine.handlers["mcp.catalog"] = (_, { answer }) =>
    answer({ presets: [hosted("granola", "Granola", true), hosted("render", "Render", false)] });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  const find = screen.getByRole("searchbox", { name: "Search connectors" });
  await user.type(find, "Granola");
  await user.click(await screen.findByRole("button", { name: "Connect Granola" }));
  const granola = within(screen.getByRole("dialog", { name: "Connect Granola" }));
  expect(granola.getByText(NOTES, { exact: false })).toBeVisible();
  expect(granola.queryByText(/background monitoring/)).toBeNull();
  await user.click(granola.getByRole("button", { name: "Cancel" }));
  await user.clear(find);
  await user.type(find, "Render");
  await user.click(await screen.findByRole("button", { name: "Connect Render" }));
  const render = within(screen.getByRole("dialog", { name: "Connect Render" }));
  expect(render.getByText("Background sync")).toBeVisible();
  expect(render.getByText("Off")).toBeVisible();
  expect(render.queryByText(/for your notes/)).toBeNull();
});

it("a connected meeting-notes app says Atlas checks it after meetings", async () => {
  const engine = new FakeEngine();
  engine.handlers["mcp.catalog"] = (_, { answer }) =>
    answer({ presets: [hosted("granola", "Granola", true)] });
  engine.handlers["mcp.list"] = (_, { answer }) =>
    answer({
      connections: [
        {
          id: "conn-g",
          name: "My notes",
          url: "https://mcp.granola.example/mcp",
          auth: "oauth" as const,
          state: "connected",
          problem: null,
          generation: 1,
          revision: 1,
          checked_at: 0,
          tools: [],
          preset_id: "granola",
        },
      ],
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  expect(await screen.findByRole("article", { name: "My notes" })).toHaveAccessibleDescription(
    expect.stringContaining(NOTES),
  );
  expect(screen.queryByText(/background monitoring/)).toBeNull();
  await user.click(await screen.findByRole("button", { name: "Manage My notes" }));
  const manage = within(screen.getByRole("dialog", { name: "My notes" }));
  expect(manage.getByText(NOTES)).toBeVisible();
  expect(manage.queryByText(/background monitoring/)).toBeNull();
});

afterEach(() => vi.useRealTimers());

it("a failed read of more apps waits for Try again rather than a timer", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  engine.handlers["mcp.catalog"] = (_, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  const failed = await screen.findByText("More apps could not be read.");
  const asked = () => engine.calls.filter((method) => method === "mcp.catalog").length;
  const before = asked();

  await act(() => vi.advanceTimersByTimeAsync(65_000));
  expect(asked()).toBe(before);

  engine.handlers["mcp.catalog"] = (_, { answer }) =>
    answer({ presets: [hosted("granola", "Granola", true)] });
  await user.click(within(failed).getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(screen.queryByText("More apps could not be read.")).toBeNull());
});

it("offers local command (stdio) setup on self-hosted Atlas", async () => {
  const engine = new FakeEngine();
  let startedParams: unknown = null;
  engine.handlers["mcp.start"] = (params, { answer }) => {
    startedParams = params;
    answer({
      attempt_id: "att-stdio",
      ready: true,
      tools: [
        {
          name: "read_file",
          description: "Read a file",
          input_schema: {},
          digest: "d1",
          enabled: true,
        },
      ],
    });
  };
  const { user } = await openMainWindow({
    engine,
    server: { serverUrl: "http://127.0.0.1:8700", token: "dev", selfHosted: true },
  });
  await railTo(user, /^Connectors/);
  await user.click(await screen.findByRole("button", { name: "Add a custom connector" }));
  const drawer = screen.getByRole("dialog", { name: "Add a custom connector" });
  await user.selectOptions(within(drawer).getByLabelText("Server type"), "stdio");
  await user.type(within(drawer).getByLabelText("Connection name"), "Local Files");
  await user.type(within(drawer).getByLabelText("Command"), "npx");
  await user.type(within(drawer).getByLabelText("Arguments"), "-y @mcp/fs /tmp");
  await user.type(within(drawer).getByLabelText(/Environment variables/), "API_KEY=secret-1");
  await user.click(within(drawer).getByRole("button", { name: "Inspect tools" }));
  expect(await within(drawer).findByRole("checkbox", { name: /read_file/ })).toBeChecked();
  expect(startedParams).toMatchObject({
    name: "Local Files",
    transport: "stdio",
    auth: "anonymous",
    command: "npx",
    args: ["-y", "@mcp/fs", "/tmp"],
    env: { API_KEY: "secret-1" },
  });
});

it("connects a catalog OAuth preset in one step without showing a raw tool picker", async () => {
  const engine = new FakeEngine();
  const vercel: McpPresetView = {
    ...hosted("vercel", "Vercel", false),
    url: "https://mcp.vercel.com",
    category: "engineering",
    business: "engineering",
    about: "Inspect and manage web projects and deployments.",
  };
  let saved: string[] | null = null;
  engine.handlers["mcp.catalog"] = (_, { answer }) => answer({ presets: [vercel] });
  engine.handlers["mcp.start"] = (params, { answer }) => {
    expect(params).toMatchObject({ preset_id: "vercel", auth: "oauth" });
    answer({
      attempt_id: "vercel-oauth",
      ready: false,
      authorization_url: "https://vercel.com/oauth/authorize?state=v1",
      sign_in_host: "vercel.com",
      tools: [],
    });
  };
  engine.handlers["mcp.status"] = (_, { answer }) =>
    answer({
      attempt_id: "vercel-oauth",
      ready: true,
      authorization_url: null,
      sign_in_host: null,
      tools: [
        {
          name: "search_vercel_documentation",
          description: "Search Vercel docs via Context7.",
          input_schema: {},
          digest: "d1",
          enabled: true,
        },
        {
          name: "create_git_project",
          description: "Create a Git-linked Vercel project.",
          input_schema: {},
          digest: "d2",
          enabled: true,
        },
      ],
    });
  engine.handlers["mcp.connect"] = ({ attempt_id, selected_tools }, { answer }) => {
    expect(attempt_id).toBe("vercel-oauth");
    saved = selected_tools;
    answer({
      connection: {
        id: "conn-vercel",
        name: "Vercel",
        url: vercel.url,
        auth: "oauth",
        state: "connected",
        problem: null,
        generation: 1,
        revision: 1,
        checked_at: 0,
        preset_id: "vercel",
        tools: [],
      },
    });
  };
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  await user.type(screen.getByRole("searchbox", { name: "Search connectors" }), "Vercel");
  await user.click(await screen.findByRole("button", { name: "Connect Vercel" }));
  const drawer = await screen.findByRole("dialog", { name: "Connect Vercel" });
  await user.click(within(drawer).getByRole("button", { name: "Connect" }));

  await waitFor(() => expect(saved).toEqual(["search_vercel_documentation", "create_git_project"]));
  expect(screen.queryByRole("dialog", { name: "Connect Vercel" })).toBeNull();
  expect(screen.queryByRole("checkbox", { name: /search_vercel_documentation/ })).toBeNull();
  expect(await screen.findByText("Vercel connected.")).toBeInTheDocument();
});

it("connects a catalog bearer preset directly with Connect instead of Inspect tools", async () => {
  const engine = new FakeEngine();
  const render: McpPresetView = {
    ...hosted("render", "Render", false),
    auth: "bearer",
    category: "engineering",
    business: "engineering",
  };
  let saved: string[] | null = null;
  engine.handlers["mcp.catalog"] = (_, { answer }) => answer({ presets: [render] });
  engine.handlers["mcp.start"] = (_, { answer }) =>
    answer({
      attempt_id: "render-setup",
      ready: true,
      authorization_url: null,
      sign_in_host: null,
      tools: [
        {
          name: "list_services",
          description: "List Render services.",
          input_schema: {},
          digest: "r1",
          enabled: true,
        },
      ],
    });
  engine.handlers["mcp.connect"] = ({ selected_tools }, { answer }) => {
    saved = selected_tools;
    answer({
      connection: {
        id: "conn-render",
        name: "Render",
        url: render.url,
        auth: "bearer",
        state: "connected",
        problem: null,
        generation: 1,
        revision: 1,
        checked_at: 0,
        preset_id: "render",
        tools: [],
      },
    });
  };
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  await user.type(screen.getByRole("searchbox", { name: "Search connectors" }), "Render");
  await user.click(await screen.findByRole("button", { name: "Connect Render" }));
  const drawer = await screen.findByRole("dialog", { name: "Connect Render" });
  expect(within(drawer).queryByRole("button", { name: "Inspect tools" })).toBeNull();
  await user.type(within(drawer).getByLabelText("Bearer token"), "render-secret");
  await user.click(within(drawer).getByRole("button", { name: "Connect" }));

  await waitFor(() => expect(saved).toEqual(["list_services"]));
  expect(screen.queryByRole("dialog", { name: "Connect Render" })).toBeNull();
  expect(await screen.findByText("Render connected.")).toBeInTheDocument();
});

it("filters a long custom MCP tool list in the custom setup drawer", async () => {
  const engine = new FakeEngine();
  engine.handlers["mcp.start"] = (_, { answer }) =>
    answer({
      attempt_id: "many-tools",
      ready: true,
      authorization_url: null,
      sign_in_host: null,
      tools: Array.from({ length: 14 }, (_, i) => ({
        name: i === 13 ? "deploy_preview" : `list_item_${i}`,
        description: `Tool description ${i}.`,
        input_schema: {},
        digest: `d${i}`,
        enabled: true,
      })),
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Connectors/);
  await user.click(await screen.findByRole("button", { name: "Add a custom connector" }));
  const drawer = screen.getByRole("dialog", { name: "Add a custom connector" });
  await user.type(within(drawer).getByLabelText("Connection name"), "Custom Server");
  await user.type(within(drawer).getByLabelText("Server URL"), "https://tools.example/mcp");
  await user.click(within(drawer).getByRole("button", { name: "Inspect tools" }));

  const find = await within(drawer).findByRole("searchbox", { name: "Find a tool" });
  await user.type(find, "deploy");
  expect(within(drawer).getByRole("checkbox", { name: /deploy_preview/ })).toBeChecked();
  expect(within(drawer).queryByRole("checkbox", { name: /list_item_0/ })).toBeNull();
});
