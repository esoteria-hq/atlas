// The bars at a card's foot: its keys while it waits (the lit card leads with what to say; a Sales
// quote's Pay and start and Change), a Link purchase's Cancel, a failed card's keys with its fix as
// the main key when the reason has one, and once it went Open in the app it went to. How a decided
// card stands is its top line's pill (`useCardState`), never a box under its keys; uncertainty
// never offers an unsafe retry.
import { Icon } from "../../components/icon";
import { OpenIn } from "./CardActionState";
import { ruleAfterSend } from "./rule-after-send";
import type { ApprovalCard } from "../../../contract/generated";
import { endsWords, setAsideWords } from "../../../shared/card-outcome";
import { useStore } from "@nanostores/react";
import { type ReactNode, use } from "react";
import { useRepZone } from "../../api/settings";
import { useNow } from "../../lib/use-now";
import { CardFoot, CardMainKey, CardProblem } from "../../components/card-frame";
import { CardMore, type MoreItem } from "../../components/card-more";
import { useStopBringingMore } from "../cards/use-card-attention";
import { DRAFTS } from "./card-view-parts";
import { WhatChanged } from "./EmailCard";
import { Button } from "../../components/ui/button";
import { NOT_NOW, NotNowKey } from "../../components/not-now-key";
import type { Sayable } from "../../components/say";
import { useNavigator } from "../../store/nav";
import { ScreenContext } from "../../store/screen";
import { atom } from "nanostores";
import { $arrived, $asking, press } from "../../store/voice";
import { useTakesSpokenYes } from "../../store/lit-card";
import { spokenRuleOf } from "../../../shared/spoken-rule";
import { useHeldBy, useWaitsOn } from "./card-voice";
import { useLostApp } from "./lost-app";
import { failedBeforeOf, yesNowKey } from "./failed-before";

/** Whether the card offers Not now, which sets it aside: never in a chat, where the user's next
 * message already cancels it (docs/adr/2026-10-30-chat-cards-follow-grok-bots-card-workflow.md,
 * 2026-11-02), nor on a card whose decline already reads Not now: a paused card, and an offer
 * ("Add rule?", "Save as a skill?", a Lessons offer), whose no is Grok Bot's Not now
 * (`held_policies.OFFER`). */
export const putsOff = (card: ApprovalCard): boolean =>
  card.place !== "chat" && noKey(card) !== NOT_NOW;

/** A waiting card's Not now: the words that say it and its key, where the card offers it
 * (`putsOff`); nothing where it doesn't. */
export function notNowOf(
  card: ApprovalCard,
  deciding: boolean,
): { say: Sayable[]; key: ReactNode } {
  if (!putsOff(card)) return { say: [], key: null };
  const notNow = () => press(card.id, "not_now", NOT_NOW, undefined, card);
  return {
    say: [{ words: NOT_NOW, run: notNow }],
    key: <NotNowKey disabled={deciding} onClick={notNow} />,
  };
}

/** The words on the card's yes key: its yes word ("Send", as Grok Bot's drafts say it: the title
 * already names who it reaches; the user, 2026-11-06), but a Ramp purchase's, which says what it
 * pays ("Buy $1,188.00"). */
export const yesKey = (card: ApprovalCard): string =>
  card.kind === "finance.buy" ? (card.yes_key ?? card.yes_word) : card.yes_word;

/** How a card is put away without its yes, as Grok Bot's keys say it: Discard for a draft, Deny for
 * an action (or the engine's own word for it), Not now for one the user's own Ask first rule paused
 * (the user, 2026-11-06: no Dismiss, one word per job). */
export const noKey = (card: ApprovalCard): string =>
  card.paused_by_rule
    ? NOT_NOW
    : DRAFTS.has(card.kind)
      ? "Discard"
      : card.no_word && card.no_word !== "Dismiss"
        ? card.no_word
        : "Deny";

/** Why a cost card's or a Sales quote's yes is held back: more than the rep's balance (a quote's
 * reason is the engine's: gone stale, more than the balance, or a balance that no longer covers
 * it). */
export function heldBack(card: ApprovalCard): string | null {
  if (card.review_problem) return card.review_problem;
  if (card.quote) return card.quote.held_back;
  const spend = card.spend;
  if (!spend || spend.balance === null) return null;
  return spend.estimated_credits > spend.balance
    ? "That's more than your balance: change how many first."
    : null;
}

/** Voice first: the lit card leads with what to say; every card's keys are the quiet fallback, so
 * the light and the words, not a black button, mark the one Atlas acts on. An unlit card keeps the
 * words' room unseen, so pointing at it (which lights it) never moves the key under the pointer.
 * The keys sit right, decline first and the yes last; a draft's approval menu sits left (`menu`).
 * No card has an Edit key (the user, 2026-11-06): a draft's fields are inputs, and a click on any
 * other card's words opens its editor there. */
export function CardKeys({
  card,
  lit,
  deciding,
  ready = true,
  canChange,
  shortens,
  menu,
  onYes,
  onChangeHint,
  onSendMyself,
  onAlwaysAllow,
  onNever,
  onSaveDraft,
}: {
  card: ApprovalCard;
  lit: boolean;
  deciding: boolean;
  /** Whether the yes can go as the card stands (a text left with no words can't). */
  ready?: boolean;
  /** "Change it" (or "Make it shorter") can be said: the card can be changed. */
  canChange: boolean;
  shortens: boolean;
  menu?: ReactNode;
  /** The yes, with whatever the card's fields, files and menu now say. */
  onYes: () => void;
  onChangeHint: () => void;
  /** A website card's "Send it myself": set aside, for the rep to send it on the Screen. */
  onSendMyself: () => void;
  /** A held action's Always allow, which changes what Atlas does from then on: a click only. */
  onAlwaysAllow: () => void;
  /** A command for the user's computer's Never: that computer becomes Never allow, nothing runs;
   * a click only. */
  onNever: () => void;
  /** An email card's Save to Drafts (Grok Bot's Save): to the mailbox's Drafts, nothing sent. */
  onSaveDraft: () => void;
}) {
  const notNow = notNowOf(card, deciding);
  const dismissWord = noKey(card);
  const stopBringing = useStopBringingMore(card);
  const zone = useRepZone();
  const now = useNow(60_000);
  const held = heldBack(card);
  const myself = useSendsMyself(card);
  // Its yes is offered to say only where a spoken one would act (`takesSpokenYes`).
  const yesHeard = useTakesSpokenYes(card.id, spokenRuleOf(card));
  // A question waits on it (Q-R5): its one invitation is "yes".
  const asking = useStore($asking)?.target === card.id;
  // Its yes acts through a lost connection and can only fail (R76): the main key is that app's
  // Reconnect, as a failed card's is; no yes is drawn, printed or heard.
  const waitsOn = useWaitsOn(card);
  // In a chat a held card keeps its yes key, but its yes is never printed or heard.
  const heldInChat = useHeldBy(card) !== null && !waitsOn;
  const navigator = useNavigator();
  const reconnect = waitsOn
    ? {
        words: `${waitsOn.fix} ${waitsOn.app.name}`,
        run: () => navigator.go("connectors", { id: waitsOn.app.id }),
      }
    : null;
  // The word keys between the decline and the yes, in the order they stand today; with more than
  // three keys in all, they go behind More in `MOVES_FIRST`'s order until three are left (Not now,
  // the decline and the yes never move). A chat's cards keep Grok Bot's keys as they are.
  const extras: (MoreItem & { key: ExtraKey })[] = [
    ...(myself ? [{ key: "myself" as const, label: "Send it myself", run: onSendMyself }] : []),
    ...(card.kind === "email.send"
      ? [{ key: "save" as const, label: "Save draft", run: onSaveDraft }]
      : []),
    ...(card.never_allow ? [{ key: "never" as const, label: "Never", run: onNever }] : []),
    ...(card.always_allow
      ? [{ key: "always" as const, label: alwaysAllowWords(card), run: onAlwaysAllow }]
      : []),
    ...(card.quote ? [{ key: "change" as const, label: "Change", run: onChangeHint }] : []),
  ].map((extra) => ({ ...extra, disabled: deciding }));
  const keys = (notNow.key ? 1 : 0) + 2 + extras.length;
  const moved = new Set(
    card.place === "chat"
      ? []
      : MOVES_FIRST.filter((key) => extras.some((e) => e.key === key)).slice(
          0,
          Math.max(0, keys - 3),
        ),
  );
  const more = MOVES_FIRST.flatMap((key) =>
    moved.has(key) ? extras.filter((extra) => extra.key === key) : [],
  );
  const extraKey = (key: ExtraKey) => {
    const extra = extras.find((one) => one.key === key);
    if (!extra || moved.has(key)) return null;
    return (
      <Button size="sm" variant="ghost" disabled={deciding} onClick={extra.run}>
        {extra.label}
      </Button>
    );
  };
  return (
    <>
      {card.ends && <p className="m-0 text-ink-2">{endsWords(card.ends, now, zone)}</p>}
      <CardFoot
        lit={lit}
        card={card.id}
        menu={menu}
        say={
          asking
            ? [{ words: "yes", run: onYes }]
            : [
                // A click-only card's yes is its key alone, and so is one a spoken yes can't act on.
                ...(reconnect
                  ? [
                      {
                        ...reconnect,
                        effect: "goes" as const,
                        doing: `Opening ${waitsOn?.app.name ?? ""} in Connectors`,
                      },
                    ]
                  : card.click_only || !yesHeard || heldInChat
                    ? []
                    : [{ words: card.yes_word, run: onYes }]),
                ...(canChange
                  ? [{ words: shortens ? "Make it shorter" : "Change it", run: onChangeHint }]
                  : []),
                ...notNow.say,
              ]
        }
      >
        {/* The yes last, rightmost, as a Mac's default button sits; the ways to put the card off
          before it (Not now only off a chat); More first, holding what passed three keys. */}
        <>
          <CardMore items={[...more, ...stopBringing]} />
          {notNow.key}
          <Button
            size="sm"
            variant={dismissWord === NOT_NOW ? "ghost" : "decline"}
            disabled={deciding}
            onClick={() => press(card.id, "dismiss", dismissWord, undefined, card)}
          >
            {dismissWord}
          </Button>
          {extraKey("myself")}
          {extraKey("save")}
          {extraKey("never")}
          {extraKey("always")}
          {extraKey("change")}
          {reconnect ? (
            <CardMainKey onClick={reconnect.run}>
              {/* The plug a stuck card's Reconnect wears (R83). */}
              <Icon name="plug" size="s" />
              {reconnect.words}
            </CardMainKey>
          ) : card.charge?.refused ? null : (
            // A yes the engine would refuse whoever pressed it is no key: the card says why.
            <CardMainKey
              disabled={deciding || held !== null || !ready}
              title={held ?? undefined}
              onClick={onYes}
            >
              {/* A card returned after its yes failed (Q3, Q-R8): its yes key, then " now". */}
              {failedBeforeOf(card) ? yesNowKey(yesKey(card)) : yesKey(card)}
            </CardMainKey>
          )}
        </>
      </CardFoot>
    </>
  );
}

/** The keys that can stand between a card's decline and its yes. */
type ExtraKey = "myself" | "save" | "never" | "always" | "change";

/** The order keys go behind More when a card has more than three (FIX-SPEC-R5 R4). */
const MOVES_FIRST: readonly ExtraKey[] = ["save", "myself", "never", "change", "always"];

const NO_SCREEN = atom<{ paneSessionId?: string | null }>({});

/** Whether the card offers "Send it myself": a website card in the chat whose Screen is open. */
function useSendsMyself(card: ApprovalCard): boolean {
  const screen = use(ScreenContext);
  const pane = useStore(screen?.$screen ?? NO_SCREEN).paneSessionId;
  return card.kind === "browser.send" && !!screen && pane === card.session_id;
}

/** Always allow, naming who on a text ("Always allow Sam Ortiz", Grok Bot's). */
const alwaysAllowWords = (card: ApprovalCard): string =>
  card.text_message ? `Always allow ${card.text_message.to}` : "Always allow";

/** Link asks the rep itself: here its purchase can only be cancelled. */
export function WaitingInLink({ cardId, deciding }: { cardId: string; deciding: boolean }) {
  return (
    <div className="flex items-center justify-between gap-3 pt-1">
      <span className="text-meta text-ink-3">Allow or deny it in Link</span>
      <Button
        size="sm"
        variant="ghost"
        disabled={deciding}
        onClick={() => press(cardId, "dismiss", "Cancel")}
      >
        Cancel
      </Button>
    </div>
  );
}

/** Once it went, what the rep changed before it did and "Open in Gmail" (or wherever its link
 * goes); what became of the rule its Send carried (`ruleAfterSend`); and why a decision didn't go.
 * How it went is its pill's, so no line here says it. `onLine`: the settled line says what became
 * of the rule, so only Open in its app stays here, never a raw receipt id. */
export function CardAfter({
  card,
  problem,
  onLine = false,
}: {
  card: ApprovalCard;
  problem?: string | null;
  onLine?: boolean;
}) {
  return (
    <>
      {onLine ? (
        <OpenIn card={card} />
      ) : (
        <>
          <OpenIn card={card} />
          {ruleAfterSend(card) && <p className="m-0 text-meta text-ink-3">{ruleAfterSend(card)}</p>}
        </>
      )}
      {card.status !== "pending" && card.email && card.email_before && (
        <WhatChanged before={card.email_before} after={card.email} />
      )}
      {problem && <CardProblem>{problem}</CardProblem>}
    </>
  );
}

/** "Send it myself" goes at once, as any decision on a card does: the card is set aside and the
 * Screen opens with the user in control, its Hand back naming `cardId`, the hand-over the engine
 * opened for the card, so Atlas wakes once to check the page. */
export function useSendItMyself(cardId: string, decide: () => void) {
  const screen = use(ScreenContext);
  return {
    press: () => {
      decide();
      screen?.show();
      void screen?.takeOver(true, { key: cardId });
    },
  };
}

/** A card set aside with Not now, in a chat that still shows it: when it comes back, and the key
 * that brings it back at once (live 2026-10-20 such a card showed no keys and its chat read
 * "needs you"). */
export function SetAsideKeys({
  card,
  deciding,
  onBringBack,
}: {
  card: ApprovalCard;
  deciding: boolean;
  onBringBack: () => void;
}) {
  const zone = useRepZone();
  const now = useNow(60_000);
  return (
    <>
      <p className="m-0 text-ink-2">{setAsideWords(card.set_aside_until ?? 0, now, zone)}</p>
      <CardFoot card={card.id}>
        <Button size="sm" variant="ghost" disabled={deciding} onClick={onBringBack}>
          Bring it back now
        </Button>
      </CardFoot>
    </>
  );
}

/** A card whose yes failed with nothing gone, still in front of the user as a stuck card (its pill
 * and reason say why): Not now off a chat (set aside until the morning, as every card there has),
 * Dismiss and Try again (the same approved action once more); when the app it acted through lost
 * its connection, Reconnect that app is the main key, opening its drawer on Connectors, with Try
 * again beside it. */
export function FailedKeys({
  card,
  deciding,
  onTryAgain,
  onNotNow,
  onDismiss,
}: {
  card: ApprovalCard;
  deciding: boolean;
  onTryAgain: () => void;
  onNotNow: () => void;
  onDismiss: () => void;
}) {
  const lost = useLostApp(card);
  const navigator = useNavigator();
  // Lit by arrival (N6): it prints its safe words and registers them as the page's (a failed card
  // takes no verbs); Try again is shown, never said.
  const arrived = useStore($arrived) === card.id;
  const tryAgain = { disabled: deciding || !!card.review_problem, onClick: onTryAgain };
  // Off a chat, a lost app's fix is the main key and Try again waits behind More (three keys); a
  // chat's cards keep Grok Bot's keys as they are.
  const folds = !!lost && card.place !== "chat";
  const arrivedSay: Sayable[] = [
    ...(lost
      ? [
          {
            words: `${lost.fix} ${lost.app.name}`,
            run: () => navigator.go("connectors", { id: lost.app.id }),
            effect: "goes" as const,
            doing: `Opening ${lost.app.name} in Connectors`,
          },
        ]
      : []),
    { words: "Try again", run: tryAgain.onClick, clickOnly: true },
    ...(putsOff(card)
      ? [
          {
            words: NOT_NOW,
            run: onNotNow,
            effect: "goes" as const,
            doing: "Setting it aside",
          },
        ]
      : []),
  ];
  return (
    <CardFoot {...(arrived ? { lit: true, say: arrivedSay } : { card: card.id })}>
      {folds && (
        <CardMore
          items={[{ label: "Try again", run: tryAgain.onClick, disabled: tryAgain.disabled }]}
        />
      )}
      {putsOff(card) && <NotNowKey disabled={deciding} onClick={onNotNow} />}
      <Button
        size="sm"
        variant={noKey(card) === NOT_NOW ? "ghost" : "decline"}
        disabled={deciding}
        onClick={onDismiss}
      >
        {noKey(card)}
      </Button>
      {lost && !folds && (
        <Button size="sm" variant="ghost" {...tryAgain}>
          Try again
        </Button>
      )}
      {lost ? (
        <CardMainKey onClick={() => navigator.go("connectors", { id: lost.app.id })}>
          {lost.fix === "Reconnect" && <Icon name="plug" size="s" />}
          {lost.fix} {lost.app.name}
        </CardMainKey>
      ) : (
        <CardMainKey {...tryAgain}>Try again</CardMainKey>
      )}
    </CardFoot>
  );
}
