// The server compatibility takeover, the update preparing screen, and the update note on a screen
// with no rail, independent of engine reach; with the rail, a newer build's card sits in it
// (UpdateCard.tsx).
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef } from "react";
import appIcon from "../../assets/brand/app-icon.png";
import { cn } from "../../lib/utils";
import { MAX_BUILD_AGE_DAYS } from "../../../shared/client-version";
import { readyToInstall } from "../../../shared/update-phase";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { reinstall, UPDATING, useInstallUpdate, useUpdateState } from "./use-update";
import { useSelfHosted } from "../../api/self-hosted";

/** A newer Atlas on a screen with no rail (Welcome, Signed out, the plan): the version and Restart
 * to update, or nothing. */
export function UpdateNote() {
  const state = useUpdateState();
  const { busy, failure, install, check } = useInstallUpdate();
  const version = state?.latest;
  // A build that can't install itself still shows it: the press says why.
  if (!state || state.tooOld) return null;
  if ((!version || !state.available) && state.error && state.checks)
    return (
      <span className="inline-flex items-center gap-2 text-meta">
        <output>{state.error}</output>
        <Button size="sm" disabled={busy} onClick={() => void check()}>
          Retry update
        </Button>
      </span>
    );
  if (!version || !state.available) return null;
  const retry = state.phase === "failed";
  const downloading = state.phase === "downloading" || state.phase === "checking";
  const error = failure ?? state.error;
  const label = `Update Atlas to ${version}. Atlas restarts; your work stays where it is.`;
  return (
    <span className="relative inline-flex flex-none items-center gap-2">
      <span className="text-meta whitespace-nowrap text-ink-3">Atlas {version} is available</span>
      <Button
        size="sm"
        title={error ?? label}
        aria-label={label}
        disabled={busy || downloading || state.phase === "verifying"}
        onClick={() => void (retry ? check() : install())}
      >
        <Icon name="upload" size="s" />
        {busy
          ? UPDATING
          : retry
            ? "Retry update"
            : downloading
              ? `Downloading ${state.progress ?? 0}%`
              : "Restart to update"}
      </Button>
      {error && (
        <output className="absolute top-[calc(100%+6px)] right-0 z-5 w-max max-w-[280px] rounded-[6px] border border-hair-2 bg-paper px-2.5 py-1.5 text-meta text-ink shadow-pop">
          {error}
        </output>
      )}
    </span>
  );
}

/** The window, held under the too-old notice while this app is older than the server talks to. */
export function UpdateRequired({
  children,
  preparing = false,
}: {
  children: ReactNode;
  preparing?: boolean;
}) {
  const state = useUpdateState();
  const blocked = state?.tooOld === true;
  return (
    <>
      <div inert={blocked || preparing} className="contents">
        {children}
      </div>
      {preparing && (
        <div role="status" className="fixed inset-0 z-96 grid place-items-center bg-paper/90">
          Saving your drafts and preparing the update…
        </div>
      )}
      {blocked && <TooOld state={state} />}
    </>
  );
}

/** What the notice says as the update goes: being fetched, ready to restart, or held. */
function noticeWords(state: NonNullable<ReturnType<typeof useUpdateState>>) {
  const version = state.latest ?? "the new version";
  if (readyToInstall(state))
    return {
      title: "Update ready",
      line: "Restart to finish. It takes a few seconds, and your chats and work stay where they are.",
    };
  if (state.phase === "downloading" || state.phase === "checking")
    return {
      title: `Getting Atlas ${version} ready`,
      line: "Downloading the update. You can keep this window open.",
    };
  return { title: "Update Atlas to keep going", line: null };
}

/** The whole window while this build is too old: Atlas's icon, where the
 * update is, its progress, the version, one key, and the download for when a restart can't. */
function TooOld({ state }: { state: NonNullable<ReturnType<typeof useUpdateState>> }) {
  const { busy, failure, install, check } = useInstallUpdate();
  const box = useRef<HTMLDivElement>(null);
  const download = useDownloadPage();
  const selfHosted = useSelfHosted();
  useEffect(() => {
    // The notice itself takes focus: its key may be held while Atlas hasn't answered.
    box.current?.focus();
    // The window's own keys (⌘K, Escape-back) hear nothing while the notice holds it.
    const hold = (event: KeyboardEvent) => {
      const target = event.target instanceof Node ? event.target : null;
      const inside = box.current?.contains(target) ?? false;
      if (event.key === "Tab" || (inside && (event.key === "Enter" || event.key === " "))) return;
      event.stopPropagation();
      if (!inside || event.metaKey || event.ctrlKey || event.key === "Escape")
        event.preventDefault();
    };
    window.addEventListener("keydown", hold, true);
    return () => window.removeEventListener("keydown", hold, true);
  }, []);
  const ready = readyToInstall(state);
  const fetching = state.phase === "downloading" || state.phase === "checking";
  const words = noticeWords(state);
  const progress = ready ? 100 : fetching ? (state.progress ?? 0) : 0;
  // Plum only while it moves (Fable 2026-11-13): downloading or checking. Finished or waiting is
  // ink; an update that did not go wears the warning colour.
  const fill = fetching ? "bg-work" : state.phase === "failed" ? "bg-warn" : "bg-ink";
  return (
    <div
      ref={box}
      tabIndex={-1}
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="update-required"
      aria-describedby="update-required-why"
      className="fixed inset-0 z-95 grid place-items-center bg-paper p-4 outline-none"
    >
      <div className="flex w-full max-w-[min(440px,100%)] flex-col items-center text-center">
        <img src={appIcon} alt="" className="mb-6 size-[92px] rounded-[16px]" />
        <b id="update-required" className="text-[1.1875rem] font-bold">
          {words.title}
        </b>
        {words.line && <p className="m-0 mt-2 text-meta text-ink-3">{words.line}</p>}
        {state.available && state.canUpdate && (
          <div
            role="progressbar"
            aria-label="Update"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progress}
            className="mt-6 h-1.5 w-[300px] max-w-full overflow-hidden rounded-full bg-paper-3"
          >
            <i
              data-fill={fill}
              className={cn(
                "block h-full rounded-full transition-[width] duration-300 motion-reduce:transition-none",
                fill,
              )}
              style={{ width: `${progress}%` }}
            />
          </div>
        )}
        {state.latest && (
          <p className="m-0 mt-3.5 text-meta text-ink-3 tabular-nums">
            Atlas {state.latest}
            {fetching ? ` · ${progress}%` : ""}
          </p>
        )}
        <p id="update-required-why" className="m-0 mt-2 text-faint text-ink-3">
          {state.tooOldBecause === "age" ? (
            `This version (${state.current}) is more than ${MAX_BUILD_AGE_DAYS} days old, and Atlas ${state.latest ?? "a newer version"} is out. Nothing is lost.`
          ) : (
            <>
              This version ({state.current}) is older than your Atlas can talk to
              {(state.minVersion ?? state.latest)
                ? `; it needs ${state.minVersion ?? state.latest}`
                : ""}
              . Nothing is lost.
            </>
          )}
        </p>
        {!state.canUpdate && (
          <output className="mt-3 text-meta">{reinstall(selfHosted)} to update this build.</output>
        )}
        {state.error && <output className="mt-3 text-meta">{state.error}</output>}
        {failure && <output className="mt-3 text-meta">{failure}</output>}
        <div className="mt-5 flex flex-wrap justify-center gap-2">
          {ready || !state.canUpdate ? (
            <Button variant="primary" disabled={busy || !ready} onClick={() => void install()}>
              {busy ? UPDATING : "Restart to update"}
            </Button>
          ) : fetching ? (
            <Button disabled>Downloading…</Button>
          ) : (
            <Button disabled={busy} onClick={() => void check()}>
              {state.phase === "failed" ? "Try again" : "Check for updates"}
            </Button>
          )}
        </div>
        {download && (
          <a
            href={download}
            target="_blank"
            rel="noreferrer"
            className="mt-4 text-faint text-ink-3 underline underline-offset-[3px] hover:text-ink"
          >
            Download the latest version
          </a>
        )}
      </div>
    </div>
  );
}

/** The newest Mac app's page at this Atlas's own address (the gateway's `/download`), or null for
 * a developer's local engine, which has none. */
function useDownloadPage(): string | null {
  const server = useQuery({
    queryKey: ["connection-server"],
    queryFn: async () => (await window.atlas.connection())?.serverUrl ?? "",
  }).data;
  return server?.startsWith("https://") ? `${server}/download` : null;
}
