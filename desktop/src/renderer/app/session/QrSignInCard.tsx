// QR-only sign-in card: renders a crisp inline SVG QR code via `uqr` alongside a direct
// tappable HTTPS link and copy action, including Google phone verification prompts.
import { useState } from "react";
import { encode } from "uqr";
import type { QrSignInPrompt } from "../../../contract/generated";
import { Button, buttonVariants } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { useTimer } from "../../lib/timers";
import "../../components/card-ink.css";

function qrSvgPath(url: string): { size: number; path: string } | null {
  try {
    const { data, size } = encode(url, { ecc: "M", border: 2 });
    const parts: string[] = [];
    for (let y = 0; y < size; y++) {
      const row = data[y];
      if (!row) continue;
      for (let x = 0; x < size; x++) {
        if (row[x]) parts.push(`M${x},${y}h1v1h-1z`);
      }
    }
    return { size, path: parts.join("") };
  } catch {
    return null;
  }
}

export function QrSignInCard({ qr }: { qr: QrSignInPrompt }) {
  const [copied, setCopied] = useState(false);
  const copiedTimer = useTimer();
  const matrix = qrSvgPath(qr.url);

  const copyLink = () => {
    void navigator.clipboard?.writeText(qr.url).catch(() => {});
    setCopied(true);
    copiedTimer.start(1500, () => setCopied(false));
  };

  return (
    <div
      className="flex flex-col gap-2.5 rounded-[10px] bg-paper p-3"
      aria-label={qr.kind === "google_phone" ? "Google phone verification QR" : "QR sign-in link"}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-row font-medium text-ink">{qr.label}</span>
        <Chip>{qr.kind === "google_phone" ? "Google verification" : "QR sign-in"}</Chip>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {matrix && (
          <div className="flex h-[104px] w-[104px] shrink-0 items-center justify-center qr-code rounded-[10px] p-1.5 shadow-[inset_0_0_0_1px_var(--color-hair)]">
            <svg
              role="img"
              aria-label={`QR code for ${qr.domain}`}
              viewBox={`0 0 ${matrix.size} ${matrix.size}`}
              className="h-full w-full"
              shapeRendering="crispEdges"
            >
              <path d={matrix.path} fill="currentColor" />
            </svg>
          </div>
        )}
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <p className="m-0 text-faint text-ink-2">
            Scan it with your phone, or open the link here.
          </p>
          <p className="m-0 truncate font-mono text-faint text-ink-3 select-text" title={qr.url}>
            {qr.url}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <a
              href={qr.url}
              target="_blank"
              rel="noopener noreferrer"
              className={buttonVariants({ variant: "quiet", size: "sm" })}
            >
              Open sign-in link
            </a>
            <Button variant="ghost" size="sm" onClick={copyLink}>
              {copied ? "Link copied" : "Copy link"}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
