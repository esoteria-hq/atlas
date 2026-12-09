// Authentication fields keep a pasted Bearer token protected until the user reveals it.
import type { McpAuth, McpPresetView, McpTransport } from "../../../contract/generated";
import { useSelfHosted } from "../../api/self-hosted";
import { DrawerField } from "../../components/drawer";
import { Button } from "../../components/ui/button";
import type { useMcpSetup } from "./use-mcp-setup";

const AUTHS = [
  ["anonymous", "No authentication"],
  ["oauth", "Sign in with the provider"],
  ["bearer", "Bearer token"],
] as const satisfies readonly (readonly [McpAuth, string])[];

const TRANSPORTS = [
  ["http", "HTTP URL"],
  ["stdio", "Local command (stdio)"],
] as const satisfies readonly (readonly [McpTransport, string])[];

export function McpSetupFields({
  state,
  reconnect,
  preset,
  showName = true,
}: {
  state: ReturnType<typeof useMcpSetup>;
  reconnect: boolean;
  preset?: McpPresetView | undefined;
  showName?: boolean | undefined;
}) {
  const selfHosted = useSelfHosted();
  const {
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
  } = state;
  const needsBearer = transport === "http" && auth === "bearer";
  if (preset && !showName && !needsBearer) return null;
  return (
    <div className="space-y-4">
      {showName && (
        <DrawerField
          label="Connection name"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      )}
      {!preset && selfHosted && (
        <label className="block text-sm">
          Server type
          <select
            className="mt-1 block w-full rounded-[6px] border border-hair-2 p-2"
            disabled={reconnect}
            value={transport}
            onChange={(e) => {
              const chosen = TRANSPORTS.find(([kind]) => kind === e.target.value);
              if (chosen) setTransport(chosen[0]);
            }}
          >
            {TRANSPORTS.map(([kind, label]) => (
              <option key={kind} value={kind}>
                {label}
              </option>
            ))}
          </select>
        </label>
      )}
      {!preset && transport === "stdio" && (
        <>
          <DrawerField
            label="Command"
            disabled={reconnect}
            placeholder="npx"
            value={command}
            onChange={(e) => setCommand(e.target.value)}
          />
          <DrawerField
            label="Arguments"
            disabled={reconnect}
            placeholder="-y @modelcontextprotocol/server-filesystem /path/to/dir"
            value={argsText}
            onChange={(e) => setArgsText(e.target.value)}
          />
          <label className="block text-sm">
            Environment variables (optional, one KEY=VALUE per line)
            <textarea
              data-raw="field"
              className="mt-1 block w-full rounded-[6px] border border-hair-2 bg-transparent p-2 font-mono text-xs"
              rows={3}
              autoComplete="off"
              placeholder="NAME=value"
              value={envText}
              onChange={(e) => setEnvText(e.target.value)}
            />
          </label>
        </>
      )}
      {!preset && transport === "http" && (
        <>
          <DrawerField
            label="Server URL"
            type="url"
            disabled={reconnect}
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
          <label className="block text-sm">
            Authentication
            <select
              className="mt-1 block w-full rounded-[6px] border border-hair-2 p-2"
              value={auth}
              onChange={(e) => {
                const chosen = AUTHS.find(([kind]) => kind === e.target.value);
                if (chosen) setAuth(chosen[0]);
              }}
            >
              {AUTHS.map(([kind, label]) => (
                <option key={kind} value={kind}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </>
      )}
      {needsBearer && (
        <div className="space-y-2">
          <DrawerField
            label="Bearer token"
            type={reveal ? "text" : "password"}
            autoComplete="off"
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
          <Button variant="ghost" onClick={() => setReveal(!reveal)}>
            {reveal ? "Hide token" : "Show token"}
          </Button>
        </div>
      )}
    </div>
  );
}
