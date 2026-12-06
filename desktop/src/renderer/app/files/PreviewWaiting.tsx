// What a file's preview says while it waits: an Office file's PDF being made, or pages opening.
export function PreviewWaiting({ office = false }: { office?: boolean }) {
  return (
    <p role="status" aria-label="Preview" className="m-auto text-meta text-ink-3">
      {office ? "Preparing the preview" : "Opening the preview"}
    </p>
  );
}
