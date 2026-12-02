// Authentication fields keep a pasted Bearer token protected until the user reveals it.
import type { McpAuth, McpPresetView } from "../../../contract/generated";
import { DrawerField } from "../../components/drawer";
import { Button } from "../../components/ui/button";
import type { useMcpSetup } from "./use-mcp-setup";

/** The ways a server can ask Atlas to sign in, in the order the menu offers them. */
const AUTHS = [
  ["anonymous", "No authentication"],
  ["oauth", "Sign in with the provider"],
  ["bearer", "Bearer token"],
] as const satisfies readonly (readonly [McpAuth, string])[];

export function McpSetupFields({
  state,
  reconnect,
  preset,
}: {
  state: ReturnType<typeof useMcpSetup>;
  reconnect: boolean;
  preset?: McpPresetView;
}) {
  const { name, setName, url, setUrl, auth, setAuth, token, setToken, reveal, setReveal } = state;
  return (
    <div className="space-y-4">
      <DrawerField label="Connection name" value={name} onChange={(e) => setName(e.target.value)} />
      {!preset && (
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
      {preset && (
        <p>
          {auth === "oauth"
            ? `Sign in with ${preset.name}.`
            : auth === "bearer"
              ? `Paste an access token from ${preset.name}.`
              : "No account sign-in is required for this endpoint."}
        </p>
      )}
      {auth === "bearer" && (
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
