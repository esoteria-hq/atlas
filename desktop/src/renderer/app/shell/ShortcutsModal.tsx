// ⌘/ (Ctrl+/ on Windows and Linux): keyboard shortcuts sheet with editable Code shortcuts and a
// live Send-key switch.
import { useState } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { Keycap } from "../../components/ui/keycap";
import { Switch } from "../../components/ui/switch";
import { type ShortcutCaptureOutcome, useShortcutCapture } from "../../lib/use-custom-shortcut";
import {
  CODE_SHORTCUT_ACTIONS,
  type CodeShortcutAction,
  codeShortcutLabel,
  formatShortcutKeys,
  hasCustomCodeShortcuts,
  isMacPlatform,
  resetCodeShortcuts,
  setCodeShortcut,
  useCodeShortcutMap,
} from "../../store/code-shortcuts";
import { setSendWithModEnter, useSendWithModEnter } from "../../store/composer-prefs";

interface ShortcutRow {
  label: string;
  keys: readonly string[];
}

interface ShortcutGroup {
  title: string;
  rows: readonly ShortcutRow[];
}

interface ShortcutFeedback {
  action: CodeShortcutAction;
  message: string;
}

function shortcutGroups(
  mod: string,
  mac: boolean,
  sendWithModEnter: boolean,
): readonly ShortcutGroup[] {
  const sendKeys = sendWithModEnter ? [mod, "↵"] : ["Enter"];
  const newlineKeys = sendWithModEnter ? ["Enter"] : ["Shift", "↵"];
  return [
    {
      title: "Navigation",
      rows: [
        { label: "Search or ask", keys: [mod, "K"] },
        { label: "Keyboard shortcuts", keys: [mod, "/"] },
        { label: "Toggle sidebar", keys: mac ? ["⌃", "⌘", "S"] : ["Ctrl", "B"] },
        { label: "Activity trail", keys: [mod, mac ? "⌥" : "Alt", "I"] },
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
  const codeShortcuts = useCodeShortcutMap();
  const [opener] = useState(() => document.activeElement);
  const [editing, setEditing] = useState<CodeShortcutAction | null>(null);
  const [feedback, setFeedback] = useState<ShortcutFeedback | null>(null);
  const mac = isMacPlatform();
  const mod = mac ? "⌘" : "Ctrl";
  const groups = shortcutGroups(mod, mac, sendWithModEnter);
  const customized = hasCustomCodeShortcuts(codeShortcuts);

  const cancelEdit = () => {
    setEditing(null);
    setFeedback(null);
  };

  const handleOutcome = (outcome: ShortcutCaptureOutcome) => {
    if (!editing) return;
    if (outcome.kind === "missing_modifier") {
      setFeedback({
        action: editing,
        message: mac ? "Include ⌘, Option, or Ctrl with a key." : "Include Ctrl or Alt with a key.",
      });
      return;
    }
    if (outcome.kind === "reserved") {
      setFeedback({
        action: editing,
        message: "That shortcut is reserved. Try another combination.",
      });
      return;
    }
    const result = setCodeShortcut(editing, outcome.combo);
    if (result.ok) {
      setEditing(null);
      setFeedback(null);
      return;
    }
    const message =
      result.reason === "conflict"
        ? `Already used by ${codeShortcutLabel(result.conflictWith)}.`
        : "That shortcut can't be used here. Try another combination.";
    setFeedback({ action: editing, message });
  };

  useShortcutCapture(editing !== null, handleOutcome, cancelEdit);

  const restoreFocus = (event: Event) => {
    event.preventDefault();
    if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
  };

  return (
    <DialogContent
      aria-label="Keyboard shortcuts"
      onCloseAutoFocus={restoreFocus}
      onEscapeKeyDown={(event) => {
        if (editing !== null) {
          event.preventDefault();
          cancelEdit();
        }
      }}
      size="md"
      className="overflow-hidden"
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
        <section className="flex flex-col gap-1" aria-label="Code & Workspace shortcuts">
          <div className="flex items-center justify-between gap-2">
            <h3 className="m-0 text-faint font-medium text-ink-3">Code &amp; Workspace</h3>
            {customized && (
              <Button
                type="button"
                variant="faint"
                size="sm"
                onClick={() => {
                  resetCodeShortcuts();
                  setEditing(null);
                  setFeedback(null);
                }}
              >
                Reset defaults
              </Button>
            )}
          </div>
          <ul className="m-0 flex list-none flex-col divide-y divide-hair-2 rounded-inset border border-hair-2 bg-paper p-0">
            {CODE_SHORTCUT_ACTIONS.map((entry) => {
              const isEditing = editing === entry.action;
              const keys = formatShortcutKeys(codeShortcuts[entry.action], mac);
              const rowFeedback = feedback?.action === entry.action ? feedback.message : null;
              return (
                <li
                  key={entry.action}
                  data-shortcut-action={entry.action}
                  className="flex flex-col gap-1 px-3.5 py-1.5 text-meta text-ink"
                >
                  <div className="flex items-center justify-between gap-3">
                    <span>{entry.label}</span>
                    <div className="flex flex-none items-center gap-1.5">
                      {isEditing ? (
                        <>
                          <span className="text-faint text-ink-2">Press keys…</span>
                          <Keycap>Esc</Keycap>
                          <Button type="button" variant="faint" size="sm" onClick={cancelEdit}>
                            Cancel
                          </Button>
                        </>
                      ) : (
                        <>
                          <span className="flex flex-none items-center gap-1">
                            {keys.map((key) => (
                              <Keycap key={key}>{key}</Keycap>
                            ))}
                          </span>
                          <Button
                            type="button"
                            variant="faint"
                            size="sm"
                            aria-label={`Edit ${entry.label}`}
                            onClick={() => {
                              setEditing(entry.action);
                              setFeedback(null);
                            }}
                          >
                            Edit
                          </Button>
                        </>
                      )}
                    </div>
                  </div>
                  {rowFeedback && (
                    <p role="status" className="m-0 text-faint text-ink-2">
                      {rowFeedback}
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
        {groups.map((group) => (
          <section key={group.title} className="flex flex-col gap-1">
            <h3 className="m-0 text-faint font-medium text-ink-3">{group.title}</h3>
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
