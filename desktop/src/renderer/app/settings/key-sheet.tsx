// A provider's key sheet in Settings (Speech's cloud services, Search's providers, Language's
// providers and plans): what Atlas does with the provider in one line, any fields of the page's own
// above the key (Language's model and a model server's address), a masked box for the key, and
// where the user makes one (opened in their browser) or the page's own note. Save hands the key to
// the page, which checks it with the provider: taken, the sheet closes with the provider's
// sentence; refused, the sentence stays in the sheet, a command in it set as code, and the key in
// its box to fix. With a key saved, or typed where the page can test one before saving, Test asks
// the provider; with one saved, Remove key takes it away. The key leaves the box only through Save
// or Test. Props and callbacks only: the page makes the calls.
import { type FormEvent, type ReactNode, useId, useState } from "react";
import { Modal, ModalField } from "../../components/modal";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import type { KeyCheck } from "./provider-card";
import { Commands, notSaved } from "./settings-parts";

export interface KeySheetProps {
  /** "OpenAI". */
  provider: string;
  /** "Atlas sends what you say to OpenAI, which bills your account." */
  does: string;
  /** The provider's page where the user makes a key; none for a key the user doesn't make there
   * (a model server's, a plan's sign-in token). */
  keysAt?: string;
  /** A key for this provider is saved: Test and Remove key are offered. */
  saved: boolean;
  onSave: (key: string) => Promise<KeyCheck>;
  /** Tests the key typed, or the saved one when nothing is typed. */
  onTest: (typed: string) => Promise<KeyCheck>;
  /** Resolves with the words to say once removed; anything but words says the key is removed. */
  onRemove: () => Promise<unknown>;
  onClose: () => void;
  /** The sheet's title; "OpenAI key" when not given. */
  title?: string;
  /** The key box's label; "OpenAI key" when not given. */
  keyLabel?: string;
  /** Said under the key, after where keys are made, in place of the key file keeping it. */
  note?: ReactNode;
  /** The page's own fields, above the key. */
  children?: ReactNode;
  /** Save goes with the key box empty: a key the provider doesn't need, or the saved one kept. */
  keyOptional?: boolean;
  /** The page's own fields are filled in: Save waits until they are. */
  ready?: boolean;
  /** Save's words while the page checks; "Checking with OpenAI…" when not given. */
  checking?: string;
  /** Test is offered for a key typed and not yet saved. */
  testsTyped?: boolean;
  /** Remove key's words. */
  removeLabel?: string;
  /** Hears each change to the key typed, for a page that reads with it (Language's model list). */
  onKeyChange?: (typed: string) => void;
}

type Working = "save" | "test" | "remove" | null;

/** What the sheet last heard: a sentence that is good news, or one to act on. */
type Heard = { works: boolean; said: string } | null;

const hostOf = (url: string): string => (URL.canParse(url) ? new URL(url).host : url);

export function KeySheet({
  provider,
  does,
  keysAt,
  saved,
  onSave,
  onTest,
  onRemove,
  onClose,
  title,
  keyLabel,
  note,
  children,
  keyOptional = false,
  ready = true,
  checking,
  testsTyped = false,
  removeLabel = "Remove key",
  onKeyChange,
}: KeySheetProps) {
  const formId = useId();
  const [key, setKey] = useState("");
  const [working, setWorking] = useState<Working>(null);
  const [heard, setHeard] = useState<Heard>(null);
  const label = keyLabel ?? `${provider} key`;
  const save = async (event: FormEvent) => {
    event.preventDefault();
    setWorking("save");
    setHeard(null);
    const checked = await attempt(onSave(key.trim()));
    setWorking(null);
    if (checked.ok && checked.value.works) {
      toast(checked.value.said);
      onClose();
      return;
    }
    setHeard(checked.ok ? checked.value : { works: false, said: notSaved(checked.error) });
  };
  const test = async () => {
    setWorking("test");
    setHeard(null);
    const checked = await attempt(onTest(key.trim()));
    setWorking(null);
    setHeard(
      checked.ok
        ? checked.value
        : {
            works: false,
            said: notSaved(checked.error, { otherwise: "Atlas couldn't test the key. Try again." }),
          },
    );
  };
  const remove = async () => {
    setWorking("remove");
    setHeard(null);
    const removed = await attempt(onRemove());
    setWorking(null);
    if (removed.ok) {
      toast(typeof removed.value === "string" ? removed.value : `Your ${provider} key is removed.`);
      onClose();
      return;
    }
    setHeard({ works: false, said: notSaved(removed.error) });
  };
  const busy = working !== null;
  const tests = saved || (testsTyped && key.trim() !== "");
  return (
    <Modal
      title={title ?? `${provider} key`}
      onClose={onClose}
      foot={
        <>
          <Button
            type="submit"
            form={formId}
            variant="primary"
            className="order-last"
            keepWidth
            disabled={busy || !ready || (!keyOptional && !key.trim())}
          >
            {working === "save" ? (checking ?? `Checking with ${provider}…`) : "Save"}
          </Button>
          {tests && (
            <Button keepWidth disabled={busy} onClick={() => void test()}>
              {working === "test" ? "Testing…" : "Test"}
            </Button>
          )}
          {saved && (
            <Button
              variant="deny"
              className="order-first mr-auto"
              disabled={busy}
              onClick={() => void remove()}
            >
              {removeLabel}
            </Button>
          )}
        </>
      }
    >
      <p className="m-0 text-body text-ink-2">{does}</p>
      <form
        id={formId}
        autoComplete="off"
        className="flex flex-col gap-3"
        onSubmit={(event) => void save(event)}
      >
        {children}
        <ModalField
          label={label}
          type="password"
          autoComplete="off"
          spellCheck={false}
          value={key}
          disabled={busy}
          placeholder={
            saved
              ? keyOptional
                ? "Leave empty to keep your saved key"
                : "Paste a new key to replace yours"
              : ""
          }
          onChange={(event) => {
            setKey(event.target.value);
            onKeyChange?.(event.target.value);
          }}
        />
      </form>
      <p className="m-0 text-faint text-ink-3">
        {keysAt && (
          <>
            Make a key at{" "}
            <a
              href={keysAt}
              target="_blank"
              rel="noreferrer"
              className="text-ink underline underline-offset-[3px]"
            >
              {hostOf(keysAt)}
            </a>
            .{" "}
          </>
        )}
        {note ?? "Atlas keeps it on its own computer and never shows it again."}
      </p>
      {heard &&
        (heard.works ? (
          <output className="text-meta text-ink-2">
            <Commands words={heard.said} />
          </output>
        ) : (
          <p role="alert" className="m-0 text-meta text-ink-2">
            <Commands words={heard.said} />
          </p>
        ))}
    </Modal>
  );
}
