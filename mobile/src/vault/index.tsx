import { useCovered } from "../privacy";
import { useEffect, useState } from "react";
import {
  ActivityIndicator,
  AppState,
  Modal,
  Pressable,
  View,
} from "react-native";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDownToLine,
  FileUp,
  KeyRound,
  Lock,
  Plus,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  User,
} from "lucide-react-native";
import type {
  VaultEntry,
  VaultKind,
  VaultStatusResult,
} from "../../../desktop/src/contract/generated";
import { useAtlas } from "../runtime";
import { useColors } from "../theme";
import { Button, Card, Field, Label, Page, Row, Section } from "../ui";
import { sources, subtitle, titleOf } from "./model";
import { Entry, Secret } from "./editor";
import { EditPage } from "./controls";
import { Backup, ImportLogins } from "./transfers";

type Tab = VaultKind | "secret";
type Panel =
  | { type: "entry"; kind: VaultKind; entry?: VaultEntry }
  | { type: "secret"; name?: string }
  | { type: "key" | "export" | "restore" | "csv" };

function KeyInfo({
  status,
  close,
  open,
}: {
  status: VaultStatusResult;
  close: () => void;
  open: (panel: Panel) => void;
}) {
  const { profile } = useAtlas();
  return (
    <EditPage title="Vault key" close={close} busy={false} problem="">
      <Label strong>{profile.name}</Label>
      <Label tone="secondary">
        Your Vault key stays on the computer running Atlas.
      </Label>
      <Card style={{ gap: 0 }}>
        <Row title="Source" detail={sources[status.source]} />
        {status.key_fingerprint && (
          <Row title="Key ID" detail={status.key_fingerprint} />
        )}
        <Row
          title="Entries"
          detail={
            status.available
              ? status.unreadable_entries
                ? `${status.unreadable_entries} unreadable`
                : "All readable"
              : "Key unavailable"
          }
        />
        {status.sealed_files !== undefined && (
          <Row title="Sealed files" detail={String(status.sealed_files)} />
        )}
      </Card>
      {(!status.available || !!status.unreadable_entries) && (
        <Label tone="error">
          Check your original key on the computer running Atlas. Return to Vault
          and pull down to check again.
        </Label>
      )}
      {status.backup_command && (
        <Section title="Back up your key">
          <Label tone="muted" size={14}>
            Run this command on the computer running Atlas.
          </Label>
          <Card>
            <Label selectable size={14}>
              {status.backup_command}
            </Label>
          </Card>
        </Section>
      )}
      {status.available && (
        <Section title="Encrypted backup">
          <Row
            icon={ArrowDownToLine}
            title="Export backup"
            detail="Save logins and contacts"
            onPress={() => open({ type: "export" })}
          />
          <Row
            icon={RotateCcw}
            title="Restore backup"
            detail="Skip existing entries"
            onPress={() => open({ type: "restore" })}
          />
        </Section>
      )}
    </EditPage>
  );
}

function Vault() {
  const covered = useCovered();
  const { engine, profile } = useAtlas();
  const c = useColors();
  const client = useQueryClient();
  const [tab, select] = useState<Tab>("login");
  const [text, search] = useState("");
  const [notice, tell] = useState("");
  const [panel, open] = useState<Panel>();
  const close = () => open(undefined);
  const refresh = () => void client.invalidateQueries({ queryKey: ["vault"] });
  const done = (message: string) => {
    refresh();
    close();
    search("");
    tell(message);
  };
  const controls = { done, close };
  const key = useQuery({
    queryKey: ["vault", "status"],
    queryFn: () => engine.request("vault.status", {}),
    gcTime: 0,
  });
  const status = key.data;
  const ready = !!status?.available;
  const list = useQuery({
    queryKey: ["vault", "entries"],
    queryFn: () => engine.request("vault.list", {}),
    gcTime: 0,
    enabled: ready,
  });
  const secrets = useQuery({
    queryKey: ["vault", "secrets"],
    queryFn: () => engine.request("secret.list", {}),
    gcTime: 0,
    enabled: ready && profile.kind === "cloud" && tab === "secret",
  });
  const entries = list.data?.entries ?? [];
  const names = secrets.data?.secrets.map((s) => s.name) ?? [];
  const q = text.trim().toLowerCase();
  const rows = entries.filter(
    (e) =>
      e.kind === tab &&
      (!q ||
        (!e.unreadable &&
          [
            titleOf(e),
            e.login?.username,
            ...(e.login?.sites ?? []),
            e.contact?.name,
            e.contact?.label,
            ...(e.contact?.emails ?? []),
            ...(e.contact?.phones ?? []),
            ...(e.contact?.addresses ?? []),
          ]
            .join(" ")
            .toLowerCase()
            .includes(q))),
  );
  const commands = names.filter((name) => name.toLowerCase().includes(q));
  const healthy = ready && !status?.unreadable_entries;
  const labels = { login: "Logins", contact: "Details", secret: "Secrets" };
  const tabs: Tab[] =
    profile.kind === "cloud"
      ? ["login", "contact", "secret"]
      : ["login", "contact"];
  const active = tab === "secret" ? secrets : list;
  const add = () =>
    open(tab === "secret" ? { type: "secret" } : { type: "entry", kind: tab });
  const empty = tab === "secret" ? !commands.length : !rows.length;
  return (
    <Page
      back
      title="Vault"
      refresh={refresh}
      refreshing={active.isRefetching || key.isRefetching}
    >
      <View
        style={{
          flexDirection: "row",
          padding: 3,
          borderRadius: 24,
          backgroundColor: c.fill,
        }}
      >
        {tabs.map((t) => (
          <Pressable
            accessibilityRole="tab"
            accessibilityState={{ selected: t === tab }}
            key={t}
            onPress={() => {
              select(t);
              search("");
              tell("");
            }}
            style={{
              flex: 1,
              borderRadius: 22,
              minHeight: 44,
              backgroundColor: tab === t ? c.bg : undefined,
              justifyContent: "center",
              alignItems: "center",
            }}
          >
            <Label
              strong={t === tab}
              size={15}
              tone={t === tab ? "ink" : "secondary"}
            >
              {labels[t]}
            </Label>
          </Pressable>
        ))}
      </View>
      {!!notice && (
        <Label accessibilityLiveRegion="polite" size={15}>
          {notice}
        </Label>
      )}
      {key.isError || (ready && active.isError) ? (
        <Card>
          <Label tone="error">
            Couldn’t load Vault. Check the connection to Atlas.
          </Label>
          <Button title="Try again" onPress={refresh} />
        </Card>
      ) : key.isPending || (ready && active.isPending) ? (
        <ActivityIndicator color={c.muted} />
      ) : !ready ? (
        <Label>Check the Vault key on the computer running Atlas.</Label>
      ) : (
        <>
          <Field
            accessibilityLabel="Search Vault"
            placeholder="Search Vault"
            autoCapitalize="none"
            autoCorrect={false}
            value={text}
            clearButtonMode="while-editing"
            onChangeText={search}
          />
          <Section
            title={
              tab === "secret"
                ? "Secrets for commands"
                : tab === "contact"
                  ? "Addresses, phones and people"
                  : "Saved logins"
            }
          >
            {tab === "secret" && (
              <Label size={15} tone="muted">
                Commands on your cloud computer can use these keys by name.
                Saved values stay hidden.
              </Label>
            )}
            <Card style={{ gap: 0 }}>
              {empty ? (
                <Label tone="muted" size={15}>
                  {q ? "No matches." : "Nothing saved yet."}
                </Label>
              ) : tab === "secret" ? (
                commands.map((name) => (
                  <Row
                    key={name}
                    title={name}
                    icon={KeyRound}
                    detail="Replace or delete"
                    onPress={() => open({ type: "secret", name })}
                  />
                ))
              ) : (
                rows.map((e) => (
                  <Row
                    key={e.id}
                    title={titleOf(e)}
                    icon={e.unreadable ? ShieldAlert : e.login ? Lock : User}
                    detail={subtitle(e)}
                    onPress={() =>
                      open({ type: "entry", kind: e.kind, entry: e })
                    }
                  />
                ))
              )}
            </Card>
            <Button
              primary
              icon={Plus}
              title={
                tab === "secret"
                  ? "Add a secret"
                  : tab === "login"
                    ? "Add a login"
                    : "Add an entry"
              }
              onPress={add}
            />
          </Section>
          {tab === "login" && (
            <Row
              icon={FileUp}
              title="Import from CSV"
              detail="Bring logins from a password manager"
              onPress={() => open({ type: "csv" })}
            />
          )}
        </>
      )}
      {status && (
        <Section title="Security">
          <Card style={{ paddingVertical: 6 }}>
            <Row
              icon={healthy ? ShieldCheck : ShieldAlert}
              title={healthy ? "Vault key · Unlocked" : "Vault needs attention"}
              detail={
                sources[status.source] + (ready ? " · Encrypted backups" : "")
              }
              onPress={() => open({ type: "key" })}
            />
          </Card>
        </Section>
      )}
      {panel && (
        <Modal visible animationType="slide" onRequestClose={close}>
          <View style={{ flex: 1, backgroundColor: c.bg }}>
            <View
              accessibilityElementsHidden={covered}
              pointerEvents={covered ? "none" : "auto"}
              style={{ flex: 1, opacity: covered ? 0 : 1 }}
            >
              {panel.type === "key" && status ? (
                <KeyInfo status={status} close={close} open={open} />
              ) : !ready ? (
                <EditPage title="Vault" busy={false} close={close} problem="">
                  <Label>Check your original key to continue.</Label>
                </EditPage>
              ) : panel.type === "entry" ? (
                <Entry {...controls} entry={panel.entry} kind={panel.kind} />
              ) : panel.type === "secret" ? (
                <Secret {...controls} name={panel.name} names={names} />
              ) : panel.type === "csv" ? (
                <ImportLogins {...controls} entries={entries} />
              ) : (
                <Backup {...controls} restore={panel.type === "restore"} />
              )}
            </View>
          </View>
        </Modal>
      )}
    </Page>
  );
}

export default function VaultScreen() {
  const { online } = useAtlas();
  const [foreground, set] = useState(AppState.currentState !== "background");
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) =>
      set(state !== "background"),
    );
    return () => sub.remove();
  }, []);
  return online && foreground ? (
    <Vault />
  ) : (
    <Page back title="Vault">
      <Label>Connect to Atlas to open Vault.</Label>
    </Page>
  );
}
