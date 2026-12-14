// Setup lifecycle keeps tokens and pending attempts out of saved renderer data.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type {
  McpAuth,
  McpConnectionView,
  McpPresetView,
  McpStartResult,
  McpTransport,
} from "../../../contract/generated";
import { answerOf, reason } from "../../api";
import { MCP_KEY, finishMcpSignIn, useCustomMcp, useMcpCatalog } from "../../api/custom-mcp";
import type { EngineClient } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { toast } from "../../components/toast";
import { attempt } from "../../lib/attempt";

export type McpSetupTarget =
  | { kind: "new-custom"; server?: { url: string; name: string } }
  | { kind: "new-preset"; preset: McpPresetView }
  | {
      kind: "existing";
      connection: McpConnectionView;
      mode: "reconnect" | "another";
    };

type SetupOptions = {
  onClose: () => void;
  target: McpSetupTarget;
};

export function useMcpSetup({ onClose, target }: SetupOptions) {
  const catalog = useMcpCatalog();
  const initial = target.kind === "existing" ? target.connection : undefined;
  const preset =
    target.kind === "new-preset"
      ? target.preset
      : catalog.data?.presets.find((p) => p.id === initial?.preset_id);
  const reconnect = target.kind === "existing" && target.mode === "reconnect";
  const another = target.kind === "existing" && target.mode === "another";
  const engine = useEngine();
  const queries = useQueryClient();
  const asked = target.kind === "new-custom" ? target.server : undefined;
  const [name, setName] = useState(
    another ? "" : (initial?.name ?? preset?.name ?? asked?.name ?? ""),
  );
  const taken = (useCustomMcp().data?.connections ?? []).find(
    (c) =>
      !(reconnect && c.id === initial?.id) &&
      c.name.trim().toLowerCase() === name.trim().toLowerCase(),
  )?.name;
  const [transport, setTransport] = useState<McpTransport>(initial?.transport ?? "http");
  const [url, setUrl] = useState(initial?.url ?? preset?.url ?? asked?.url ?? "");
  const [command, setCommand] = useState(initial?.command ?? "");
  const [argsText, setArgsText] = useState(formatCommandArgs(initial?.args ?? []));
  const [envText, setEnvText] = useState("");
  const [auth, setAuth] = useState<McpAuth>(initial?.auth ?? preset?.auth ?? "anonymous");
  const [token, setToken] = useState("");
  const [reveal, setReveal] = useState(false);
  const [setup, setSetup] = useState<McpStartResult | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { activeRef, attemptRef, controllerRef } = useSetupLifetime(engine);
  const inspect = async () => {
    setBusy(true);
    setError(null);
    const settle = () => {
      if (activeRef.current) setBusy(false);
    };
    const failed = (err: unknown) => {
      if (attemptRef.current) {
        void engine.once("mcp.cancel", { attempt_id: attemptRef.current }).catch(() => {});
        attemptRef.current = null;
      }
      if (activeRef.current) {
        setSetup(null);
        setToken("");
        setError(reason(err));
      }
      settle();
    };
    const parsedEnv =
      transport === "stdio" ? parseEnvLines(envText) : { ok: true as const, value: {} };
    if (!parsedEnv.ok) return failed(new Error(parsedEnv.error));
    controllerRef.current = new AbortController();
    const relay =
      transport === "http" && auth === "oauth" ? await window.atlas.signInRelay() : null;
    const presetId = preset?.id ?? initial?.preset_id;
    const started = await attempt(
      engine
        .once("mcp.start", {
          name,
          transport,
          ...(transport === "stdio"
            ? {
                auth: "anonymous" as const,
                command: command.trim(),
                args: reconnect && initial ? [...(initial.args ?? [])] : parseCommandArgs(argsText),
                env: parsedEnv.value,
              }
            : {
                url,
                auth,
                ...(presetId ? { preset_id: presetId } : {}),
                ...(auth === "bearer" ? { token } : {}),
              }),
          ...(reconnect && initial ? { connection_id: initial.id } : {}),
          ...(relay !== null ? { relay_port: relay } : {}),
        })
        .then(answerOf),
    );
    if (!started.ok) return failed(started.error);
    let answer = started.value;
    if (!activeRef.current) {
      const cancelled = await attempt(engine.once("mcp.cancel", { attempt_id: answer.attempt_id }));
      if (!cancelled.ok) return failed(cancelled.error);
      return settle();
    }
    attemptRef.current = answer.attempt_id;
    if (!answer.ready) {
      setSetup(answer);
      const finished = await attempt(finishMcpSignIn(engine, answer, controllerRef.current.signal));
      if (!finished.ok) return failed(finished.error);
      answer = finished.value;
      if (!activeRef.current) return settle();
    }
    setToken("");
    setEnvText("");
    const defaults = answer.tools.filter((t) => t.enabled).map((t) => t.name);
    if (preset) {
      const done = await saveMcpConnection(engine, queries, answer.attempt_id, defaults);
      if (!done.ok) return failed(done.error);
      attemptRef.current = null;
      toast(`${name.trim() || preset.name} connected.`);
      onClose();
      return settle();
    }
    setSetup(answer);
    setSelected(defaults);
    settle();
  };
  const connect = async () => {
    if (!setup) return;
    setBusy(true);
    setError(null);
    const done = await saveMcpConnection(engine, queries, setup.attempt_id, selected);
    if (!done.ok) {
      setError(reason(done.error));
      setBusy(false);
      return;
    }
    attemptRef.current = null;
    onClose();
    setBusy(false);
  };
  return {
    preset,
    reconnect,
    another,
    taken: taken ?? null,
    name,
    setName,
    transport,
    setTransport,
    url,
    setUrl,
    command,
    setCommand,
    argsText,
    setArgsText,
    envText,
    setEnvText,
    auth,
    setAuth,
    token,
    setToken,
    reveal,
    setReveal,
    setup,
    selected,
    setSelected,
    busy,
    error,
    inspect,
    connect,
  };
}

function saveMcpConnection(
  engine: EngineClient,
  queries: ReturnType<typeof useQueryClient>,
  attemptId: string,
  selectedTools: string[],
) {
  return attempt(
    engine
      .once("mcp.connect", { attempt_id: attemptId, selected_tools: selectedTools })
      .then(() => queries.invalidateQueries({ queryKey: MCP_KEY })),
  );
}

function formatCommandArgs(args: readonly string[]): string {
  return args
    .map((arg) => {
      if (!arg) return '""';
      if (!/[\s"']/.test(arg)) return arg;
      if (!arg.includes('"')) return `"${arg}"`;
      if (!arg.includes("'")) return `'${arg}'`;
      return `"${arg}"`;
    })
    .join(" ");
}

function parseCommandArgs(text: string): string[] {
  const args: string[] = [];
  let current = "";
  let quote: '"' | "'" | null = null;
  for (const ch of text) {
    if (quote) {
      if (ch === quote) quote = null;
      else current += ch;
    } else if (ch === '"' || ch === "'") {
      quote = ch;
    } else if (/\s/.test(ch)) {
      if (current) {
        args.push(current);
        current = "";
      }
    } else {
      current += ch;
    }
  }
  if (current) args.push(current);
  return args;
}

function parseEnvLines(
  text: string,
): { ok: true; value: Record<string, string> } | { ok: false; error: string } {
  const env: Record<string, string> = {};
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const eq = line.indexOf("=");
    if (eq <= 0) {
      return {
        ok: false,
        error: `Use KEY=VALUE format for environment variables (bad line: ${line}).`,
      };
    }
    env[line.slice(0, eq).trim()] = line.slice(eq + 1);
  }
  return { ok: true, value: env };
}

function useSetupLifetime(engine: EngineClient) {
  const controllerRef = useRef<AbortController | null>(null);
  const attemptRef = useRef<string | null>(null);
  const activeRef = useRef(true);
  useEffect(() => {
    activeRef.current = true;
    return () => {
      activeRef.current = false;
      controllerRef.current?.abort();
      if (attemptRef.current)
        void engine.once("mcp.cancel", { attempt_id: attemptRef.current }).catch(() => {});
    };
  }, [engine]);
  return { activeRef, attemptRef, controllerRef };
}
