// Sharing a file or Canvas, the user's own action (.scratch/files-and-documents/issues/20): it is
// private until they share it, with named people (who sign in at Atlas's website with those
// emails to open it) or as a link that ends. Every share open now is listed, with who or which
// link, when it ends, Copy link and Revoke, which stops it at once. Where nobody else can reach
// Atlas (a self-hosted one), a link would open only on the user's own computer, so it offers the
// file itself instead: Download, with the one line why.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type { DriveFileView, ShareView } from "../../../contract/generated";
import { reason } from "../../api";
import { useSources } from "../../api/sources";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { downloadFile, downloadWords } from "./download";

/** How long a link may stay open, as the user picks it. */
const LINK_DAYS = [1, 7, 30] as const;

export const sharesKey = (fileId: string) => ["shares", fileId] as const;

type SharedFile = { id: string; name: string; kind?: string; driveFile?: DriveFileView | null };

export function SharePanel({ file }: { file: SharedFile }) {
  const { id: fileId, name } = file;
  const sources = useSources();
  const queries = useQueryClient();
  const shares = useQuery({ queryKey: sharesKey(fileId), queryFn: () => sources.shares(fileId) });
  const [people, setPeople] = useState("");
  const [days, setDays] = useState<number>(7);
  const [busy, setBusy] = useState(false);
  const reread = () => queries.invalidateQueries({ queryKey: sharesKey(fileId) });

  const shareWith = async (how: { people: string[] } | { days: number }) => {
    setBusy(true);
    const failed = (error: unknown) => {
      toast(`Atlas couldn't share ${name}: ${reason(error)}`);
      setBusy(false);
    };
    const made = await attempt(sources.share(fileId, how));
    if (!made.ok) return failed(made.error);
    const read = await attempt(reread());
    if (!read.ok) return failed(read.error);
    if ("people" in how) setPeople("");
    const copied = await attempt(copy(made.value.url));
    if (!copied.ok) return failed(copied.error);
    toast(
      "people" in how
        ? `Shared with ${how.people.join(", ")}.${copied.value ? " Link copied." : ""}`
        : `Made a link that ends in ${how.days} ${how.days === 1 ? "day" : "days"}.${copied.value ? " Copied." : ""}`,
    );
    setBusy(false);
  };
  const submitPeople = (event: FormEvent) => {
    event.preventDefault();
    const emails = people
      .split(/[\s,;]+/)
      .map((email) => email.trim())
      .filter(Boolean);
    if (emails.length > 0) void shareWith({ people: emails });
  };
  const revoke = async (share: ShareView) => {
    try {
      await sources.revokeShare(share.id);
      await reread();
      toast("Revoked. It no longer opens.");
    } catch (error) {
      toast(`Atlas couldn't revoke it: ${reason(error)}`);
    }
  };

  if (shares.data?.reachable === false) return <DownloadInstead file={file} />;
  const open = shares.data?.shares ?? [];
  return (
    <section
      aria-label={`Sharing ${name}`}
      className="flex flex-col gap-3 rounded-paper px-4 py-3.5 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      {open.length === 0 ? (
        <p className="m-0 text-meta text-ink-2">{unshared(shares)}</p>
      ) : (
        <OpenShares shares={open} onRevoke={(share) => void revoke(share)} />
      )}
      {shares.data?.reachable === true && (
        <>
          <form onSubmit={submitPeople} className="flex flex-wrap items-center gap-2">
            <label className="flex min-w-0 flex-1 flex-col gap-1 text-faint text-ink-3">
              Share with people
              <input
                value={people}
                onChange={(event) => setPeople(event.target.value)}
                placeholder="dana@acme.com"
                className="rounded-[6px] bg-paper px-3 py-1.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair)]"
              />
            </label>
            <Button type="submit" variant="quiet" size="sm" disabled={busy || !people.trim()}>
              Share
            </Button>
          </form>
          <div className="flex flex-wrap items-center gap-2 text-faint text-ink-3">
            <label className="flex items-center gap-2">
              Or a link that ends in
              <select
                value={days}
                onChange={(event) => setDays(Number(event.target.value))}
                className="rounded-[6px] bg-paper px-2 py-1 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair)]"
              >
                {LINK_DAYS.map((count) => (
                  <option key={count} value={count}>
                    {count} {count === 1 ? "day" : "days"}
                  </option>
                ))}
              </select>
            </label>
            <Button
              variant="quiet"
              size="sm"
              disabled={busy}
              onClick={() => void shareWith({ days })}
            >
              Make link
            </Button>
          </div>
        </>
      )}
    </section>
  );
}

/** Share on an Atlas nobody else can reach: the file to send yourself, and why there's no link. */
function DownloadInstead({ file }: { file: SharedFile }) {
  const sources = useSources();
  const [busy, setBusy] = useState(false);
  const words = downloadWords(file);
  const download = async () => {
    setBusy(true);
    await downloadFile(sources, file);
    setBusy(false);
  };
  return (
    <section
      aria-label={`Sharing ${file.name}`}
      className="flex flex-wrap items-center gap-3 rounded-paper px-4 py-3.5 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <p className="m-0 min-w-0 flex-1 text-meta text-ink-2">
        Links need Atlas to be reachable from the internet.
      </p>
      {words && (
        <Button variant="quiet" size="sm" disabled={busy} onClick={() => void download()}>
          {words}
        </Button>
      )}
    </section>
  );
}

/** The shares open now, each with Copy link and Revoke. */
function OpenShares({
  shares,
  onRevoke,
}: {
  shares: ShareView[];
  onRevoke: (share: ShareView) => void;
}) {
  return (
    <ul aria-label="Shared with" className="m-0 flex list-none flex-col gap-2 p-0">
      {shares.map((share) => (
        <li key={share.id} className="flex flex-wrap items-center gap-2 text-meta">
          <span className="min-w-0 flex-1">
            <span className="block truncate">{whom(share)}</span>
            <span className="text-faint text-ink-3">{ends(share)}</span>
          </span>
          <Button variant="ghost" size="sm" onClick={() => void copy(share.url, true)}>
            Copy link
          </Button>
          <Button variant="ghost" size="sm" onClick={() => onRevoke(share)}>
            Revoke
          </Button>
        </li>
      ))}
    </ul>
  );
}

/** What the panel says when no share is listed: still reading, couldn't read, or none. */
function unshared({ isLoading, isError }: { isLoading: boolean; isError: boolean }): string {
  if (isLoading) return "Reading who it's shared with";
  return isError ? "Atlas can't read who it's shared with right now." : "Only you can open it.";
}

const whom = (share: ShareView) =>
  share.kind === "people" ? share.people.join(", ") : "Anyone with the link";

function ends(share: ShareView): string {
  if (share.expires_at === null) return "Until you revoke it";
  const day = new Date(share.expires_at * 1000).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
  return `Ends ${day}`;
}

/** Puts a share's link on the clipboard; says so when asked to. */
async function copy(url: string, say = false): Promise<boolean> {
  const copied = (await window.atlas.clipboard?.writeText(url).catch(() => false)) ?? false;
  if (say) toast(copied ? "Link copied." : url);
  return copied;
}
