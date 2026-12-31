// Skills tab inside Plugins: the user's own, then each line of work's, in columns along one lane
// (auto-loaded connector and internal runtime files stay out of the way). A switch answers at once,
// and one held and drawn down the column sets every switch it passes the same.
import {
  type FormEvent,
  type PointerEvent as ReactPointerEvent,
  useId,
  useRef,
  useState,
} from "react";
import type { SkillKind, SkillView } from "../../../contract/generated";
import { failureWords } from "../../api";
import { useSkillActions, useSkills } from "../../api/skills";
import { Modal, ModalField, ModalText } from "../../components/modal";
import { actsOnReturn } from "../../components/fresh-press-guard";
import { Icon } from "../../components/icon";
import { Empty, ReadFailed, Skeleton } from "../../components/page";
import { toast, toastWithUndo } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { WalkGroup } from "../../components/walk";
import { attempt } from "../../lib/attempt";
import { after, useTimer } from "../../lib/timers";
import type { Light } from "../../lib/lights";
import { useOffline } from "../../store/reach";
import { ConnectorMark, Lane, LaneHead, oneLine, toFirstFound } from "../connectors";
import { SkillInspectModal } from "./SkillFolderModal";
import { teachSweepOnce } from "../../store/taught";
import { skillApp, skillIcon } from "../teammates/skill-icon";
import { skillTitle } from "../teammates/skill-title";
import { apart, skillWork, workLight, workPlace } from "../teammates/skill-work";
import { PUBLISHER } from "./teammate-templates";

function skillKindOf(skill: SkillView): SkillKind {
  if (skill.kind) return skill.kind;
  if (skill.origin === "personal") return "personal";
  if (skill.connector) return "connector";
  return "builtin";
}

export function isUserFacingSkill(skill: SkillView): boolean {
  const kind = skillKindOf(skill);
  return kind === "personal" || kind === "builtin" || kind === "template";
}

/** A skill's description is written for Atlas ("When the user asks to find a hotel"); its tile says
 * the thing itself ("Find a hotel"). */
const FOR_ATLAS =
  /^(?:use (?:this )?(?:skill )?)?when(?:ever)? (?:the user|someone|you) (?:asks?|wants?|needs?|is asked)(?: you| atlas)?(?: to| for)? /i;

function whatItDoes(description: string): string {
  const said = oneLine(description.trim().replace(FOR_ATLAS, ""));
  return said.slice(0, 1).toUpperCase() + said.slice(1);
}

function matchesSkill(skill: SkillView, query: string): boolean {
  const q = query.trim().toLowerCase().replace(/^\//, "");
  if (!q) return true;
  return (
    skill.name.toLowerCase().includes(q) ||
    skill.description.toLowerCase().includes(q) ||
    (skill.category ?? "").toLowerCase().includes(q)
  );
}

/** The skills by the work they do, the user's own first, no two alike in their mark side by
 * side. */
function groupsOf(skills: readonly SkillView[]) {
  const works = new Map<string, SkillView[]>();
  for (const skill of skills) {
    const work = skillWork(skill, skillKindOf(skill) === "personal");
    works.set(work, [...(works.get(work) ?? []), skill]);
  }
  return [...works]
    .sort(([a], [b]) => workPlace(a) - workPlace(b))
    .map(([name, items]) => ({
      name,
      items: apart(items, (skill) => skillApp(skill) ?? skillIcon(skill)),
    }));
}

/** Each skill's switch as the user last left it, ahead of the engine's answer. */
function useSwitches() {
  const actions = useSkillActions();
  const [asked, setAsked] = useState<ReadonlyMap<string, boolean>>(new Map());
  const latest = useRef(new Map<string, number>());
  const set = async (skill: SkillView, enabled: boolean): Promise<void> => {
    const turn = (latest.current.get(skill.id) ?? 0) + 1;
    latest.current.set(skill.id, turn);
    setAsked((was) => new Map(was).set(skill.id, enabled));
    const done = await attempt(actions.setEnabled(skill.id, enabled));
    if (!done.ok) toast(failureWords(done.error, "Atlas could not save that. Nothing changed."));
    if (latest.current.get(skill.id) !== turn) return;
    setAsked((was) => {
      const next = new Map(was);
      next.delete(skill.id);
      return next;
    });
  };
  return { isOn: (skill: SkillView) => asked.get(skill.id) ?? skill.enabled, set };
}

type Switches = ReturnType<typeof useSwitches>;

const switchAt = (target: EventTarget | null) =>
  target instanceof Element ? target.closest('[role="switch"]') : null;

const skillAt = (x: number, y: number): string | undefined =>
  document.elementFromPoint(x, y)?.closest<HTMLElement>("[data-skill]")?.dataset.skill;

/** A switch held and drawn over others sets each as it sets the first; let go on its own row it is
 * an ordinary press. */
function sweeper(skills: readonly SkillView[], switches: Switches) {
  return (event: ReactPointerEvent<HTMLElement>) => {
    const pressed = switchAt(event.target);
    const first = event.target instanceof Element && event.target.closest("[data-skill]");
    if (!pressed || pressed.matches(":disabled") || event.button !== 0) return;
    if (!(first instanceof HTMLElement)) return;
    const find = (id: string | undefined) => skills.find((one) => one.id === id);
    const start = find(first.dataset.skill);
    if (!start) return;
    const to = !switches.isOn(start);
    const swept: SkillView[] = [];
    const sweep = (skill: SkillView | undefined) => {
      if (!skill || swept.includes(skill) || switches.isOn(skill) === to) return;
      swept.push(skill);
      void switches.set(skill, to);
    };
    const root = document.documentElement;
    let sweeping = false;
    const move = (at: PointerEvent) => {
      const over = skillAt(at.clientX, at.clientY);
      if (!sweeping && (!over || over === start.id)) return;
      if (!sweeping) {
        sweeping = true;
        root.dataset.sweeping = "";
        sweep(start);
      }
      sweep(find(over));
    };
    const stop = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
      delete root.dataset.sweeping;
      if (!sweeping) return;
      // Let go over a switch, the browser would press it too, and undo the last one swept.
      const refuse = (click: Event) => {
        click.preventDefault();
        click.stopPropagation();
      };
      window.addEventListener("click", refuse, { capture: true, once: true });
      after(0, () => window.removeEventListener("click", refuse, { capture: true }));
      if (swept.length < 2) return;
      toastWithUndo(`${swept.length} skills turned ${to ? "on" : "off"}.`, {
        label: `Turn ${swept.length} skills ${to ? "on" : "off"}`,
        run: () => {
          for (const skill of swept) void switches.set(skill, !to);
        },
      });
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
  };
}

const HINT_AFTER_MS = 350;

/** The first time the hand rests on a switch, or flips one, that row says it can be drawn over
 * others: once on this computer, until the hand leaves the row. */
function useSweepHint() {
  const [on, setOn] = useState<string | null>(null);
  const timer = useTimer();
  const show = (id: string) => {
    timer.cancel();
    if (teachSweepOnce()) setOn(id);
  };
  const rowOf = (target: EventTarget | null) =>
    target instanceof Element ? target.closest<HTMLElement>("[data-skill]") : null;
  return {
    on,
    flipped: show,
    hands: {
      onPointerOver: (event: ReactPointerEvent<HTMLElement>) => {
        const id = rowOf(event.target)?.dataset.skill;
        if (on && id !== on) setOn(null);
        if (on || !id || event.pointerType === "touch" || !switchAt(event.target))
          return timer.cancel();
        if (!timer.armed()) timer.start(HINT_AFTER_MS, () => show(id));
      },
      onPointerLeave: () => {
        timer.cancel();
        setOn(null);
      },
    },
  };
}

export function SkillsTab({
  head,
  onOpenConnectors,
}: {
  head: HTMLElement | null;
  onOpenConnectors: () => void;
}) {
  const read = useSkills();
  const [find, setFind] = useState("");
  const [at, setAt] = useState<string | null>(null);
  const [inspectingId, setInspectingId] = useState<string | null>(null);
  const allSkills = (read.data ?? []).filter(isUserFacingSkill);
  const switches = useSwitches();
  const sweep = sweeper(allSkills, switches);
  const hint = useSweepHint();

  if (read.isPending && !read.data) {
    return <Skeleton rows={9} height={56} columns={3} />;
  }
  if (read.isError && !read.data) {
    return (
      <ReadFailed what="your skills" busy={read.isFetching} onRetry={() => void read.refetch()} />
    );
  }

  const found = allSkills.filter((skill) => matchesSkill(skill, find));
  // Set apart before Find narrows them, so finding one never moves another past it.
  const all = groupsOf(allSkills);
  const groups = all
    .map(({ name, items }) => ({ name, items: items.filter((one) => matchesSkill(one, find)) }))
    .filter(({ items }) => items.length > 0);
  const inspecting = allSkills.find((skill) => skill.id === inspectingId);
  const [only] = found;
  return (
    <>
      <LaneHead
        slot={head}
        find={find}
        onFind={setFind}
        onEnter={() => {
          if (find.trim() && found.length === 1 && only) setInspectingId(only.id);
          else toFirstFound();
        }}
        searchLabel="Search skills"
        menuLabel="Go to"
        stops={all.map(({ name }) => ({
          name,
          count: groups.find((group) => group.name === name)?.items.length ?? 0,
        }))}
        at={at}
        onPick={setAt}
      />
      {groups.length > 0 ? (
        <Lane
          label="Skills"
          order={groups.flatMap(({ items }) => items.map((skill) => skill.id)).join(" ")}
          find={find}
          onStop={setAt}
        >
          <div className="contents" onPointerDown={sweep} {...hint.hands}>
            {groups.map(({ name, items }) => (
              <WalkGroup key={name} name={name} count={items.length} className="lane-chips">
                {items.map((skill) => (
                  <SkillTile
                    key={skill.id}
                    skill={skill}
                    light={workLight(name)}
                    on={switches.isOn(skill)}
                    find={find}
                    hinted={hint.on === skill.id}
                    onFlip={() => void switches.set(skill, !switches.isOn(skill))}
                    onPressed={() => hint.flipped(skill.id)}
                    onInspect={() => setInspectingId(skill.id)}
                  />
                ))}
              </WalkGroup>
            ))}
          </div>
          {!find.trim() && (
            <p className="m-0 flex w-[190px] flex-none flex-col items-start justify-center gap-2 text-meta text-ink-3">
              An app&apos;s own skills come with it.
              <Button variant="quiet" size="sm" onClick={onOpenConnectors}>
                View Connectors
              </Button>
            </p>
          )}
        </Lane>
      ) : (
        <Empty title={find.trim() ? `No skill matches "${find.trim()}".` : "No skills yet."} />
      )}
      {inspecting && <SkillInspectModal skill={inspecting} onClose={() => setInspectingId(null)} />}
    </>
  );
}

/** One skill, printed in the ink of its work while it is on and plain paper while it is off. Its
 * switch comes out under the hand or the keyboard, and stays in sight on one that is off. */
function SkillTile({
  skill,
  light,
  on,
  find,
  hinted,
  onFlip,
  onPressed,
  onInspect,
}: {
  skill: SkillView;
  light: Light;
  on: boolean;
  find: string;
  /** Says once that its switch can be drawn over others. */
  hinted: boolean;
  onFlip: () => void;
  /** Its switch was pressed by hand. */
  onPressed: () => void;
  onInspect: () => void;
}) {
  const offline = useOffline();
  const described = useId();
  const title = skillTitle(skill.name);
  const isPersonal = skillKindOf(skill) === "personal";
  const kind = skill.category === PUBLISHER ? "General" : skill.category;
  const files =
    isPersonal && skill.file_count
      ? ` · ${skill.file_count} ${skill.file_count === 1 ? "file" : "files"}`
      : "";
  const badge = `${kind ?? (isPersonal ? "Personal" : "Built-in")}${files}`;
  const app = skillApp(skill);
  // Found by what it does and not by its name, it says why.
  const words = find.trim().toLowerCase().replace(/^\//, "");
  const said = words !== "" && !title.toLowerCase().includes(words);

  return (
    <article
      aria-label={title}
      aria-describedby={described}
      aria-keyshortcuts="Space"
      tabIndex={-1}
      data-roving=""
      data-roving-words={title}
      data-app-tile=""
      data-skill={skill.id}
      data-place={skill.id}
      data-light={light}
      data-walk-item={light}
      data-off={on ? undefined : ""}
      data-said={said ? "" : undefined}
      {...actsOnReturn}
      ref={(tile) => {
        // The tile is the one Tab stop; Space on it is its switch.
        tile?.querySelector('[role="switch"]')?.setAttribute("tabindex", "-1");
      }}
      onKeyDown={(event) => {
        if (event.target !== event.currentTarget || event.repeat) return;
        if (event.key === "Enter") {
          event.preventDefault();
          onInspect();
        } else if (event.key === " ") {
          event.preventDefault();
          if (!offline) onFlip();
        }
      }}
      onClick={(event) => {
        if (!switchAt(event.target)) return onInspect();
        event.currentTarget.focus({ preventScroll: true });
        onPressed();
      }}
      title={`/${skill.name}\n${badge}\n${skill.description}`}
      className="skill-tile leaf"
    >
      <span className="flex h-[22px] flex-none items-center justify-between">
        <span data-mark="">
          {app ? (
            <ConnectorMark c={{ id: app, monogram: title }} size="row" />
          ) : (
            <Icon name={skillIcon(skill)} solid />
          )}
        </span>
        <span data-switch="">
          <Switch on={on} label={title} disabled={offline} onFlip={onFlip} />
        </span>
      </span>
      <span className="flex min-w-0 flex-col">
        <b className="line-clamp-3 text-body leading-[19px] font-medium">{title}</b>
        <span data-more="" aria-hidden="true">
          <span className="line-clamp-2 text-faint leading-4">
            {whatItDoes(skill.description) || `/${skill.name}`}
          </span>
        </span>
        <span id={described} className="sr-only">
          <span>{badge}</span> <span>{skill.description}</span>
        </span>
      </span>
      {hinted && (
        <span aria-hidden="true" className="sweep-hint">
          Drag to set several
        </span>
      )}
    </article>
  );
}

function encodeUtf8Base64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

function slugOf(value: string): string {
  return value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80);
}

export function NewSkillModal({ onClose }: { onClose: () => void }) {
  const actions = useSkillActions();
  const offline = useOffline();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [instructions, setInstructions] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const slug = slugOf(name);
    if (!slug) {
      setError("Give this skill a name with letters or numbers.");
      return;
    }
    const cleanDesc = description.trim();
    if (!cleanDesc) {
      setError("Add a short description so Atlas knows when to use this skill.");
      return;
    }
    const body = instructions.trim() || `# ${name.trim()}\n`;
    const skillMd = `---\nname: ${slug}\ndescription: ${JSON.stringify(cleanDesc)}\n---\n\n${body}\n`;
    setError(null);
    setSaving(true);
    const done = await attempt(actions.importSkill({ "SKILL.md": encodeUtf8Base64(skillMd) }));
    setSaving(false);
    if (!done.ok) {
      const msg = failureWords(done.error, "Atlas could not save that skill.");
      setError(msg);
      return;
    }
    toast(`${name.trim()} saved to Your skills.`);
    onClose();
  };

  return (
    <Modal
      title="New skill"
      sub={<span className="text-faint text-ink-3">Saved to Your skills</span>}
      onClose={onClose}
      foot={
        <>
          <Button variant="quiet" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            disabled={offline || saving || !slugOf(name) || !description.trim()}
            onClick={(event) => void submit(event)}
          >
            {saving ? "Saving" : "Save skill"}
          </Button>
        </>
      }
    >
      <form onSubmit={(event) => void submit(event)} className="flex flex-col gap-4">
        <ModalField
          label="Name"
          placeholder="Weekly board brief"
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <ModalField
          label="When to use it"
          placeholder="Compile ARR movement, risks, and customer wins every Monday."
          value={description}
          onChange={(event) => setDescription(event.target.value)}
        />
        <ModalText
          label="Instructions"
          placeholder="1. Pull closed-won deals from the past 7 days…"
          value={instructions}
          onChange={(event) => setInstructions(event.target.value)}
        />
        {error && (
          <p role="alert" className="m-0 text-meta text-ink">
            {error}
          </p>
        )}
      </form>
    </Modal>
  );
}
