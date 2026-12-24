// 1-click importer dialog for Claude Code, Codex, and Antigravity MCP servers, skills, and chats.
import { useState } from "react";
import type {
  CodeImportApplyResult,
  CodeImportChatItem,
  CodeImportMcpItem,
  CodeImportSkillItem,
  CodeImportSource,
} from "../../../contract/generated";
import { useCodeImportApply, useCodeImportScan } from "../../api/code-import";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useChatStores } from "./chat-context";

function sourceLabel(source: CodeImportSource): string {
  if (source === "codex") return "Codex";
  if (source === "antigravity") return "Antigravity";
  return "Claude Code";
}

function pathBasename(path: string): string {
  const parts = path.split(/[\\/]+/).filter(Boolean);
  return parts.at(-1) ?? path;
}

function toggleSetItem(previous: ReadonlySet<string>, id: string): Set<string> {
  const next = new Set(previous);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  return next;
}

function formatSummary(result: CodeImportApplyResult): string {
  const parts: string[] = [];
  const impMcp = result.imported.mcp_servers ?? 0;
  const impSkills = result.imported.skills ?? 0;
  const impChats = result.imported.chats ?? 0;
  if (impMcp > 0) parts.push(`${impMcp} MCP ${impMcp === 1 ? "server" : "servers"}`);
  if (impSkills > 0) parts.push(`${impSkills} ${impSkills === 1 ? "skill" : "skills"}`);
  if (impChats > 0) parts.push(`${impChats} ${impChats === 1 ? "chat" : "chats"}`);
  const skipped =
    (result.skipped.mcp_servers ?? 0) + (result.skipped.skills ?? 0) + (result.skipped.chats ?? 0);
  const errors = result.errors ?? [];
  if (parts.length > 0) {
    const base = `Imported ${parts.join(", ")}.`;
    return errors.length > 0 ? `${base} ${errors.length} could not be imported.` : base;
  }
  if (errors.length > 0) {
    return errors[0]?.message ?? "Atlas couldn't import the selected items.";
  }
  if (skipped > 0) return "Selected items were already imported.";
  return "Nothing was imported.";
}

export function CodeImportDialog({
  open,
  onOpenChange,
  workspaceRoot = null,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  workspaceRoot?: string | null;
}) {
  const { sessions } = useChatStores();
  const scan = useCodeImportScan(workspaceRoot, open);
  const apply = useCodeImportApply();
  const [excluded, setExcluded] = useState<Set<string>>(() => new Set());
  const [preserveHarness, setPreserveHarness] = useState(true);

  const handleOpenChange = (nextOpen: boolean) => {
    if (!nextOpen) {
      setExcluded(new Set());
      setPreserveHarness(true);
    }
    onOpenChange(nextOpen);
  };

  const mcpServers = scan.data?.mcp_servers ?? [];
  const skills = scan.data?.skills ?? [];
  const chats = scan.data?.chats ?? [];
  const selectedMcpIds = mcpServers
    .filter((item) => !item.already_imported && !excluded.has(item.id))
    .map((item) => item.id);
  const selectedSkillIds = skills
    .filter((item) => !item.already_imported && !excluded.has(item.id))
    .map((item) => item.id);
  const selectedChatIds = chats
    .filter((item) => !item.already_imported && !excluded.has(item.id))
    .map((item) => item.id);
  const totalDiscovered = mcpServers.length + skills.length + chats.length;
  const totalSelected = selectedMcpIds.length + selectedSkillIds.length + selectedChatIds.length;

  const handleImport = async () => {
    if (totalSelected === 0 || apply.isPending) return;
    const outcome = await attempt(
      apply.mutateAsync({
        ...(workspaceRoot ? { workspace_root: workspaceRoot } : {}),
        source: "all",
        mcp_ids: selectedMcpIds,
        skill_ids: selectedSkillIds,
        chat_ids: selectedChatIds,
        preserve_harness: preserveHarness,
      }),
    );
    if (!outcome.ok) {
      toast(
        outcome.error instanceof Error
          ? outcome.error.message
          : "Atlas couldn't complete the import.",
      );
      return;
    }
    const result = outcome.value;
    if ("imported" in result) {
      if ((result.imported.chats ?? 0) > 0) sessions.refresh();
      toast(formatSummary(result));
    } else {
      toast("Import already completed.");
    }
    handleOpenChange(false);
  };

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent size="md" className="overflow-hidden" data-code-import-dialog="">
        <div className="flex items-start justify-between gap-3 border-b border-hair px-5 py-4">
          <div className="min-w-0">
            <DialogTitle className="m-0 text-title font-medium text-ink">
              Import from Claude Code, Codex, and Antigravity
            </DialogTitle>
            <p className="mt-0.5 text-meta text-ink-3">
              Select MCP servers, skills, and recent chats to bring into Atlas.
            </p>
          </div>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Close import dialog"
            onClick={() => handleOpenChange(false)}
          >
            <Icon name="x" size="s" />
          </Button>
        </div>

        <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-5 py-4">
          {scan.isPending && (
            <div className="py-8 text-center text-meta text-ink-3">
              Looking for Claude Code, Codex, and Antigravity items…
            </div>
          )}
          {scan.isError && (
            <div className="flex flex-col items-center gap-2 py-8 text-center">
              <div className="text-meta text-ink-2">
                {scan.error instanceof Error
                  ? scan.error.message
                  : "Atlas couldn't scan local configurations."}
              </div>
              <Button variant="outline" size="sm" onClick={() => void scan.refetch()}>
                Try again
              </Button>
            </div>
          )}
          {!scan.isPending && !scan.isError && totalDiscovered === 0 && (
            <div className="py-8 text-center">
              <div className="text-body font-medium text-ink">Nothing found to import</div>
              <p className="mt-1 text-meta text-ink-3">
                Atlas checked your Claude Code, Codex, and Antigravity folders for MCP servers,
                skills, and recent chats.
              </p>
            </div>
          )}
          {!scan.isPending && !scan.isError && totalDiscovered > 0 && (
            <>
              {mcpServers.length > 0 && (
                <ImportGroup title="MCP servers" count={mcpServers.length}>
                  {mcpServers.map((item) => (
                    <McpRow
                      key={item.id}
                      item={item}
                      checked={!item.already_imported && !excluded.has(item.id)}
                      onToggle={() => setExcluded((prev) => toggleSetItem(prev, item.id))}
                    />
                  ))}
                </ImportGroup>
              )}
              {skills.length > 0 && (
                <ImportGroup title="Skills" count={skills.length}>
                  {skills.map((item) => (
                    <SkillRow
                      key={item.id}
                      item={item}
                      checked={!item.already_imported && !excluded.has(item.id)}
                      onToggle={() => setExcluded((prev) => toggleSetItem(prev, item.id))}
                    />
                  ))}
                </ImportGroup>
              )}
              {chats.length > 0 && (
                <ImportGroup
                  title="Recent chats"
                  count={chats.length}
                  aside={
                    <label className="ml-auto flex cursor-pointer items-center gap-1.5 text-faint text-ink-3">
                      <input
                        type="checkbox"
                        checked={preserveHarness}
                        onChange={() => setPreserveHarness((prev) => !prev)}
                        className="accent-ink"
                      />
                      Continue in original harness
                    </label>
                  }
                >
                  {chats.map((item) => (
                    <ChatRow
                      key={item.id}
                      item={item}
                      checked={!item.already_imported && !excluded.has(item.id)}
                      onToggle={() => setExcluded((prev) => toggleSetItem(prev, item.id))}
                    />
                  ))}
                </ImportGroup>
              )}
            </>
          )}
        </div>

        <div className="flex items-center justify-between gap-2 border-t border-hair bg-paper-2 px-5 py-3">
          <span className="text-meta text-ink-3">
            {totalSelected > 0
              ? `${totalSelected} selected`
              : totalDiscovered > 0
                ? "Everything discovered is already imported"
                : ""}
          </span>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" onClick={() => handleOpenChange(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              disabled={totalSelected === 0 || apply.isPending}
              onClick={() => void handleImport()}
            >
              {apply.isPending ? "Importing…" : "Import selected"}
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function ImportGroup({
  title,
  count,
  aside,
  children,
}: {
  title: string;
  count: number;
  aside?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="flex flex-col gap-1.5">
      <div className="flex items-center gap-2">
        <h3 className="label">{title}</h3>
        <span className="text-faint text-ink-3">{count}</span>
        {aside}
      </div>
      <div className="flex flex-col divide-y divide-hair overflow-hidden rounded-[10px] border border-hair bg-paper-2">
        {children}
      </div>
    </section>
  );
}

function SourceBadge({ source }: { source: CodeImportSource }) {
  return (
    <span className="shrink-0 rounded-[4px] border border-hair bg-paper px-1.5 py-0.5 text-faint text-ink-3">
      {sourceLabel(source)}
    </span>
  );
}

function ImportedBadge() {
  return (
    <span className="shrink-0 rounded-[4px] bg-paper-3 px-1.5 py-0.5 text-faint text-ink-3">
      Imported
    </span>
  );
}

function McpRow({
  item,
  checked,
  onToggle,
}: {
  item: CodeImportMcpItem;
  checked: boolean;
  onToggle: () => void;
}) {
  const envKeys = item.env_keys ?? [];
  const envNote =
    envKeys.length > 0 ? ` · ${envKeys.length} env ${envKeys.length === 1 ? "var" : "vars"}` : "";
  return (
    <label
      className={cn(
        "flex cursor-pointer items-start gap-2.5 px-3 py-2.5 hover:bg-paper-3/60",
        item.already_imported && "cursor-default opacity-70",
      )}
    >
      <input
        type="checkbox"
        aria-label={item.name}
        checked={checked}
        disabled={item.already_imported}
        onChange={onToggle}
        className="mt-0.5 accent-ink"
      />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <span className="truncate text-meta font-medium text-ink">{item.name}</span>
          <SourceBadge source={item.source} />
          {item.already_imported && <ImportedBadge />}
        </div>
        <div className="mt-0.5 truncate font-mono text-faint text-ink-3">
          {item.transport} · {item.target}
          {envNote}
        </div>
      </div>
    </label>
  );
}

function SkillRow({
  item,
  checked,
  onToggle,
}: {
  item: CodeImportSkillItem;
  checked: boolean;
  onToggle: () => void;
}) {
  return (
    <label
      className={cn(
        "flex cursor-pointer items-start gap-2.5 px-3 py-2.5 hover:bg-paper-3/60",
        item.already_imported && "cursor-default opacity-70",
      )}
    >
      <input
        type="checkbox"
        aria-label={item.name}
        checked={checked}
        disabled={item.already_imported}
        onChange={onToggle}
        className="mt-0.5 accent-ink"
      />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <span className="truncate text-meta font-medium text-ink">{item.name}</span>
          <SourceBadge source={item.source} />
          {item.already_imported && <ImportedBadge />}
        </div>
        {item.description && (
          <div className="mt-0.5 truncate text-faint text-ink-3">{item.description}</div>
        )}
      </div>
    </label>
  );
}

function ChatRow({
  item,
  checked,
  onToggle,
}: {
  item: CodeImportChatItem;
  checked: boolean;
  onToggle: () => void;
}) {
  const countLabel =
    item.trimmed && item.total_message_count
      ? `Latest ${item.message_count} of ${item.total_message_count} messages`
      : `${item.message_count} ${item.message_count === 1 ? "message" : "messages"}`;
  const detailParts = [countLabel];
  if (item.workspace_root) detailParts.push(pathBasename(item.workspace_root));
  return (
    <label
      className={cn(
        "flex cursor-pointer items-start gap-2.5 px-3 py-2.5 hover:bg-paper-3/60",
        item.already_imported && "cursor-default opacity-70",
      )}
    >
      <input
        type="checkbox"
        aria-label={item.title}
        checked={checked}
        disabled={item.already_imported}
        onChange={onToggle}
        className="mt-0.5 accent-ink"
      />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <span className="truncate text-meta font-medium text-ink">{item.title}</span>
          <SourceBadge source={item.source} />
          {item.already_imported && <ImportedBadge />}
        </div>
        <div className="mt-0.5 truncate text-faint text-ink-3">{detailParts.join(" · ")}</div>
      </div>
    </label>
  );
}
