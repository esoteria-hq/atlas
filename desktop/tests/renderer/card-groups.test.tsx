// A card group (GLOSSARY: Card group; docs/adr/2026-11-09-one-card-for-many-approvals.md): the
// waiting cards the engine gives one group are one card on Needs you, counted once, each a line
// to open and decide alone, and one press of Send all or Dismiss all decides every one.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { $heard, $inView, $target } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { FOLLOW_UPS, TO_MANY, followUp, openNeeds } from "./fake-follow-ups";
import { openMainWindow, rowOf } from "./open-main-window";
import { engineDoes, messageBox } from "./open-session";

afterEach(() => {
  $target.set(null);
  $inView.set(null);
  $heard.set({});
});

describe("a card group", () => {
  it("is one card on Needs you, counted once, beside a card the floor keeps", async () => {
    await openNeeds([...FOLLOW_UPS, TO_MANY]);

    const group = await screen.findByRole("region", { name: "3 emails to send" });
    const lines = within(group).getByRole("list", { name: "3 emails to send" });
    expect(within(lines).getAllByRole("listitem")).toHaveLength(3);
    // Each line says what the email is: its subject after who it goes to.
    for (const line of within(lines).getAllByRole("listitem"))
      expect(line).toHaveTextContent(/^Email .+ · Following up/);
    expect(within(group).getByRole("button", { name: "Send all 3" })).toBeEnabled();
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    expect(within(rail).getByRole("button", { name: /^Needs you/ })).toHaveTextContent(
      "Needs you2",
    );
  });

  it("sends every follow-up with one press of Send all", async () => {
    const { user, engine } = await openNeeds(FOLLOW_UPS);

    const group = await screen.findByRole("region", { name: "3 emails to send" });
    await user.click(within(group).getByRole("button", { name: "Send all 3" }));

    await waitFor(() =>
      expect([...engine.cards.values()].map((card) => card.status)).toEqual([
        "sending",
        "sending",
        "sending",
      ]),
    );
    const [pressed] = engine.requests.filter((request) => request.method === "approval.decide_all");
    expect(pressed?.params).toMatchObject({
      decision: "approve",
      cards: [
        { approval_id: "card-priya" },
        { approval_id: "card-sam" },
        { approval_id: "card-dana" },
      ],
    });
  });

  it("in a chat is one card with no tag, which says what went once every card is sent", async () => {
    const engine = new FakeEngine();
    const page = await openMainWindow({ engine });
    await page.user.type(messageBox(), "Follow up with Priya, Sam and Dana{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      FOLLOW_UPS.forEach((card, n) =>
        run.proposeCard(`call-${n}`, {
          ...structuredClone(card),
          place: "chat",
          session_id: run.sessionId,
          group: `${run.sessionId}|email.send|google-1`,
        }),
      );
      run.complete("The three follow-ups wait for your Send.");
    });

    const group = await screen.findByRole("region", { name: "3 emails to send" });
    expect(within(group).queryByText("Answer")).toBeNull();
    await page.user.click(within(group).getByRole("button", { name: "Send all 3" }));
    await engineDoes(() => {
      for (const card of FOLLOW_UPS) engine.settleCard(card.id, "sent");
    });

    expect(await screen.findByRole("region", { name: "3 emails sent" })).toBeInTheDocument();
  });

  it("opens one follow-up in place, to read and send it alone", async () => {
    const { user, engine } = await openNeeds(FOLLOW_UPS);

    const group = await screen.findByRole("region", { name: "3 emails to send" });
    await user.click(within(group).getByRole("button", { name: /sam@globex\.com/ }));
    const one = within(group).getByRole("region", {
      name: "Email to sam@globex.com: Following up",
    });
    await user.click(within(one).getByRole("button", { name: /^Send/ }));

    await waitFor(() => expect(engine.cards.get("card-sam")?.status).toBe("sending"));
    expect(engine.cards.get("card-priya")?.status).toBe("pending");
  });

  it("holds Send all while a line has the user's unsent edits, which it would send without", async () => {
    const { user, engine } = await openNeeds(FOLLOW_UPS);
    const group = await screen.findByRole("region", { name: "3 emails to send" });
    await user.click(within(group).getByRole("button", { name: /sam@globex\.com/ }));
    const sam = within(group).getByRole("region", {
      name: "Email to sam@globex.com: Following up",
    });
    await user.type(within(sam).getByRole("textbox", { name: "Body" }), " Thanks.");

    await user.click(within(group).getByRole("button", { name: "Send all 3" }));

    expect(await within(group).findByText(/Finish your edits to .* first/)).toBeInTheDocument();
    expect(engine.requests.filter((request) => request.method === "approval.decide_all")).toEqual(
      [],
    );
    expect([...engine.cards.values()].map((card) => card.status)).toEqual([
      "pending",
      "pending",
      "pending",
    ]);
  });

  it("decides at most 50 with one press, and says so on its key", async () => {
    const many = Array.from({ length: 51 }, (_, n) =>
      followUp(`card-${n}`, `buyer${n}@acme.com`, n),
    );
    const { user, engine } = await openNeeds(many);

    const group = await screen.findByRole("region", { name: "51 emails to send" });
    await user.click(within(group).getByRole("button", { name: "Send all 50" }));

    await waitFor(() =>
      expect([...engine.cards.values()].filter((card) => card.status === "sending")).toHaveLength(
        50,
      ),
    );
    // The one left waits alone, as its own card.
    expect([...engine.cards.values()].filter((card) => card.status === "pending")).toHaveLength(1);
  });

  it("opens from its line while another card is open, and no spoken yes lands on its cards", async () => {
    const { user, engine, say } = await openNeeds([...FOLLOW_UPS, TO_MANY]);
    await screen.findByRole("region", { name: "3 emails to send" });
    await user.click(screen.getByRole("button", { name: rowOf(TO_MANY.summary) }));
    await screen.findByRole("region", { name: TO_MANY.summary });

    await user.click(screen.getByRole("button", { name: /3 emails to send/ }));

    expect(await screen.findByRole("region", { name: "3 emails to send" })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("region", { name: TO_MANY.summary })).toBeNull());
    await say("send it");
    const pressed = engine.decisions.map((decision) => decision.approval_id);
    for (const card of FOLLOW_UPS) expect(pressed).not.toContain(card.id);
  });

  it("is reached by “Show me the next one”", async () => {
    const { user } = await openNeeds([...FOLLOW_UPS, TO_MANY]);
    await screen.findByRole("region", { name: "3 emails to send" });
    await user.click(screen.getByRole("button", { name: rowOf(TO_MANY.summary) }));
    await screen.findByRole("region", { name: TO_MANY.summary });

    await user.click(screen.getByRole("button", { name: "“Show me the next one”" }));

    expect(await screen.findByRole("region", { name: "3 emails to send" })).toBeInTheDocument();
  });

  it("open, it wears the light and prints no words, so the page's one phrase shows (R62, R83)", async () => {
    const { say, engine } = await openNeeds([...FOLLOW_UPS, TO_MANY]);
    const group = await screen.findByRole("region", { name: "3 emails to send" });
    const hint = () => screen.getByRole("button", { name: "“Show me the next one”" });
    // The group open: the line's phrase shows; the light is on the group, its words none.
    await waitFor(() => expect(hint().closest(".hidden")).toBeNull());
    const lights = document.querySelectorAll(".dotlight");
    expect(lights).toHaveLength(1);
    expect(lights[0]?.contains(group)).toBe(true);
    expect(group).toHaveAttribute("aria-current", "true");
    expect(document.querySelectorAll("[data-card-say]")).toHaveLength(0);
    // Command-Return on the lit group presses nothing: a group is sent by a click alone.
    group.focus();
    fireEvent.keyDown(group, { key: "Enter", metaKey: true });
    expect(engine.decisions).toHaveLength(0);
    expect(engine.requests.some((request) => request.method === "approval.decide_all")).toBe(false);
    // Said with the group open, it opens the next.
    await say("Show me the next one");
    expect(await screen.findByRole("region", { name: TO_MANY.summary })).toBeInTheDocument();
    await waitFor(() => expect(hint().closest(".hidden")).not.toBeNull());
  });
});

// R148 (N4, checkpoint 21): with a letter open, the letter's Send is the one black key, inside the
// one light; the group's Send all stays in its place as a quiet key, same words and Tab place.
describe("a card group with a letter open (R148)", () => {
  const mainKeys = () => [...document.querySelectorAll("main [data-main-key]")];

  it("has one black key, the open letter's Send, and Send all is quiet in its place", async () => {
    const { user } = await openNeeds(FOLLOW_UPS);
    const group = await screen.findByRole("region", { name: "3 emails to send" });
    const sendAll = () => within(group).getByRole("button", { name: "Send all 3" });
    expect(mainKeys()).toEqual([sendAll()]);

    await user.click(within(group).getByRole("button", { name: /sam@globex\.com/ }));
    const letter = within(group).getByRole("region", {
      name: "Email to sam@globex.com: Following up",
    });
    // Its line is marked a letter, so its Details brings the letter into view, not the group
    // (R141 for letters, letter-details-in-view.test.tsx).
    expect(letter.closest("li[data-letter]")).not.toBeNull();
    await waitFor(() => expect(mainKeys()).toHaveLength(1));
    const [key] = mainKeys();
    expect(key).toHaveAccessibleName(/^Send\b/);
    expect(letter.contains(key ?? null)).toBe(true);
    // The open letter carries the one light.
    const lights = document.querySelectorAll(".dotlight");
    expect(lights).toHaveLength(1);
    expect(lights[0]?.contains(key ?? null)).toBe(true);
    // Send all: still there, same words, enabled, quiet, and last in the group's Tab order.
    expect(sendAll()).toBeEnabled();
    expect(sendAll()).not.toHaveAttribute("data-main-key");
    expect(sendAll()).toHaveAttribute("data-variant", "quiet");
    const keys = within(group).getAllByRole("button");
    expect(keys.at(-1)).toBe(sendAll());
    expect(keys.at(-2)).toHaveAccessibleName("Dismiss all");

    // Closed again: Send all is the one black key.
    await user.click(within(group).getByRole("button", { name: /sam@globex\.com/ }));
    await waitFor(() => expect(mainKeys()).toEqual([sendAll()]));
  });
});

describe("a card group in a chat", () => {
  async function chatGroup() {
    const engine = new FakeEngine();
    const page = await openMainWindow({ engine });
    await page.user.type(messageBox(), "Follow up with Priya, Sam and Dana{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      FOLLOW_UPS.forEach((card, n) =>
        run.proposeCard(`call-${n}`, {
          ...structuredClone(card),
          place: "chat",
          session_id: run.sessionId,
          group: `${run.sessionId}|email.send|google-1`,
        }),
      );
      run.complete("The three follow-ups wait for your Send.");
    });
    await screen.findByRole("region", { name: "3 emails to send" });
    return { ...page, engine };
  }

  it("with one card left waiting is that card again", async () => {
    const { engine } = await chatGroup();

    await engineDoes(() => {
      engine.settleCard("card-priya", "sent");
      engine.settleCard("card-sam", "sent");
    });

    const dana = await screen.findByRole("region", {
      name: "Email to dana@initech.com: Following up",
    });
    expect(within(dana).getByRole("button", { name: /^Send/ })).toBeEnabled();
    expect(screen.queryByRole("region", { name: /emails? to send/ })).toBeNull();
  });

  it("says it was dismissed once every card was", async () => {
    const { engine } = await chatGroup();

    await engineDoes(() => {
      for (const card of FOLLOW_UPS) engine.settleCard(card.id, "dismissed");
    });

    expect(await screen.findByRole("region", { name: "3 emails dismissed" })).toBeInTheDocument();
  });
});

// R170 (H2, the re-walk verdict): an open letter is a layer, as `Details` and `How?` are. One Escape,
// from anywhere in the group, closes the letter, focus on its line, the group lit again and Send
// all black again; the next Escape closes the group to its row.
describe("a card group with a letter open, and Escape (R170)", () => {
  const mainKeys = () => [...document.querySelectorAll("main [data-main-key]")];
  const LETTER = "Email to sam@globex.com: Following up";

  async function letterOpen() {
    const page = await openNeeds([TO_MANY, ...FOLLOW_UPS]);
    let group = screen.queryByRole("region", { name: "3 emails to send" });
    if (!group) {
      await page.user.click(await screen.findByRole("button", { name: rowOf("3 emails to send") }));
      group = await screen.findByRole("region", { name: "3 emails to send" });
    }
    const line = within(group).getByRole("button", { name: /sam@globex\.com/ });
    await page.user.click(line);
    const letter = within(group).getByRole("region", { name: LETTER });
    return { ...page, group, line, letter };
  }

  async function escapeTwice(from: () => HTMLElement) {
    const { user, group, line } = await letterOpen();
    from().focus();
    await user.keyboard("{Escape}");
    // The letter closed, the group still open, focus on the letter's line.
    await waitFor(() => expect(screen.queryByRole("region", { name: LETTER })).toBeNull());
    expect(screen.getByRole("region", { name: "3 emails to send" })).toBe(group);
    expect(document.activeElement).toBe(line);
    expect(line).toHaveAttribute("aria-expanded", "false");
    // The group lit again, Send all black again.
    const sendAll = within(group).getByRole("button", { name: "Send all 3" });
    await waitFor(() => expect(mainKeys()).toEqual([sendAll]));
    const lights = document.querySelectorAll(".dotlight");
    expect(lights).toHaveLength(1);
    expect(lights[0]?.contains(group)).toBe(true);

    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "3 emails to send" })).toBeNull(),
    );
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: rowOf("3 emails to send") }),
      ),
    );
  }

  it("closes the letter first from the letter's line, then the group", async () => {
    await escapeTwice(() =>
      within(screen.getByRole("region", { name: "3 emails to send" })).getByRole("button", {
        name: /sam@globex\.com/,
      }),
    );
  });

  it("closes the letter first from a quiet key inside the letter, then the group", async () => {
    await escapeTwice(() => {
      const letter = screen.getByRole("region", { name: LETTER });
      const quiet = within(letter)
        .getAllByRole("button")
        .find(
          (key) => !key.hasAttribute("data-main-key") && !/^Details/.test(key.textContent ?? ""),
        );
      if (!quiet) throw new Error("no quiet key in the letter");
      return quiet;
    });
  });

  it("closes the letter first from the quiet Send all, then the group", async () => {
    await escapeTwice(() =>
      within(screen.getByRole("region", { name: "3 emails to send" })).getByRole("button", {
        name: "Send all 3",
      }),
    );
  });
});

/** Rule A clause 6 (R171): a card's black key is never drawn without the light. A page's own act
 * and an ask box's or composer's Send are not a card's key. */
function blackKeysWithoutLight(): string[] {
  return [...document.querySelectorAll("main [data-card] [data-main-key]")]
    .filter((key) => !key.closest(".dotlight"))
    .map((key) => key.textContent ?? "");
}

// R171 (H3, the re-walk verdict): a chat's latest waiting card group is lit, by the rule a single
// chat card follows: its Send all inside the one light, and no card's black key outside it.
describe("a card group waiting in a chat (R171)", () => {
  async function chatWith(groups: ApprovalCard[][]) {
    const engine = new FakeEngine();
    const page = await openMainWindow({ engine });
    await page.user.type(messageBox(), "Follow up with everyone{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      groups.forEach((cards, g) =>
        cards.forEach((card, n) =>
          run.proposeCard(`call-${g}-${n}`, {
            ...structuredClone(card),
            place: "chat",
            session_id: run.sessionId,
            group: `${run.sessionId}|email.send|google-${g}`,
          }),
        ),
      );
      run.complete("They wait for your Send.");
    });
    return { ...page, engine };
  }

  it("is lit, with Send all inside the one light", async () => {
    await chatWith([FOLLOW_UPS]);
    const group = await screen.findByRole("region", { name: "3 emails to send" });
    const sendAll = within(group).getByRole("button", { name: "Send all 3" });
    await waitFor(() => expect(document.querySelectorAll(".dotlight")).toHaveLength(1));
    const [light] = document.querySelectorAll(".dotlight");
    expect(light?.contains(sendAll)).toBe(true);
    expect(blackKeysWithoutLight()).toEqual([]);
  });

  it("gives the light to an open letter, and takes it back when it closes", async () => {
    const { user } = await chatWith([FOLLOW_UPS]);
    const group = await screen.findByRole("region", { name: "3 emails to send" });
    await user.click(within(group).getByRole("button", { name: /sam@globex\.com/ }));
    const letter = within(group).getByRole("region", {
      name: "Email to sam@globex.com: Following up",
    });
    await waitFor(() => expect(document.querySelectorAll(".dotlight")).toHaveLength(1));
    expect(document.querySelector(".dotlight")?.contains(letter)).toBe(true);
    expect(blackKeysWithoutLight()).toEqual([]);

    await user.click(within(group).getByRole("button", { name: /sam@globex\.com/ }));
    const sendAll = within(group).getByRole("button", { name: "Send all 3" });
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(sendAll)).toBe(true));
    expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
    expect(blackKeysWithoutLight()).toEqual([]);
  });

  it("lights only the latest of two waiting groups", async () => {
    const OTHERS = [
      followUp("card-lee", "lee@hooli.com", 5),
      followUp("card-kim", "kim@hooli.com", 6),
    ];
    await chatWith([OTHERS, FOLLOW_UPS]);
    const newer = await screen.findByRole("region", { name: "3 emails to send" });
    await screen.findByRole("region", { name: "2 emails to send" });
    await waitFor(() => expect(document.querySelectorAll(".dotlight")).toHaveLength(1));
    expect(document.querySelector(".dotlight")?.contains(newer)).toBe(true);
  });
});

// Rule A clause 6 on Needs you: the open group's Send all, and an open letter's Send, sit in the light.
it("on Needs you no card's black key is drawn without the light (Rule A.6)", async () => {
  const { user } = await openNeeds(FOLLOW_UPS);
  const group = await screen.findByRole("region", { name: "3 emails to send" });
  await waitFor(() => expect(document.querySelectorAll(".dotlight")).toHaveLength(1));
  expect(blackKeysWithoutLight()).toEqual([]);
  await user.click(within(group).getByRole("button", { name: /sam@globex\.com/ }));
  await waitFor(() => expect(document.querySelectorAll(".dotlight")).toHaveLength(1));
  expect(blackKeysWithoutLight()).toEqual([]);
});

// R175 (H4, the re-walk verdict): an open letter's line is its head. It draws no kind label and no
// title of its own, and its money chip sits on its line, left of Close.
describe("a card group's open letter (R175)", () => {
  const PRICED: ApprovalCard = {
    ...followUp("card-sam", "sam@globex.com", 2),
    heading: "Email Sam Lee",
    value: {
      deal_id: "deal-globex",
      amount_cents: 2_250_000,
      currency: "USD",
      book: "grow",
      basis: "Globex pilot",
      how: "Globex's open deal at Proposal",
      source: null,
      by: "atlas",
    },
  };

  // The other letter's figure makes the head's total ($31,500) differ from this one's, so the
  // letter's own figure is drawn (R190).
  const OTHER: ApprovalCard = {
    ...(FOLLOW_UPS[0] as ApprovalCard),
    value: {
      ...(PRICED.value as NonNullable<ApprovalCard["value"]>),
      deal_id: "deal-acme",
      amount_cents: 900_000,
    },
  };

  it("says its title and its figure once, both on its line", async () => {
    const { user } = await openNeeds([OTHER, PRICED]);
    const group = await screen.findByRole("region", { name: "2 emails to send" });
    const line = within(group).getByRole("button", { name: /Email Sam Lee/ });
    await user.click(line);
    const li = line.closest("li") as HTMLElement;
    const letter = within(li).getByRole("region", { name: "Email Sam Lee" });
    const count = (words: string) => (li.textContent ?? "").split(words).length - 1;
    expect(count("Email Sam Lee")).toBe(1);
    expect(count("$22,500")).toBe(1);
    // Both are on the line, the figure left of Close; the letter itself repeats neither.
    expect(line).toHaveTextContent(/Email Sam Lee.*\$22,500.*Close$/);
    expect(letter).not.toHaveTextContent("Email Sam Lee");
    expect(letter).not.toHaveTextContent("$22,500");
    // Its fields, body and keys are unchanged.
    expect(letter).toHaveTextContent("Any thoughts on the proposal?");
    expect(within(letter).getByRole("button", { name: /^Send/ })).toBeEnabled();
  });
});

// R189 (after the tag): in a chat the newest waiting thing, a single card or a group, takes the
// light as it arrives. Anything else waiting is unlit: its main key quiet in the same place and
// width, and no say line. The light, the black key and the say line move together.
describe("a chat's single card and card group waiting together (R189)", () => {
  /** One chat: `first` proposed before `then`; each a single card (no group) or a group. */
  async function openCase(order: "single-then-group" | "group-then-single") {
    const engine = new FakeEngine();
    const page = await openMainWindow({ engine });
    await page.user.type(messageBox(), "Follow up with everyone{Enter}");
    const run = await engine.nextRun();
    const single = (n: number) => () =>
      run.proposeCard(`call-single-${n}`, {
        ...followUp("card-lee", "lee@hooli.com", 9),
        place: "chat",
        session_id: run.sessionId,
        group: null,
      });
    const group = () =>
      FOLLOW_UPS.forEach((card, n) =>
        run.proposeCard(`call-group-${n}`, {
          ...structuredClone(card),
          place: "chat",
          session_id: run.sessionId,
          group: `${run.sessionId}|email.send|google-1`,
        }),
      );
    await engineDoes(() => {
      if (order === "single-then-group") {
        single(0)();
        group();
      } else {
        group();
        single(0)();
      }
      run.complete("They wait for your Send.");
    });
    const groupCard = await screen.findByRole("region", { name: "3 emails to send" });
    const singleCard = await screen.findByRole("region", {
      name: "Email to lee@hooli.com: Following up",
    });
    return { ...page, groupCard, singleCard };
  }
  const lit = () => [...document.querySelectorAll(".dotlight")];
  const keyOf = (card: HTMLElement, name: RegExp) => within(card).getByRole("button", { name });

  it("the newest, a group, takes the light; the earlier single card's Send is quiet and says nothing", async () => {
    const { groupCard, singleCard } = await openCase("single-then-group");
    await waitFor(() => expect(lit()).toHaveLength(1));
    expect(lit()[0]?.contains(groupCard)).toBe(true);
    expect(keyOf(groupCard, /^Send all 3$/)).toHaveAttribute("data-main-key");
    const send = keyOf(singleCard, /^Send$/);
    expect(send).not.toHaveAttribute("data-main-key");
    expect(send).toBeVisible();
    expect(singleCard.querySelector("[data-card-say]")).toBeNull();
    expect(blackKeysWithoutLight()).toEqual([]);
  });

  it("the newest, a single card, takes the light; the earlier group's Send all is quiet", async () => {
    const { groupCard, singleCard } = await openCase("group-then-single");
    await waitFor(() => expect(lit()).toHaveLength(1));
    expect(lit()[0]?.contains(singleCard)).toBe(true);
    expect(keyOf(groupCard, /^Send all 3$/)).not.toHaveAttribute("data-main-key");
    expect(blackKeysWithoutLight()).toEqual([]);
  });

  it("the light, the black key and the say line move together on a click, and back", async () => {
    const { user, groupCard, singleCard } = await openCase("single-then-group");
    await waitFor(() => expect(lit()[0]?.contains(groupCard)).toBe(true));

    await user.click(within(singleCard).getByText("Any thoughts on the proposal?"));
    await waitFor(() => expect(lit()[0]?.contains(singleCard)).toBe(true));
    expect(lit()).toHaveLength(1);
    expect(keyOf(singleCard, /^Send$/)).toHaveAttribute("data-main-key");
    expect(keyOf(groupCard, /^Send all 3$/)).not.toHaveAttribute("data-main-key");
    expect(blackKeysWithoutLight()).toEqual([]);

    await user.click(within(groupCard).getByRole("heading", { name: "3 emails to send" }));
    await waitFor(() => expect(lit()[0]?.contains(groupCard)).toBe(true));
    expect(lit()).toHaveLength(1);
    expect(keyOf(singleCard, /^Send$/)).not.toHaveAttribute("data-main-key");
    expect(singleCard.querySelector("[data-card-say]")).toBeNull();
    expect(blackKeysWithoutLight()).toEqual([]);
  });

  it("Tab into the earlier card moves the light there", async () => {
    const { groupCard, singleCard } = await openCase("single-then-group");
    await waitFor(() => expect(lit()[0]?.contains(groupCard)).toBe(true));
    act(() => keyOf(singleCard, /^Send$/).focus());
    await waitFor(() => expect(lit()[0]?.contains(singleCard)).toBe(true));
    expect(keyOf(singleCard, /^Send$/)).toHaveAttribute("data-main-key");
  });

  // FIX-SPEC-QUEUE Q0: Tab into a group moves the light there too, and Tab back returns it.
  it("Tab into the earlier group moves the light, the black key and the say line there, and back", async () => {
    const { groupCard, singleCard } = await openCase("group-then-single");
    await waitFor(() => expect(lit()[0]?.contains(singleCard)).toBe(true));
    expect(singleCard.querySelector("[data-card-say]")).not.toBeNull();

    // Tab lands on the group's first line, the first key in it.
    act(() => within(groupCard).getAllByRole("button", { expanded: false })[0]?.focus());
    await waitFor(() => expect(lit()[0]?.contains(groupCard)).toBe(true));
    expect(lit()).toHaveLength(1);
    expect(keyOf(groupCard, /^Send all 3$/)).toHaveAttribute("data-main-key");
    expect(document.querySelectorAll("[data-main-key]")).toHaveLength(1);
    expect(keyOf(singleCard, /^Send$/)).not.toHaveAttribute("data-main-key");
    expect(singleCard.querySelector("[data-card-say]")).toBeNull();
    expect(blackKeysWithoutLight()).toEqual([]);

    act(() => keyOf(singleCard, /^Send$/).focus());
    await waitFor(() => expect(lit()[0]?.contains(singleCard)).toBe(true));
    expect(lit()).toHaveLength(1);
    expect(keyOf(singleCard, /^Send$/)).toHaveAttribute("data-main-key");
    expect(keyOf(groupCard, /^Send all 3$/)).not.toHaveAttribute("data-main-key");
    expect(singleCard.querySelector("[data-card-say]")).not.toBeNull();
    expect(blackKeysWithoutLight()).toEqual([]);
  });
});

// R194 (RULINGS-B1, after VERIFY-B1's break 2): hover never moves the light. A pointer resting
// on, entering or crossing an older card, moved or not, leaves the light, the black key, the say
// line and the spoken yes's card where they were; a press on the card's body moves them.
describe("hover and the chat's light (R194)", () => {
  it("a pointer brushing the older card moves nothing; a press on its body lights it", async () => {
    const engine = new FakeEngine();
    const page = await openMainWindow({ engine });
    await page.user.type(messageBox(), "Follow up with everyone{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      run.proposeCard("call-single", {
        ...followUp("card-lee", "lee@hooli.com", 9),
        place: "chat",
        session_id: run.sessionId,
        group: null,
      });
      FOLLOW_UPS.forEach((card, n) =>
        run.proposeCard(`call-group-${n}`, {
          ...structuredClone(card),
          place: "chat",
          session_id: run.sessionId,
          group: `${run.sessionId}|email.send|google-1`,
        }),
      );
      run.complete("They wait for your Send.");
    });
    const group = await screen.findByRole("region", { name: "3 emails to send" });
    const single = await screen.findByRole("region", {
      name: "Email to lee@hooli.com: Following up",
    });
    const frame = single.closest<HTMLElement>("[data-card]") ?? single;
    const send = within(single).getByRole("button", { name: /^Send$/ });
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(group)).toBe(true));
    const target = $target.get();

    // Resting under the pointer, entered, and crossed with real movement.
    fireEvent.pointerOver(frame);
    fireEvent.pointerEnter(frame);
    fireEvent.pointerMove(frame, { movementX: 0, movementY: 0 });
    fireEvent.pointerMove(frame, { movementX: 12, movementY: 3 });
    fireEvent.pointerMove(send, { movementX: 5, movementY: 0 });
    fireEvent.pointerLeave(frame);
    await new Promise((done) => setTimeout(done, 50));
    expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
    expect(document.querySelector(".dotlight")?.contains(group)).toBe(true);
    expect(send).not.toHaveAttribute("data-main-key");
    expect(single.querySelector("[data-card-say]")).toBeNull();
    expect($target.get()).toBe(target);
    expect(blackKeysWithoutLight()).toEqual([]);

    // A press on its body (its words, not a key) lights it.
    fireEvent.pointerDown(within(single).getByText("Any thoughts on the proposal?"));
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(single)).toBe(true));
    expect(send).toHaveAttribute("data-main-key");
    expect(blackKeysWithoutLight()).toEqual([]);
  });
});
