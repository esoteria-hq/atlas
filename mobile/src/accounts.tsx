import { MeetingAlerts } from "./notifications";
import { router } from "expo-router";
import {
  createContext,
  useContext,
  useCallback,
  useState,
  useRef,
  type ReactNode,
} from "react";
import { Access } from "./access";
import {
  profiles,
  chooseProfile,
  forgetProfile,
  saveProfile,
} from "./profiles";
import type { Storage } from "./cache";
import { SessionProvider } from "./runtime";
import { Page, Label, Button, Card, Problem, Row } from "./ui";
import {
  Check,
  Plus,
  Cloud,
  Server,
  Smartphone,
  UserPlus,
  CreditCard,
} from "lucide-react-native";
import { useColors } from "./theme";
import { signOut } from "./connection";

type Accounts = ReturnType<typeof profiles> & {
  choose: (id: string) => void;
  add: () => void;
  leave: () => Promise<void>;
};
const Context = createContext<Accounts | null>(null);

export function AccountsProvider({
  storage,
  children,
}: {
  storage: Storage;
  children: ReactNode;
}) {
  const [account, set] = useState(() => profiles(storage));
  const [adding, add] = useState(false);
  const [message, tell] = useState("");
  const { active, saved } = account;
  const remove = useCallback(
    (id: string) => {
      if (profiles(storage).active?.id !== id) return;
      forgetProfile(storage, id);
      const next = profiles(storage).saved[0];
      if (next) chooseProfile(storage, next.id);
      set(profiles(storage));
    },
    [storage],
  );
  const id = active?.id;
  const signingOut = useRef<string | null>(null);
  const revoked = useCallback(() => {
    if (id) {
      remove(id);
      if (signingOut.current !== id)
        tell("This iPhone no longer has access. Connect again.");
    }
  }, [remove, id]);
  if (!active || adding)
    return (
      <Access
        message={active ? undefined : message}
        cancel={active ? () => add(false) : undefined}
        onConnect={(profile) => {
          saveProfile(storage, profile);
          set(profiles(storage));
          add(false);
          tell("");
        }}
      />
    );
  return (
    <Context.Provider
      value={{
        active,
        saved,
        choose: (key) => {
          if (key === id) return;
          chooseProfile(storage, key);
          set(profiles(storage));
        },
        leave: async () => {
          if (signingOut.current) return;
          signingOut.current = active.id;
          try {
            await signOut(active);
            remove(active.id);
          } finally {
            signingOut.current = null;
          }
        },
        add: () => add(true),
      }}
    >
      <SessionProvider
        key={active.id}
        storage={storage}
        profile={active}
        revoked={revoked}
      >
        <MeetingAlerts />
        {children}
      </SessionProvider>
    </Context.Provider>
  );
}
export function AccountPage() {
  const accounts = useContext(Context);
  const c = useColors();
  const [confirm, ask] = useState(false);
  const [busy, wait] = useState(false);
  const [error, fail] = useState<unknown>(null);
  if (!accounts?.active) return null;
  const { active, saved, choose, add, leave: disconnect } = accounts;
  async function leave() {
    if (!active || busy) return;
    wait(true);
    fail(null);
    try {
      await disconnect();
    } catch (e) {
      fail(e);
      wait(false);
    }
  }
  return (
    <Page title="Your Atlas" back>
      <Card>
        {saved.map((p) => (
          <Row
            key={p.id}
            icon={p.kind === "cloud" ? Cloud : Server}
            title={p.name}
            detail={p.serverUrl}
            end={
              active.id === p.id ? (
                <Check
                  accessibilityLabel="Current Atlas"
                  color={c.ink}
                  size={19}
                />
              ) : undefined
            }
            onPress={
              active.id === p.id || busy ? undefined : () => choose(p.id)
            }
          />
        ))}
        <Row
          title="Connect another Atlas"
          icon={Plus}
          onPress={busy ? undefined : add}
        />
      </Card>
      {!confirm && (
        <Card style={{ gap: 0, paddingVertical: 4 }}>
          <Row
            title="Devices"
            icon={Smartphone}
            onPress={() => router.push("/devices")}
          />
          {active.kind === "cloud" && (
            <>
              <Row
                title="Plan and billing"
                icon={CreditCard}
                onPress={() => router.push("/plan")}
              />
              <Row
                title="Invite someone"
                icon={UserPlus}
                onPress={() => router.push("/invite")}
              />
            </>
          )}
        </Card>
      )}
      {confirm ? (
        <Card>
          <Label strong>Sign out of {active.name}?</Label>
          <Label tone="secondary">
            This removes drafts and saved data for this Atlas from your iPhone.
            Your chats stay on the server.
          </Label>
          <Problem error={error} />
          <Button
            title="Sign out this iPhone"
            destructive
            busy={busy}
            onPress={leave}
          />
          <Button
            title="Cancel"
            disabled={busy}
            onPress={() => {
              ask(false);
              fail(null);
            }}
          />
        </Card>
      ) : (
        <Button title="Sign out" destructive onPress={() => ask(true)} />
      )}
    </Page>
  );
}
