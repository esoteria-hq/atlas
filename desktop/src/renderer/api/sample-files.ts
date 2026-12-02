// Sample files for development (see sample.ts): the files the sample documents carry, each with a
// small one-page PDF written here, so the preview draws real pages before the engine serves files;
// a text file's words; a workbook's one sheet; and a Save to Drive that lands in a sample Drive.
import type { DrivePlace, FileWords, OpenFile, PdfRead, SheetsRead } from "./files";
import { sleep } from "../lib/timers";

const HOUR_MS = 3_600_000;

const FILES: (OpenFile & { lines: string[] })[] = [
  {
    id: "file-check",
    name: "pipeline-check.pdf",
    kind: "pdf",
    at: new Date(Date.now() - 4 * HOUR_MS).toISOString(),
    bytes: 48_211,
    madeBy: { routine: "Pipeline check" },
    lines: [
      "Pipeline check",
      "Northwind: no next step, 9 days quiet",
      "Fabrikam: demo not booked",
      "Tailspin: close date passed on Oct 2",
      "Wingtip: no owner on their side",
    ],
  },
  {
    id: "file-check-sheet",
    name: "pipeline-check.xlsx",
    kind: "office",
    at: new Date(Date.now() - 4 * HOUR_MS).toISOString(),
    bytes: 12_480,
    madeBy: { routine: "Pipeline check" },
    lines: ["Deal, Days quiet, Next step", "Northwind, 9, none", "Fabrikam, 4, demo"],
  },
  {
    id: "file-acme-notes",
    name: "acme-call-notes.md",
    kind: "markdown",
    at: new Date(Date.now() - 22 * HOUR_MS).toISOString(),
    bytes: 640,
    madeBy: { askSession: "sample-acme" },
    lines: [
      "# Acme call notes",
      "",
      "- Priya wants the **multi-year price** in writing.",
      "- Legal may slow the signature.",
    ],
  },
];

/** How long an Office file's view-only PDF takes to prepare. */
const PREPARING_MS = 1_200;

const find = (id: string) => FILES.find((file) => file.id === id);

/** The sample file `id`, which the other reads need to exist. */
function kept(id: string) {
  const found = find(id);
  if (!found) throw new Error("file_missing");
  return found;
}

export async function sampleFile(id: string): Promise<OpenFile | null> {
  const found = find(id);
  if (!found) return null;
  const { id: fileId, name, kind, at, bytes, madeBy } = found;
  return { id: fileId, name, kind, at, bytes, madeBy };
}

export async function sampleFilePdf(id: string): Promise<PdfRead> {
  const found = kept(id);
  if (found.kind === "office") await sleep(PREPARING_MS);
  return { pdf: onePagePdf(found.lines) };
}

export async function sampleFileText(id: string): Promise<FileWords> {
  const found = kept(id);
  return { text: found.lines.join("\n"), truncated: false };
}

export async function sampleFileSheets(id: string): Promise<SheetsRead> {
  const found = kept(id);
  if (!/\.xlsx?$/i.test(found.name)) throw new Error("Not a workbook.");
  const rows = found.lines.map((line) => line.split(", "));
  return { sheets: [{ name: "Pipeline check", rows, truncated: false }] };
}

export async function sampleFileBytes(id: string): Promise<Uint8Array> {
  const found = kept(id);
  return found.kind === "pdf"
    ? onePagePdf(found.lines)
    : new TextEncoder().encode(found.lines.join("\n"));
}

export async function sampleSaveFileToDrive(id: string): Promise<DrivePlace> {
  kept(id);
  return { provider: "google", url: "https://drive.google.com/" };
}

/** A one-page PDF of lines of Helvetica, the first as its title. */
function onePagePdf(lines: readonly string[]): Uint8Array {
  const escape = (text: string) => text.replace(/[\\()]/g, (c) => `\\${c}`);
  const text = lines
    .map(
      (line, i) => `BT /F1 ${i === 0 ? 20 : 12} Tf 72 ${720 - i * 28} Td (${escape(line)}) Tj ET`,
    )
    .join("\n");
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    `<< /Length ${text.length} >>\nstream\n${text}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
  ];
  let pdf = "%PDF-1.4\n";
  const offsets = objects.map((body, i) => {
    const at = pdf.length;
    pdf += `${i + 1} 0 obj\n${body}\nendobj\n`;
    return at;
  });
  const xref = pdf.length;
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  pdf += offsets.map((at) => `${String(at).padStart(10, "0")} 00000 n \n`).join("");
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return new TextEncoder().encode(pdf);
}
