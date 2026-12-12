import { useState } from "react";
import { Platform, Share, View } from "react-native";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { Link2, Share2 } from "lucide-react-native";
import type {
  ArtifactView,
  ShareView,
  ShareListResult,
} from "../../../desktop/src/contract/generated";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { exportFile } from "../export-file";
import { Button, Card, Field, Label, Problem, Section } from "../ui";
import { Filters, Load } from "../collections";
import {
  createParams,
  durations,
  sharingState,
  linkToSend,
  type Access,
} from "./model";

export function ShareViaAtlas({ id }: { id: string }) {
  const { online } = useAtlas();
  return (
    <Button
      icon={Link2}
      title="Share via Atlas"
      disabled={!online}
      onPress={() =>
        router.push({ pathname: "/file", params: { id, mode: "share" } })
      }
    />
  );
}

type Change = { create: Access } | { revoke: string };
export function Sharing({ file }: { file: ArtifactView }) {
  const { online, engine } = useAtlas();
  const client = useQueryClient();
  const key = ["shares", file.id];
  const [mode, choose] = useState<Access["kind"]>("people");
  const [text, edit] = useState("");
  const [days, select] = useState(7);
  const [remove, ask] = useState("");
  const [notice, announce] = useState("");
  const list = useQuery({
    queryKey: key,
    enabled: online,
    staleTime: 0,
    gcTime: 0,
    queryFn: () => engine.request("share.list", { file_id: file.id }),
  });
  const change = useMutation({
    gcTime: 0,
    mutationFn: async (action: Change) => {
      if ("create" in action) {
        const params = createParams(file.id, action.create);
        return answerOf(await engine.once("share.create", params)).share;
      }
      return answerOf(await engine.once("share.revoke", { id: action.revoke }))
        .revoked;
    },
    onMutate: () => announce(""),
    onSuccess: (result, action) => {
      if (typeof result === "object") {
        edit("");
        announce("Link created. Send it when you’re ready.");
        client.setQueryData<ShareListResult>(key, (old) =>
          old
            ? {
                ...old,
                shares: [
                  result,
                  ...old.shares.filter((s) => s.id !== result.id),
                ],
              }
            : old,
        );
      } else if ("revoke" in action) {
        ask("");
        announce(
          result
            ? "Link revoked. It no longer opens."
            : "That link was already closed.",
        );
        client.setQueryData<ShareListResult>(key, (old) =>
          old
            ? {
                ...old,
                shares: old.shares.filter((s) => s.id !== action.revoke),
              }
            : old,
        );
      }
      void client.invalidateQueries({ queryKey: ["shares"] });
    },
  });
  const download = useMutation({ mutationFn: () => exportFile(engine, file) });
  const state = sharingState(online, list.data);
  const locked = state !== "available" || change.isPending || !!list.error;
  const open = list.data?.shares ?? [];
  return (
    <>
      <Label strong size={22}>
        {file.name}
      </Label>
      <Load read={list} />
      {state === "offline" && (
        <Label>Reconnect to check or change who can open this file.</Label>
      )}
      {state === "unavailable" && (
        <Card>
          <Label strong>Share a copy instead</Label>
          <Label>
            Links need Atlas to be reachable from the internet. This server
            doesn’t offer links.
          </Label>
          <Button
            primary
            title="Share or save to Files"
            icon={Share2}
            busy={download.isPending}
            onPress={() => download.mutate()}
          />
          <Problem error={download.error} />
        </Card>
      )}
      {state === "available" && (
        <>
          {file.kind === "canvas" && (
            <Label tone="secondary">
              Links always open the latest version of this Canvas.
            </Label>
          )}
          <Card>
            <Filters
              items={{ people: "Named people", link: "Anyone" }}
              current={mode}
              onSelect={(next) => {
                if (change.isPending) return;
                choose(next);
                announce("");
                change.reset();
              }}
            />
            {mode === "people" ? (
              <>
                <Label size={15} tone="secondary">
                  Only these people can open the link. They’ll need to sign in.
                  Separate email addresses with commas.
                </Label>
                <Field
                  accessibilityLabel="Email addresses"
                  value={text}
                  placeholder="Email addresses"
                  autoCapitalize="none"
                  autoCorrect={false}
                  keyboardType="email-address"
                  editable={!locked}
                  onChangeText={(value) => {
                    edit(value);
                    announce("");
                    change.reset();
                  }}
                />
              </>
            ) : (
              <>
                <Label size={15} tone="secondary">
                  Anyone with the link can open this file until it expires.
                  Choose how long it lasts.
                </Label>
                <View style={{ flexDirection: "row", gap: 6 }}>
                  {durations.map((n) => (
                    <Button
                      key={n}
                      title={n === 1 ? "1 day" : n + " days"}
                      style={{ flex: 1, paddingHorizontal: 6 }}
                      primary={days === n}
                      disabled={locked}
                      onPress={() => {
                        select(n);
                        announce("");
                      }}
                    />
                  ))}
                </View>
              </>
            )}
            <Button
              primary
              title={
                mode === "people"
                  ? "Create private link"
                  : "Create expiring link"
              }
              disabled={
                locked ||
                open.some((s) => s.id === remove) ||
                (mode === "people" && !text.trim())
              }
              busy={
                change.isPending &&
                !!change.variables &&
                "create" in change.variables
              }
              onPress={() =>
                change.mutate({
                  create:
                    mode === "people"
                      ? { kind: mode, text }
                      : { kind: mode, days },
                })
              }
            />
          </Card>
          <Problem error={change.error} />
          {!!notice && <Label accessibilityRole="alert">{notice}</Label>}
          <Section title="Active links">
            {!open.length && !list.error && (
              <Label tone="muted">Only you can open it.</Label>
            )}
            {open.map((s) => (
              <Active
                key={s.id}
                share={s}
                locked={locked}
                confirming={remove === s.id}
                ask={() => {
                  announce("");
                  ask(remove === s.id ? "" : s.id);
                }}
                revoke={() => change.mutate({ revoke: s.id })}
              />
            ))}
          </Section>
        </>
      )}
    </>
  );
}

function Active({
  share,
  locked,
  confirming,
  ask,
  revoke,
}: {
  share: ShareView;
  locked: boolean;
  confirming: boolean;
  ask: () => void;
  revoke: () => void;
}) {
  const send = useMutation({
    mutationFn: async () => {
      const url = linkToSend(share.url);
      if (Platform.OS === "web") {
        if (!navigator.clipboard)
          throw new Error("Open Atlas in a secure browser to copy links.");
        return navigator.clipboard.writeText(url);
      }
      await Share.share({ url });
    },
  });
  return (
    <Card>
      <Label strong>
        {share.kind === "people"
          ? share.people.join(", ")
          : "Anyone with the link"}
      </Label>
      <Label tone="muted" size={14}>
        {share.expires_at
          ? "Ends " +
            new Date(share.expires_at * 1000).toLocaleString(undefined, {
              month: "short",
              day: "numeric",
              hour: "numeric",
              minute: "2-digit",
            })
          : "Until you revoke it"}
      </Label>
      <Problem error={send.error} />
      {send.isSuccess && Platform.OS === "web" && <Label>Link copied.</Label>}
      {confirming && (
        <Label>Revoke this link? It will stop working immediately.</Label>
      )}
      <View style={{ flexDirection: "row", gap: 8 }}>
        {confirming ? (
          <Button
            title="Cancel"
            style={{ flex: 1 }}
            disabled={locked}
            onPress={ask}
          />
        ) : (
          <Button
            title={Platform.OS === "web" ? "Copy link" : "Share link"}
            style={{ flex: 1 }}
            icon={Share2}
            disabled={locked}
            busy={send.isPending}
            onPress={() => send.mutate()}
          />
        )}
        <Button
          destructive
          style={{ flex: 1 }}
          title={confirming ? "Revoke link" : "Revoke"}
          disabled={locked || send.isPending}
          onPress={confirming ? revoke : ask}
        />
      </View>
    </Card>
  );
}
