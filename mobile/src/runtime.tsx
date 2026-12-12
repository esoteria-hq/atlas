import React, { createContext, useContext, useEffect, useState } from "react";
import { AppState, View } from "react-native";
import NetInfo from "@react-native-community/netinfo";
import { randomUUID } from "expo-crypto";
import {
  QueryClient,
  QueryClientProvider,
  hydrate,
  dehydrate,
} from "@tanstack/react-query";
import { createMobileEngine, type EngineClient } from "./engine";
import { namespace, type Storage } from "./cache";
import { type Profile, verifyServer, Revoked } from "./connection";
import { Label } from "./ui";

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
  const saved = cache.get("pages.v1");
  if (saved) {
    try {
      const { at, state } = JSON.parse(saved);
      if (Date.now() - at < 7 * 86400000) hydrate(queries, state);
      else cache.set("pages.v1", null);
    } catch {
      cache.set("pages.v1", null);
    }
  }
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
  const [status, setStatus] = useState(engine.state);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    let active = true;
    let checking = false;
    const refresh = () => void queries.invalidateQueries();
    const invalidate = (key: string) =>
      void queries.invalidateQueries({ queryKey: [key] });
    const validate = async () => {
      if (checking) return;
      checking = true;
      try {
        await verifyServer(profile);
        if (active) setProblem("");
      } catch (e) {
        if (!active) return;
        if (e instanceof Revoked) {
          engine.endHold();
          engine.close();
          revoked();
        } else if (e instanceof Error && engine.state !== "open")
          setProblem(e.message);
      } finally {
        checking = false;
      }
    };
    let timer: ReturnType<typeof setTimeout> | undefined;
    const persist = () => {
      clearTimeout(timer);
      const snap = dehydrate(queries, {
        shouldDehydrateQuery: (q) =>
          q.meta?.cache === true && q.state.status === "success",
      });
      const state = {
        ...snap,
        mutations: [],
        queries: snap.queries
          .sort((a, b) => b.state.dataUpdatedAt - a.state.dataUpdatedAt)
          .slice(0, 30),
      };
      const value = JSON.stringify({ at: Date.now(), state });
      cache.set("pages.v1", value.length <= 2_000_000 ? value : null);
    };
    const removers = [
      engine.onState((s) => {
        setStatus(s);
        if (s === "open") {
          setProblem("");
          refresh();
        } else if (s === "reconnecting") void validate();
      }),
      engine.onProfileEvent("pages.changed", (e) =>
        e.payload.pages.forEach(invalidate),
      ),
      engine.onEvent((e) => {
        if (e.type === "approval.request" || e.type === "approval.update")
          invalidate("approvals");
      }),
      engine.onStale(() => invalidate("chats")),
      engine.onLanded(refresh),
      queries.getQueryCache().subscribe((e) => {
        if (
          e.type === "updated" &&
          e.action.type === "success" &&
          e.query.meta?.cache === true
        ) {
          clearTimeout(timer);
          timer = setTimeout(persist, 750);
        }
      }),
      NetInfo.addEventListener((state) => {
        if (state.isConnected && AppState.currentState !== "background") {
          engine.reachable();
          engine.checkNow();
        }
      }),
    ];
    const app = AppState.addEventListener("change", (state) => {
      if (state === "background") {
        persist();
        engine.close();
      }
      if (state === "active") {
        engine.start();
        engine.checkNow();
        void validate();
      }
    });
    engine.start();
    void validate();
    return () => {
      active = false;
      clearTimeout(timer);
      app.remove();
      removers.forEach((f) => f());
      engine.endHold();
      engine.close();
      queries.clear();
    };
  }, [engine, cache, queries, profile, revoked]);
  const online = status === "open";
  return (
    <Current.Provider value={{ profile, engine, online, cache }}>
      <QueryClientProvider client={queries}>
        <View style={{ flex: 1 }}>{children}</View>
        {!online && (
          <View style={{ padding: 10, backgroundColor: "#121117" }}>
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
