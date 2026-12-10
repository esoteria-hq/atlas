// A Doc in the side pane, edited by the user and Atlas in versions
// (docs/adr/2026-11-02-docs-are-edited-by-the-user-and-atlas-in-versions.md).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { DocView } from "../../../contract/generated";
import type { OpenFile } from "../../api/files";
import { useFilesApi } from "../../api/published-files";
import { Markdown } from "../../components/markdown";
import { ReadFailed } from "../../components/page";
import { Button } from "../../components/ui/button";
import { FOLLOW_MS } from "./CanvasFrame";

export function DocPane({ file }: { file: OpenFile }) {
  const filesApi = useFilesApi();
  const [editing, setEditing] = useState(false);
  const doc = useQuery({
    queryKey: ["doc", file.id],
    queryFn: () => filesApi.doc(file.id),
    // Atlas's changes show while it is read; an edit in progress isn't moved under the user.
    refetchInterval: (query) => (editing || query.state.status === "error" ? false : FOLLOW_MS),
  });
  const shown = doc.data;
  if (doc.isError)
    return <ReadFailed what="this Doc" onRetry={() => void doc.refetch()} busy={doc.isFetching} />;
  if (shown === null)
    return (
      <p role="status" className="m-0 text-meta text-ink-3">
        This Doc isn&apos;t kept any more.
      </p>
    );
  if (!shown)
    return (
      <p role="status" className="m-0 text-meta text-ink-3">
        Opening the Doc
      </p>
    );
  if (editing)
    return (
      <DocEditor
        fileId={file.id}
        doc={shown}
        newest={async () => (await doc.refetch()).data ?? null}
        done={() => setEditing(false)}
      />
    );
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      <div className="flex items-center gap-2 text-meta text-ink-3">
        <span>{shown.by === "user" ? "You edited it last" : "Atlas wrote it last"}</span>
        <Button variant="quiet" size="sm" className="ml-auto" onClick={() => setEditing(true)}>
          Edit
        </Button>
      </div>
      <Markdown text={shown.body} variant="document" />
    </div>
  );
}

function DocEditor({
  fileId,
  doc,
  newest,
  done,
}: {
  fileId: string;
  doc: DocView;
  newest: () => Promise<DocView | null>;
  done: () => void;
}) {
  const filesApi = useFilesApi();
  const queries = useQueryClient();
  const [from, setFrom] = useState(doc.version);
  const [text, setText] = useState(doc.body);
  const [saving, setSaving] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const save = () => {
    setSaving(true);
    setRefused(null);
    filesApi
      .saveDoc(fileId, text, from)
      .then((answer) => {
        if (answer.refused) return setRefused(answer.refused);
        queries.setQueryData(["doc", fileId], answer.doc);
        done();
      })
      .catch(() => setRefused("Atlas couldn't save it. Try again."))
      .finally(() => setSaving(false));
  };
  const openNewest = () =>
    void newest().then((now) => {
      if (!now) return;
      setFrom(now.version);
      setText(now.body);
      setRefused(null);
    });
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      <textarea
        data-raw="editor"
        aria-label={doc.title}
        className="min-h-[50vh] w-full flex-1 resize-none rounded-[6px] bg-paper-2 p-3 font-mono text-meta text-ink shadow-lift"
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      {refused && (
        <p role="alert" className="m-0 text-meta text-ink-2">
          {refused}
        </p>
      )}
      <div className="flex items-center gap-2">
        {refused && (
          <Button variant="quiet" size="sm" onClick={openNewest}>
            Open its newest version
          </Button>
        )}
        <Button variant="quiet" size="sm" className="ml-auto" onClick={done}>
          Cancel
        </Button>
        <Button size="sm" disabled={saving} onClick={save}>
          Save
        </Button>
      </div>
    </div>
  );
}
