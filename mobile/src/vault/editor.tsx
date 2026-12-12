import { useEffect, useState } from "react";
import { AppState } from "react-native";
import { getRandomValues } from "expo-crypto";
import { Clock, Globe, KeyRound, Lock, User } from "lucide-react-native";
import type {
  VaultEntry,
  VaultKind,
} from "../../../desktop/src/contract/generated";
import { Button, Card, Label, Row, Section } from "../ui";
import { EditPage, Input, Remove, useCommand, type Controls } from "./controls";
import {
  contact,
  draftOf,
  generate,
  loginChange,
  secondsLeft,
  secretAdvice,
  subtitle,
  titleOf,
  type Draft,
} from "./model";

function Code({ id }: { id: string }) {
  const { engine, busy, problem, run } = useCommand();
  const [shown, show] = useState<{ code: string; expires: number }>();
  const [now, tick] = useState(Date.now);
  const remaining = shown ? secondsLeft(shown.expires, now) : 0;
  useEffect(() => {
    if (!shown) return;
    const timer = setInterval(() => {
      const now = Date.now();
      if (now >= shown.expires) show(undefined);
      tick(now);
    }, 250);
    const sub = AppState.addEventListener("change", (state) => {
      if (state !== "active") show(undefined);
    });
    return () => {
      clearInterval(timer);
      sub.remove();
    };
  }, [shown]);
  const reveal = () =>
    run(async () => {
      const started = Date.now();
      const result = await engine.request("vault.totp_code", { id });
      const expires = started + result.seconds_remaining * 1000;
      if (AppState.currentState !== "active" || expires <= Date.now())
        throw new Error();
      tick(Date.now());
      show({ code: result.code, expires });
    }, "Couldn’t get a current code. Try again.");
  return (
    <Section title="Two-factor authentication">
      {shown && remaining > 0 ? (
        <Card>
          <Label
            strong
            size={26}
            style={{ letterSpacing: 3, textAlign: "center" }}
          >
            {shown.code}
          </Label>
          <Label tone="muted" size={14} style={{ textAlign: "center" }}>
            Expires in {remaining}s
          </Label>
          <Button title="Hide code" onPress={() => show(undefined)} />
        </Card>
      ) : (
        <Button
          icon={Clock}
          title="Show current code"
          busy={busy}
          onPress={reveal}
        />
      )}
      {!!problem && <Label tone="error">{problem}</Label>}
    </Section>
  );
}

export function Entry({
  entry,
  kind,
  close,
  done,
}: Controls & { entry?: VaultEntry; kind: VaultKind }) {
  const [d, set] = useState(() => draftOf(entry));
  const login = kind === "login";
  const [editing, edit] = useState(!entry || (!login && !entry.unreadable));
  const [generated, mark] = useState(false);
  const { engine, busy, problem, run } = useCommand();
  const change = (patch: Partial<Draft>) =>
    set((prev) => ({ ...prev, ...patch }));
  const details = contact(d);
  const credentials = loginChange(d);
  const valid = login
    ? credentials.sites.length > 0 &&
      !!credentials.username &&
      (!!d.password || !!entry)
    : !!details.label &&
      !!(
        details.name ||
        details.phones?.length ||
        details.emails?.length ||
        details.addresses?.length
      );
  const noun = login ? "login" : "entry";
  const save = () =>
    run(
      async () => {
        if (!valid || entry?.unreadable) return;
        if (login) {
          if (entry)
            await engine.once("vault.update_login", {
              id: entry.id,
              login: credentials,
            });
          else {
            const { clear_totp, ...fields } = credentials;
            await engine.once("vault.save_login", {
              login: {
                ...fields,
                password: d.password,
                created_by: generated ? "generated" : "user",
              },
            });
          }
        } else if (entry)
          await engine.once("vault.update", { id: entry.id, details });
        else await engine.once("vault.save", { kind: "contact", details });
        done(login ? "Login saved." : "Entry saved.");
      },
      login
        ? "Couldn’t confirm the save. Check the sites and authenticator key, then check Vault."
        : "Couldn’t confirm the save. Check the contact details and refresh Vault.",
    );
  const remove = entry ? (
    <Remove
      name={titleOf(entry)}
      kind={noun}
      busy={busy}
      remove={() =>
        run(async () => {
          await engine.once("vault.delete", { id: entry.id });
          done(login ? "Login deleted." : "Entry deleted.");
        }, "Couldn’t confirm deletion. Refresh Vault before trying again.")
      }
    />
  ) : null;
  if (entry && !editing)
    return (
      <EditPage
        title={titleOf(entry)}
        close={close}
        busy={busy}
        problem={problem}
        action={
          !entry.unreadable && (
            <Button
              title="Edit login"
              disabled={busy}
              primary
              onPress={() => edit(true)}
            />
          )
        }
      >
        {entry.unreadable ? (
          <Label>
            Check the original Vault key on the computer running Atlas before
            removing this entry.
          </Label>
        ) : (
          <>
            <Section title="Sign-in">
              <Card style={{ gap: 0 }}>
                {entry.login?.sites.map((site) => (
                  <Row key={site} title={site} icon={Globe} />
                ))}
                <Row icon={User} title="Username" detail={subtitle(entry)} />
                <Row
                  icon={Lock}
                  title="Password"
                  detail="Saved password, hidden"
                />
                {!!entry.login?.hint && (
                  <Row title="When to use" detail={entry.login.hint} />
                )}
              </Card>
            </Section>
            {entry.login?.has_totp && <Code id={entry.id} />}
          </>
        )}
        {remove}
      </EditPage>
    );
  function field(
    key: Exclude<keyof Draft, "clear">,
    label: string,
    multiline = false,
    secure = false,
    placeholder?: string,
  ) {
    return (
      <Input
        label={label}
        value={d[key]}
        editable={!busy}
        multiline={multiline}
        secureTextEntry={secure}
        placeholder={placeholder}
        onChangeText={(value) => {
          if (key === "password") mark(false);
          change({ [key]: value });
        }}
      />
    );
  }
  return (
    <EditPage
      title={(entry ? "Edit " : "New ") + noun}
      close={close}
      busy={busy}
      problem={problem}
      action={
        <Button
          title={entry ? "Save changes" : "Add " + noun}
          primary
          busy={busy}
          disabled={!valid}
          onPress={save}
        />
      }
    >
      {login ? (
        <>
          {field("sites", "Sites", true, false, "One website per line")}
          {field("username", "Username")}
          {field(
            "password",
            entry ? "New password" : "Password",
            false,
            true,
            entry ? "Leave blank to keep" : undefined,
          )}
          <Button
            title={generated ? "Generate another" : "Generate password"}
            icon={KeyRound}
            disabled={busy}
            onPress={() =>
              run(async () => {
                change({
                  password: generate((n) => getRandomValues(new Uint8Array(n))),
                });
                mark(true);
              }, "Password generation is unavailable. Enter a password instead.")
            }
          />
          {generated && (
            <Label size={14} tone="muted">
              Save this login to keep the generated password. This won’t change
              the password on the website.
            </Label>
          )}
          {field("nickname", "Nickname")}
          {!d.clear &&
            field(
              "totp",
              "Authenticator key",
              false,
              true,
              entry?.login?.has_totp ? "Leave blank to keep" : "Optional",
            )}
          {entry?.login?.has_totp && (
            <Button
              title={
                d.clear
                  ? "Keep authenticator key"
                  : "Remove authenticator key on save"
              }
              destructive={!d.clear}
              disabled={busy}
              onPress={() => change({ clear: !d.clear, totp: "" })}
            />
          )}
        </>
      ) : (
        <>
          {field("label", "Label", false, false, "Home or work")}
          {field("nickname", "Nickname")}
          {field("name", "Name")}
          <Label size={14} tone="muted">
            Enter a name or at least one contact detail.
          </Label>
          {field("addresses", "Addresses", true, false, "One per line")}
          {field("phones", "Phones", true, false, "One per line")}
          {field("emails", "Emails", true, false, "One per line")}
        </>
      )}
      {field("hint", "When to use", true, false, "Optional")}
      {!login && remove}
    </EditPage>
  );
}

export function Secret({
  name,
  names,
  close,
  done,
}: Controls & { name?: string; names: string[] }) {
  const [draft, set] = useState(name ?? "");
  const [value, setValue] = useState("");
  const { engine, busy, problem, run } = useCommand();
  const advice = secretAdvice(draft.trim(), Array.from(value).length);
  const duplicate = !name && names.includes(draft.trim());
  const save = () =>
    run(async () => {
      setValue("");
      await engine.once("secret.save", { name: draft.trim(), value });
      done(name ? "Secret replaced." : "Secret saved.");
    }, "Couldn’t confirm the save. Check the secret name and refresh Vault.");
  return (
    <EditPage
      title={name ? "Replace secret" : "Add a secret"}
      close={close}
      busy={busy}
      problem={problem}
      action={
        <Button
          title={name ? "Replace" : "Save secret"}
          primary
          disabled={!!advice || duplicate || !draft.trim() || !value}
          busy={busy}
          onPress={save}
        />
      }
    >
      <Input
        label="Name"
        value={draft}
        editable={!busy && !name}
        onChangeText={set}
        placeholder="API_KEY"
      />
      {duplicate && (
        <Label tone="error">
          Open the existing secret to replace its value.
        </Label>
      )}
      <Input
        label={name ? "New value" : "Value"}
        secureTextEntry
        value={value}
        editable={!busy}
        onChangeText={setValue}
      />
      {!!advice && (
        <Label size={14} tone="error">
          {advice}
        </Label>
      )}
      <Label tone="muted" size={15}>
        Commands on your cloud computer can use this value by name. Saved values
        stay hidden.
      </Label>
      {name && (
        <Remove
          name={name}
          kind="secret"
          busy={busy}
          remove={() =>
            run(async () => {
              await engine.once("secret.delete", { name });
              done("Secret deleted.");
            }, "Couldn’t confirm deletion. Refresh Vault before trying again.")
          }
        />
      )}
    </EditPage>
  );
}
