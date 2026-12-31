// Atlas out of reach is said once: by the page where it has nothing to show, else by the line at
// the top, which promises what Atlas last had only where something kept is on the page.
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { AtlasOut, useKeptOnPage, useUnanswered } from "../../src/renderer/components/atlas-out";
import { ReadFailed } from "../../src/renderer/components/page";
import { createReach, ReachContext } from "../../src/renderer/store/reach";
import { forgetMe, rememberMe, useLastKnown } from "../../src/renderer/store/me";
import { EngineClient } from "../../src/shared/engine-client";
import type { Reach } from "../../src/shared/reach";

afterEach(() => {
  cleanup();
  forgetMe();
});

/** A reach whose main says `reach`, and how often it was asked again. */
function reachSaying(reach: Reach) {
  const asked = { times: 0 };
  const engine = new EngineClient({ address: async () => null });
  const store = createReach(engine, {
    now: async () => reach,
    onChange: () => () => undefined,
    onShown: () => () => undefined,
    isShown: async () => true,
    report: () => undefined,
    check: async () => {
      asked.times += 1;
      return "unreachable" as const;
    },
  });
  return { store, asked };
}

const SENTENCE = "This shows once Atlas can be reached again.";

it("is said once however many parts of a page have nothing, and its key asks for Atlas now", async () => {
  const { store, asked } = reachSaying("offline");
  render(
    <ReachContext value={store}>
      <AtlasOut />
      <AtlasOut />
      <ReadFailed what="your people" onRetry={() => undefined} />
      <ReadFailed what="your deals" refresh onRetry={() => undefined} />
    </ReachContext>,
  );
  await act(async () => undefined);
  expect(screen.getAllByText(SENTENCE)).toHaveLength(1);
  expect(screen.queryByText(/couldn't/)).toBeNull();
  const before = asked.times;
  await act(async () => screen.getByRole("button", { name: "Try again" }).click());
  expect(asked.times).toBe(before + 1);
});

it("is a quiet line, once, where only a part of a page has nothing", async () => {
  const { store } = reachSaying("offline");
  render(
    <ReachContext value={store}>
      <ReadFailed what="your people" onRetry={() => undefined} />
      <ReadFailed what="your deals" onRetry={() => undefined} />
    </ReachContext>,
  );
  await act(async () => undefined);
  expect(screen.getAllByText(SENTENCE)).toHaveLength(1);
  expect(screen.queryByRole("button")).toBeNull();
});

it("knows nothing only while no read was ever answered", async () => {
  const { store } = reachSaying("offline");
  const Says = ({ reads }: { reads: { data: unknown }[] }) => (
    <p>{useUnanswered(reads) ? "nothing" : "something"}</p>
  );
  const Promised = () => <p>{useKeptOnPage() ? "promised" : "plain"}</p>;
  const { rerender } = render(
    <ReachContext value={store}>
      <Promised />
      <Says reads={[{ data: undefined }]} />
    </ReachContext>,
  );
  await act(async () => undefined);
  expect(screen.getByText("plain")).toBeInTheDocument();
  rerender(
    <ReachContext value={store}>
      <Promised />
      <Says reads={[{ data: undefined }]} />
      <Says reads={[{ data: undefined }, { data: [] }]} />
    </ReachContext>,
  );
  await act(async () => undefined);
  expect(screen.getAllByText(/thing$/).map((one) => one.textContent)).toEqual([
    "nothing",
    "something",
  ]);
  expect(screen.getByText("promised")).toBeInTheDocument();
});

it("keeps the user's own name until Atlas answers, and forgets it on Sign out", () => {
  const Name = () => <p data-testid="name">{useLastKnown(null)?.name ?? "You"}</p>;
  rememberMe({ name: "Dana Whitfield", email: "dana@northwind.io" });
  render(<Name />);
  expect(screen.getByTestId("name")).toHaveTextContent("Dana Whitfield");
  act(() => forgetMe());
  expect(screen.getByTestId("name")).toHaveTextContent("You");
});
