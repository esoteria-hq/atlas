// Floating skill inspect modal with folder browser, in-app text editor, stale-edit guard,
// versioned History, and Roll back confirmation.
import { type ChangeEvent, useRef, useState } from "react";
import type {
  SkillFileEntry,
  SkillFileReadResult,
  SkillKind,
  SkillRevisionView,
  SkillView,
} from "../../../contract/generated";
import { failureWords } from "../../api";
import { useSkillActions, useSkillFileRead, useSkillHistory } from "../../api/skills";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { Modal, ModalInput } from "../../components/modal";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Segmented } from "../../components/ui/segmented";
import { Switch } from "../../components/ui/switch";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { FactRows } from "../connectors";
import { RollbackConfirmModal, SkillHistoryPane } from "./SkillHistoryPane";

type ModalTab = "files" | "history";

function skillKindOf(skill: SkillView): SkillKind {
  if (skill.kind) return skill.kind;
  if (skill.origin === "personal") return "personal";
  if (skill.connector) return "connector";
  return "builtin";
}

function displayTitle(name: string): string {
  const words = name.replaceAll("-", " ").trim();
  return words ? words.slice(0, 1).toUpperCase() + words.slice(1) : name;
}

function skillInitials(name: string): string {
  const parts = name.split("-").filter(Boolean);
  if (parts.length >= 2) return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase();
  return name.slice(0, 2).toUpperCase() || "SK";
}

function stripSkillFrontmatter(raw: string): string {
  return raw.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n*/, "").trim() || raw;
}

function formatBytes(size: number): string {
  if (size >= 1024 * 1024) return `${(size / (1024 * 1024)).toFixed(1)} MB`;
  if (size >= 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${size} B`;
}

function bytesToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(binary);
}

function uploadPathFor(fileName: string): string {
  const clean = fileName.trim().replaceAll("\\", "/").split("/").pop() || "attachment.bin";
  const lower = clean.toLowerCase();
  const isText =
    lower.endsWith(".md") ||
    lower.endsWith(".txt") ||
    lower.endsWith(".json") ||
    lower.endsWith(".yaml") ||
    lower.endsWith(".yml") ||
    lower.endsWith(".csv") ||
    lower.endsWith(".py");
  return isText ? `references/${clean}` : `assets/${clean}`;
}

export function SkillInspectModal({ skill, onClose }: { skill: SkillView; onClose: () => void }) {
  const kind = skillKindOf(skill);
  const personal = kind === "personal";
  const actions = useSkillActions();
  const offline = useOffline();

  const [tab, setTab] = useState<ModalTab>("files");
  const [selectedPath, setSelectedPath] = useState("SKILL.md");
  const [viewMode, setViewMode] = useState<"edit" | "preview">(personal ? "edit" : "preview");
  const [draftState, setDraftState] = useState<{ key: string; value: string } | null>(null);
  const [editNote, setEditNote] = useState("");
  const [staleReason, setStaleReason] = useState<string | null>(null);
  const [refusedReason, setRefusedReason] = useState<string | null>(null);
  const [addingFile, setAddingFile] = useState(false);
  const [newFilePath, setNewFilePath] = useState("");
  const [saving, setSaving] = useState(false);
  const [toggling, setToggling] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [expandedDiffId, setExpandedDiffId] = useState<string | null>(null);
  const [pendingRollback, setPendingRollback] = useState<SkillRevisionView | null>(null);
  const [rollingBack, setRollingBack] = useState(false);

  const fileRead = useSkillFileRead(skill.id, selectedPath);
  const historyRead = useSkillHistory(skill.id, personal);
  const loaded = fileRead.data ?? null;
  const revisions = historyRead.data?.revisions ?? [];

  const syncedKey = loaded ? `${loaded.file_path}:${loaded.sha256}` : "";
  const serverContent = loaded?.editable ? (loaded.content ?? "") : "";
  const draft = draftState && draftState.key === syncedKey ? draftState.value : serverContent;
  const openedSha = loaded?.sha256 ?? null;
  const setDraft = (next: string) => setDraftState({ key: syncedKey, value: next });

  const isDirty = Boolean(personal && loaded && loaded.editable && draft !== serverContent);

  const selectPath = (nextPath: string) => {
    setSelectedPath(nextPath);
    setDraftState(null);
    setStaleReason(null);
    setRefusedReason(null);
    setEditNote("");
  };

  const flipEnabled = async () => {
    setToggling(true);
    const done = await attempt(actions.setEnabled(skill.id, !skill.enabled));
    if (!done.ok) toast(failureWords(done.error, "Atlas could not save that. Nothing changed."));
    setToggling(false);
  };

  const removeSkill = async () => {
    setRemoving(true);
    const done = await attempt(actions.removeSkill(skill.id));
    setRemoving(false);
    if (!done.ok) {
      toast(failureWords(done.error, "Atlas could not remove that skill."));
      return;
    }
    toast(`${displayTitle(skill.name)} was removed.`);
    onClose();
  };

  const saveFile = async () => {
    if (!loaded || !loaded.editable || staleReason) return;
    setSaving(true);
    setRefusedReason(null);
    const cleanNote = editNote.trim();
    const done = await attempt(
      actions.writeFile(skill.id, selectedPath, {
        content: draft,
        openedSha256: openedSha,
        ...(cleanNote ? { summary: cleanNote } : {}),
      }),
    );
    setSaving(false);
    if (!done.ok) {
      setRefusedReason(failureWords(done.error, "Atlas could not save that file."));
      return;
    }
    const res = done.value;
    if (res.status === "stale") {
      setStaleReason(res.reason || "This file changed while you had it open.");
      return;
    }
    if (res.status === "refused") {
      setRefusedReason(res.reason || "Atlas could not save that file.");
      return;
    }
    setDraftState(null);
    setEditNote("");
    toast(`Saved ${selectedPath}.`);
  };

  const loadCurrentFile = async () => {
    setDraftState(null);
    setStaleReason(null);
    setRefusedReason(null);
    const refreshed = await fileRead.refetch();
    if (refreshed.data) {
      setEditNote("");
      toast("Loaded the current file.");
    }
  };

  const createTextFile = async () => {
    let clean = newFilePath.trim().replace(/^\/+/, "");
    if (!clean) return;
    if (!clean.includes(".")) clean += ".md";
    const heading =
      clean
        .split("/")
        .pop()
        ?.replace(/\.[^.]+$/, "")
        .replaceAll("-", " ") || "Notes";
    const starter = `# ${heading}\n\n`;
    setSaving(true);
    setRefusedReason(null);
    const done = await attempt(
      actions.writeFile(skill.id, clean, {
        content: starter,
        openedSha256: null,
        summary: `Added ${clean}`,
      }),
    );
    setSaving(false);
    if (!done.ok) {
      setRefusedReason(failureWords(done.error, "Atlas could not add that file."));
      return;
    }
    if (done.value.status !== "saved") {
      setRefusedReason(done.value.reason || "Atlas could not add that file.");
      return;
    }
    setAddingFile(false);
    setNewFilePath("");
    selectPath(clean);
    setViewMode("edit");
    toast(`Added ${clean}.`);
  };

  const handleUpload = async (event: ChangeEvent<HTMLInputElement>, replacePath?: string) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const targetPath = replacePath ?? uploadPathFor(file.name);
    const buffer = await file.arrayBuffer();
    setSaving(true);
    setRefusedReason(null);
    const done = await attempt(
      actions.writeFile(skill.id, targetPath, {
        contentBase64: bytesToBase64(buffer),
        openedSha256: replacePath ? openedSha : null,
        summary: replacePath ? `Replaced ${targetPath}` : `Added ${targetPath}`,
      }),
    );
    setSaving(false);
    if (!done.ok) {
      setRefusedReason(failureWords(done.error, "Atlas could not upload that file."));
      return;
    }
    if (done.value.status === "stale") {
      setStaleReason(done.value.reason || "This file changed while you had it open.");
      return;
    }
    if (done.value.status === "refused") {
      setRefusedReason(done.value.reason || "Atlas could not upload that file.");
      return;
    }
    selectPath(targetPath);
    toast(replacePath ? `Replaced ${targetPath}.` : `Added ${targetPath}.`);
  };

  const deleteCurrentFile = async () => {
    if (!loaded || selectedPath === "SKILL.md") return;
    setSaving(true);
    setRefusedReason(null);
    const done = await attempt(
      actions.deleteFile(skill.id, selectedPath, { openedSha256: openedSha }),
    );
    setSaving(false);
    if (!done.ok) {
      setRefusedReason(failureWords(done.error, "Atlas could not remove that file."));
      return;
    }
    if (done.value.status === "stale") {
      setStaleReason(done.value.reason || "This file changed while you had it open.");
      return;
    }
    if (done.value.status === "refused") {
      setRefusedReason(done.value.reason || "Atlas could not remove that file.");
      return;
    }
    toast(`Removed ${selectedPath}.`);
    selectPath("SKILL.md");
  };

  const confirmRollback = async () => {
    if (!pendingRollback) return;
    setRollingBack(true);
    const done = await attempt(actions.rollback(skill.id, pendingRollback.id));
    setRollingBack(false);
    if (!done.ok) {
      toast(failureWords(done.error, "Atlas could not roll back this skill."));
      return;
    }
    setDraftState(null);
    setPendingRollback(null);
    setSelectedPath("SKILL.md");
    toast("Skill files rolled back.");
  };

  const title = displayTitle(skill.name);
  const sourceLabel =
    kind === "personal" ? "Personal skill" : kind === "template" ? "Role workflow" : "Built-in";
  const quotaNote = loaded
    ? `${formatBytes(loaded.total_bytes)} of ${formatBytes(loaded.max_package_bytes)}`
    : null;

  return (
    <>
      <Modal
        size="lg"
        dirty={isDirty}
        title={title}
        mark={
          <span
            aria-hidden="true"
            className="grid size-9 flex-none place-items-center rounded-inset bg-paper text-faint font-medium text-ink-2"
          >
            {skillInitials(skill.name)}
          </span>
        }
        sub={
          <div className="flex flex-wrap items-center gap-1.5 text-faint text-ink-3">
            <code className="font-mono">/{skill.name}</code>
            <span aria-hidden="true">·</span>
            <span>{sourceLabel}</span>
            {quotaNote && (
              <>
                <span aria-hidden="true">·</span>
                <span className="tabular-nums">{quotaNote}</span>
              </>
            )}
          </div>
        }
        onClose={onClose}
        foot={
          isDirty && tab === "files" ? (
            <>
              <span className="mr-auto text-faint text-ink-3">
                Unsaved edits in <code className="font-mono">{selectedPath}</code>
              </span>
              <Button
                variant="quiet"
                disabled={saving}
                onClick={() => {
                  setDraftState(null);
                  setEditNote("");
                  setStaleReason(null);
                  setRefusedReason(null);
                }}
              >
                Discard
              </Button>
              <Button
                variant="primary"
                disabled={offline || saving || Boolean(staleReason)}
                onClick={() => void saveFile()}
              >
                {saving ? "Saving" : "Save file"}
              </Button>
            </>
          ) : (
            <>
              {personal && (
                <Button
                  variant="sever"
                  className="mr-auto"
                  disabled={offline || removing}
                  onClick={() => void removeSkill()}
                >
                  {removing ? "Removing" : "Remove skill"}
                </Button>
              )}
              <Button variant="primary" onClick={onClose}>
                Done
              </Button>
            </>
          )
        }
      >
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-paper bg-paper px-3.5 py-2.5 shadow-line">
          {personal ? (
            <Segmented<ModalTab>
              label="Skill views"
              size="sm"
              value={tab}
              options={[
                { value: "files", label: "Files", count: loaded?.files.length ?? 1 },
                { value: "history", label: "History", count: revisions.length },
              ]}
              onChange={(next) => setTab(next)}
            />
          ) : (
            <span className="text-body font-medium text-ink">
              {skill.enabled ? "Active for Atlas" : "Off"}
            </span>
          )}
          <div className="flex items-center gap-2.5">
            {personal && (
              <span className="text-faint font-medium text-ink-2">
                {skill.enabled ? "Active for Atlas" : "Off"}
              </span>
            )}
            <Switch
              on={skill.enabled}
              label={`Enable ${title}`}
              disabled={offline || toggling}
              onFlip={() => void flipEnabled()}
            />
          </div>
        </div>

        {!personal && (
          <>
            {skill.description && <p className="m-0 text-body text-ink-2">{skill.description}</p>}
            <FactRows
              rows={[
                [
                  "spark",
                  "Command",
                  <code key="cmd" className="font-mono">
                    /{skill.name}
                  </code>,
                ],
                ["book", "Source", sourceLabel],
                ...(skill.category ? ([["layers", "Category", skill.category]] as const) : []),
              ]}
            />
          </>
        )}

        {tab === "files" || !personal ? (
          <SkillFilesWorkspace
            personal={personal}
            offline={offline}
            saving={saving}
            loading={fileRead.isPending && !loaded}
            failed={fileRead.isError && !loaded}
            loaded={loaded}
            selectedPath={selectedPath}
            viewMode={viewMode}
            draft={draft}
            isDirty={isDirty}
            editNote={editNote}
            staleReason={staleReason}
            refusedReason={refusedReason}
            addingFile={addingFile}
            newFilePath={newFilePath}
            onSelectPath={selectPath}
            onToggleView={() => setViewMode((m) => (m === "edit" ? "preview" : "edit"))}
            onDraftChange={setDraft}
            onEditNoteChange={setEditNote}
            onToggleAddFile={() => setAddingFile((v) => !v)}
            onNewFilePathChange={setNewFilePath}
            onCreateTextFile={() => void createTextFile()}
            onCancelAddFile={() => {
              setAddingFile(false);
              setNewFilePath("");
            }}
            onUpload={(e, replacePath) => void handleUpload(e, replacePath)}
            onLoadCurrent={() => void loadCurrentFile()}
            onDeleteFile={() => void deleteCurrentFile()}
          />
        ) : (
          <SkillHistoryPane
            loading={historyRead.isPending && !historyRead.data}
            revisions={revisions}
            expandedDiffId={expandedDiffId}
            offline={offline}
            onToggleDiff={(id) => setExpandedDiffId((prev) => (prev === id ? null : id))}
            onRequestRollback={setPendingRollback}
          />
        )}
      </Modal>

      {pendingRollback && (
        <RollbackConfirmModal
          revision={pendingRollback}
          busy={rollingBack}
          onCancel={() => setPendingRollback(null)}
          onConfirm={() => void confirmRollback()}
        />
      )}
    </>
  );
}

function SkillFilesWorkspace({
  personal,
  offline,
  saving,
  loading,
  failed,
  loaded,
  selectedPath,
  viewMode,
  draft,
  isDirty,
  editNote,
  staleReason,
  refusedReason,
  addingFile,
  newFilePath,
  onSelectPath,
  onToggleView,
  onDraftChange,
  onEditNoteChange,
  onToggleAddFile,
  onNewFilePathChange,
  onCreateTextFile,
  onCancelAddFile,
  onUpload,
  onLoadCurrent,
  onDeleteFile,
}: {
  personal: boolean;
  offline: boolean;
  saving: boolean;
  loading: boolean;
  failed: boolean;
  loaded: SkillFileReadResult | null;
  selectedPath: string;
  viewMode: "edit" | "preview";
  draft: string;
  isDirty: boolean;
  editNote: string;
  staleReason: string | null;
  refusedReason: string | null;
  addingFile: boolean;
  newFilePath: string;
  onSelectPath: (path: string) => void;
  onToggleView: () => void;
  onDraftChange: (value: string) => void;
  onEditNoteChange: (value: string) => void;
  onToggleAddFile: () => void;
  onNewFilePathChange: (value: string) => void;
  onCreateTextFile: () => void;
  onCancelAddFile: () => void;
  onUpload: (event: ChangeEvent<HTMLInputElement>, replacePath?: string) => void;
  onLoadCurrent: () => void;
  onDeleteFile: () => void;
}) {
  const uploadInputRef = useRef<HTMLInputElement>(null);
  const replaceInputRef = useRef<HTMLInputElement>(null);
  const files: readonly SkillFileEntry[] = loaded?.files ?? [];
  const showRail = personal || files.length > 1;

  if (loading) {
    return (
      <div className="rounded-paper bg-paper p-4 text-faint text-ink-3 shadow-line">
        Loading files…
      </div>
    );
  }
  if (failed || !loaded) {
    return (
      <div className="rounded-paper bg-paper p-4 text-faint text-ink-3 shadow-line">
        Could not load this skill.
      </div>
    );
  }

  return (
    <div
      className={cn(
        "grid items-start gap-3.5",
        showRail ? "grid-cols-[216px_minmax(0,1fr)] max-[640px]:grid-cols-1" : "grid-cols-1",
      )}
    >
      {showRail && (
        <aside
          aria-label="Skill folder"
          className="flex flex-col gap-2 rounded-paper bg-paper p-2.5 shadow-line"
        >
          <div className="flex items-center justify-between gap-1 px-1">
            <span className="text-faint font-medium text-ink-3">Folder · {files.length}</span>
            {personal && (
              <div className="flex items-center gap-1">
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={offline || saving}
                  onClick={onToggleAddFile}
                >
                  <Icon name="plus" size="xs" />
                  File
                </Button>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label="Upload file to skill folder"
                  disabled={offline || saving}
                  onClick={() => uploadInputRef.current?.click()}
                >
                  <Icon name="upload" size="xs" />
                </Button>
                <input
                  ref={uploadInputRef}
                  type="file"
                  className="hidden"
                  onChange={(e) => onUpload(e)}
                />
              </div>
            )}
          </div>

          <div className="flex flex-col gap-0.5">
            {files.map((entry) => {
              const active = entry.path === selectedPath;
              return (
                <button
                  key={entry.path}
                  type="button"
                  data-raw="row"
                  aria-current={active ? "true" : undefined}
                  onClick={() => onSelectPath(entry.path)}
                  className={cn(
                    "flex w-full items-center gap-2 rounded-inset px-2 py-1.5 text-left transition-colors duration-150",
                    active
                      ? "bg-paper-2 text-ink shadow-line"
                      : "text-ink-2 hover:bg-paper-3 hover:text-ink",
                  )}
                >
                  <Icon
                    name={entry.editable ? "file" : "clip"}
                    size="xs"
                    className="flex-none text-ink-3"
                  />
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate font-mono text-faint">{entry.path}</span>
                    <span className="text-[11px] text-ink-3 tabular-nums">
                      {formatBytes(entry.size_bytes)}
                      {!entry.editable ? " · Binary" : ""}
                    </span>
                  </span>
                </button>
              );
            })}
          </div>

          {addingFile && personal && (
            <div className="flex flex-col gap-2 rounded-inset bg-paper-2 p-2 shadow-edge">
              <ModalInput
                aria-label="New file path"
                placeholder="references/rubric.md"
                value={newFilePath}
                onChange={(e) => onNewFilePathChange(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    onCreateTextFile();
                  }
                }}
              />
              <div className="flex justify-end gap-1.5">
                <Button variant="ghost" size="sm" onClick={onCancelAddFile}>
                  Cancel
                </Button>
                <Button
                  variant="primary"
                  size="sm"
                  disabled={saving || !newFilePath.trim()}
                  onClick={onCreateTextFile}
                >
                  Add
                </Button>
              </div>
            </div>
          )}

          {personal && (
            <p className="m-0 border-t border-hair-2 px-1 pt-2 text-[11.5px] leading-[1.4] text-ink-3">
              Atlas reads these files without turning on the computer. Up to{" "}
              {formatBytes(loaded.max_file_bytes)} per file, {formatBytes(loaded.max_package_bytes)}{" "}
              total.
            </p>
          )}
        </aside>
      )}

      <section aria-label="Skill file view" className="flex min-w-0 flex-col gap-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <code className="truncate font-mono text-meta font-medium text-ink">
              {selectedPath}
            </code>
            <span className="text-faint text-ink-3 tabular-nums">
              {formatBytes(loaded.size_bytes)}
            </span>
          </div>
          <div className="flex items-center gap-1.5">
            {loaded.editable && personal && (
              <Button variant="quiet" size="sm" onClick={onToggleView}>
                {viewMode === "edit" ? "Preview" : "Edit"}
              </Button>
            )}
            {personal && selectedPath !== "SKILL.md" && loaded.editable && (
              <Button variant="ghost" size="sm" disabled={offline || saving} onClick={onDeleteFile}>
                Delete
              </Button>
            )}
          </div>
        </div>

        {staleReason && (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-2.5 rounded-paper bg-paper p-3 shadow-edge"
          >
            <div className="flex min-w-0 flex-1 flex-col gap-0.5">
              <span className="text-meta font-medium text-ink">{staleReason}</span>
              <span className="text-faint text-ink-3">
                Load the latest copy before saving so newer edits are not overwritten.
              </span>
            </div>
            <Button variant="quiet" size="sm" onClick={onLoadCurrent}>
              Load the current file
            </Button>
          </div>
        )}

        {refusedReason && (
          <div role="alert" className="rounded-paper bg-paper p-3 text-meta text-ink shadow-edge">
            {refusedReason}
          </div>
        )}

        {!loaded.editable ? (
          <div className="flex min-h-[220px] flex-col items-center justify-center gap-2 rounded-paper bg-paper px-5 py-7 text-center shadow-line">
            <span className="grid size-10 place-items-center rounded-inset bg-paper-2 text-ink-2 shadow-line">
              <Icon name="clip" size="s" />
            </span>
            <p className="m-0 text-body font-medium text-ink">
              This file can&apos;t be edited here.
            </p>
            <p className="m-0 max-w-[320px] text-faint text-ink-3">
              Binary file ({formatBytes(loaded.size_bytes)}). Stored in this skill&apos;s folder so
              Atlas can read its metadata without starting the computer.
            </p>
            {personal && (
              <div className="mt-2 flex items-center gap-2">
                <Button
                  variant="quiet"
                  size="sm"
                  disabled={offline || saving}
                  onClick={() => replaceInputRef.current?.click()}
                >
                  Replace file
                </Button>
                <Button
                  variant="sever"
                  size="sm"
                  disabled={offline || saving}
                  onClick={onDeleteFile}
                >
                  Remove file
                </Button>
                <input
                  ref={replaceInputRef}
                  type="file"
                  className="hidden"
                  onChange={(e) => onUpload(e, selectedPath)}
                />
              </div>
            )}
          </div>
        ) : personal && viewMode === "edit" ? (
          <>
            <textarea
              data-raw="editor"
              aria-label={`Edit ${selectedPath}`}
              rows={11}
              spellCheck={false}
              value={draft}
              onChange={(e) => onDraftChange(e.target.value)}
              className="min-h-[220px] w-full resize-y rounded-inset bg-paper px-3 py-2.5 font-mono text-faint leading-[1.55] text-ink shadow-line outline-none focus:bg-paper-2 focus:shadow-edge"
            />
            {isDirty && !staleReason && (
              <ModalInput
                aria-label="Short note for History"
                placeholder="Short note for History (optional)"
                value={editNote}
                onChange={(e) => onEditNoteChange(e.target.value)}
              />
            )}
          </>
        ) : (
          <div className="min-h-[200px] rounded-paper bg-paper p-3.5 text-meta text-ink-2 shadow-line">
            <Markdown
              text={
                selectedPath === "SKILL.md"
                  ? stripSkillFrontmatter(personal ? draft : (loaded.content ?? ""))
                  : personal
                    ? draft
                    : (loaded.content ?? "")
              }
            />
          </div>
        )}
      </section>
    </div>
  );
}
