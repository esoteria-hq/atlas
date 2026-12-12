import { Recorder } from "../src/day/Recorder";
import { Notes } from "../src/day/Notes";
import { useState } from "react";
import { ActivityIndicator, Linking, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useQuery, useQueryClient, useMutation } from "@tanstack/react-query";
import { Mic, Video, Send, Pencil, ArrowUp } from "lucide-react-native";
import type { Meeting } from "../../desktop/src/contract/generated";
import { answerOf } from "../src/engine";
import { useAtlas } from "../src/runtime";
import {
  Button,
  Card,
  Capsule,
  Field,
  Label,
  Page,
  Problem,
  Row,
  Section,
} from "../src/ui";
import {
  addressValid,
  clock,
  dateLabel,
  meetingName,
  parseGuests,
  shift,
  wallTime,
  windowFor,
} from "../src/day/time";

export default function Detail() {
  const { id, start, connection, mode } = useLocalSearchParams<{
    mode?: string;
    id?: string;
    start?: string;
    connection?: string;
  }>();
  if (mode === "record") return <Recorder id={id} />;
  if (!id)
    return (
      <Page back title="Meeting">
        <Label>Open a meeting from Calendar.</Label>
      </Page>
    );
  return <MeetingPage key={id} id={id} start={start} connection={connection} />;
}

function MeetingPage({
  id,
  start,
  connection,
}: {
  id: string;
  start?: string;
  connection?: string;
}) {
  const { engine, online } = useAtlas();
  const [panel, setPanel] = useState<"share" | "edit" | "ask">("ask");
  const [text, setText] = useState("");
  const q = useQueryClient();
  const detail = useQuery({
    queryKey: ["calendar", "meeting", id],
    enabled: online,
    staleTime: 0,
    queryFn: async () => {
      const result = await engine.request("meeting.get", { meeting_id: id });
      if (!result.meeting && start && Number.isFinite(Date.parse(start))) {
        await engine.request("calendar.list", {
          ...windowFor(shift(new Date(start), -1), 3),
          connection_id: connection || null,
        });
        return engine.request("meeting.get", { meeting_id: id });
      }
      return result;
    },
    refetchInterval: ({ state }) =>
      online &&
      state.data?.meeting &&
      (state.data.meeting.brief_state === "drafting" ||
        state.data.meeting.write_up_state === "drafting" ||
        ["transcribing", "pending"].includes(
          state.data.meeting.transcript_state,
        ))
        ? 15000
        : false,
  });
  const history = useQuery({
    queryKey: ["meeting-history", id],
    enabled: online && !!detail.data?.meeting,
    queryFn: () => engine.request("meeting.history", { meeting_id: id }),
  });
  const m = detail.data?.meeting;
  function change(mode: typeof panel) {
    setPanel(mode);
    setText("");
  }
  const submit = useMutation({
    mutationFn: async () => {
      if (panel === "share") {
        const result = await engine
          .once("calendar.send_link", {
            meeting_id: id,
            people: parseGuests(text),
          })
          .then(answerOf);
        await q.invalidateQueries({ queryKey: ["approvals"] });
        router.push({ pathname: "/approval", params: { id: result.card.id } });
      } else {
        const answer = await engine
          .once("meeting.ask", {
            meeting_id: id,
            text:
              panel === "edit"
                ? "Please update this calendar event: " + text.trim()
                : text.trim(),
          })
          .then(answerOf);
        if (answer.session_id && answer.status === "streaming")
          router.push({ pathname: "/chat", params: { id: answer.session_id } });
        await history.refetch();
        await q.invalidateQueries({ queryKey: ["calendar"] });
        return answer.text;
      }
    },
    onSuccess: () => change("ask"),
  });
  const join = useMutation({
    mutationFn: async () => {
      if (!m?.join_url) return;
      const url = new URL(m.join_url);
      if (url.protocol !== "https:" || url.username || url.password)
        throw new Error("Check this meeting link with the organizer.");
      await Linking.openURL(url.href);
    },
  });
  const people = parseGuests(text);
  const invalid =
    !text.trim() ||
    (panel === "share" &&
      (!people.length || people.length > 10 || !people.every(addressValid)));
  const refresh = () => {
    void detail.refetch();
    void history.refetch();
  };
  return (
    <Page
      title="Meeting"
      back
      refresh={online ? refresh : undefined}
      refreshing={detail.isRefetching}
      footer={
        m ? (
          <View style={{ gap: 8 }}>
            {panel !== "ask" && (
              <View
                style={{
                  flexDirection: "row",
                  alignItems: "center",
                  justifyContent: "space-between",
                }}
              >
                <Label strong size={14}>
                  {panel === "edit"
                    ? "Ask Atlas to edit the invite"
                    : "Send link for review"}
                </Label>
                <Button
                  title="Cancel"
                  disabled={submit.isPending}
                  onPress={() => change("ask")}
                />
              </View>
            )}
            <View style={{ flexDirection: "row", gap: 8 }}>
              <Field
                accessibilityLabel={
                  panel === "share"
                    ? "Recipients"
                    : panel === "edit"
                      ? "Meeting changes"
                      : "Ask about this meeting"
                }
                placeholder={
                  panel === "share"
                    ? "Emails, separated by commas"
                    : panel === "edit"
                      ? "What should change?"
                      : "Ask about this meeting"
                }
                style={{ flex: 1, maxHeight: 120 }}
                multiline
                value={text}
                onChangeText={setText}
                editable={online && !submit.isPending}
              />
              <Button
                title={panel === "share" ? "Review" : "Ask"}
                icon={panel === "share" ? Send : ArrowUp}
                primary
                disabled={!online || invalid}
                busy={submit.isPending}
                onPress={() => submit.mutate()}
              />
            </View>
            {panel === "share" && invalid && !!text && (
              <Label tone="error" size={14}>
                Enter up to 10 valid email addresses.
              </Label>
            )}
            <Problem error={submit.error} />
          </View>
        ) : undefined
      }
    >
      <Problem error={detail.error} retry={refresh} />
      {detail.isLoading && <ActivityIndicator />}
      {!online && <Label tone="muted">Reconnect to load this meeting.</Label>}
      {detail.isSuccess && !m && (
        <Label>This meeting is no longer available.</Label>
      )}
      {m && (
        <>
          <Label strong size={25}>
            {meetingName(m)}
          </Label>
          <Label tone="secondary">
            {m.all_day
              ? `${dateLabel(wallTime(m.start.slice(0, 10), "00:00") ?? new Date(m.start))} · All day`
              : `${dateLabel(new Date(m.start))} · ${clock(m.start)} – ${clock(m.end)}`}
          </Label>
          {m.declined && <Label tone="muted">Declined</Label>}
          <View style={{ flexDirection: "row", gap: 10 }}>
            {!!m.join_url && (
              <Button
                title="Join"
                primary
                icon={Video}
                onPress={() => join.mutate()}
                style={{ flex: 1 }}
              />
            )}
            <Button
              title="Record"
              icon={Mic}
              disabled={!online}
              onPress={() =>
                router.push({
                  pathname: "/meeting",
                  params: { mode: "record", id },
                })
              }
              style={{ flex: 1 }}
            />
          </View>
          <Problem error={join.error} />
          {!!m.join_url && (
            <Row
              title="Send the link"
              detail="Review the message before sending"
              icon={Send}
              onPress={
                online && !submit.isPending ? () => change("share") : undefined
              }
            />
          )}
          {m.location || m.agenda ? (
            <Card>
              {!!m.location && <Label selectable>{m.location}</Label>}
              {!!m.agenda && (
                <Label selectable tone="secondary">
                  {m.agenda}
                </Label>
              )}
            </Card>
          ) : null}
          <Brief meeting={m} />
          <Notes
            meeting={m}
            record={detail.data?.recording}
            ask={(text) => {
              setPanel("ask");
              setText(text);
            }}
          />
          {(!!m.organizer || !!m.attendees.length) && (
            <Section title="Guests">
              <Card>
                {!!m.organizer && (
                  <Row title={m.organizer} detail="Organizer" />
                )}
                {m.attendees
                  .filter((a) => a !== m.organizer)
                  .map((a, i) => (
                    <Label key={i} selectable>
                      {a}
                    </Label>
                  ))}
              </Card>
            </Section>
          )}
          {!m.off_calendar && (
            <Row
              title="Edit meeting"
              icon={Pencil}
              detail="Ask Atlas to change this calendar event"
              onPress={
                online && !submit.isPending ? () => change("edit") : undefined
              }
            />
          )}
          <Problem error={history.error} retry={() => void history.refetch()} />
          {history.data?.asks.map((ask, index) => (
            <Card key={index}>
              <Label strong>{ask.question}</Label>
              <Label selectable>{ask.answer}</Label>
            </Card>
          ))}
          {!!submit.data &&
            history.data?.asks.at(-1)?.answer !== submit.data && (
              <Card>
                <Label selectable>{submit.data}</Label>
              </Card>
            )}
          {!!history.data?.session_id && (
            <Button
              title="Open meeting chat"
              onPress={() =>
                router.push({
                  pathname: "/chat",
                  params: { id: history.data?.session_id ?? "" },
                })
              }
            />
          )}
        </>
      )}
    </Page>
  );
}

function Brief({ meeting: m }: { meeting: Meeting }) {
  const { engine, online } = useAtlas();
  const queries = useQueryClient();
  const make = useMutation({
    mutationFn: () =>
      engine
        .once("brief.generate", { kind: "pre", meeting_id: m.id })
        .then(answerOf),
    onSuccess: () => queries.invalidateQueries({ queryKey: ["calendar"] }),
  });
  const id = m.brief_id || make.data?.document_id;
  const read = useQuery({
    queryKey: ["calendar", "brief", id],
    enabled: online && !!id,
    queryFn: () => engine.request("document.get", { id: id! }),
  });
  if (
    m.off_calendar ||
    (!id &&
      m.brief_state === "absent" &&
      (!m.briefs_enabled || m.declined || Date.parse(m.end) < Date.now()))
  )
    return null;
  if (make.isPending || m.brief_state === "drafting")
    return <Capsule title="Preparing your brief" />;
  return (
    <Section title="Meeting brief">
      {id ? (
        <Card>
          {read.isLoading && <ActivityIndicator />}
          {read.isSuccess && (
            <Label selectable>
              {read.data?.document?.body ||
                "This brief is no longer available."}
            </Label>
          )}
          <Problem error={read.error} retry={() => void read.refetch()} />
        </Card>
      ) : (
        <Button
          title={m.brief_state === "failed" ? "Retry brief" : "Prepare brief"}
          onPress={() => make.mutate()}
          disabled={!online}
        />
      )}
      <Problem error={make.error} />
    </Section>
  );
}
