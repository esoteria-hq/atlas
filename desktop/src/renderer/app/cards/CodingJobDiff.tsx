// Changed files and bounded unified diff for a coding job inside `CodingJobView`.
import { useCodingJobDiff } from "../../api/coding-jobs";
import { Skeleton } from "../../components/page";
import { cn } from "../../lib/utils";

export function CodingJobDiff({ jobId, revision }: { jobId: string; revision: string }) {
  const read = useCodingJobDiff(jobId, true, revision);
  if (read.isError) {
    return (
      <p role="alert" className="m-0 text-meta text-ink-3">
        {read.error instanceof Error
          ? read.error.message
          : "Atlas couldn't read this job's changes."}
      </p>
    );
  }
  if (!read.data) return <Skeleton />;
  const { files = [], patch = "", truncated, unavailable } = read.data;
  if (unavailable) return <p className="m-0 text-meta text-ink-3">{unavailable}</p>;
  if (files.length === 0) {
    return <p className="m-0 text-meta text-ink-3">No tracked file changes yet.</p>;
  }
  const lines = patch ? patch.split("\n") : [];
  return (
    <div className="flex flex-col gap-3">
      <ul
        aria-label="Changed files"
        className="m-0 flex list-none flex-col gap-1 rounded-inset border border-hair p-2.5"
      >
        {files.map((file) => (
          <li key={file.path} className="flex min-w-0 items-center justify-between gap-2 text-meta">
            <span className="min-w-0 truncate font-mono text-faint text-ink">{file.path}</span>
            <span className="flex-none tabular-nums text-faint">
              {file.binary ? (
                <span className="text-ink-3">binary</span>
              ) : (
                <>
                  {(file.added ?? 0) > 0 && <span className="text-done">+{file.added} </span>}
                  {(file.removed ?? 0) > 0 && <span className="text-ink">−{file.removed}</span>}
                </>
              )}
            </span>
          </li>
        ))}
      </ul>
      {truncated && (
        <p className="m-0 text-faint text-ink-3">
          Diff output was shortened to keep this view fast.
        </p>
      )}
      {lines.length > 0 && (
        <pre
          aria-label="Unified diff"
          className="m-0 overflow-x-auto rounded-inset border border-hair bg-paper-2 p-3 font-mono text-faint leading-relaxed"
        >
          {lines.map((line, index) => (
            <div
              key={index}
              className={cn(
                line.startsWith("+") && !line.startsWith("+++")
                  ? "text-done"
                  : line.startsWith("-") && !line.startsWith("---")
                    ? "text-ink"
                    : line.startsWith("@@") || line.startsWith("diff --git")
                      ? "text-ink-3"
                      : "text-ink-2",
              )}
            >
              {line || " "}
            </div>
          ))}
        </pre>
      )}
    </div>
  );
}
