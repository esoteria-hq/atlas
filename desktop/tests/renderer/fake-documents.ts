// A fake of what Atlas wrote for the user, behind the documents sources.
import type {
  DocKind,
  DocSummary,
  DocumentsList,
  OpenDocument,
  ReaderSection,
} from "../../src/renderer/api/documents";
import type { AtlasSources } from "../../src/renderer/api/sources";
import { dayKeyOf } from "../../src/renderer/lib/time";

export interface FakeDocument extends Partial<DocSummary> {
  id: string;
  kind: DocKind;
  title: string;
  /** Hours before the fake's now that Atlas wrote it. */
  hoursAgo?: number;
  sections?: ReaderSection[];
  from?: string;
  taskId?: string;
  routine?: { id: string; name: string };
  skillId?: string;
  area?: NonNullable<NonNullable<DocSummary["origin"]>["area"]>;
  file?: string;
  session?: string;
  page?: boolean;
  meetingId?: string | null;
  startsAt?: string;
  notAMeeting?: boolean;
}

const DAY_MS = 86_400_000;

export class FakeDocuments {
  /** Every document id the user stamped read, in order. */
  readonly reads: string[] = [];
  /** True makes every read fail, as when Atlas can't be reached. */
  failing = false;
  /** True says some of the user's documents couldn't be read, so the list misses some. */
  unreadable = false;
  private readonly docs: { summary: DocSummary; sections: ReaderSection[] }[];

  constructor(
    docs: FakeDocument[],
    private readonly now: Date,
  ) {
    this.docs = docs.map(
      ({
        hoursAgo = 1,
        sections,
        from,
        taskId,
        routine,
        skillId,
        area,
        file,
        session,
        page,
        meetingId,
        startsAt,
        notAMeeting,
        meeting,
        origin,
        attachment,
        ...doc
      }) => {
        const at = new Date(now.getTime() - hoursAgo * 3_600_000);
        const mergedMeeting = {
          ...(meetingId !== undefined ? { id: meetingId } : {}),
          ...(startsAt !== undefined ? { startsAt } : {}),
          ...(notAMeeting !== undefined ? { notAMeeting } : {}),
          ...meeting,
        };
        const mergedOrigin = {
          ...(from !== undefined ? { from } : {}),
          ...(taskId !== undefined ? { taskId } : {}),
          ...(routine !== undefined ? { routine } : {}),
          ...(skillId !== undefined ? { skillId } : {}),
          ...(area !== undefined ? { area } : {}),
          ...origin,
        };
        const mergedAttachment = {
          ...(file !== undefined ? { file } : {}),
          ...(session !== undefined ? { session } : {}),
          ...(page !== undefined ? { page } : {}),
          ...attachment,
        };
        return {
          summary: {
            line: "",
            readAt: null,
            at: at.toISOString(),
            forDate: dayKeyOf(at),
            ...doc,
            ...(Object.keys(mergedMeeting).length ? { meeting: mergedMeeting } : {}),
            ...(Object.keys(mergedOrigin).length ? { origin: mergedOrigin } : {}),
            ...(Object.keys(mergedAttachment).length ? { attachment: mergedAttachment } : {}),
          },
          sections: sections ?? [{ key: "body", label: "The document", md: `${doc.title}.` }],
        };
      },
    );
  }

  get sources(): Pick<AtlasSources, "documents" | "document" | "markDocumentRead"> {
    return {
      documents: async () => this.list(),
      document: async (id) => this.open(id),
      markDocumentRead: async (id) => this.read(id),
    };
  }

  private list(): DocumentsList {
    if (this.failing) throw new Error("Atlas can't be reached");
    const today = dayKeyOf(this.now);
    const summaries = this.docs
      .map(({ summary }) => summary)
      .sort((a, b) => b.at.localeCompare(a.at));
    const unread = summaries.filter((d) => !d.readAt);
    return {
      documents: summaries,
      today,
      counts: {
        today: summaries.filter((d) => d.forDate === today).length,
        unread: unread.filter((d) => this.now.getTime() - Date.parse(d.at) <= 7 * DAY_MS).length,
      },
      unreadable: this.unreadable,
    };
  }

  private open(id: string): OpenDocument | null {
    if (this.failing) throw new Error("Atlas can't be reached");
    const found = this.docs.find(({ summary }) => summary.id === id);
    if (!found) return null;
    const sameKind = this.docs
      .map(({ summary }) => summary)
      .filter((d) => d.kind === found.summary.kind)
      .sort((a, b) => a.at.localeCompare(b.at));
    const at = sameKind.indexOf(found.summary);
    const step = (d: DocSummary | undefined) => d && { id: d.id, at: d.at };
    const earlier = step(sameKind[at - 1]);
    const later = step(sameKind[at + 1]);
    return {
      document: found.summary,
      sections: found.sections,
      ...(earlier !== undefined ? { earlier } : {}),
      ...(later !== undefined ? { later } : {}),
    };
  }

  private read(id: string): string {
    if (this.failing) throw new Error("Atlas can't be reached");
    const found = this.docs.find(({ summary }) => summary.id === id);
    const at = this.now.toISOString();
    if (found && !found.summary.readAt) found.summary = { ...found.summary, readAt: at };
    this.reads.push(id);
    return at;
  }
}
