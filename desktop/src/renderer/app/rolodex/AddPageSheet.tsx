// Modal to manually add a person or company to the Rolodex without starting a chat.
import { type FormEvent, useId, useState } from "react";
import type { CreatableKind, Relationship } from "../../../contract/generated";
import { useCreateRolodexPage } from "../../api/rolodex-pages";
import { Face } from "../../components/face";
import { Icon } from "../../components/icon";
import { Modal } from "../../components/modal";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { Textarea } from "../../components/ui/textarea";
import { useOffline } from "../../store/reach";
import { FIELD_GROUP, FIELD_LOOK } from "../../components/ui/field";
import { Segmented } from "../../components/ui/segmented";
import { CompanyMark } from "./Faces";
import { initials } from "./people-words";

const RELATIONSHIPS: { value: Relationship; label: string }[] = [
  { value: "client", label: "Client" },
  { value: "prospect", label: "Prospect" },
  { value: "partner", label: "Partner" },
  { value: "investor", label: "Investor" },
  { value: "advisor", label: "Advisor" },
  { value: "vendor", label: "Vendor" },
  { value: "personal", label: "Personal" },
];

const FIELD = `${FIELD_LOOK} w-full px-3 py-[7px] text-body`;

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
  const form = useId();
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
          toast(`Added ${name.trim()} to People.`);
          onCreated(created.path);
        },
        onError: (err) =>
          setError(err instanceof Error && err.message ? err.message : "Couldn't add that page."),
      },
    );
  };

  return (
    <Modal
      title="Add to People"
      onClose={onClose}
      foot={
        <>
          <Button type="button" variant="ghost" className="mr-auto -ml-4" onClick={onAskAtlas}>
            Ask Atlas instead
          </Button>
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            form={form}
            variant="primary"
            disabled={!name.trim() || offline || create.isPending}
          >
            {create.isPending ? "Adding…" : kind === "person" ? "Add person" : "Add company"}
          </Button>
        </>
      }
    >
      <form
        id={form}
        onSubmit={submit}
        className="grid grid-cols-2 gap-4 max-[560px]:grid-cols-1 [&>*]:min-w-0"
      >
        <div className="col-span-full">
          <Segmented
            label="Kind"
            value={kind}
            options={[
              { value: "person", label: "Person" },
              { value: "company", label: "Company" },
            ]}
            onChange={setKind}
          />
        </div>

        <div className="col-span-full flex items-end gap-4">
          {/* Their face, drawn from their name as it is typed. */}
          {kind === "person" ? (
            name.trim() ? (
              <Face name={name} initials={initials(name)} size="xl" />
            ) : (
              <span
                aria-hidden="true"
                className="grid size-[72px] flex-none place-items-center rounded-full bg-paper-3 text-ink-3"
              >
                <Icon name="person" size="l" />
              </span>
            )
          ) : (
            <CompanyMark name={name} size="xl" />
          )}
          <label className={`${FIELD_GROUP} min-w-0 flex-1`}>
            <span>Name</span>
            <input
              autoFocus
              required
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder={kind === "person" ? "Full name" : "Company name"}
              className={FIELD}
            />
          </label>
        </div>

        {kind === "person" ? (
          <>
            <label className={FIELD_GROUP}>
              <span>Email or phone</span>
              <input
                value={contact}
                onChange={(event) => setContact(event.target.value)}
                placeholder="name@company.com"
                className={FIELD}
              />
            </label>
            <label className={FIELD_GROUP}>
              <span>Title</span>
              <input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="VP of Operations"
                className={FIELD}
              />
            </label>
            <label className={FIELD_GROUP}>
              <span>Company</span>
              <input
                value={company}
                onChange={(event) => setCompany(event.target.value)}
                placeholder="Company name"
                className={FIELD}
              />
            </label>
          </>
        ) : (
          <>
            <label className={FIELD_GROUP}>
              <span>Domain</span>
              <input
                value={contact}
                onChange={(event) => setContact(event.target.value)}
                placeholder="company.com"
                className={FIELD}
              />
            </label>
            <label className={FIELD_GROUP}>
              <span>Website</span>
              <input
                value={website}
                onChange={(event) => setWebsite(event.target.value)}
                placeholder="https://company.com"
                className={FIELD}
              />
            </label>
            <label className={FIELD_GROUP}>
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

        <label className={FIELD_GROUP}>
          <span>Relationship</span>
          <Select
            className="w-full"
            value={relationship}
            onChange={(event) => {
              const found = RELATIONSHIPS.find((r) => r.value === event.target.value);
              setRelationship(found ? found.value : "");
            }}
          >
            <option value="">Not set</option>
            {RELATIONSHIPS.map((rel) => (
              <option key={rel.value} value={rel.value}>
                {rel.label}
              </option>
            ))}
          </Select>
        </label>

        <div className="col-span-full flex flex-col gap-1.5 text-meta text-ink-2">
          <label htmlFor={notesId}>Notes</label>
          <Textarea
            id={notesId}
            rows={3}
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            placeholder="Context, how you met, or what matters to them"
            size="lines"
          />
        </div>

        {error && (
          <p role="alert" className="col-span-full m-0 text-meta text-ink">
            {error}
          </p>
        )}
      </form>
    </Modal>
  );
}
