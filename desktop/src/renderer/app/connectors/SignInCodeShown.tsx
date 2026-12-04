// A sign-in by a code the user types on the provider's page (GitHub's, through Esoteria's desktop
// app): the code, large to read and to copy, and the provider's page opened only when the user
// asks; the drawer closes by itself once the connection lands.
import { useState } from "react";
import type { SignInCode } from "../../api/connectors";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { possessive } from "../../lib/words";

export function SignInCodeShown({ code, provider }: { code: SignInCode; provider: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-3 rounded-inset bg-paper-2 p-3 pl-4 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
        <code
          aria-label={`Code for ${provider}`}
          className="min-w-0 flex-1 font-mono text-page tracking-widest text-ink"
        >
          {code.userCode}
        </code>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            void navigator.clipboard?.writeText(code.userCode);
            setCopied(true);
          }}
        >
          <Icon name="copy" size="xs" />
          {copied ? "Copied" : "Copy code"}
        </Button>
      </div>
      <p className="m-0 text-meta text-ink-2">
        Type this code on {possessive(provider)} page. This panel closes by itself when the
        connection lands.
      </p>
      <div className="flex">
        <Button variant="primary" onClick={() => window.atlas.links.open(code.url)}>
          <Icon name="out" size="s" />
          Open {provider}
        </Button>
      </div>
    </div>
  );
}
