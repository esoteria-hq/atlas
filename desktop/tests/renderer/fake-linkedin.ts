// The fake engine's LinkedIn connections file (rolodex.upload_linkedin, rolodex.linkedin_file):
// each part the desktop sends kept in `uploads`, answered with `read` (else as every connection
// under the header new) or refused in `refusal`'s words, and the last file as the engine keeps it,
// a part that continues it adding its connections.
import {
  type RolodexLinkedinFileResult,
  type RolodexUploadLinkedinParams,
  type RolodexUploadLinkedinResult,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";
import { invalid } from "./fake-rolodex";

export class FakeLinkedIn {
  /** Every part the desktop sent, as it sent it. */
  readonly uploads: RolodexUploadLinkedinParams[] = [];
  /** What each part landed; null counts each row under the header as a connection added. */
  read: RolodexUploadLinkedinResult | null = null;
  /** Set, the words the engine refuses the next file in. */
  refusal: string | null = null;
  /** The last file read, as rolodex.linkedin_file answers it. */
  file: RolodexLinkedinFileResult = { read_at: null, connections: 0, stale: false };

  readonly handlers: Pick<
    FakeEngine["handlers"],
    "rolodex.upload_linkedin" | "rolodex.linkedin_file"
  > = {
    "rolodex.upload_linkedin": (params, { answer, refuse }) => {
      this.uploads.push(structuredClone(params));
      if (this.refusal) return refuse(invalid(this.refusal));
      const landed = this.read ?? counted(params.text);
      const before = params.continues ? this.file.connections : 0;
      this.file = {
        read_at: Date.now() / 1000,
        connections: before + landed.connections,
        stale: false,
      };
      answer(structuredClone(landed));
    },
    "rolodex.linkedin_file": (_params, { answer }) => answer(structuredClone(this.file)),
  };
}

/** Every non-blank line after LinkedIn's header, added. */
function counted(text: string): RolodexUploadLinkedinResult {
  const lines = text.split(/\r?\n/);
  const header = lines.findIndex((line) => line.startsWith("First Name,"));
  const rows = lines.slice(header + 1).filter((line) => line.trim()).length;
  return { connections: rows };
}
