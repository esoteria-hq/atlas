// Authentication fields keep a pasted Bearer token protected until the user reveals it.
import type { McpAuth, McpPresetView, McpTransport } from "../../../contract/generated";
import { useSelfHosted } from "../../api/self-hosted";
import { ModalField } from "../../components/modal";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import type { useMcpSetup } from "./use-mcp-setup";
import { FIELD_LABEL, FIELD_LOOK } from "../../components/ui/field";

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
        <ModalField
          label="Connection name"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      )}
      {!preset && selfHosted && (
        <label className={`block ${FIELD_LABEL}`}>
          Server type
          <Select
            className="mt-1.5 w-full"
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
          </Select>
        </label>
      )}
      {!preset && transport === "stdio" && (
        <>
          <ModalField
            label="Command"
            disabled={reconnect}
            placeholder="npx"
            value={command}
            onChange={(e) => setCommand(e.target.value)}
          />
          <ModalField
            label="Arguments"
            disabled={reconnect}
            placeholder="-y @modelcontextprotocol/server-filesystem /path/to/dir"
            value={argsText}
            onChange={(e) => setArgsText(e.target.value)}
          />
          <label className={`block ${FIELD_LABEL}`}>
            Environment variables (optional, one KEY=VALUE per line)
            <textarea
              data-raw="field"
              className={`${FIELD_LOOK} mt-1.5 block w-full p-2.5 font-mono text-meta`}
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
          <ModalField
            label="Server URL"
            type="url"
            disabled={reconnect}
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
          <label className={`block ${FIELD_LABEL}`}>
            Authentication
            <Select
              className="mt-1.5 w-full"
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
            </Select>
          </label>
        </>
      )}
      {needsBearer && (
        <div className="space-y-2">
          <ModalField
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
