// A Result opened in place in Home's Today: what went, what let it go, and its keys.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import type { AutoReviewSettings } from "../../../contract/generated";
import { failureWords } from "../../../shared/engine-client";
import { AUTO_REVIEW_KEY, useAutoReview, useAutoReviewChange } from "../../api/auto-review";
import { useEngine } from "../../api/engine-context";
import { useTrailApi } from "../../api/engine-trail";
import type { TrailEntry } from "../../api/trail";
import {
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
  CardRuleBox,
  CardStatePill,
} from "../../components/card-frame";
import { toast, toastWithUndo, UNDO_MS } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useNavigator } from "../../store/nav";
import {
  askFirstRuleOf,
  letGoOf,
  offersAskFirst,
  resultOutcome,
  resultTopLine,
} from "./result-words";
import { bookOf, FigureSource, Lines, pillWorth } from "../approvals";
import { iconOf } from "../trail";

const NOT_SAVED = "Atlas couldn't save that rule. Nothing changed.";

export function HomeResult({ record, bare = false }: { record: TrailEntry; bare?: boolean }) {
  const navigator = useNavigator();
  useSeenOnOpening(record.id);
  const worth = typeof record.value?.worth === "object" ? record.value.worth : undefined;
  const category = {
    ...(record.value?.financial !== undefined ? { financial: record.value.financial } : {}),
    ...(worth !== undefined ? { worth } : {}),
  };
  const by = record.attribution?.by;
  const letGo = letGoOf(by);
  const rule = useSavedRule(by?.kind === "rule" ? by.name : null);
  const opens = record.receipt?.opens;
  const byRule = bare && by?.kind === "rule";
  const body = (
    <>
      <FigureSource of={category} />
      {record.receipt?.sent && <Sent sent={record.receipt.sent} />}
      {letGo && (
        <CardRuleBox
          label={byRule ? "Went without asking, by your rule." : letGo.label}
          action={
            rule ? (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => navigator.go("settings", { tab: "reach", id: rule })}
              >
                Edit rule
              </Button>
            ) : undefined
          }
        >
          {byRule ? undefined : ownWordsMarked(letGo.words)}
        </CardRuleBox>
      )}
      <CardFoot menu={offersAskFirst(by) ? <AskFirst record={record} /> : undefined}>
        <Button size="sm" variant="ghost" onClick={() => navigator.go("trail", { id: record.id })}>
          Open the record
        </Button>
        {opens && (
          <CardMainKey onClick={() => window.atlas.links.open(opens.url)}>
            Open in {opens.app}
          </CardMainKey>
        )}
      </CardFoot>
    </>
  );
  if (bare)
    return (
      <div data-open-row="" className="flex flex-col gap-2.5">
        {body}
      </div>
    );
  return (
    <CardFrame label={record.text} book={bookOf(category)}>
      <CardHead
        icon={iconOf(record)}
        kind={resultTopLine(record)}
        tag={
          <CardStatePill
            state={{ tone: "success", word: resultOutcome(record) }}
            worth={pillWorth(category)}
          />
        }
      />
      <CardHeading>{record.text}</CardHeading>
      {body}
    </CardFrame>
  );
}

export function ownWordsMarked(words: string | null | undefined) {
  const quoted = words ? /^(.*?)(“[^”]*”)(.*)$/s.exec(words) : null;
  if (!quoted) return words;
  return (
    <>
      {quoted[1]}
      <span data-content="">{quoted[2]}</span>
      {quoted[3]}
    </>
  );
}

function Sent({ sent }: { sent: NonNullable<NonNullable<TrailEntry["receipt"]>["sent"]> }) {
  const to = sent.to?.join(", ");
  return (
    <>
      <Lines
        lines={[
          ["To", to ? <span data-content="">{to}</span> : undefined],
          ["Subject", sent.subject ? <span data-content="">{sent.subject}</span> : undefined],
        ]}
      />
      {sent.body && (
        <p
          data-content=""
          className="m-0 rounded-inset bg-paper px-3 py-2.5 whitespace-pre-wrap text-ink [overflow-wrap:anywhere]"
        >
          {sent.body}
        </p>
      )}
    </>
  );
}

function useSavedRule(words: string | null | undefined): string | null {
  const settings = useAutoReview().data;
  if (!words || !settings) return null;
  const saved = [...settings.allow_automatically, ...settings.ask_first];
  return saved.some((each) => each.text === words) ? words : null;
}

function useSeenOnOpening(id: string) {
  const trailApi = useTrailApi();
  useEffect(() => {
    trailApi.markTrailRead([id]).catch(() => undefined);
  }, [trailApi, id]);
}

function AskFirst({ record }: { record: TrailEntry }) {
  const engine = useEngine();
  const queries = useQueryClient();
  const change = useAutoReviewChange();
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const text = askFirstRuleOf(record);
  const save = async () => {
    setBusy(true);
    const failed = (error: unknown) => {
      toast(failureWords(error, NOT_SAVED, { refusals: true }));
      setBusy(false);
    };
    const before = await attempt(engine.request("auto_review.read", {}));
    if (!before.ok) return failed(before.error);
    if (before.value.ask_first.some((each) => each.text === text)) {
      setSaved(true);
      toast("That's in your Ask first rules already.");
      setBusy(false);
      return;
    }
    const kept = await attempt(change("auto_review.add_rule", { text, kind: "ask_first" }));
    if (!kept.ok) return failed(kept.error);
    const after = queries.getQueryData<AutoReviewSettings>(AUTO_REVIEW_KEY);
    const added = after?.ask_first.find((each) => each.text === text);
    setSaved(true);
    if (!added) {
      setBusy(false);
      return;
    }
    toastWithUndo(
      "Atlas will ask you first next time.",
      {
        label: "Ask me first next time",
        run: () =>
          void change("auto_review.remove_rule", { rule_id: added.id }).then(
            () => setSaved(false),
            () => toast("Atlas couldn't take that rule back. Remove it in Settings."),
          ),
      },
      { ms: UNDO_MS },
    );
    setBusy(false);
  };
  return (
    <Button size="sm" variant="ghost" disabled={busy || saved} onClick={() => void save()}>
      {saved ? "Atlas will ask first" : "Ask me first next time"}
    </Button>
  );
}
