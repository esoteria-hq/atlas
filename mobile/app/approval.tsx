import { useEffect, useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Pencil, Undo2 } from "lucide-react-native";
import {
  KIND_FACTS,
  type ApprovalCard,
  type ApprovalDecision,
} from "../../desktop/src/contract/generated";
import { answerOf } from "../src/engine";
import { useAtlas } from "../src/runtime";
import { Label, Button, Page, Problem, Row, Field } from "../src/ui";
import { choices, groupFor, member } from "../src/decisions/actions";
import {
  useApprovals,
  useConfirmation,
  useEditingHold,
  usePress,
} from "../src/decisions/hooks";
import { changed } from "../src/decisions/queue";
import { review, editsFor } from "../src/decisions/review";
import { Face, initial } from "../src/decisions/Face";

const done = () =>
  router.canGoBack()
    ? router.back()
    : router.replace({ pathname: "/", params: { tab: "needs" } });

export default function Approval() {
  const { id } = useLocalSearchParams<{ id: string }>();
  return <Decision key={id} id={id} />;
}

function Decision({ id }: { id: string }) {
  const { online, engine } = useAtlas();
  const client = useQueryClient();
  const read = useApprovals();
  const confirmation = useConfirmation(id);
  const [snapshot, setSnapshot] = useState<ApprovalCard[]>();
  const [draft, setDraft] = useState(initial);
  const [editing, setEditing] = useState(false);
  const [words, setWords] = useState("");
  const [confirm, setConfirm] = useState<ApprovalDecision>();
  const [undo, setUndo] = useState<number>();
  const all = read.data
    ? [...read.data.waiting, ...read.data.aside, ...read.data.recent]
    : [];
  const current = all.find((c) => c.id === id);
  useEffect(() => {
    if (!snapshot && current?.status === "pending") setSnapshot([current]);
  }, [snapshot, current]);
  const cards = snapshot ?? (current ? [current] : []);
  const card = cards[0];
  const multiple = cards.length > 1;
  const edits = card
    ? editsFor(card.body, draft.values, draft.removed)
    : undefined;
  const group = current ? groupFor(current, read.data?.waiting ?? []) : [];
  const stale =
    !!snapshot &&
    changed(snapshot, multiple ? group : current ? [current] : []);
  const press = usePress(stale || !!read.error || confirmation.pending);
  const reset = () => {
    setSnapshot(undefined);
    setConfirm(undefined);
    setDraft(initial);
    setEditing(false);
    setWords("");
  };
  const revision = useMutation({
    mutationFn: async (revert: boolean) => {
      const response = revert
        ? await engine.once("approval.revise_undo", member(card))
        : await engine.once("approval.revise", {
            ...member(card),
            words: words.trim(),
            edits,
          });
      return answerOf(response).card;
    },
    onSuccess: (after, revert) => {
      reset();
      setSnapshot([after]);
      setUndo(revert ? undefined : after.content_revision);
    },
    onSettled: () => client.invalidateQueries({ queryKey: ["approvals"] }),
  });
  useEditingHold(id, (editing || !!edits) && !stale && !press.isSuccess);
  if (press.isSuccess) {
    const { cards: acted, left } = press.data;
    return (
      <Page
        title="Decision"
        back
        footer={<Button title="Done" primary onPress={done} />}
      >
        {!!left.length && <Label strong>Still waiting · {left.length}</Label>}
        {left.map((item) => (
          <Row
            key={item.approval_id}
            title={
              cards.find((c) => c.id === item.approval_id)?.heading ||
              "Review again"
            }
            detail={item.problem}
            onPress={() =>
              router.replace({
                pathname: "/approval",
                params: { id: item.approval_id },
              })
            }
          />
        ))}
        {acted.map((result) => {
          const live = all.find((c) => c.id === result.id);
          const receipt =
            live && (live.state_revision ?? 0) >= (result.state_revision ?? 0)
              ? live
              : result;
          return <Face key={result.id} card={receipt} />;
        })}
        {acted.length === 1 && choices(acted[0]).includes("back_now") && (
          <Button
            title="Bring it back now"
            disabled={!online}
            onPress={() => {
              reset();
              press.send({ cards: acted, decision: "back_now" });
            }}
          />
        )}
      </Page>
    );
  }
  if (!card)
    return (
      <Page title="Review" back>
        <Problem error={read.error} retry={() => void read.refetch()} />
        {!read.error &&
          (!read.data ? (
            <ActivityIndicator />
          ) : (
            <Label>
              This card is no longer waiting. Check recent decisions in Needs
              you.
            </Label>
          ))}
      </Page>
    );
  const problem = read.error || press.error || revision.error;
  const blocked = !online || !!read.error || read.isFetching;
  const options = choices(card);
  const view = review(card.body);
  const editable =
    options.includes("approve") &&
    (view.files.length > 0 || view.lines.some((l) => l.key));
  const no = card.paused_by_rule
    ? "Not now"
    : KIND_FACTS[card.kind]?.family === "draft"
      ? "Discard"
      : card.no_word || "Dismiss";
  const labels: Record<ApprovalDecision, string> = {
    approve: edits ? card.yes_word : card.yes_key || card.yes_word,
    dismiss: no,
    not_now: "Not now",
    back_now: "Bring it back now",
    try_again: "Try again",
    save_draft: "Save to drafts",
    always_allow: "Always allow",
    always_allow_next_time: "Always allow next time",
    never: "Never allow",
    do_it_myself: "Do it myself",
  };
  const send = (decision: ApprovalDecision) => {
    const data =
      decision === "approve" || decision === "save_draft" ? edits : undefined;
    press.send({ cards, decision, edits: data });
  };
  const ask = (decision: ApprovalDecision) => {
    setSnapshot(cards);
    setConfirm(decision);
  };
  const primary = options.includes("approve")
    ? "approve"
    : options.includes("try_again")
      ? "try_again"
      : options.includes("back_now")
        ? "back_now"
        : undefined;
  const key = (decision: ApprovalDecision, main = false) => {
    const title = multiple
      ? (decision === "approve" ? card.yes_word : no) + " all " + cards.length
      : labels[decision];
    return (
      <Button
        key={decision}
        title={title}
        primary={main}
        disabled={blocked}
        onPress={() =>
          multiple ||
          decision === "always_allow" ||
          decision === "never" ||
          decision === "always_allow_next_time" ||
          (edits && decision === "dismiss")
            ? ask(decision)
            : send(decision)
        }
        style={{ flex: 1 }}
      />
    );
  };
  const dock = () => {
    if (press.seconds)
      return (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
          <View style={{ flex: 1, gap: 3 }}>
            <Label strong accessibilityLiveRegion="polite">
              Sending{multiple ? " " + cards.length : ""} in {press.seconds} s
            </Label>
            <Label tone="muted" size={13}>
              Leaving this screen cancels the send.
            </Label>
          </View>
          <Button
            title="Undo"
            primary
            icon={Undo2}
            onPress={() => {
              press.undo();
              setConfirm(undefined);
            }}
          />
        </View>
      );
    if (press.isPending || revision.isPending) return <ActivityIndicator />;
    if (confirmation.pending)
      return (
        <>
          <Label accessibilityLiveRegion="polite">
            Waiting for Atlas to confirm your decision. It won’t be sent again.
          </Label>
          <Button
            title="Check status"
            disabled={!online}
            onPress={confirmation.check}
          />
        </>
      );
    if (stale)
      return (
        <>
          <Label tone="error" accessibilityRole="alert">
            This card changed. Review the latest version before deciding.
            {!!edits && " Your edits are still shown above."}
          </Label>
          <Button
            title={edits ? "Discard edits and reload" : "Review latest"}
            onPress={() => {
              reset();
              press.reset();
              revision.reset();
              void read.refetch();
            }}
          />
        </>
      );
    if (editing)
      return (
        <View style={{ flexDirection: "row", gap: 10 }}>
          <Button title="Cancel" style={{ flex: 1 }} onPress={reset} />
          <Button
            title="Review changes"
            primary
            style={{ flex: 1.5 }}
            onPress={() => setEditing(false)}
          />
        </View>
      );
    if (confirm)
      return (
        <>
          <Label strong>
            {multiple
              ? "Apply this decision to all " + cards.length + " cards?"
              : confirm === "dismiss"
                ? "Discard this card and your edits?"
                : confirm === "never"
                  ? "Block future commands on this computer?"
                  : "Allow this on future requests?"}
          </Label>
          <View style={{ flexDirection: "row", gap: 10 }}>
            <Button
              title="Cancel"
              style={{ flex: 1 }}
              onPress={() => setConfirm(undefined)}
            />
            <Button
              title={labels[confirm]}
              primary
              style={{ flex: 1.3 }}
              disabled={blocked}
              onPress={() => send(confirm)}
            />
          </View>
        </>
      );
    return (
      <View style={{ flexDirection: "row", gap: 10 }}>
        {options.includes("dismiss") && key("dismiss")}
        {primary && key(primary, true)}
      </View>
    );
  };
  const showExtras =
    !editing &&
    !confirm &&
    !stale &&
    !confirmation.pending &&
    !press.seconds &&
    !press.isPending &&
    !revision.isPending;
  return (
    <Page
      title={multiple ? "Review group" : editing ? "Edit" : "Review"}
      back
      refresh={() => void read.refetch()}
      refreshing={read.isRefetching}
      footer={
        options.length || stale || confirmation.pending ? (
          <>
            {!!problem && !confirmation.pending && <Problem error={problem} />}
            {dock()}
          </>
        ) : undefined
      }
    >
      {multiple && !press.seconds && !press.isPending && (
        <Button title="Review individually" onPress={reset} />
      )}
      <View
        style={{ gap: 14 }}
        pointerEvents={press.seconds ? "none" : "auto"}
        accessibilityElementsHidden={!!press.seconds}
      >
        {cards.map((one) => (
          <Face
            key={one.id}
            card={one}
            draft={draft}
            edit={
              editing && !stale && !revision.isPending ? setDraft : undefined
            }
          />
        ))}
      </View>
      {editing && !stale && (
        <View style={{ gap: 10 }}>
          <Label strong size={15}>
            Ask Atlas to revise
          </Label>
          <Field
            accessibilityLabel="Ask Atlas to revise"
            placeholder="Make it shorter…"
            multiline
            value={words}
            onChangeText={setWords}
          />
          <Button
            title="Revise draft"
            disabled={!words.trim() || blocked}
            busy={revision.isPending}
            onPress={() => revision.mutate(false)}
          />
        </View>
      )}
      {showExtras && !multiple && (
        <>
          {undo !== undefined && undo === card.content_revision && !edits && (
            <Button
              title="Undo revision"
              icon={Undo2}
              disabled={blocked}
              onPress={() => revision.mutate(true)}
            />
          )}
          {editable && (
            <Button
              title="Edit"
              icon={Pencil}
              onPress={() => {
                setSnapshot([card]);
                setEditing(true);
              }}
            />
          )}
          {!!edits && <Button title="Discard edits" onPress={reset} />}
          {options
            .filter(
              (action) =>
                action !== primary &&
                action !== "dismiss" &&
                (!edits || action === "save_draft"),
            )
            .map((action) => (
              <Row
                key={action}
                title={labels[action]}
                onPress={
                  blocked
                    ? undefined
                    : () =>
                        action === "save_draft" || action === "not_now"
                          ? send(action)
                          : ask(action)
                }
              />
            ))}
          {!edits && group.length > 1 && group.some((c) => c.id === id) && (
            <Row
              title={"Review " + group.length + " together"}
              onPress={() => setSnapshot(group)}
            />
          )}
        </>
      )}
    </Page>
  );
}
