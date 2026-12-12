import React, { createContext, useContext, useEffect, useState } from "react";
import { AppState, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import NetInfo from "@react-native-community/netinfo";
import { randomUUID } from "expo-crypto";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMobileEngine, type EngineClient } from "./engine";
import { namespace, type Storage } from "./cache";
import { type Profile, verifyServer, Revoked } from "./connection";
import { Label } from "./ui";
import { snapshot, restorePages } from "./sync/pages";
import { pageUpdates } from "./sync/events";

type Session = {
  engine: EngineClient;
  online: boolean;
  profile: Profile;
  cache: ReturnType<typeof namespace>;
};
const Current = createContext<Session | null>(null);
export function useAtlas(): Session {
  const session = useContext(Current);
  if (!session) throw new Error("Open an Atlas profile first.");
  return session;
}

function openSession(storage: Storage, profile: Profile) {
  const cache = namespace(storage, profile.id);
  const engine = createMobileEngine({
    ...profile,
    randomUUID,
    keyStore: {
      read: () => cache.get("keys"),
      write: (value) => cache.set("keys", value),
    },
  });
  const queries = new QueryClient({
    defaultOptions: {
      queries: { retry: false, staleTime: 15000 },
      mutations: { retry: false },
    },
  });
  restorePages(queries, cache.get("pages.v2") ?? cache.get("pages.v1"));
  return { cache, engine, queries };
}
export function SessionProvider({
  storage,
  profile,
  revoked,
  children,
}: {
  storage: Storage;
  profile: Profile;
  revoked: () => void;
  children: React.ReactNode;
}) {
  const [{ cache, engine, queries }] = useState(() =>
    openSession(storage, profile),
  );
  const insets = useSafeAreaInsets();
  const [status, setStatus] = useState(engine.state);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    cache.resume();
    const updates = pageUpdates(queries);
    let active = true;
    let foreground = AppState.currentState !== "background";
    let connected = true;
    let checking = false;
    let checkTimer: ReturnType<typeof setTimeout> | undefined;
    let saveTimer: ReturnType<typeof setTimeout> | undefined;
    const awake = () => active && foreground && connected;
    const refresh = () =>
      void queries.invalidateQueries({}, { cancelRefetch: false });
    const validate = async () => {
      if (!awake() || checking) return;
      clearTimeout(checkTimer);
      checking = true;
      try {
        await verifyServer(profile);
        if (awake()) setProblem("");
      } catch (e) {
        if (!active) return;
        if (e instanceof Revoked) {
          active = false;
          clearTimeout(saveTimer);
          cache.retire();
          engine.endHold();
          engine.close();
          queries.clear();
          revoked();
        } else if (e instanceof Error && engine.state !== "open" && awake())
          setProblem(e.message);
      } finally {
        checking = false;
        // A refused first connection can stay in "connecting" across several dials.
        if (awake() && engine.state !== "open")
          checkTimer = setTimeout(validate, 30000);
      }
    };
    const persist = () => {
      clearTimeout(saveTimer);
      if (!active) return;
      try {
        cache.set("pages.v2", snapshot(queries));
        if (cache.get("pages.v1")) cache.set("pages.v1", null);
      } catch {
        // A full device must not interrupt lifecycle or socket cleanup.
      }
    };
    const sleep = () => {
      if (!active) return;
      clearTimeout(checkTimer);
      persist();
      engine.close();
    };
    const wake = () => {
      if (!awake()) return;
      engine.start();
      engine.reachable();
      engine.checkNow();
      void validate();
    };
    const removers = [
      engine.onState((s) => {
        if (!active) return;
        setStatus(s);
        if (s === "open") {
          clearTimeout(checkTimer);
          setProblem("");
          refresh();
        } else if (s === "reconnecting") void validate();
      }),
      engine.onProfileEvent("pages.changed", (e) =>
        updates.changed(e.payload.pages),
      ),
      engine.onProfileEvent("connections.changed", () =>
        updates.changed(["connections"]),
      ),
      engine.onProfileEvent("routines.changed", () =>
        updates.changed(["routines"]),
      ),
      engine.onProfileEvent("financial.changed", () =>
        updates.changed(["money", "approvals"]),
      ),
      engine.onProfileEvent("rolodex.changed", () =>
        updates.changed(["rolodex"]),
      ),
      engine.onEvent((e) => {
        if (e.type === "approval.request" || e.type === "approval.update")
          updates.changed(["approvals", "money"]);
      }),
      engine.onStale(() => updates.changed(["chats", "approvals"])),
      engine.onLanded(refresh),
      queries.getQueryCache().subscribe((e) => {
        if (
          e.type === "updated" &&
          e.action.type === "success" &&
          e.query.meta?.cache === true
        ) {
          clearTimeout(saveTimer);
          saveTimer = setTimeout(persist, 750);
        }
      }),
      NetInfo.addEventListener((state) => {
        if (!active) return;
        connected = state.isConnected !== false;
        if (!connected) {
          setProblem("Offline · Drafts stay on this iPhone.");
          sleep();
        } else if (foreground) {
          wake();
        }
      }),
    ];
    const app = AppState.addEventListener("change", (state) => {
      if (state === "background") {
        foreground = false;
        sleep();
      }
      if (state === "active") {
        foreground = true;
        wake();
        void NetInfo.refresh().catch(() => {});
      }
    });
    wake();
    return () => {
      active = false;
      clearTimeout(saveTimer);
      clearTimeout(checkTimer);
      app.remove();
      removers.forEach((f) => f());
      updates.close();
      engine.endHold();
      engine.close();
      cache.retire();
      queries.clear();
    };
  }, [engine, cache, queries, profile, revoked]);
  const online = status === "open";
  return (
    <Current.Provider value={{ profile, engine, online, cache }}>
      <QueryClientProvider client={queries}>
        <View style={{ flex: 1 }}>{children}</View>
        {!online && (
          <View
            style={{
              padding: 10,
              paddingBottom: Math.max(insets.bottom, 10),
              backgroundColor: "#121117",
            }}
          >
            <Label
              accessibilityLiveRegion="polite"
              size={14}
              style={{ color: "#EDEBF0", textAlign: "center" }}
            >
              {problem ||
                (status === "connecting"
                  ? "Connecting to Atlas…"
                  : "Offline · Reconnecting to Atlas…")}
            </Label>
          </View>
        )}
      </QueryClientProvider>
    </Current.Provider>
  );
}
