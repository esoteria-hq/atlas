import { useState } from "react";
import { Share, View } from "react-native";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { Send } from "lucide-react-native";
import type {
  Meeting,
  Recording,
  MeetingPromise,
  WriteUpVerdict,
} from "../../../desktop/src/contract/generated";
import { answerOf } from "../engine";
import { useAtlas } from "../runtime";
import {
  Button,
  Card,
  Capsule,
  Field,
  Label,
  Problem,
  Row,
  Section,
} from "../ui";
import { meetingRoute } from "./time";
import { elapsed, findTurns } from "./transcript";

function FollowUp({
  item,
  recording,
}: {
  item: MeetingPromise;
  recording: string;
}) {
  const { engine, online } = useAtlas();
  const [details, set] = useState("");
  const q = useQueryClient();
  const file = useMutation({
    mutationFn: async () => {
      const result = await engine
        .once("write_up.tell", {
          recording_id: recording,
          index: item.index,
          answer: details.trim() || "Go ahead.",
        })
        .then(answerOf);
      if (result.status === "busy")
        throw new Error("Atlas is still working. Try again shortly.");
      return result;
    },
    onSuccess: (r) => {
      void q.invalidateQueries({ queryKey: ["calendar"] });
      if (r.session_id)
        router.push({ pathname: "/chat", params: { id: r.session_id } });
    },
  });
  return (
    <Card>
      <Label strong>{item.task}</Label>
      <Label size={14} tone="muted">
        {[
          item.whose === "user" ? "You" : item.who || "Owner unclear",
          item.due,
          item.condition,
          item.filed,
        ]
          .filter(Boolean)
          .join(" · ")}
      </Label>
      {!!item.quote && (
        <Label selectable tone="secondary">
          “{item.quote}”
        </Label>
      )}
      {item.whose === "user" &&
        item.doer === "atlas" &&
        item.filed !== "done" && (
          <>
            {!!item.needs && !item.filed && (
              <>
                <Label>{item.needs}</Label>
                <Field
                  accessibilityLabel="Details for Atlas"
                  placeholder="Tell Atlas"
                  value={details}
                  onChangeText={set}
                />
              </>
            )}
            <Button
              title={item.filed ? "Open task" : "Ask Atlas to do it"}
              disabled={
                !online || (!!item.needs && !item.filed && !details.trim())
              }
              busy={file.isPending}
              onPress={() => file.mutate()}
            />
          </>
        )}
      <Problem error={file.error} />
    </Card>
  );
}

export function Notes({
  meeting: m,
  record: r,
  ask,
}: {
  meeting: Meeting;
  record?: Recording | null;
  ask: (text: string) => void;
}) {
  const { engine, online } = useAtlas();
  const q = useQueryClient();
  const [transcript, open] = useState(false);
  const [search, find] = useState("");
  const [limit, more] = useState(40);
  const [speaker, rename] = useState("");
  const [title, name] = useState("");
  const [note, feedback] = useState("");
  const [value, type] = useState("");
  const w = r?.write_up;
  const read = useQuery({
    queryKey: ["calendar", "write-up", m.write_up_id],
    enabled: !!m.write_up_id && !w && online,
    queryFn: () => engine.request("document.get", { id: m.write_up_id! }),
  });
  const update = useMutation({
    mutationFn: async (
      action:
        | "speaker"
        | "retry"
        | "title"
        | "rewrite"
        | "undo"
        | "share"
        | WriteUpVerdict,
    ) => {
      if (!r) return;
      const args = { recording_id: r.id };
      switch (action) {
        case "speaker":
          await engine
            .once("transcript.rename-speaker", {
              ...args,
              from_name: speaker,
              to_name: value.trim(),
            })
            .then(answerOf);
          rename("");
          type("");
          break;
        case "retry":
          await engine.once("recording.retry", args).then(answerOf);
          break;
        case "title": {
          const result = await engine
            .once("recording.rename", { ...args, title: title.trim() })
            .then(answerOf);
          name("");
          if (result.meeting && result.meeting.id !== m.id)
            router.replace(meetingRoute(result.meeting));
          break;
        }
        case "rewrite":
          await engine.once("write_up.rewrite", args).then(answerOf);
          break;
        case "undo":
          await engine.once("write_up.undo_rewrite", args).then(answerOf);
          break;
        case "share": {
          const result = await engine.request("transcript.download", args);
          await Share.share({ title: result.name, message: result.text });
          break;
        }
        default:
          await engine
            .once("write_up.rate", {
              ...args,
              verdict: w?.verdict === action && !note.trim() ? null : action,
              note: note.trim() || null,
            })
            .then(answerOf);
          feedback("");
      }
    },
    onSuccess: () => q.invalidateQueries({ queryKey: ["calendar"] }),
  });
  const locked = update.isPending || !online;
  const turns = r && transcript ? findTurns(r.turns, search) : [];
  if (!r && !m.write_up_id && m.write_up_state === "absent") return null;
  return (
    <>
      {r && m.off_calendar && (
        <Section title="Recording name">
          <Field
            accessibilityLabel="Recording name"
            placeholder={r.title}
            value={title}
            onChangeText={name}
            maxLength={120}
          />
          {!!title.trim() && (
            <Button
              title="Rename recording"
              disabled={locked}
              onPress={() => update.mutate("title")}
            />
          )}
        </Section>
      )}
      <Problem error={update.error} />
      {r && (r.state === "pending" || r.state === "transcribing") && (
        <Capsule
          title={
            r.state === "pending"
              ? "Waiting for audio"
              : "Transcribing recording"
          }
        />
      )}
      {r?.state === "failed" && (
        <Card>
          <Label tone="error">{r.problem || "Transcription failed."}</Label>
          <Button
            title="Retry transcription"
            disabled={locked}
            onPress={() => update.mutate("retry")}
          />
        </Card>
      )}
      {!!r?.skipped && (
        <Label tone="muted">Atlas didn’t hear speech in this recording.</Label>
      )}
      {m.write_up_state === "drafting" && (
        <Capsule title="Writing up this meeting" />
      )}
      {read.error && (
        <Problem error={read.error} retry={() => void read.refetch()} />
      )}
      {!!read.data?.document && (
        <Section title="Write-up">
          <Label selectable>{read.data.document.body}</Label>
        </Section>
      )}
      {w && (
        <>
          <Section title="Write-up">
            <Label selectable>{w.summary}</Label>
          </Section>
          {!!w.decisions.length && (
            <Section title="Decisions">
              {w.decisions.map((d, i) => (
                <Label key={i} selectable>
                  • {d}
                </Label>
              ))}
            </Section>
          )}
          {!!w.promises.length && (
            <Section title="Follow-ups">
              {w.promises.map((p) => (
                <FollowUp key={p.index} item={p} recording={r!.id} />
              ))}
            </Section>
          )}
          {!!w.risks.length && (
            <Section title="Open questions">
              {w.risks.map((risk, i) => (
                <Card key={i}>
                  <Label>{risk.text}</Label>
                  <Label tone="muted" size={14}>
                    {risk.basis === "inferred"
                      ? "Atlas’s reading"
                      : risk.quote || "Raised in the meeting"}
                  </Label>
                </Card>
              ))}
            </Section>
          )}
          {w.moments?.map((question) => (
            <Row
              key={question}
              title={question}
              onPress={() => ask(question)}
            />
          ))}
          <Section title="Was this useful?">
            <Field
              value={note}
              onChangeText={feedback}
              maxLength={2000}
              placeholder="Feedback (optional)"
              accessibilityLabel="Feedback"
            />
            <View style={{ flexDirection: "row", gap: 8 }}>
              {(["up", "down"] as const).map((v) => (
                <Button
                  key={v}
                  title={v === "up" ? "Good" : "Not good"}
                  primary={w.verdict === v}
                  style={{ flex: 1 }}
                  disabled={locked}
                  onPress={() => update.mutate(v)}
                />
              ))}
            </View>
          </Section>
        </>
      )}
      {r?.state === "ready" && !r.skipped && (
        <>
          {m.write_up_state !== "drafting" && m.briefs_enabled && (
            <Button
              title={
                w?.rewritten
                  ? "Undo rewrite"
                  : m.write_up_id
                    ? "Rewrite the write-up"
                    : "Write up this meeting"
              }
              disabled={locked}
              onPress={() => update.mutate(w?.rewritten ? "undo" : "rewrite")}
            />
          )}
          <Button
            title={transcript ? "Hide transcript" : "Transcript"}
            onPress={() => open(!transcript)}
          />
          {transcript && (
            <Section title="Transcript">
              {(!!r.capture_loss_ms || !!r.stalled_ms || r.mic_silent) && (
                <Label tone="error">
                  Audio was missing from part of the recording.
                </Label>
              )}
              <Button
                title="Share transcript"
                icon={Send}
                disabled={locked}
                onPress={() => update.mutate("share")}
              />
              <Field
                value={search}
                onChangeText={(s) => {
                  find(s);
                  more(40);
                }}
                placeholder="Search transcript"
                accessibilityLabel="Search transcript"
              />
              {!!speaker && (
                <Card>
                  <Label>Rename {speaker} throughout the transcript</Label>
                  <Field
                    value={value}
                    onChangeText={type}
                    accessibilityLabel="Speaker name"
                    placeholder="Speaker name"
                  />
                  <Button
                    title="Save name"
                    disabled={locked || !value.trim()}
                    onPress={() => update.mutate("speaker")}
                  />
                  <Button title="Cancel" onPress={() => rename("")} />
                </Card>
              )}
              {!turns.length && <Label tone="muted">No matching lines.</Label>}
              {turns.slice(0, limit).map((t, index) => (
                <View key={index}>
                  <Row
                    title={t.speaker || "Speaker"}
                    detail={elapsed(t.at_sec)}
                    onPress={
                      t.speaker
                        ? () => {
                            rename(t.speaker);
                            type(t.speaker);
                          }
                        : undefined
                    }
                  />
                  <Label selectable>{t.text}</Label>
                </View>
              ))}
              {turns.length > limit && (
                <Button title="Show more" onPress={() => more(limit + 40)} />
              )}
            </Section>
          )}
        </>
      )}
    </>
  );
}
