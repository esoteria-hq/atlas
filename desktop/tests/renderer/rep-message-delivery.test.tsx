// Delivery status badges and Resend/Delete controls on user chat messages, both isolated and on
// the live Session page.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { ChatContext } from "../../src/renderer/app/session/chat-context";
import { RepMessageView } from "../../src/renderer/app/session/RepMessageView";
import { createChat, type DeliveryState, type RepMessage } from "../../src/renderer/store/chat";
import { createMadeFiles } from "../../src/renderer/store/made-files";
import { createSessionList } from "../../src/renderer/store/sessions";
import { createSidePane, SidePaneContext } from "../../src/renderer/store/side-pane";
import { createUnsent } from "../../src/renderer/store/unsent";
import { EngineClient } from "../../src/shared/engine-client";
import { DEV_SERVER, fakeBridge } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { signIn } from "./open-main-window";
import { engineDoes, openFromRail, openSessionPage, sessionLog } from "./open-session";

function renderUserMessage({
  delivery,
  onResend,
  onDelete,
}: {
  delivery?: DeliveryState | undefined;
  onResend?: () => void;
  onDelete?: () => void;
}) {
  window.atlas = fakeBridge({
    computer: new FakeComputer(),
    server: DEV_SERVER,
    checked: () => "signed-in",
  });
  const engine = new EngineClient({
    address: async () => null,
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const chat = createChat(engine);
  const sessions = createSessionList(engine, { queries: queryClient });
  const unsent = createUnsent();
  const madeFiles = createMadeFiles();
  const sidePane = createSidePane();
  const message: RepMessage = {
    id: "m1",
    role: "rep",
    text: "Send the quarterly summary",
    messageId: delivery ? null : 12,
    compacted: false,
    sentAt: Date.now(),
    files: [],
    ...(delivery ? { delivery } : {}),
  };

  return render(
    <QueryClientProvider client={queryClient}>
      <EngineContext value={engine}>
        <SidePaneContext value={sidePane}>
          <ChatContext value={{ chat, sessions, unsent, madeFiles }}>
            <RepMessageView
              message={message}
              canAct={false}
              editing={false}
              onEditing={() => undefined}
              onEdit={() => false}
              onResend={onResend}
              onDelete={onDelete}
            />
          </ChatContext>
        </SidePaneContext>
      </EngineContext>
    </QueryClientProvider>,
  );
}

describe("user message delivery states", () => {
  afterEach(() => {
    signIn.verdict = "signed-in";
  });

  it("renders queued offline status and wires Cancel to onDelete", () => {
    const onDelete = vi.fn();
    renderUserMessage({ delivery: { state: "queued" }, onDelete });

    expect(screen.getByRole("status")).toHaveTextContent(
      "Sent while offline · Will send when back online",
    );
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onDelete).toHaveBeenCalledTimes(1);
  });

  it("renders retrying status while automatic retries are in flight", () => {
    renderUserMessage({ delivery: { state: "retrying", attempt: 1 } });

    expect(screen.getByRole("status")).toHaveTextContent("Retrying send…");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("renders failed alert with error detail and invokes Resend and Delete callbacks", () => {
    const onResend = vi.fn();
    const onDelete = vi.fn();
    renderUserMessage({
      delivery: { state: "failed", error: "Connection timed out." },
      onResend,
      onDelete,
    });

    expect(screen.getByRole("alert")).toHaveTextContent("Failed to send · Connection timed out.");
    fireEvent.click(screen.getByRole("button", { name: "Resend message" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete message" }));
    expect(onResend).toHaveBeenCalledTimes(1);
    expect(onDelete).toHaveBeenCalledTimes(1);
  });

  it("renders no delivery status chrome once a message has been delivered", () => {
    renderUserMessage({ delivery: undefined });

    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Resend message" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete message" })).not.toBeInTheDocument();
  });

  it("queues a message typed in an open chat while offline and flushes it when back online", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "Earlier question"]], "Acme");
    const { user, messageBox } = await openSessionPage(engine);
    await openFromRail("Acme");
    await waitFor(() => expect(within(sessionLog()).getByText("Earlier question")).toBeVisible());

    signIn.verdict = "unreachable";
    engine.refusing = true;
    await engineDoes(() => engine.drop());

    await user.type(messageBox(), "Queued offline note{Enter}");
    expect(await within(sessionLog()).findByText("Queued offline note")).toBeVisible();
    expect(
      within(sessionLog()).getByText("Sent while offline · Will send when back online"),
    ).toBeVisible();

    signIn.verdict = "signed-in";
    engine.refusing = false;
    const run = await engine.nextRun();
    expect(run.prompt).toBe("Queued offline note");
    await waitFor(() =>
      expect(
        within(sessionLog()).queryByText("Sent while offline · Will send when back online"),
      ).not.toBeInTheDocument(),
    );
  });

  it("lets the user resend or delete a failed message directly from the session transcript", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "Earlier question"]], "Acme");
    const { user, messageBox } = await openSessionPage(engine);
    await openFromRail("Acme");
    await waitFor(() => expect(within(sessionLog()).getByText("Earlier question")).toBeVisible());

    engine.submitRefusal = "Try again shortly.";
    await user.type(messageBox(), "Retry this prompt{Enter}");

    const alert = await within(sessionLog()).findByRole("alert");
    expect(alert).toHaveTextContent("Failed to send");
    expect(alert).toHaveTextContent("Try again shortly.");

    engine.submitRefusal = null;
    await user.click(within(sessionLog()).getByRole("button", { name: "Resend message" }));
    const run = await engine.nextRun();
    expect(run.prompt).toBe("Retry this prompt");
    await engineDoes(() => run.complete("Done."));
    await waitFor(() => expect(within(sessionLog()).queryByRole("alert")).not.toBeInTheDocument());

    engine.submitRefusal = "Cannot accept.";
    await user.type(messageBox(), "Delete this prompt{Enter}");
    await within(sessionLog()).findByRole("alert");

    await user.click(within(sessionLog()).getByRole("button", { name: "Delete message" }));
    expect(within(sessionLog()).queryByText("Delete this prompt")).not.toBeInTheDocument();
  });
});
