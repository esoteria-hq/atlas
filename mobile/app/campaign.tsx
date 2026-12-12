import { ActivityIndicator, View } from "react-native";
import { useQuery } from "@tanstack/react-query";
import { useLocalSearchParams } from "expo-router";
import { ListChecks, MessageSquare } from "lucide-react-native";
import { useAtlas } from "../src/runtime";
import {
  Button,
  Card,
  Capsule,
  Label,
  Page,
  Problem,
  Section,
} from "../src/ui";
import { openTask, openChat } from "../src/work";

const modes = {
  research: "Research only",
  draft: "Draft only",
  send: "Requested outreach",
};
export default function Campaign() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { online, engine } = useAtlas();
  const read = useQuery({
    queryKey: ["chats", "campaign", id],
    enabled: online && !!id,
    queryFn: async () =>
      (await engine.request("campaign.get", { campaign_id: id })).campaign,
    refetchInterval: (query) =>
      query.state.data?.status === "running" ? 15000 : false,
  });
  const campaign = read.data;
  const refresh = () => void read.refetch();
  if (!campaign)
    return (
      <Page back title="Campaign">
        {read.isLoading ? (
          <ActivityIndicator />
        ) : read.error ? (
          <Problem error={read.error} retry={refresh} />
        ) : (
          <Label>
            {online
              ? "Campaign unavailable."
              : "Reconnect to open this campaign."}
          </Label>
        )}
      </Page>
    );
  const { plan, progress, status } = campaign;
  const window = plan.send_window;
  const counts = [
    ["People", progress.people],
    ["Unresolved", progress.unresolved],
    ["Scheduled", progress.scheduled],
    ["Accepted", progress.accepted],
    ["Sent", progress.sent],
    ["Delivered", progress.delivered],
    ["Replied", progress.replied],
    ["CRM updates pending", progress.crm_pending],
  ] as const;
  return (
    <Page
      back
      title="Campaign"
      refresh={online ? refresh : undefined}
      refreshing={read.isRefetching}
      footer={
        <View style={{ flexDirection: "row", gap: 8 }}>
          <Button
            title="Task"
            icon={ListChecks}
            style={{ flex: 1 }}
            onPress={() => openTask(campaign.origin_task_id)}
          />
          <Button
            title="Open chat"
            primary
            icon={MessageSquare}
            style={{ flex: 1.6 }}
            onPress={() => openChat(campaign.session_id)}
          />
        </View>
      }
    >
      <Problem error={read.error} retry={refresh} />
      <Label strong size={23}>
        {plan.name}
      </Label>
      <Label tone="muted">
        {modes[plan.mode]} · Revision {campaign.revision}
      </Label>
      <Capsule
        title={status[0].toUpperCase() + status.slice(1).replaceAll("_", " ")}
      >
        <Card>
          {status === "completed" && (
            <Label>
              {plan.mode === "send"
                ? "Finished. Nothing more will be sent."
                : "Preparation complete."}
            </Label>
          )}
          {campaign.blockers.map((blocker, i) => (
            <Label key={i} tone="error">
              {blocker}
            </Label>
          ))}
          {counts.map(
            ([label, count]) =>
              count !== undefined &&
              (count > 0 || label === "People" || plan.mode === "send") && (
                <View
                  key={label}
                  style={{
                    flexDirection: "row",
                    justifyContent: "space-between",
                    gap: 10,
                  }}
                >
                  <Label>{label}</Label>
                  <Label strong>{count}</Label>
                </View>
              ),
          )}
          <Label size={14} tone="muted">
            Updated {new Date(campaign.updated_at * 1000).toLocaleString()}
          </Label>
        </Card>
      </Capsule>
      <Section title="Audience">
        <Label>{plan.audience}</Label>
        <Label tone="muted">Target · {plan.desired_count}</Label>
        {!!plan.exclusions.length && (
          <Label>Exclude {plan.exclusions.join(", ")}</Label>
        )}
      </Section>
      {(plan.sender_accounts.length > 0 || !!plan.schedule || window) && (
        <Section title="Delivery">
          {!!plan.sender_accounts.length && (
            <Label>{plan.sender_accounts.join(", ")}</Label>
          )}
          {!!plan.schedule && <Label>{plan.schedule}</Label>}
          {window && (
            <>
              <Label>
                {window.days.join(", ")} · {window.start} – {window.end}
              </Label>
              <Label tone="muted">
                {window.timezone} · Up to {window.daily_limit} per day
              </Label>
            </>
          )}
        </Section>
      )}
      {!!plan.sequence.length && (
        <Section title="Sequence">
          {plan.sequence.map((step, i) => (
            <Card key={step.id}>
              <Label size={14} tone="muted">
                Message {i + 1}
                {step.delay_days
                  ? " · After " +
                    step.delay_days +
                    (step.delay_days === 1 ? " day" : " days")
                  : ""}
              </Label>
              {!!step.subject && (
                <Label strong selectable>
                  {step.subject}
                </Label>
              )}
              <Label selectable>{step.body}</Label>
            </Card>
          ))}
        </Section>
      )}
    </Page>
  );
}
