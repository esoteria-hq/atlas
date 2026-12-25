import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type { AtlasBridge } from "../../../preload/bridge";
import type { WritingDraft } from "../../../shared/writing-preferences";
import { Modal, ModalText } from "../../components/modal";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { Group, Row, ROWS } from "./settings-parts";

const KEY = ["dictation-writing"];
type Writing = NonNullable<AtlasBridge["writing"]>;

export function WritingSettings({ writing }: { writing: Writing }) {
  const client = useQueryClient();
  const [editing, setEditing] = useState(false);
  const { data, isError, refetch } = useQuery({
    queryKey: KEY,
    queryFn: () => writing.read(),
    networkMode: "always",
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
  });
  const count = data?.apps.split("\n").filter((name) => name.trim()).length ?? 0;
  const summary = count
    ? `${count} ${count === 1 ? "app" : "apps"} · Review changes before typing`
    : "Off · Dictate keeps your words as spoken";
  if (!data && !isError) return null;
  return (
    <Group title="Writing">
      <ul className={ROWS}>
        <Row title="Polish dictation" sub={isError ? "Atlas couldn't read your choices." : summary}>
          {isError ? (
            <Button size="sm" onClick={() => void refetch()}>
              Try again
            </Button>
          ) : (
            <Button size="sm" onClick={() => setEditing(true)}>
              {count ? "Edit" : "Choose apps"}
            </Button>
          )}
        </Row>
      </ul>
      {editing && data && (
        <WritingDialog
          initial={data}
          writing={writing}
          close={() => setEditing(false)}
          saved={(draft) => {
            client.setQueryData(KEY, draft);
            setEditing(false);
          }}
        />
      )}
    </Group>
  );
}

function WritingDialog({
  initial,
  writing,
  close,
  saved,
}: {
  initial: WritingDraft;
  writing: Writing;
  close(): void;
  saved(draft: WritingDraft): void;
}) {
  const apps = useRef<HTMLTextAreaElement>(null);
  const [draft, setDraft] = useState(initial);
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const changed = draft.apps !== initial.apps || draft.spellings !== initial.spellings;
  const edit = (next: WritingDraft) => {
    setMessage("");
    setDraft(next);
  };
  const save = async () => {
    setSaving(true);
    const result = await attempt(writing.save(draft));
    const problem = result.ok ? result.value : "Atlas couldn't confirm your changes. Try again.";
    if (!problem) {
      saved(draft);
      return;
    }
    setMessage(problem);
    setSaving(false);
  };
  return (
    <Modal
      title="Polish dictation"
      sub={
        <span className="text-meta text-ink-3">
          “Tuesday, sorry, Thursday” becomes “Thursday” only if you accept the change.
        </span>
      }
      dirty={changed}
      initialFocusRef={apps}
      onClose={() => {
        if (!saving) close();
      }}
      foot={
        <>
          {message && (
            <p role="alert" className="m-0 mr-auto max-w-full flex-1 text-meta text-ink">
              {message}
            </p>
          )}
          <Button disabled={saving} onClick={close}>
            Cancel
          </Button>
          <Button variant="primary" disabled={saving || !changed} onClick={() => void save()}>
            Save
          </Button>
        </>
      }
    >
      <div className="flex flex-none flex-col gap-3">
        <ModalText
          className="gap-1"
          ref={apps}
          label="Apps"
          placeholder="e.g. Notes"
          hint="One name per line, as shown in the menu bar. Clear the list to turn off edits."
          value={draft.apps}
          disabled={saving}
          spellCheck={false}
          onChange={(event) => edit({ ...draft, apps: event.target.value })}
        />
        <ModalText
          className="gap-1"
          label="Custom spellings"
          placeholder="atlas labs => Atlas Labs"
          hint="One pair per line. Saved on this Mac until you sign out or switch profiles."
          value={draft.spellings}
          disabled={saving}
          spellCheck={false}
          onChange={(event) => edit({ ...draft, spellings: event.target.value })}
        />
      </div>
    </Modal>
  );
}
