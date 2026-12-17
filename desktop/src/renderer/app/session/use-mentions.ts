// Reads Apps, Repository files (when a repo/folder is attached), Rolodex people/companies, and
// Documents/Canvases for Composer @ mentions.
import { useQuery } from "@tanstack/react-query";
import type {
  BusinessCategory,
  ListTab,
  McpPresetView,
  RolodexPageEntry,
} from "../../../contract/generated";
import { useBacks } from "../../api/backs";
import { codingFilesQuery } from "../../api/coding-jobs";
import { connectorId, connectorsQuery } from "../../api/connectors";
import { customMcpQuery, mcpCatalogQuery } from "../../api/custom-mcp";
import { documentsQuery } from "../../api/documents";
import { useEngine } from "../../api/engine-context";
import { useConnectorsApi } from "../../api/engine-connectors";
import { useDocumentsApi } from "../../api/engine-documents";
import { followed } from "../../api/followed-pages";
import { PEOPLE_KEY, useRolodexApi, useRolodexFind } from "../../api/rolodex-pages";
import type { IconName } from "../../components/icon";
import { dayLabelOf } from "../../lib/time";
import { headingOf, kindName } from "../documents";
import { nameOf } from "../rolodex";
import { type MentionItem, rankMentions } from "./mention-query";

interface MentionCodingContext {
  folder?: string | null | undefined;
  jobId?: string | null | undefined;
}

const BUSINESS_ICONS: Record<BusinessCategory, IconName> = {
  communication: "chat",
  sales: "sales",
  marketing: "marketing",
  finance: "finance",
  productivity: "doc",
  support: "headset",
  operations: "ops",
  hr: "people",
  research: "research",
  data: "scale",
  design: "pen",
  engineering: "eng",
  automation: "bolt",
};

function hostOf(url: string): string {
  try {
    return new URL(url).hostname;
  } catch {
    return "";
  }
}

function rolodexDetail(page: RolodexPageEntry, label: string): string {
  if (page.kind === "company") {
    return ["Company", page.title, ...page.labels.slice(0, 2)].filter(Boolean).join(" · ");
  }
  const email = page.emails[0] && page.emails[0] !== label ? page.emails[0] : null;
  return [page.title, page.company_name, email].filter(Boolean).join(" · ") || "Person";
}

function useRolodexRowPreview(tab: ListTab, most: number, enabled: boolean) {
  const api = useRolodexApi();
  return useQuery({
    queryKey: [...PEOPLE_KEY, "rows", tab, most],
    queryFn: async () => {
      const read = await api.rolodexPages({ tab, limit: most });
      return { rows: read.pages, count: read.counts.find((c) => c.tab === tab)?.count ?? 0 };
    },
    enabled,
    ...followed("rolodex"),
  });
}

/** Returns ranked @ mention items across Apps, attached repo files, Rolodex, and Documents. */
export function useMentions(
  query: string,
  open: boolean,
  coding?: MentionCodingContext | null | undefined,
): MentionItem[] {
  const engine = useEngine();
  const connectorsRead = useQuery({ ...connectorsQuery(useConnectorsApi()), enabled: open });
  const catalogRead = useQuery({ ...mcpCatalogQuery(engine), enabled: open });
  const customRead = useQuery({ ...customMcpQuery(engine), enabled: open });
  const docsRead = useQuery({ ...documentsQuery(useDocumentsApi(), useBacks()), enabled: open });

  const asked = query.trim();
  const hasCodingSource = Boolean(coding?.folder || coding?.jobId);
  const filesRead = useQuery({
    ...codingFilesQuery(engine, {
      folder: coding?.folder ?? null,
      job_id: coding?.jobId ?? null,
      query: asked,
      limit: 20,
    }),
    enabled: open && hasCodingSource,
  });
  const showDefaults = open && asked === "";
  const findRead = useRolodexFind(open ? asked : "", 8, { keep: true });
  const peopleRows = useRolodexRowPreview("all", 6, showDefaults);
  const companyRows = useRolodexRowPreview("companies", 4, showDefaults);

  if (!open) return [];

  const shelves = connectorsRead.data?.shelves ?? [];
  const shelfIcons = new Map(shelves.map((shelf) => [shelf.id, shelf.icon]));
  const presets = catalogRead.data?.presets ?? [];
  const presetById = new Map<string, McpPresetView>(presets.map((preset) => [preset.id, preset]));

  const nativeApps: MentionItem[] = (connectorsRead.data?.connectors ?? [])
    .filter((connector) => connector.status !== "unavailable")
    .map((connector) => {
      const connected = connector.status === "on";
      const detail = connected
        ? connector.identity?.account || connector.identity?.workspace || connector.what
        : connector.status === "need"
          ? connector.identity?.account || "Needs reconnecting"
          : connector.what;
      return {
        id: `app:${connector.id}`,
        group: "app",
        label: connector.name,
        detail,
        status: connected ? "connected" : "connect",
        icon: connector.copy?.glyph ?? shelfIcons.get(connector.shelf) ?? "plug",
        connectorId: connectorId(connector),
      };
    });

  const connectedCustom = (customRead.data?.connections ?? []).filter(
    (connection) => connection.state === "connected",
  );
  const connectedPresetIds = new Set(
    connectedCustom.map((connection) => connection.preset_id).filter((id): id is string => !!id),
  );

  const customApps: MentionItem[] = connectedCustom.map((connection) => {
    const preset = connection.preset_id ? presetById.get(connection.preset_id) : undefined;
    return {
      id: `mcp:${connection.id}`,
      group: "app",
      label: connection.name,
      detail: preset?.about || hostOf(connection.url) || "Connected app",
      status: "connected",
      icon: preset ? BUSINESS_ICONS[preset.business] : "plug",
      ...(preset ? { connectorId: preset.service_id } : {}),
    };
  });

  const offeredPresets: MentionItem[] = presets
    .filter((preset) => preset.offered && !connectedPresetIds.has(preset.id))
    .map((preset) => ({
      id: `preset:${preset.id}`,
      group: "app",
      label: preset.name,
      detail: preset.about,
      status: "connect",
      icon: BUSINESS_ICONS[preset.business],
      connectorId: preset.service_id,
    }));

  const rawPages = asked
    ? (findRead.data?.pages ?? [])
    : [...(peopleRows.data?.rows ?? []), ...(companyRows.data?.rows ?? [])];
  const seenPaths = new Set<string>();
  const rolodexItems: MentionItem[] = [];
  for (const page of rawPages) {
    if (page.kind !== "person" && page.kind !== "company") continue;
    if (seenPaths.has(page.path)) continue;
    seenPaths.add(page.path);
    const label =
      page.kind === "person" ? nameOf({ name: page.name, email: page.emails[0] ?? "" }) : page.name;
    rolodexItems.push({
      id: `rolodex:${page.path}`,
      group: "rolodex",
      label,
      detail: rolodexDetail(page, label),
      icon: "people",
    });
  }

  const today = docsRead.data?.today ?? "";
  const docItems: MentionItem[] = [...(docsRead.data?.documents ?? [])]
    .sort((a, b) => b.at.localeCompare(a.at))
    .map((doc) => {
      const kindLabel = doc.attachment?.page ? "Canvas" : kindName(doc);
      const dayLabel = doc.forDate
        ? doc.forDate === today
          ? "Today"
          : today
            ? dayLabelOf(doc.forDate, today)
            : doc.forDate
        : "";
      return {
        id: `doc:${doc.id}`,
        group: "doc",
        label: headingOf(doc),
        detail: [kindLabel, dayLabel].filter(Boolean).join(" · "),
        icon: "doc",
      };
    });

  const fileItems: MentionItem[] = hasCodingSource
    ? (filesRead.data?.files ?? []).map((filePath) => ({
        id: `file:${filePath}`,
        group: "file",
        label: filePath,
        detail: "Repository file",
        icon: "file",
      }))
    : [];

  return rankMentions(
    [...nativeApps, ...customApps, ...offeredPresets, ...fileItems, ...rolodexItems, ...docItems],
    query,
  );
}
