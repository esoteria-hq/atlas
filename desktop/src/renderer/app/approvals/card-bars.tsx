// The bars at a card's foot: its keys while it waits, a failed card's keys, Open in once it went.
import { Icon } from "../../components/icon";
import { OpenIn } from "./CardActionState";
import { ruleAfterSend } from "../../../shared/rule-after-send";
import type { ApprovalCard } from "../../../contract/generated";
import { endsWords, setAsideUntilOf, setAsideWords } from "../../../shared/card-outcome";
import { useStore } from "@nanostores/react";
import { type ReactNode, use } from "react";
import { useRepZone } from "../../api/settings";
import { useNow } from "../../lib/use-now";
import { cn } from "../../lib/utils";
import { yesKey } from "../../../shared/yes-key";
import { CardFoot, CardMainKey, CardProblem } from "../../components/card-frame";
import { CardMore, type MoreItem } from "../../components/card-more";
import { useStopBringingMore } from "../cards/use-card-attention";
import { DRAFTS } from "./card-view-parts";
import { WhatChanged } from "./EmailCard";
import { Button } from "../../components/ui/button";
import { SpokenBar } from "../../components/proposal-card";
import { NOT_NOW, NotNowKey } from "../../components/not-now-key";
import type { Sayable } from "../../components/say";
import { useNavigator } from "../../store/nav";
import { ScreenContext } from "../../store/screen";
import { atom } from "nanostores";
import { $arrived, $asking, type Heard, press } from "../../store/voice";
import { useKeysWait } from "../../store/reach";
import { useTakesSpokenYes } from "../../store/lit-card";
import { worthOf } from "../../api/worth";
import { bookOf } from "./CategoryTag";
import { spokenRuleOf } from "../../../shared/spoken-rule";
import { useHeldBy, useWaitsOn } from "./card-voice";
import { useLostApp } from "./lost-app";
import { failedBeforeOf, yesNowKey } from "./failed-before";
import { PRESS_ROOM } from "../../components/ui/press-room";

/** No Not now in a chat (docs/adr/2026-10-30-chat-cards-follow-one-card-workflow.md). */
export const putsOff = (card: ApprovalCard): boolean =>
  card.place !== "chat" && noKey(card) !== NOT_NOW;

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

/** The no beside Not now: Discard for what Atlas drafted, Deny for everything else it asks
 * (docs/design.md, "Words"). An offer and a card the user's own rule paused have Not now alone. */
export const noKey = (card: ApprovalCard): string =>
  card.paused_by_rule || card.no_word === NOT_NOW
    ? NOT_NOW
    : DRAFTS.has(card.kind)
      ? "Discard"
      : "Deny";

export function heldBack(card: ApprovalCard): string | null {
  return card.review_problem ?? null;
}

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
  counting = null,
}: {
  card: ApprovalCard;
  /** Its yes is on its way and can still be undone: only the keys give way, to that. */
  counting?: Heard | null;
  lit: boolean;
  deciding: boolean;
  ready?: boolean;
  canChange: boolean;
  shortens: boolean;
  menu?: ReactNode;
  onYes: () => void;
  onChangeHint: () => void;
  onSendMyself: () => void;
  onAlwaysAllow: () => void;
  onNever: () => void;
  onSaveDraft: () => void;
}) {
  const notNow = notNowOf(card, deciding);
  const dismissWord = noKey(card);
  const stopBringing = useStopBringingMore(card);
  const zone = useRepZone();
  const now = useNow(60_000);
  const held = heldBack(card);
  const myself = useSendsMyself(card);
  const yesHeard = useTakesSpokenYes(card.id, spokenRuleOf(card));
  const asking = useStore($asking)?.target === card.id;
  const arrived = useStore($arrived) === card.id;
  const unreachable = useKeysWait();
  const knownBook = bookOf({
    financial: card.financial,
    worth: worthOf(card),
    category: card.category,
  });
  const savePurchase =
    knownBook === null &&
    card.kind === "finance.buy" &&
    (card.category === "save" ||
      (card.body.kind === "finance.buy" && Boolean(card.body.purchase.savings_display)));
  const mainLabel = failedBeforeOf(card) ? yesNowKey(yesKey(card)) : yesKey(card);
  const waitsOn = useWaitsOn(card);
  const heldInChat = useHeldBy(card) !== null && !waitsOn;
  const navigator = useNavigator();
  const reconnect = waitsOn
    ? {
        words: `${waitsOn.fix} ${waitsOn.app.name}`,
        run: () => navigator.go("connectors", { id: waitsOn.app.id }),
      }
    : null;
  const extras: (MoreItem & { key: ExtraKey })[] = [
    ...(myself ? [{ key: "myself" as const, label: "Send it myself", run: onSendMyself }] : []),
    ...(card.kind === "email.send"
      ? [{ key: "save" as const, label: saveDraftLabel(card), run: onSaveDraft }]
      : []),
    ...(card.never_allow ? [{ key: "never" as const, label: "Never", run: onNever }] : []),
    ...(card.always_allow
      ? [{ key: "always" as const, label: alwaysAllowWords(card), run: onAlwaysAllow }]
      : []),
  ].map((extra) => ({ ...extra, disabled: deciding }));
  const keys = (notNow.key ? 1 : 0) + 2 + extras.length;
  const moved = new Set(
    MOVES_FIRST.filter((key) => extras.some((e) => e.key === key)).slice(0, Math.max(0, keys - 3)),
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
  const teammate = card.teammate;
  const teammateLink =
    teammate && card.place !== "chat" ? (
      <button
        type="button"
        data-raw="row"
        data-open-teammate=""
        onClick={() => navigator.go("session", { id: teammate.session_id })}
        className={cn(
          PRESS_ROOM,
          "text-faint font-medium text-ink-3 underline decoration-hair-2 underline-offset-[3px] transition-colors hover:text-ink",
        )}
      >
        Open {teammate.name} →
      </button>
    ) : null;
  const footMenu =
    menu || teammateLink ? (
      <span className="inline-flex items-center gap-2">
        {menu}
        {teammateLink}
      </span>
    ) : undefined;
  return (
    <>
      {card.ends && <p className="m-0 text-meta text-ink-2">{endsWords(card.ends, now, zone)}</p>}
      <CardFoot
        lit={lit}
        card={card.id}
        menu={footMenu}
        say={
          counting
            ? []
            : asking
              ? [{ words: "yes", run: onYes }]
              : [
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
        {counting && <SpokenBar heard={counting} doing="Sending" inFoot />}
        {/* The yes last, rightmost, as a Mac's default button sits. While it counts down they keep
            their room and are neither seen nor reached, so nothing on the card moves. */}
        <span
          aria-hidden={counting ? "true" : undefined}
          inert={!!counting}
          className={cn("contents", counting && "invisible")}
        >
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
          {reconnect ? (
            <CardMainKey onClick={reconnect.run}>
              <Icon name="plug" size="s" />
              {reconnect.words}
            </CardMainKey>
          ) : card.charge?.refused ? null : savePurchase ? (
            <Button
              size="sm"
              keepWidth
              data-main-key={lit || arrived ? "" : undefined}
              variant={lit || arrived ? "save" : "quiet"}
              disabled={deciding || held !== null || !ready || unreachable}
              title={held ?? undefined}
              onClick={onYes}
            >
              {mainLabel}
            </Button>
          ) : (
            <CardMainKey
              disabled={deciding || held !== null || !ready}
              title={held ?? undefined}
              onClick={onYes}
            >
              {mainLabel}
            </CardMainKey>
          )}
        </span>
      </CardFoot>
    </>
  );
}

type ExtraKey = "myself" | "save" | "never" | "always";

const MOVES_FIRST: readonly ExtraKey[] = ["save", "myself", "never", "always"];

const NO_SCREEN = atom<{ paneSessionId?: string | null }>({});

function useSendsMyself(card: ApprovalCard): boolean {
  const screen = use(ScreenContext);
  const pane = useStore(screen?.$screen ?? NO_SCREEN).paneSessionId;
  return card.kind === "browser.send" && !!screen && pane === card.session_id;
}

const saveDraftLabel = (card: ApprovalCard): string => {
  const mailbox = card.body.kind === "email.send" ? card.body.email.mailbox : null;
  return mailbox === "Gmail"
    ? "Save to Gmail Drafts"
    : mailbox === "Outlook"
      ? "Save to Outlook Drafts"
      : "Save to Drafts";
};

const alwaysAllowWords = (card: ApprovalCard): string =>
  card.body.kind === "imessage.send" ? `Always allow ${card.body.text_message.to}` : "Always allow";

/** Link asks the user itself: here its purchase can only be cancelled. */
export function WaitingInLink({ card, deciding }: { card: ApprovalCard; deciding: boolean }) {
  return (
    <CardFoot
      card={card.id}
      menu={<span className="text-meta text-ink-3">Allow or deny it in Link</span>}
    >
      <Button
        size="sm"
        variant="decline"
        disabled={deciding}
        onClick={() => press(card.id, "dismiss", "Cancel", undefined, card)}
      >
        Cancel
      </Button>
    </CardFoot>
  );
}

/** `onLine`: the settled line says what became of the rule and opens it in its app. */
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
      {!onLine && (
        <>
          <OpenIn card={card} />
          {ruleAfterSend(card) && <p className="m-0 text-meta text-ink-3">{ruleAfterSend(card)}</p>}
        </>
      )}
      {card.status !== "pending" && card.body.kind === "email.send" && card.body.email_before && (
        <WhatChanged before={card.body.email_before} after={card.body.email} />
      )}
      {problem && <CardProblem>{problem}</CardProblem>}
    </>
  );
}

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
      <p className="m-0 text-meta text-ink-2">
        {setAsideWords(setAsideUntilOf(card) ?? 0, now, zone)}
      </p>
      <CardFoot card={card.id}>
        <Button size="sm" variant="ghost" disabled={deciding} onClick={onBringBack}>
          Bring it back now
        </Button>
      </CardFoot>
    </>
  );
}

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
  const arrived = useStore($arrived) === card.id;
  const tryAgain = { disabled: deciding || !!card.review_problem, onClick: onTryAgain };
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
