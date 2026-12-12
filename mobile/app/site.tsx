import { useState } from "react";
import { Linking, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  FileText,
  ExternalLink,
  MessageSquare,
  Square,
} from "lucide-react-native";
import type {
  CodingJobCard,
  CodingJobReplyMode,
} from "../../desktop/src/contract/generated";
import { answerOf } from "../src/engine";
import { useAtlas } from "../src/runtime";
import { when } from "../src/library";
import { Filters, Load } from "../src/collections";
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
import { active, stateOf, useProjects, jobKey } from "../src/make/jobs";

export default function Site() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { read, sites } = useProjects();
  const project = sites.find(
    (p) => p.name === id || p.changes.some((c) => c.id === id),
  );
  const [selected, set] = useState(id);
  if (!project)
    return (
      <Page back title="Sites and apps">
        <Load read={read} />
        {read.data && <Label>This project is no longer available.</Label>}
      </Page>
    );
  const current =
    project.changes.find((j) => j.id === selected) ?? project.changes[0];
  return (
    <Page
      back
      title={project.name}
      refresh={() => void read.refetch()}
      refreshing={read.isRefetching}
      footer={
        <Button
          title="Open chat"
          icon={MessageSquare}
          onPress={() =>
            router.push({
              pathname: "/chat",
              params: { id: current.session_id },
            })
          }
        />
      }
    >
      <Problem error={read.error} retry={() => void read.refetch()} />
      <Change key={current.id} job={current} />
      <Section title="Change history">
        {project.changes.map((j) => (
          <Row
            key={j.id}
            title={j.title}
            detail={
              (j.id === current.id ? "Viewing · " : "") +
              stateOf(j) +
              " · " +
              when(j.started_at)
            }
            onPress={j.id === current.id ? undefined : () => set(j.id)}
          />
        ))}
      </Section>
    </Page>
  );
}

function Change({ job }: { job: CodingJobCard }) {
  const { online, engine, cache } = useAtlas();
  const client = useQueryClient();
  const job_id = job.id;
  const [diff, show] = useState(false);
  const [stop, confirm] = useState(false);
  const [mode, choose] = useState<CodingJobReplyMode>("steer");
  const [text, change] = useState(() => cache.get("site." + job_id) ?? "");
  const running = active(job);
  const work = useQuery({
    queryKey: [...jobKey, job_id, "work"],
    enabled: online,
    queryFn: () => engine.request("coding_job.work", { job_id }),
    refetchInterval: running ? 7000 : false,
  });
  const patch = useQuery({
    queryKey: [...jobKey, job_id, "diff"],
    enabled: online && diff,
    queryFn: () => engine.request("coding_job.diff", { job_id }),
  });
  const act = useMutation({
    mutationFn: async (action: "stop" | "reply") => {
      if (action === "stop")
        answerOf(await engine.once("coding_job.stop", { job_id }));
      else {
        answerOf(
          await engine.once("coding_job.reply", {
            job_id,
            text: text.trim(),
            mode: running ? mode : "steer",
          }),
        );
        cache.set("site." + job_id, null);
        change("");
      }
      confirm(false);
    },
    onSettled: () => client.invalidateQueries({ queryKey: jobKey }),
  });
  const open = useMutation({
    mutationFn: async (url: string) => Linking.openURL(url),
  });
  const pr = job.pull_request;
  const changeCount = job.changes?.files;
  const summary = work.data?.summary;
  const busy = act.isPending;
  return (
    <>
      <Label strong size={22}>
        {job.title}
      </Label>
      <Capsule title={stateOf(job)}>
        <Card>
          {!!summary && <Label selectable>{summary}</Label>}
          {!!job.error && <Label tone="error">{job.error}</Label>}
          <Label size={14} tone="muted">
            {job.agent} · {job.computer || "Cloud computer"}
          </Label>
          {!!job.branch && <Label selectable>{job.branch}</Label>}
          {changeCount !== undefined && (
            <Label size={14} tone="muted">
              {changeCount} files changed · +{job.changes?.added} −
              {job.changes?.removed}
            </Label>
          )}
          <Load read={work} />
          {!!work.data?.unavailable && !summary && (
            <Label tone="muted">{work.data.unavailable}</Label>
          )}
          {pr && /^https:\/\//i.test(pr.url) && (
            <Button
              primary
              title={
                pr.state === "draft" || pr.state === "open"
                  ? "Review pull request"
                  : "View pull request"
              }
              icon={ExternalLink}
              onPress={() => open.mutate(pr.url)}
            />
          )}
          <Problem error={open.error} />
          {job.artifacts?.map((a) => (
            <Row
              icon={FileText}
              key={a.path}
              title={a.name}
              detail={a.file_id ? undefined : "On the project computer"}
              onPress={
                a.file_id
                  ? () =>
                      router.push({
                        pathname: "/file",
                        params: { id: a.file_id! },
                      })
                  : undefined
              }
            />
          ))}
          <Button
            title={diff ? "Hide changes" : "View changes"}
            disabled={!online}
            onPress={() => show(!diff)}
          />
          {diff && (
            <>
              <Load read={patch} />
              {patch.data?.files?.map((f) => (
                <Label selectable size={14} key={f.path}>
                  {f.path}
                </Label>
              ))}
              {patch.data && (
                <Label selectable size={13}>
                  {patch.data.patch ||
                    patch.data.unavailable ||
                    "No changes recorded."}
                </Label>
              )}
              {patch.data?.truncated && (
                <Label tone="muted">Only part of this change is shown.</Label>
              )}
            </>
          )}
        </Card>
      </Capsule>
      <Problem error={act.error} />
      {running &&
        (stop ? (
          <Card>
            <Label strong>Stop this change?</Label>
            <Label>Any files already changed may remain on the computer.</Label>
            <Button
              title="Keep working"
              disabled={busy}
              onPress={() => confirm(false)}
            />
            <Button
              title="Stop change"
              destructive
              busy={busy}
              disabled={!online}
              onPress={() => act.mutate("stop")}
            />
          </Card>
        ) : (
          <Button
            title="Stop"
            icon={Square}
            disabled={busy || !online}
            onPress={() => confirm(true)}
          />
        ))}
      {!stop && (
        <Section title="Ask for a change">
          <Field
            placeholder="Say what to change"
            accessibilityLabel="Say what to change"
            multiline
            maxLength={20000}
            value={text}
            editable={!busy}
            onChangeText={(value) => {
              change(value);
              cache.set("site." + job_id, value || null);
            }}
          />
          {running && (
            <Filters
              items={{
                steer: "Guide now",
                queue: "Queue",
                interrupt: "Interrupt",
              }}
              current={mode}
              onSelect={choose}
            />
          )}
          {running && mode === "interrupt" && (
            <Label tone="muted">Sending interrupts the current step.</Label>
          )}
          <View>
            <Button
              primary
              title="Send request"
              disabled={!online || !text.trim()}
              busy={busy}
              onPress={() => act.mutate("reply")}
            />
          </View>
        </Section>
      )}
    </>
  );
}
