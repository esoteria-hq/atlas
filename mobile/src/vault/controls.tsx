import { useRef, useState, type ReactNode } from "react";
import { View, type TextInputProps } from "react-native";
import { X } from "lucide-react-native";
import { failureWords } from "../../../desktop/src/shared/engine-answers";
import { useAtlas } from "../runtime";
import { Button, Card, Field, IconButton, Label, Page } from "../ui";

export type Controls = { close: () => void; done: (notice: string) => void };

export function useCommand() {
  const { engine, online } = useAtlas();
  const [busy, setBusy] = useState(false);
  const [problem, tell] = useState("");
  const writing = useRef(false);
  const run = async (send: () => Promise<void>, fallback: string) => {
    if (!online || writing.current) return;
    writing.current = true;
    setBusy(true);
    tell("");
    try {
      await send();
    } catch (error) {
      tell(failureWords(error, fallback));
    } finally {
      writing.current = false;
      setBusy(false);
    }
  };
  return { engine, run, busy, problem };
}

export function Input({ label, ...props }: TextInputProps & { label: string }) {
  return (
    <View style={{ gap: 6 }}>
      <Label strong size={14}>
        {label}
      </Label>
      <Field
        autoComplete="off"
        autoCorrect={false}
        autoCapitalize="none"
        spellCheck={false}
        accessibilityLabel={label}
        {...props}
      />
    </View>
  );
}

export function EditPage({
  title,
  close,
  action,
  busy,
  problem,
  children,
}: {
  title: string;
  close: () => void;
  action?: ReactNode;
  busy: boolean;
  problem: string;
  children: ReactNode;
}) {
  return (
    <Page
      title={title}
      right={
        <IconButton label="Close" icon={X} onPress={close} disabled={busy} />
      }
      footer={
        <View style={{ gap: 10, paddingBottom: 16 }}>
          {!!problem && (
            <Label accessibilityRole="alert" size={14} tone="error">
              {problem}
            </Label>
          )}
          {action}
        </View>
      }
    >
      {children}
    </Page>
  );
}

export function Remove({
  name,
  kind,
  busy,
  remove,
}: {
  name: string;
  kind: "entry" | "login" | "secret";
  busy: boolean;
  remove: () => void;
}) {
  const [confirm, ask] = useState(false);
  const title = "Delete " + kind;
  return confirm ? (
    <Card>
      <Label strong>Delete {name}?</Label>
      <Label size={15} tone="secondary">
        {kind === "secret"
          ? "Commands using this secret may stop working. This won’t revoke the original key."
          : kind === "login"
            ? "This removes the username, password and any authenticator key. Make sure you can still sign in."
            : "This removes the contact and all its saved details from Vault."}
      </Label>
      <View style={{ flexDirection: "row", gap: 10 }}>
        <Button
          title="Keep"
          disabled={busy}
          onPress={() => ask(false)}
          style={{ flex: 1 }}
        />
        <Button
          title={title}
          destructive
          busy={busy}
          onPress={remove}
          style={{ flex: 1 }}
        />
      </View>
    </Card>
  ) : (
    <Button
      title={title}
      disabled={busy}
      destructive
      onPress={() => ask(true)}
    />
  );
}
