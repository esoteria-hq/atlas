// Durable user-managed references under What Atlas knows (`references.*`).
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReferenceKind } from "../../contract/generated";
import { useReferencesApi } from "./engine-references";
import { kept } from "./page-copy";

export type { ReferenceKind };

/** One saved reference shown under What Atlas knows. */
export interface ReferenceItem {
  id: string;
  kind: ReferenceKind;
  title: string;
  url: string | null;
  note: string;
  topics: string[];
  fileName: string | null;
  bytes: number;
  createdAt: string;
  updatedAt: string;
  preview: string | null;
}

/** Input for saving a new link, pasted text, or uploaded file. */
export type AddReferenceInput =
  | {
      kind: "link";
      title: string;
      url: string;
      note?: string;
      topics?: string[];
    }
  | {
      kind: "text";
      title: string;
      text: string;
      note?: string;
      topics?: string[];
    }
  | {
      kind: "file";
      title: string;
      fileName: string;
      fileBase64: string;
      note?: string;
      topics?: string[];
    };

/** Full content returned by `references.read`. */
interface ReferenceReadItem {
  reference: ReferenceItem;
  content: string | null;
  isBinary: boolean;
}

export interface ReferencesApi {
  referencesList(): Promise<ReferenceItem[]>;
  addReference(input: AddReferenceInput): Promise<ReferenceItem>;
  removeReference(id: string): Promise<boolean>;
  readReference(id: string): Promise<ReferenceReadItem>;
}

const REFERENCES_KEY = ["references"] as const;

const referencesQuery = (sources: Pick<ReferencesApi, "referencesList">) =>
  queryOptions({
    queryKey: [...REFERENCES_KEY, "list"],
    queryFn: () => sources.referencesList(),
    ...kept,
  });

export function useReferences() {
  return useQuery(referencesQuery(useReferencesApi()));
}

export function useReferenceActions() {
  const api = useReferencesApi();
  const queries = useQueryClient();
  const invalidate = () => queries.invalidateQueries({ queryKey: REFERENCES_KEY });

  return {
    add: async (input: AddReferenceInput) => {
      const added = await api.addReference(input);
      await invalidate();
      return added;
    },
    remove: async (id: string) => {
      const removed = await api.removeReference(id);
      await invalidate();
      return removed;
    },
    read: (id: string) => api.readReference(id),
  };
}
