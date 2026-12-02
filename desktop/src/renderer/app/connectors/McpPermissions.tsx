// Permission information stays readable before a hosted app is switched on.
import type { McpAuth, McpPresetView } from "../../../contract/generated";

/** How a hosted app signs Atlas in, in words; a custom connector's Manage says it too. */
export const AUTHENTICATION: Readonly<Record<McpAuth, string>> = {
  oauth: "Sign in with the provider",
  bearer: "Provider access token",
  anonymous: "Public tools without sign-in",
};

export function McpPermissions({ preset }: { preset: McpPresetView }) {
  return (
    <details className="text-sm text-ink-2">
      <summary className="cursor-pointer">Connection and permissions</summary>
      <p>{AUTHENTICATION[preset.auth]}</p>
      {preset.advertised_scopes.length > 0 ? (
        <>
          <p>
            Possible provider permissions; the provider's sign-in page determines what you grant.
          </p>
          <ul className="list-inside list-disc break-words">
            {preset.advertised_scopes.map((scope) => (
              <li key={scope}>{scope}</li>
            ))}
          </ul>
        </>
      ) : (
        <p>The provider has not published a permission list for this entry.</p>
      )}
      <p>
        {preset.auth === "anonymous"
          ? "This endpoint does not establish private account access."
          : "Your account or token permissions and the tools you enable both limit Atlas's access."}
      </p>
    </details>
  );
}
