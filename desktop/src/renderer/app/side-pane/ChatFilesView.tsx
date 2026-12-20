// Lists files created in a chat as Bento cards so the user can open any file in the right pane.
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
      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-auto bg-paper p-3.5">
        <Skeleton />
      </div>
    );
  }

  if (files.length === 0) {
    return (
      <div className="flex min-h-0 flex-1 flex-col overflow-auto bg-paper p-3.5">
        <div
          data-chat-files-empty=""
          className="flex flex-col items-center justify-center gap-3 rounded-[14px] border border-hair-2 bg-paper-2 px-6 py-10 text-center shadow-(--shadow-sheet)"
        >
          <div className="flex size-10 items-center justify-center rounded-[10px] border border-hair-2 bg-paper text-ink-3">
            <Icon name="folder" size="m" />
          </div>
          <div className="flex flex-col gap-1">
            <p className="m-0 text-meta font-medium text-ink">No files yet</p>
            <p className="m-0 max-w-[260px] text-faint text-ink-3">
              Files and documents created in this chat appear here.
            </p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2.5 overflow-auto bg-paper p-3.5">
      <div className="flex items-center justify-between px-0.5">
        <span className="label">Files · {files.length}</span>
        <span className="text-faint text-ink-3">Click to open</span>
      </div>
      <ul aria-label="Chat files" className="m-0 flex list-none flex-col gap-2 p-0">
        {files.map((file) => {
          const meta =
            file.bytes > 0 ? `${fileWord(file.name)} · ${sizeOf(file.bytes)}` : fileWord(file.name);
          return (
            <li key={file.id}>
              <button
                type="button"
                data-raw="row"
                data-bento-file-card=""
                onClick={() => pane.open(sessionId, fileItem(file))}
                className="group/file flex w-full items-center gap-3 rounded-[14px] border border-hair-2 bg-paper-2 p-3 text-left shadow-(--shadow-sheet) transition-colors outline-none hover:border-hair hover:bg-paper-2 focus-visible:ring-2 focus-visible:ring-grow-line"
              >
                <span className="flex size-9 flex-none items-center justify-center rounded-[10px] border border-hair-2 bg-paper text-ink-2">
                  <Icon name={fileIcon(file.kind)} size="s" />
                </span>
                <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span className="truncate text-meta font-medium text-ink">{file.name}</span>
                  <span className="truncate text-faint text-ink-3">{meta}</span>
                </span>
                <Icon
                  name="right"
                  size="xs"
                  className="flex-none text-ink-3 transition-transform group-hover/file:translate-x-0.5 group-hover/file:text-ink"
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
