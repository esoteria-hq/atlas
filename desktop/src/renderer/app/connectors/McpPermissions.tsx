// Permission information stays readable before a hosted app is switched on.
import type { McpAuth, McpPresetView } from "../../../contract/generated";
import { PANEL_BOX } from "./connector-parts";

export const AUTHENTICATION: Readonly<Record<McpAuth, string>> = {
  oauth: "OAuth sign-in",
  bearer: "Access token",
  anonymous: "No sign-in required",
};

export function McpPermissions({ preset }: { preset: McpPresetView }) {
  return (
    <details className={PANEL_BOX}>
      <summary className="cursor-pointer px-4 py-3 text-meta font-medium text-ink-2">
        Permissions
      </summary>
      <div className="flex flex-col gap-2 px-4 py-3 text-meta text-ink-2">
        {preset.advertised_scopes.length > 0 ? (
          <>
            <p className="m-0">
              Possible provider permissions; the provider&apos;s sign-in page determines what you
              grant.
            </p>
            <ul className="m-0 list-inside list-disc break-words pl-0">
              {preset.advertised_scopes.map((scope) => (
                <li key={scope}>{scope}</li>
              ))}
            </ul>
          </>
        ) : (
          <p className="m-0">
            {preset.auth === "anonymous"
              ? "Public tools only; no private account access."
              : "Your provider permissions and enabled tools both limit what Atlas can do."}
          </p>
        )}
      </div>
    </details>
  );
}
