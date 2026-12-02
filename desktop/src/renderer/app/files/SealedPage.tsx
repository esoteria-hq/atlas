// A web page Atlas made, running sealed (docs/adr/2026-10-12-web-page-previews-run-sealed.md): main
// serves its bytes on an atlas-page: address that loads nothing from anywhere, and the frame's
// sandbox lets its scripts run without Atlas's window, socket or `window.atlas`. Main keeps the
// few most recent pages, so the window keeps an address only while its preview shows.
import { useQuery } from "@tanstack/react-query";
import type { OpenFile } from "../../api/files";
import { useSources } from "../../api/sources";

/** A file the side pane runs as a page rather than showing its words. */
export const isWebPage = (file: Pick<OpenFile, "name" | "mediaType">) =>
  file.mediaType === "text/html" || /\.html?$/i.test(file.name);

export function SealedPage({ file }: { file: OpenFile }) {
  const sources = useSources();
  const served = useQuery({
    queryKey: ["sealed-page", file.id],
    queryFn: async () =>
      window.atlas.pages.serve(new TextDecoder().decode(await sources.fileBytes(file.id))),
    staleTime: Infinity,
    // Main keeps only its newest pages, so an address isn't kept past this view: shown again,
    // the page asks for a fresh one rather than one main may have let go ("Not found").
    gcTime: 0,
  });
  const url = served.data;
  if (served.isError)
    return (
      <p role="alert" className="m-0 text-meta text-ink-2">
        This page can&apos;t be previewed. Download it to open it in your browser.
      </p>
    );
  if (!url)
    return (
      <p role="status" className="m-0 text-meta text-ink-3">
        Opening the page
      </p>
    );
  return (
    <iframe
      title={file.name}
      src={url}
      sandbox="allow-scripts"
      className="min-h-[60vh] w-full flex-1 rounded-[6px] bg-white shadow-lift"
    />
  );
}
