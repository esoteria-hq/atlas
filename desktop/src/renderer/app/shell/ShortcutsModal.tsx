// ⌘/ (Ctrl+/ on Windows and Linux): keyboard shortcuts sheet with a live Send-key switch.
import { useState } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { Keycap } from "../../components/ui/keycap";
import { Switch } from "../../components/ui/switch";
import { setSendWithModEnter, useSendWithModEnter } from "../../store/composer-prefs";

interface ShortcutRow {
  label: string;
  keys: readonly string[];
}

interface ShortcutGroup {
  title: string;
  rows: readonly ShortcutRow[];
}

function isMac(): boolean {
  return typeof window !== "undefined" && window.atlas?.platform === "darwin";
}

function shortcutGroups(mod: string, sendWithModEnter: boolean): readonly ShortcutGroup[] {
  const sendKeys = sendWithModEnter ? [mod, "↵"] : ["Enter"];
  const newlineKeys = sendWithModEnter ? ["Enter"] : ["Shift", "↵"];
  return [
    {
      title: "Navigation",
      rows: [
        { label: "Search or ask", keys: [mod, "K"] },
        { label: "Keyboard shortcuts", keys: [mod, "/"] },
        { label: "Toggle sidebar", keys: [mod, "\\"] },
        { label: "Activity trail", keys: [mod, isMac() ? "⌥" : "Alt", "I"] },
        { label: "Dismiss menu, leave field, or go back", keys: ["Esc"] },
      ],
    },
    {
      title: "Composer",
      rows: [
        { label: "Send message", keys: sendKeys },
        { label: "Insert new line", keys: newlineKeys },
        { label: "Insert emoji", keys: [":emoji"] },
        { label: "Smart arrow (→)", keys: ["->"] },
        { label: "Continue list or quote", keys: ["- ", "1. ", "> "] },
      ],
    },
    {
      title: "Workspace",
      rows: [
        { label: "Reset split pane width", keys: ["Double-click divider"] },
        { label: "Reset focused divider", keys: ["Home"] },
        { label: "Pop out chat window", keys: ["Chat menu", "Open in new window"] },
      ],
    },
  ];
}

export function ShortcutsModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      {open && <ShortcutsSheet onClose={onClose} />}
    </Dialog>
  );
}

function ShortcutsSheet({ onClose }: { onClose: () => void }) {
  const sendWithModEnter = useSendWithModEnter();
  const [opener] = useState(() => document.activeElement);
  const mod = isMac() ? "⌘" : "Ctrl";
  const groups = shortcutGroups(mod, sendWithModEnter);

  const restoreFocus = (event: Event) => {
    event.preventDefault();
    if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
  };

  return (
    <DialogContent
      aria-label="Keyboard shortcuts"
      onCloseAutoFocus={restoreFocus}
      className="inset-x-0 top-[min(6vh,48px)] mx-auto flex max-h-[calc(100dvh-80px)] w-[min(560px,calc(100vw-32px))] animate-cap-in flex-col overflow-hidden rounded-sheet border border-hair-2 bg-paper-2 shadow-pop motion-reduce:animate-none"
    >
      <div className="flex flex-none items-center justify-between gap-3 border-b border-hair-2 px-5 py-3">
        <DialogTitle className="m-0 text-title font-medium text-ink">
          Keyboard shortcuts
        </DialogTitle>
        <Button variant="ghost" size="icon" aria-label="Close" onClick={onClose}>
          <Icon name="x" />
        </Button>
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-3.5 overflow-y-auto px-5 py-3.5">
        {groups.map((group) => (
          <section key={group.title} className="flex flex-col gap-1">
            <h3 className="m-0 text-faint font-medium tracking-wide text-ink-3 uppercase">
              {group.title}
            </h3>
            <ul className="m-0 flex list-none flex-col divide-y divide-hair-2 rounded-inset border border-hair-2 bg-paper p-0">
              {group.rows.map((row) => (
                <li
                  key={row.label}
                  className="flex items-center justify-between gap-3 px-3.5 py-1.5 text-meta text-ink"
                >
                  <span>{row.label}</span>
                  <span className="flex flex-none items-center gap-1">
                    {row.keys.map((key) => (
                      <Keycap key={key}>{key}</Keycap>
                    ))}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        ))}
        <div className="flex items-center justify-between gap-4 rounded-inset border border-hair-2 bg-paper px-3.5 py-2.5">
          <div className="flex min-w-0 flex-col gap-0.5">
            <span className="text-meta font-medium text-ink">Send with {mod}↵</span>
            <span className="text-faint text-ink-3">
              {sendWithModEnter
                ? `Enter adds a new line. Press ${mod}↵ to send.`
                : "Enter sends right away. Press Shift+↵ for a new line."}
            </span>
          </div>
          <Switch
            on={sendWithModEnter}
            onFlip={() => setSendWithModEnter(!sendWithModEnter)}
            label={`Send with ${mod}↵`}
          />
        </div>
      </div>
    </DialogContent>
  );
}
