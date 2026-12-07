// A provider's key sheet in Settings (Speech's cloud services, Search's providers): what Atlas does
// with the provider in one line, where the user makes a key (opened in their browser), and a masked
// box for it. Save hands the key to the page, which checks it with the provider: taken, the sheet
// closes with the provider's sentence; refused, the sentence stays in the sheet and the key in its
// box to fix. With a key saved, Test asks the provider again and Remove key takes it away. The key
// leaves the box only through Save. Props and callbacks only: the page makes the calls.
import { type FormEvent, useId, useState } from "react";
import { Drawer, DrawerField } from "../../components/drawer";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import type { KeyCheck } from "./provider-card";
import { notSaved } from "./settings-parts";

export interface KeySheetProps {
  /** "OpenAI". */
  provider: string;
  /** "Atlas sends what you say to OpenAI, which bills your account." */
  does: string;
  /** The provider's page where the user makes a key. */
  keysAt: string;
  /** A key for this provider is saved: Test and Remove key are offered. */
  saved: boolean;
  onSave: (key: string) => Promise<KeyCheck>;
  onTest: () => Promise<KeyCheck>;
  onRemove: () => Promise<void>;
  onClose: () => void;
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
}: KeySheetProps) {
  const formId = useId();
  const [key, setKey] = useState("");
  const [working, setWorking] = useState<Working>(null);
  const [heard, setHeard] = useState<Heard>(null);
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
    const checked = await attempt(onTest());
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
      toast(`Your ${provider} key is removed.`);
      onClose();
      return;
    }
    setHeard({ works: false, said: notSaved(removed.error) });
  };
  const busy = working !== null;
  return (
    <Drawer
      title={`${provider} key`}
      onClose={onClose}
      foot={
        <>
          <Button
            type="submit"
            form={formId}
            variant="primary"
            keepWidth
            disabled={busy || !key.trim()}
          >
            {working === "save" ? `Checking with ${provider}…` : "Save"}
          </Button>
          {saved && (
            <>
              <Button keepWidth disabled={busy} onClick={() => void test()}>
                {working === "test" ? "Testing…" : "Test"}
              </Button>
              <Button
                variant="deny"
                className="ml-auto"
                disabled={busy}
                onClick={() => void remove()}
              >
                Remove key
              </Button>
            </>
          )}
        </>
      }
    >
      <p className="m-0 text-body text-ink-2">{does}</p>
      <form id={formId} autoComplete="off" onSubmit={(event) => void save(event)}>
        <DrawerField
          alone
          label={`${provider} key`}
          type="password"
          autoComplete="off"
          spellCheck={false}
          value={key}
          disabled={busy}
          placeholder={saved ? "Paste a new key to replace yours" : ""}
          onChange={(event) => setKey(event.target.value)}
        />
      </form>
      <p className="m-0 text-faint text-ink-3">
        Make a key at{" "}
        <a
          href={keysAt}
          target="_blank"
          rel="noreferrer"
          className="text-ink underline underline-offset-[3px]"
        >
          {hostOf(keysAt)}
        </a>
        . Atlas keeps it in the key file on its computer and never shows it again.
      </p>
      {heard &&
        (heard.works ? (
          <output className="text-meta text-ink-2">{heard.said}</output>
        ) : (
          <p role="alert" className="m-0 text-meta text-ink-2">
            {heard.said}
          </p>
        ))}
    </Drawer>
  );
}
