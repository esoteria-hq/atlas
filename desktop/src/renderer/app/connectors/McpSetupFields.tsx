// Authentication fields keep a pasted Bearer token protected until the user reveals it.
import type { McpAuth, McpPresetView, McpTransport } from "../../../contract/generated";
import { useSelfHosted } from "../../api/self-hosted";
import { Icon } from "../../components/icon";
import { ModalField } from "../../components/modal";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { nameOfAddress } from "./mcp-address";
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
  const nameField = showName && (
    <ModalField label="Connection name" value={name} onChange={(e) => setName(e.target.value)} />
  );
  const bearer = needsBearer && (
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
  );
  if (preset)
    return (
      <div className="space-y-4">
        {nameField}
        {bearer}
      </div>
    );
  const stdio = transport === "stdio";
  return (
    <div className="space-y-4">
      {stdio ? (
        <ModalField
          label="Command"
          disabled={reconnect}
          placeholder="npx"
          value={command}
          onChange={(e) => setCommand(e.target.value)}
        />
      ) : (
        <ModalField
          label="Server URL"
          type="url"
          disabled={reconnect}
          placeholder="https://mcp.example.com"
          value={url}
          onChange={(e) => {
            const next = e.target.value;
            // Named after its address until the user names it.
            if (showName && (!name || name === nameOfAddress(url))) setName(nameOfAddress(next));
            setUrl(next);
          }}
        />
      )}
      {nameField}
      {/* A token is asked for in the open once it is what the server wants. */}
      {bearer}
      <details className="group/more">
        <summary className="-mx-2 flex min-h-10 list-none items-center gap-2 rounded-paper px-2 text-body font-medium text-ink-2 transition-colors duration-150 hover:bg-paper hover:text-ink">
          <Icon
            name="chev"
            size="xs"
            className="flex-none transition-transform duration-150 group-open/more:rotate-90 motion-reduce:transition-none"
          />
          More
          <span className="truncate text-meta font-normal text-ink-3">
            {
              (stdio ? TRANSPORTS : AUTHS).find(
                ([kind]) => kind === (stdio ? transport : auth),
              )?.[1]
            }
          </span>
        </summary>
        <div className="space-y-4 pt-2">
          {!stdio && (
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
          )}
          {selfHosted && (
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
          {stdio && (
            <>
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
        </div>
      </details>
    </div>
  );
}
