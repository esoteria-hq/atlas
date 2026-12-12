import { useState } from "react";
import { Pressable, View, ActivityIndicator } from "react-native";
import { router } from "expo-router";
import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  CalendarDays,
  Check,
  Mail,
  MessageSquare,
  ShieldCheck,
  Banknote,
  FileText,
  Clock,
  AlertCircle,
} from "lucide-react-native";
import {
  KIND_FACTS,
  type ApprovalCard,
} from "../../../desktop/src/contract/generated";
import {
  outcomeOf,
  setAsideUntilOf,
  setAsideWords,
} from "../../../desktop/src/shared/card-outcome";
import { Button, Card, Capsule, Label, Page, Problem, Row } from "../ui";
import { useColors } from "../theme";
import { useAtlas } from "../runtime";
import { meetingTime } from "./review";
import { draftPreview } from "./queue";
import { choices } from "./actions";
import { useApprovals, usePress } from "./hooks";

export { useApprovals };
const open = (id: string) =>
  router.push({ pathname: "/approval", params: { id } });

function info(card: ApprovalCard) {
  const { body } = card;
  if (body.kind === "email.send")
    return {
      icon: Mail,
      subject: body.email.subject,
      preview: body.email.body,
      source: body.email.to.join(", "),
      action: "Review email",
    };
  if (body.kind === "calendar.change")
    return {
      icon: CalendarDays,
      subject: body.calendar.title,
      preview: [
        meetingTime(body.calendar.start, body.calendar),
        body.calendar.all_day ? "All day" : body.calendar.location,
      ]
        .filter(Boolean)
        .join(" · "),
      source: card.account,
      action:
        body.calendar.action === "create" ? "Review invite" : "Review change",
    };
  if (body.kind === "slack.send")
    return {
      icon: MessageSquare,
      subject: card.heading,
      preview: body.slack.text,
      source: body.slack.destination.label,
      action: "Review post",
    };
  if (body.kind === "imessage.send")
    return {
      icon: MessageSquare,
      subject: card.heading,
      preview: body.text_message.text,
      source: body.text_message.to,
      action: "Review text",
    };
  return {
    icon: card.charge
      ? Banknote
      : body.kind === "notes.append"
        ? FileText
        : ShieldCheck,
    subject: card.heading,
    preview: card.summary,
    source: card.charge?.shop || card.acts_from || card.account,
    action: "Review",
  };
}

function Arrows({
  index,
  total,
  move,
}: {
  index: number;
  total: number;
  move: (step: number) => void;
}) {
  const arrow = (direction: 1 | -1) => {
    const Icon = direction === 1 ? ChevronRight : ChevronLeft;
    return (
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={direction === 1 ? "Next card" : "Previous card"}
        onPress={() => move(direction)}
        style={({ pressed }) => ({
          width: 44,
          height: 44,
          alignItems: "center",
          justifyContent: "center",
          opacity: pressed ? 0.6 : 1,
        })}
      >
        <Icon color="#EDEBF0" size={16} />
      </Pressable>
    );
  };
  return (
    <View style={{ flexDirection: "row", alignItems: "center" }}>
      <View style={{ height: 16, width: 1, backgroundColor: "#3F3D46" }} />
      {arrow(-1)}
      <Label
        size={13}
        accessibilityLiveRegion="polite"
        style={{ color: "#EDEBF0", fontVariant: ["tabular-nums"] }}
      >
        {index + 1} / {total}
      </Label>
      {arrow(1)}
    </View>
  );
}

function Queue({ cards }: { cards: ApprovalCard[] }) {
  const c = useColors();
  const { online } = useAtlas();
  const [chosen, select] = useState<string>();
  const index = Math.max(
    0,
    cards.findIndex((card) => card.id === chosen),
  );
  const card = cards[index];
  const press = usePress();
  const { icon: Icon, subject, preview, source, action } = info(card);
  const failed = card.status === "failed";
  const status = failed
    ? "Needs a fix"
    : card.charge
      ? "Payment"
      : card.kind === "calendar.change"
        ? "Calendar"
        : KIND_FACTS[card.kind]?.family === "draft"
          ? "Draft ready"
          : "Review";
  const move = (step: number) =>
    select(cards[(index + step + cards.length) % cards.length].id);
  return (
    <Capsule
      title={status}
      controls={
        cards.length > 1 ? (
          <Arrows index={index} total={cards.length} move={move} />
        ) : null
      }
    >
      <Card key={card.id}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
          <Icon size={15} color={c.muted} />
          <Label tone="muted" size={14} numberOfLines={1} style={{ flex: 1 }}>
            {source || "Atlas"}
          </Label>
          {!!card.charge && !card.charge.cancels && (
            <Label strong size={14}>
              {card.charge.amount}
            </Label>
          )}
        </View>
        <View style={{ gap: 5 }}>
          <Label strong size={17} numberOfLines={2}>
            {subject || card.summary}
          </Label>
          <Label
            numberOfLines={3}
            size={15}
            tone={failed ? "error" : "secondary"}
          >
            {card.review_problem ||
              card.lifecycle.problem ||
              draftPreview(preview) ||
              card.summary}
          </Label>
        </View>
        {press.isError && <Problem error={press.error} />}
        <View style={{ flexDirection: "row", gap: 10 }}>
          {choices(card).includes("not_now") && (
            <Button
              title="Not now"
              disabled={!online}
              busy={press.isPending}
              style={{ flex: 1 }}
              onPress={() => press.send({ cards: [card], decision: "not_now" })}
            />
          )}
          <Button
            primary
            title={action}
            onPress={() => open(card.id)}
            style={{ flex: 1.35 }}
          />
        </View>
      </Card>
    </Capsule>
  );
}

export function DecisionQueue() {
  const c = useColors();
  const read = useApprovals();
  const cards = read.data?.waiting ?? [];
  return (
    <View style={{ gap: 6 }}>
      <View
        style={{
          flexDirection: "row",
          justifyContent: "space-between",
          alignItems: "center",
        }}
      >
        <Label strong size={15}>
          Needs you{cards.length ? " · " + cards.length : ""}
        </Label>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="All decisions"
          style={{
            flexDirection: "row",
            alignItems: "center",
            minHeight: 44,
            minWidth: 44,
            justifyContent: "flex-end",
            gap: 4,
          }}
          onPress={() =>
            router.navigate({ pathname: "/", params: { tab: "needs" } })
          }
        >
          <Label tone="muted" size={14}>
            All
          </Label>
          <ArrowRight size={14} color={c.muted} />
        </Pressable>
      </View>
      {read.error ? (
        <Problem error={read.error} retry={() => void read.refetch()} />
      ) : !read.data ? (
        <ActivityIndicator />
      ) : cards.length ? (
        <Queue cards={cards} />
      ) : (
        <Label tone="muted" size={15}>
          You’re all caught up.
        </Label>
      )}
    </View>
  );
}

export function Needs() {
  const c = useColors();
  const read = useApprovals();
  const [tab, setTab] = useState<"waiting" | "aside" | "recent">("waiting");
  const cards = read.data?.[tab] ?? [];
  const tabs = { waiting: "Waiting", aside: "Set aside", recent: "Recent" };
  return (
    <Page
      title="Needs you"
      refresh={() => void read.refetch()}
      refreshing={read.isRefetching}
    >
      <View
        style={{
          borderRadius: 24,
          padding: 3,
          flexDirection: "row",
          backgroundColor: c.fill,
        }}
      >
        {(["waiting", "aside", "recent"] as const).map((key) => (
          <Pressable
            key={key}
            accessibilityRole="tab"
            accessibilityState={{ selected: key === tab }}
            onPress={() => setTab(key)}
            style={{
              flex: 1,
              minHeight: 44,
              alignItems: "center",
              justifyContent: "center",
              borderRadius: 24,
              backgroundColor: tab === key ? c.surface : "transparent",
            }}
          >
            <Label
              size={14}
              strong={tab === key}
              tone={tab === key ? "ink" : "secondary"}
            >
              {tabs[key]}
            </Label>
          </Pressable>
        ))}
      </View>
      <Problem error={read.error} retry={() => void read.refetch()} />
      {!read.data && !read.error && <ActivityIndicator />}
      {!!read.data && !cards.length && (
        <View
          style={{
            flex: 1,
            justifyContent: "center",
            alignItems: "center",
            gap: 10,
          }}
        >
          <Check size={26} color={c.muted} />
          <Label strong size={18}>
            {tab === "waiting"
              ? "You’re all caught up."
              : tab === "aside"
                ? "Nothing set aside."
                : "No recent decisions."}
          </Label>
          {tab === "aside" && (
            <Label size={15} tone="muted">
              Use Not now to review a card later.
            </Label>
          )}
        </View>
      )}
      {tab === "waiting" && !!cards.length && !read.error && (
        <Queue cards={cards} />
      )}
      {!!cards.length && (
        <View style={{ gap: 4 }}>
          <Label strong size={15}>
            {tabs[tab]} · {cards.length}
          </Label>
          {cards.map((card) => {
            const until = setAsideUntilOf(card);
            const note = until
              ? setAsideWords(until)
              : card.review_problem ||
                card.lifecycle.problem ||
                outcomeOf(card).word ||
                card.row_detail ||
                card.acts_from ||
                card.account;
            return (
              <View
                key={card.id}
                style={{ borderBottomColor: c.line, borderBottomWidth: 1 }}
              >
                <Row
                  title={card.row_title || card.heading || card.summary}
                  detail={note || undefined}
                  icon={
                    until
                      ? Clock
                      : card.status === "failed"
                        ? AlertCircle
                        : info(card).icon
                  }
                  onPress={() => open(card.id)}
                />
              </View>
            );
          })}
        </View>
      )}
    </Page>
  );
}
