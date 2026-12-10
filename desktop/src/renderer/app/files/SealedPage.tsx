// A web page Atlas made, running sealed (docs/adr/2026-10-12-web-page-previews-run-sealed.md).
import { useQuery } from "@tanstack/react-query";
import type { OpenFile } from "../../api/files";
import { useFilesApi } from "../../api/published-files";

export const isWebPage = (file: {
  name: string;
  mediaType?: string;
  meta?: { mediaType?: string };
}) => (file.meta?.mediaType ?? file.mediaType) === "text/html" || /\.html?$/i.test(file.name);

export function SealedPage({ file }: { file: OpenFile }) {
  const filesApi = useFilesApi();
  const served = useQuery({
    queryKey: ["sealed-page", file.id],
    queryFn: async () =>
      window.atlas.pages.serve(new TextDecoder().decode(await filesApi.fileBytes(file.id))),
    staleTime: Infinity,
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
