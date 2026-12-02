// The saved-login row (GLOSSARY: Saved-login row): Atlas filling a login from the Vault or a
// password manager on the cloud computer's page, under the reply whose browser_fill or
// password_manager step did it, one of its asked cards (`AskedCards.tsx`). A fill is one row with
// no keys: the site's tile, its host, "Saved login · {username}" (a manager's name when Atlas
// doesn't know the username) and a pill, Filling… then Filled or Failed with the cloud computer's words. A Vault login on a
// website it isn't saved for asks first, a small card: "Also use your {title} login on {host}?",
// the sites it is saved for, the lookalike warning as its caption, and Don't allow · Allow, by
// click only (no spoken word answers it). Allow makes it the fill's row; Don't allow, or the work
// ending first, shrinks it to its settled line
// (docs/adr/2026-11-02-cards-take-grok-bots-layout-in-atlas-look.md).
import { answerOf } from "../../api";
import type { SavedLoginRow as Row, SavedLoginState } from "../../../contract/generated";
import { useKeepAskedCard } from "../../api/asked-cards";
import { useEngine } from "../../api/engine-context";
import {
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
  CardProblem,
  type CardState,
  CardStatePill,
  CardSub,
  type SettledLine,
} from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import { ConnectorMark } from "../connectors/connector-parts";
import { siteName, siteOf } from "./SecureFormCard";
import { useCardRequest } from "./use-card-request";

/** Grok Bot's warning, under the card that asks for a new website. */
export const LOOKALIKE =
  "Only allow this if it's the same service as the saved site. A lookalike site could take your password.";

const ROW =
  "flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[10px] bg-paper-2 px-3 py-2.5 shadow-sheet";

/** One saved-login row in a chat: a fill's row, or the ask before a fill on a new website. */
export function SavedLoginInChat({ row }: { row: Row }) {
  return isFill(row.state) ? <FillRow row={row} state={row.state} /> : <NewWebsiteCard row={row} />;
}

/** A fill's states; the others are its ask's. */
type FillState = Exclude<SavedLoginState, "asking" | "declined" | "ended">;
const isFill = (state: SavedLoginState): state is FillState => state in PILL;

/** A fill's pill: its words and tone. */
const PILL: Record<FillState, CardState> = {
  filling: { word: "Filling…", tone: "working" },
  filled: { word: "Filled", tone: "success" },
  failed: { word: "Failed", tone: "failure" },
};

/** What the second line names: the username, else the login's own name. */
const loginWords = (row: Row) => `Saved login · ${row.username || row.title}`;

/** One fill: the site, the login and how it went, with no keys. */
function FillRow({ row, state }: { row: Row; state: FillState }) {
  const host = siteOf(row.site);
  const name = siteName(row.site);
  const pill = PILL[state];
  return (
    <section aria-label={`Saved login · ${host}`} className={ROW}>
      <ConnectorMark
        c={{ id: name, connector: name, monogram: name.slice(0, 1).toUpperCase() }}
        small
      />
      <div className="flex min-w-[12rem] flex-1 flex-col">
        <span className="text-body font-medium text-ink">{host}</span>
        <span className="text-meta text-ink-3 [overflow-wrap:anywhere]">{loginWords(row)}</span>
        {state === "failed" && row.reason && (
          <span className="text-meta text-warn [overflow-wrap:anywhere]">{row.reason}</span>
        )}
      </div>
      <span role="status" className="flex flex-none">
        <CardStatePill state={pill} />
      </span>
    </section>
  );
}

/** What an answered ask shrinks to, by how it ended: Not allowed, or No longer needed when its
 * work ended. */
const ENDED: Record<AskEnding, Pick<SettledLine, "outcome" | "tone">> = {
  declined: { outcome: "Not allowed", tone: "quiet" },
  ended: { outcome: "No longer needed", tone: "quiet" },
};
type AskEnding = "declined" | "ended";
const isEnded = (state: SavedLoginState): state is AskEnding => state in ENDED;

function settledLine(row: Row): SettledLine | null {
  if (!isEnded(row.state)) return null;
  return {
    icon: "lock",
    source: siteOf(row.site),
    detail: `Your ${row.title} login`,
    ...ENDED[row.state],
  };
}

/** The ask before a Vault login fills a website it isn't saved for. */
function NewWebsiteCard({ row }: { row: Row }) {
  const engine = useEngine();
  const keep = useKeepAskedCard("saved_login");
  const { busy, problem, request } = useCardRequest();
  const host = siteOf(row.site);
  const heading = `Also use your ${row.title} login on ${host}?`;
  const answer = (method: "saved_login.allow" | "saved_login.decline") =>
    request(async () => {
      const { row: answered } = await engine.once(method, { row_id: row.id }).then(answerOf);
      keep(answered);
    }, "Atlas couldn't answer that.");
  const asking = row.state === "asking";
  return (
    <CardFrame
      label={heading}
      compact
      caption={asking ? [LOOKALIKE] : []}
      settled={settledLine(row)}
    >
      <div className="flex flex-col gap-3">
        <CardHead icon="lock" kind="Saved login" meta={host} />
        <div className="flex flex-col gap-1">
          <CardHeading>{heading}</CardHeading>
          <CardSub>Saved for {(row.saved_for ?? []).map(siteOf).join(", ")}</CardSub>
        </div>
        {problem && <CardProblem>{problem}</CardProblem>}
        {asking && (
          <CardFoot>
            <Button
              size="sm"
              variant="ghost"
              disabled={busy}
              onClick={() => void answer("saved_login.decline")}
            >
              Don't allow
            </Button>
            <CardMainKey disabled={busy} onClick={() => void answer("saved_login.allow")}>
              Allow
            </CardMainKey>
          </CardFoot>
        )}
      </div>
    </CardFrame>
  );
}
