import { useState } from "react";
import {
  ActivityIndicator,
  Image,
  useWindowDimensions,
  View,
} from "react-native";
import { useQuery } from "@tanstack/react-query";
import { Reply, Attachment } from "./ReviewDetails";
import { type ApprovalCard } from "../../../desktop/src/contract/generated";
import {
  outcomeOf,
  setAsideUntilOf,
  setAsideWords,
  endsWords,
} from "../../../desktop/src/shared/card-outcome";
import { useColors } from "../theme";
import { useAtlas } from "../runtime";
import { Card, Field, Label, Button, Problem } from "../ui";
import { review, meetingTime } from "./review";

export type Draft = { values: Record<string, string>; removed: number[] };
export const initial: Draft = { values: {}, removed: [] };

function Picture({ card }: { card: ApprovalCard }) {
  const { online, engine } = useAtlas();
  const [open, setOpen] = useState(false);
  const [ratio, setRatio] = useState(1);
  const result = useQuery({
    queryKey: ["approvals", "picture", card.id, card.content_revision],
    queryFn: () => engine.request("approval.picture", { approval_id: card.id }),
    enabled: open && online,
  });
  return (
    <>
      <Button
        title={open ? "Hide screenshot" : "View screenshot"}
        onPress={() => setOpen(!open)}
      />
      {open && result.isLoading && <ActivityIndicator />}
      {open && (
        <Problem error={result.error} retry={() => void result.refetch()} />
      )}
      {open && result.data && (
        <Image
          accessibilityLabel="Page captured by Atlas"
          resizeMode="contain"
          source={{ uri: "data:image/jpeg;base64," + result.data.jpeg }}
          onLoad={({ nativeEvent: { source } }) => {
            if (source?.height) setRatio(source.width / source.height);
          }}
          style={{ width: "100%", aspectRatio: ratio }}
        />
      )}
    </>
  );
}

export function Face({
  card,
  draft = initial,
  edit,
}: {
  card: ApprovalCard;
  draft?: Draft;
  edit?: (draft: Draft) => void;
}) {
  const c = useColors();
  const { fontScale } = useWindowDimensions();
  const lineHeight = 22;
  const bodyStyle = {
    lineHeight,
    minHeight: 7 * Math.ceil(lineHeight * fontScale) + 2 * (12 + 1),
  };
  const { lines, files, warnings } = review(card.body);
  const outcome = outcomeOf(card);
  const until = setAsideUntilOf(card);
  const { charge } = card;
  const status = until ? setAsideWords(until) : outcome.word;
  const problems = [
    card.review_problem,
    card.lifecycle.problem,
    card.risk,
    charge?.refused,
    ...warnings,
  ];
  const heading = card.heading || card.summary;
  const from = card.acts_from || card.account;
  return (
    <Card>
      {status && (
        <Label
          strong
          size={14}
          tone={card.status === "failed" ? "error" : "secondary"}
        >
          {status}
        </Label>
      )}
      <Label strong size={20}>
        {heading}
      </Label>
      {heading !== card.summary &&
        !edit &&
        !Object.keys(draft.values).length && (
          <Label size={15} tone="secondary">
            {card.summary}
          </Label>
        )}
      {!!from && (
        <Label tone="muted" size={14} selectable>
          {from}
        </Label>
      )}
      {!!card.paused_by_rule && (
        <Label size={15}>
          Paused by your Ask first rule · {card.paused_by_rule}
        </Label>
      )}
      {!!card.auto_review_reason && (
        <Label size={15}>{card.auto_review_reason}</Label>
      )}
      {!!card.changed_in_revision?.length && (
        <Label size={14} strong>
          Changed · {card.changed_in_revision.join(", ")}
        </Label>
      )}
      {charge && (
        <View
          style={{
            backgroundColor: c.fill,
            borderRadius: 12,
            padding: 12,
            gap: 5,
          }}
        >
          <Label strong>{charge.shop}</Label>
          {!charge.cancels && (
            <>
              <Label size={23} strong>
                {charge.amount}
              </Label>
              {!!charge.total && (
                <Label size={14}>Page total · {charge.total}</Label>
              )}
              <Label tone="secondary" size={15}>
                {charge.method}
              </Label>
            </>
          )}
          {["pending", "failed"].includes(card.status) && !charge.refused && (
            <Label size={15}>
              Open this card in Atlas on your computer to confirm with your
              passkey.
            </Label>
          )}
        </View>
      )}
      {[...new Set(problems.filter(Boolean))].map((w) => (
        <Label key={w} tone="error" size={15}>
          {w}
        </Label>
      ))}
      <Reply key={card.content_revision} card={card} />
      {lines.map(({ label, value, key, input, before }, i) => {
        const calendar =
          card.body.kind === "calendar.change" ? card.body.calendar : null;
        const show = (value: string) =>
          input === "time" && calendar
            ? meetingTime(value, calendar, label === "Last day")
            : value;
        const text =
          key && Object.hasOwn(draft.values, key) ? draft.values[key] : value;
        if (!text && !before && !(edit && key) && !value) return null;
        return (
          <View
            style={{
              gap: 4,
              borderTopWidth: 1,
              borderTopColor: c.line,
              paddingTop: 10,
            }}
            key={i}
          >
            <Label tone="muted" size={14}>
              {edit && input === "time" && calendar?.all_day && key === "end"
                ? "Ends at midnight after the last day"
                : label}
            </Label>
            {!!before && before !== text && (
              <Label
                tone="muted"
                size={15}
                style={{ textDecorationLine: "line-through" }}
              >
                {show(before)}
              </Label>
            )}
            {edit && key ? (
              <Field
                accessibilityLabel={label}
                value={text}
                keyboardType={
                  input === "addresses"
                    ? "email-address"
                    : input === "count"
                      ? "number-pad"
                      : "default"
                }
                autoCorrect={input === "long"}
                autoCapitalize={input === "long" ? "sentences" : "none"}
                multiline={input === "long" || input === "addresses"}
                textAlignVertical="top"
                style={input === "long" ? bodyStyle : undefined}
                onChangeText={(value) =>
                  edit({ ...draft, values: { ...draft.values, [key]: value } })
                }
              />
            ) : (
              <Label selectable>{show(text) || "Removed"}</Label>
            )}
          </View>
        );
      })}
      {files.map((file, i) => {
        const removed = draft.removed.includes(i);
        return (
          <Attachment
            key={i}
            card={card}
            index={i}
            file={file}
            removed={removed}
            toggle={
              edit
                ? () =>
                    edit({
                      ...draft,
                      removed: removed
                        ? draft.removed.filter((index) => index !== i)
                        : [...draft.removed, i],
                    })
                : undefined
            }
          />
        );
      })}
      {(card.kind === "browser.send" ||
        (card.kind === "finance.buy" && card.status === "sent")) && (
        <Picture card={card} />
      )}
      {card.ends && (
        <Label size={14} tone="muted">
          {endsWords(card.ends)}
        </Label>
      )}
      {!!card.category_reason && (
        <Label size={14} tone="muted">
          {card.category_reason}
        </Label>
      )}
      {!!outcome.why && !problems.includes(outcome.why) && (
        <Label size={15}>{outcome.why}</Label>
      )}
      {!!outcome.detail && (
        <Label size={15} tone="secondary">
          {outcome.detail}
        </Label>
      )}
      {card.status === "unknown" && (
        <Label size={15}>
          Atlas can’t confirm the outcome. Check the app before asking again.
        </Label>
      )}
    </Card>
  );
}
