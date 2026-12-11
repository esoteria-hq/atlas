// Drawer to manually add a person or company to the Rolodex without starting a chat.
import { type FormEvent, useId, useState } from "react";
import type { CreatableKind, Relationship } from "../../../contract/generated";
import { useCreateRolodexPage } from "../../api/rolodex-pages";
import { Drawer } from "../../components/drawer";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";
import { useOffline } from "../../store/reach";

const RELATIONSHIPS: { value: Relationship; label: string }[] = [
  { value: "client", label: "Client" },
  { value: "prospect", label: "Prospect" },
  { value: "partner", label: "Partner" },
  { value: "investor", label: "Investor" },
  { value: "advisor", label: "Advisor" },
  { value: "vendor", label: "Vendor" },
  { value: "personal", label: "Personal" },
];

const FIELD =
  "w-full rounded-[10px] bg-paper-2 px-3 py-2 text-body text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none placeholder:text-ink-3 focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]";

export function AddPageSheet({
  initialKind = "person",
  onCreated,
  onAskAtlas,
  onClose,
}: {
  initialKind?: CreatableKind;
  onCreated: (path: string) => void;
  onAskAtlas: () => void;
  onClose: () => void;
}) {
  const offline = useOffline();
  const create = useCreateRolodexPage();
  const notesId = useId();
  const [kind, setKind] = useState<CreatableKind>(initialKind);
  const [name, setName] = useState("");
  const [contact, setContact] = useState("");
  const [title, setTitle] = useState("");
  const [company, setCompany] = useState("");
  const [website, setWebsite] = useState("");
  const [industry, setIndustry] = useState("");
  const [relationship, setRelationship] = useState<Relationship | "">("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim() || offline) return;
    setError(null);
    const items = contact
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
    create.mutate(
      kind === "person"
        ? {
            kind: "person",
            name: name.trim(),
            handles: items,
            title: title.trim() || null,
            company: company.trim() || null,
            relationship: relationship || null,
            notes: notes.trim() || null,
          }
        : {
            kind: "company",
            name: name.trim(),
            domains: items,
            website: website.trim() || null,
            industry: industry.trim() || null,
            relationship: relationship || null,
            notes: notes.trim() || null,
          },
      {
        onSuccess: (created) => {
          toast(`Added ${name.trim()} to your Rolodex.`);
          onCreated(created.path);
        },
        onError: (err) =>
          setError(err instanceof Error && err.message ? err.message : "Couldn't add that page."),
      },
    );
  };

  return (
    <Drawer title="Add to Rolodex" onClose={onClose}>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <div role="radiogroup" aria-label="Kind" className="flex gap-2">
          {(["person", "company"] as const).map((option) => (
            <Button
              key={option}
              type="button"
              role="radio"
              aria-checked={kind === option}
              variant={kind === option ? "primary" : "ghost"}
              size="sm"
              onClick={() => setKind(option)}
            >
              {option === "person" ? "Person" : "Company"}
            </Button>
          ))}
        </div>

        <label className="flex flex-col gap-1.5 text-meta text-ink-2">
          <span>Name</span>
          <input
            autoFocus
            required
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder={kind === "person" ? "Hannah Kowalski" : "Northwind Logistics"}
            className={FIELD}
          />
        </label>

        {kind === "person" ? (
          <>
            <label className="flex flex-col gap-1.5 text-meta text-ink-2">
              <span>Email or phone</span>
              <input
                value={contact}
                onChange={(event) => setContact(event.target.value)}
                placeholder="hannah@northwind.io"
                className={FIELD}
              />
            </label>
            <label className="flex flex-col gap-1.5 text-meta text-ink-2">
              <span>Title</span>
              <input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="VP of Operations"
                className={FIELD}
              />
            </label>
            <label className="flex flex-col gap-1.5 text-meta text-ink-2">
              <span>Company</span>
              <input
                value={company}
                onChange={(event) => setCompany(event.target.value)}
                placeholder="Northwind Logistics"
                className={FIELD}
              />
            </label>
          </>
        ) : (
          <>
            <label className="flex flex-col gap-1.5 text-meta text-ink-2">
              <span>Domain</span>
              <input
                value={contact}
                onChange={(event) => setContact(event.target.value)}
                placeholder="northwind.io"
                className={FIELD}
              />
            </label>
            <label className="flex flex-col gap-1.5 text-meta text-ink-2">
              <span>Website</span>
              <input
                value={website}
                onChange={(event) => setWebsite(event.target.value)}
                placeholder="https://northwind.io"
                className={FIELD}
              />
            </label>
            <label className="flex flex-col gap-1.5 text-meta text-ink-2">
              <span>Industry</span>
              <input
                value={industry}
                onChange={(event) => setIndustry(event.target.value)}
                placeholder="Freight & logistics"
                className={FIELD}
              />
            </label>
          </>
        )}

        <label className="flex flex-col gap-1.5 text-meta text-ink-2">
          <span>Relationship</span>
          <select
            value={relationship}
            onChange={(event) => {
              const found = RELATIONSHIPS.find((r) => r.value === event.target.value);
              setRelationship(found ? found.value : "");
            }}
            className={FIELD}
          >
            <option value="">Not set</option>
            {RELATIONSHIPS.map((rel) => (
              <option key={rel.value} value={rel.value}>
                {rel.label}
              </option>
            ))}
          </select>
        </label>

        <div className="flex flex-col gap-1.5 text-meta text-ink-2">
          <label htmlFor={notesId}>Notes</label>
          <Textarea
            id={notesId}
            rows={3}
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            placeholder="Context, how you met, or what matters to them"
            variant="paper"
            size="lines"
          />
        </div>

        {error && (
          <p role="alert" className="m-0 text-meta text-ink">
            {error}
          </p>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <Button type="button" variant="ghost" size="sm" onClick={onAskAtlas}>
            Ask Atlas instead
          </Button>
          <div className="flex gap-2">
            <Button type="button" variant="ghost" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={!name.trim() || offline || create.isPending}
            >
              {create.isPending ? "Adding…" : kind === "person" ? "Add person" : "Add company"}
            </Button>
          </div>
        </div>
      </form>
    </Drawer>
  );
}
