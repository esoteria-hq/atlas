// Lists files created in a direct chat so the user can open any file in the right pane.
import type { OpenFile } from "../../api/files";
import { useSessionFiles } from "../../api/session-files";
import { Icon, type IconName } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { fileItem, useSidePane } from "../../store/side-pane";
import { fileWord, sizeOf } from "../files/file-words";

export function ChatFilesView({ sessionId }: { sessionId: string | null }) {
  const pane = useSidePane();
  const query = useSessionFiles(sessionId);
  const files = (query.data ?? []).filter((file) => !file.plan);

  if (sessionId !== null && query.isPending) {
    return (
      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-auto bg-paper p-sheet">
        <Skeleton />
      </div>
    );
  }

  if (files.length === 0) {
    return (
      <div
        data-chat-files-empty=""
        className="flex min-h-0 flex-1 flex-col items-center justify-center gap-2.5 overflow-auto bg-paper p-6 text-center"
      >
        <div className="flex size-10 items-center justify-center rounded-[10px] border border-hair bg-paper-2 text-ink-3">
          <Icon name="folder" size="m" />
        </div>
        <div className="flex flex-col gap-1">
          <p className="m-0 text-meta font-medium text-ink">No files yet</p>
          <p className="m-0 max-w-[260px] text-faint text-ink-3">
            Files and documents created in this chat appear here.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-auto bg-paper">
      <div className="flex items-center justify-between px-4 pt-3.5 pb-2">
        <span className="label">Files · {files.length}</span>
        <span className="text-faint text-ink-3">Click to open</span>
      </div>
      <ul
        aria-label="Chat files"
        className="m-0 flex list-none flex-col divide-y divide-hair px-4 pb-4"
      >
        {files.map((file) => {
          const meta =
            file.bytes > 0 ? `${fileWord(file.name)} · ${sizeOf(file.bytes)}` : fileWord(file.name);
          return (
            <li key={file.id}>
              <button
                type="button"
                data-raw="row"
                onClick={() => pane.open(sessionId, fileItem(file))}
                className="group/file -mx-2 flex w-[calc(100%+16px)] items-center gap-2.5 rounded-[10px] px-2 py-2.5 text-left transition-colors outline-none hover:bg-paper-2 focus-visible:ring-2 focus-visible:ring-grow-line"
              >
                <span className="flex size-[30px] flex-none items-center justify-center rounded-[6px] border border-hair bg-paper-2 text-ink-2">
                  <Icon name={fileIcon(file.kind)} size="s" />
                </span>
                <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span className="truncate text-meta font-medium text-ink">{file.name}</span>
                  <span className="truncate text-faint text-ink-3">{meta}</span>
                </span>
                <Icon
                  name="right"
                  size="xs"
                  className="flex-none text-ink-3 opacity-0 transition-opacity group-hover/file:opacity-100 group-focus-visible/file:opacity-100"
                />
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function fileIcon(kind: OpenFile["kind"]): IconName {
  if (kind === "image") return "camera";
  if (kind === "canvas") return "dashboard";
  if (
    kind === "pdf" ||
    kind === "office" ||
    kind === "markdown" ||
    kind === "text" ||
    kind === "doc"
  )
    return "doc";
  return "file";
}
