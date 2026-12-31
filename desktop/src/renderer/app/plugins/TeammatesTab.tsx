// Teammates tab inside Plugins, along one lane: Atlas and the user's team, large, then the
// specialists they can add by their line of work, then one of the user's own making. Whoever is
// added joins where they stand.
import { type KeyboardEvent, type MouseEvent, useId, useState } from "react";
import type {
  TeammateTemplatePluginView,
  TeammateTemplateSummaryView,
  TeammateView,
} from "../../../contract/generated";
import { failureWords } from "../../api";
import {
  useCreateTeammateFromTemplate,
  useDeleteTeammate,
  useTeammateTemplates,
  useTeammates,
} from "../../api/teammates";
import { actsOnReturn } from "../../components/fresh-press-guard";
import { Icon } from "../../components/icon";
import { Empty, ReadFailed, Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { WalkGroup } from "../../components/walk";
import { WorkingDots } from "../../components/working-dots";
import { attempt } from "../../lib/attempt";
import { nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { ConnectorMark, Lane, LaneHead, oneLine, toFirstFound } from "../connectors";
import { TeammatePortrait, underTheHand } from "../teammates/TeammatePortrait";
import {
  byWork,
  countsLine,
  findMatchingMember,
  markIdOf,
  matchesMember,
  matchesTemplate,
  primaryCategory,
} from "./teammate-templates";
import { MemberModal, TemplateModal } from "./TeammateWindows";

const TEAM = "On your team";
/** Up to this many people in all stand as tall cards, their portraits large; with more, all but
 * Atlas stand two or more to a column. */
const TALL_MOST = 6;

export function TeammatesTab({ head, onNew }: { head: HTMLElement | null; onNew: () => void }) {
  const navigator = useNavigator();
  const offline = useOffline();
  const read = useTeammates({ includeHidden: false });
  const catalog = useTeammateTemplates();
  const createFromTemplate = useCreateTeammateFromTemplate();
  const remove = useDeleteTeammate();
  const [at, setAt] = useState<string | null>(null);
  const [find, setFind] = useState("");
  const [adding, setAdding] = useState<ReadonlySet<string>>(new Set());
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [preview, setPreview] = useState<
    | { kind: "template"; template: TeammateTemplateSummaryView }
    | { kind: "member"; member: TeammateView }
    | null
  >(null);

  const members = read.data ?? [];
  const templates = catalog.data?.templates ?? [];
  const team = members
    .filter((member) => matchesMember(member, find))
    .sort((a, b) => Number(b.is_primary) - Number(a.is_primary));
  const toAdd = byWork(
    templates.filter((template) => !findMatchingMember(template, members)),
    catalog.data?.categories ?? [],
  );
  // By who there is, never by what is typed, so finding someone never changes the look.
  const tall = members.length + templates.length <= TALL_MOST;
  const tiles = tall ? "lane-tiles lane-grand" : "lane-tiles";
  const works = toAdd
    .map(({ name, items }) => ({ name, items: items.filter((one) => matchesTemplate(one, find)) }))
    .filter(({ items }) => items.length > 0);

  const addTemplate = async (template: TeammateTemplateSummaryView) => {
    setAdding((was) => new Set(was).add(template.slug));
    const done = await attempt(
      createFromTemplate.mutateAsync({
        slug: template.slug,
        kickstart: true,
      }),
    );
    setAdding((was) => new Set([...was].filter((slug) => slug !== template.slug)));
    if (!done.ok) {
      toast(failureWords(done.error, "Atlas could not add that teammate right now."));
      return;
    }
    toast(`${template.name} joined your team.`, {
      action: { label: "Open chat", onClick: () => openChat(done.value) },
    });
    setPreview(null);
    // The card goes to the team; the keyboard goes with it, never left on nothing.
    nextFrame(() => {
      if (document.activeElement !== document.body) return;
      document
        .querySelector<HTMLElement>(`[data-place="${CSS.escape(template.slug)}"]`)
        ?.focus({ preventScroll: true });
    });
  };

  const removeMember = async (member: TeammateView) => {
    setRemovingId(member.id);
    const done = await attempt(remove.mutateAsync(member.id));
    setRemovingId(null);
    if (!done.ok) {
      toast(failureWords(done.error, "Atlas could not remove that teammate right now."));
      return;
    }
    toast(`${member.name} was removed from your team.`);
    setPreview(null);
  };
  const openChat = (member: TeammateView) => navigator.go("session", { id: member.session_id });

  if ((read.isPending && !read.data) || (catalog.isPending && !catalog.data)) {
    return <Skeleton rows={6} height={56} columns={3} />;
  }
  if (read.isError && !read.data) {
    return (
      <ReadFailed
        what="your teammates"
        busy={read.isFetching}
        onRetry={() => void read.refetch()}
      />
    );
  }
  if (catalog.isError && !catalog.data) {
    return (
      <ReadFailed
        what="teammate templates"
        busy={catalog.isFetching}
        onRetry={() => void catalog.refetch()}
      />
    );
  }

  const stops = [
    ...(members.length > 0 ? [{ name: TEAM, count: team.length }] : []),
    ...toAdd.map(({ name }) => ({
      name,
      count: works.find((work) => work.name === name)?.items.length ?? 0,
    })),
  ];

  return (
    <>
      <LaneHead
        slot={head}
        find={find}
        onFind={setFind}
        onEnter={toFirstFound}
        searchLabel="Search teammates"
        menuLabel="Go to"
        stops={stops}
        at={at}
        onPick={setAt}
      />
      {team.length + works.length > 0 || !find.trim() ? (
        <Lane
          label="Teammates"
          order={[
            ...team.map(placeOf),
            ...works.flatMap(({ items }) => items.map((template) => template.slug)),
          ].join(" ")}
          find={find}
          onStop={setAt}
        >
          {team.length > 0 && (
            <WalkGroup name={TEAM} count={team.length} className={tiles}>
              {team.map((member) => (
                <MemberCard
                  key={member.id}
                  member={member}
                  tall={tall || member.is_primary}
                  onOpenChat={() => openChat(member)}
                  onInspect={() => setPreview({ kind: "member", member })}
                />
              ))}
            </WalkGroup>
          )}
          {works.map(({ name, items }) => (
            <WalkGroup key={name} name={name} count={items.length} className={tiles}>
              {items.map((template) => (
                <TemplateCard
                  key={template.slug}
                  template={template}
                  tall={tall}
                  busy={adding.has(template.slug)}
                  offline={offline}
                  onAdd={() => void addTemplate(template)}
                  onInspect={() => setPreview({ kind: "template", template })}
                />
              ))}
            </WalkGroup>
          ))}
        </Lane>
      ) : (
        <Empty title={`No teammate matches "${find.trim()}".`}>
          <Button variant="ghost" onClick={onNew}>
            Make your own
          </Button>
        </Empty>
      )}

      {preview?.kind === "template" && (
        <TemplateModal
          template={preview.template}
          busy={adding.has(preview.template.slug)}
          offline={offline}
          onAdd={() => void addTemplate(preview.template)}
          onClose={() => setPreview(null)}
        />
      )}

      {preview?.kind === "member" && (
        <MemberModal
          member={preview.member}
          busy={removingId === preview.member.id}
          offline={offline}
          onOpenChat={() => {
            setPreview(null);
            openChat(preview.member);
          }}
          onRemove={() => void removeMember(preview.member)}
          onClose={() => setPreview(null)}
        />
      )}
    </>
  );
}

/** What a teammate works with, under their mark: the logos of their apps, as many as a line holds.
 * The window behind the card names every one. */
function Tools({ plugins }: { plugins: readonly TeammateTemplatePluginView[] }) {
  const shown = [
    ...new Map(plugins.map((plugin) => [markIdOf(plugin), plugin.name] as const)).entries(),
  ].flatMap(([id, name]) => (id ? [{ id, name }] : []));
  return (
    <span aria-hidden="true" className="mt-1.5 flex h-4 items-center gap-3 text-ink-2 empty:hidden">
      {shown.slice(0, 5).map(({ id, name }) => (
        <ConnectorMark key={id} c={{ id, monogram: name }} size="bare" />
      ))}
    </span>
  );
}

/** What a member carries, each a picture and a figure; what they have none of goes unsaid. */
function Holdings({ member }: { member: TeammateView }) {
  const held = (
    [
      ["repeat", member.routine_count ?? 0, "routine"],
      ["bolt", member.skill_count ?? 0, "skill"],
      ["book", member.memory_count ?? 0, "memory"],
    ] as const
  ).filter(([, count]) => count > 0);
  if (held.length === 0) return null;
  return (
    <span className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-meta text-ink-2">
      {held.map(([icon, count, word]) => (
        <span key={word} className="inline-flex items-center gap-1.5">
          <Icon name={icon} size="s" />
          {count} {count === 1 ? word : word === "memory" ? "memories" : `${word}s`}
        </span>
      ))}
    </span>
  );
}

/** A card whose whole face opens it, and whose keys act on their own. */
const opensOn = (open: () => void) => ({
  tabIndex: -1,
  "data-roving": "",
  "data-app-tile": "",
  ...actsOnReturn,
  onKeyDown: (event: KeyboardEvent<HTMLElement>) => {
    if (event.key !== "Enter" || event.target !== event.currentTarget) return;
    event.preventDefault();
    open();
  },
  onClick: (event: MouseEvent<HTMLElement>) => {
    if (event.target instanceof Element && event.target.closest("button")) return;
    open();
  },
});

/** Where someone stands on the lane, the same before they joined and after. */
const placeOf = (member: TeammateView) => member.template_slug ?? member.id;

/** Someone on the team. Atlas, first, is always tall. */
function MemberCard({
  member,
  tall,
  onOpenChat,
  onInspect,
}: {
  member: TeammateView;
  /** Their portrait as large as the card, their words under it; else the words are beside it. */
  tall: boolean;
  onOpenChat: () => void;
  onInspect: () => void;
}) {
  const role = member.label || (member.is_primary ? "Primary" : "Teammate");
  return (
    <article
      aria-label={member.name}
      data-walk-item=""
      data-place={placeOf(member)}
      {...opensOn(onInspect)}
      {...underTheHand}
      className={cn(
        "leaf lane-leaf member-card relative flex rounded-paper-2 p-5",
        tall ? "lane-tall" : "member-beside",
      )}
    >
      <span className="member-portrait">
        <TeammatePortrait
          name={member.name}
          color={member.avatar_color}
          working={member.working}
          className="size-full"
        />
      </span>
      <span className="flex min-w-0 flex-none flex-col">
        <b className="truncate text-title font-medium text-ink">{member.name}</b>
        {role !== member.name && <span className="truncate text-meta text-ink-3">{role}</span>}
        {member.description && (
          <span
            title={member.description}
            className="member-about mt-1.5 line-clamp-2 text-meta text-ink-2"
          >
            {oneLine(member.description)}
          </span>
        )}
        <Holdings member={member} />
        <Button size="sm" variant="quiet" className="mt-4 self-start" onClick={onOpenChat}>
          <Icon name="chat" size="xs" />
          Open chat
        </Button>
      </span>
    </article>
  );
}

function TemplateCard({
  template,
  tall,
  busy,
  offline,
  onAdd,
  onInspect,
}: {
  template: TeammateTemplateSummaryView;
  /** As tall as someone on the team, their portrait as large and more said of them. */
  tall: boolean;
  busy: boolean;
  offline: boolean;
  onAdd: () => void;
  onInspect: () => void;
}) {
  const described = useId();
  const does = template.title && template.title !== template.name ? template.title : "";
  return (
    <article
      aria-label={template.name}
      aria-describedby={described}
      data-walk-item=""
      data-place={template.slug}
      {...opensOn(onInspect)}
      {...underTheHand}
      className={cn(
        "leaf lane-leaf relative flex min-w-0 rounded-paper-2",
        tall ? "member-card lane-tall p-5" : "w-[236px] flex-col justify-between gap-2 p-4",
      )}
      title={template.description}
    >
      <span data-mark="" className={tall ? "member-portrait" : "flex min-h-0 flex-1 items-start"}>
        <TeammatePortrait
          name={template.name}
          color={template.avatar_color}
          joining={busy}
          className={tall ? "size-full" : "h-full max-h-[104px] min-h-0"}
        />
      </span>
      <Button
        size="icon-sm"
        variant="quiet"
        className="absolute! top-4 right-4"
        disabled={offline || busy}
        title={busy ? "Adding" : "Add to team"}
        aria-label={`Add ${template.name} to team`}
        onClick={onAdd}
      >
        {busy ? <WorkingDots /> : <Icon name="plus" size="xs" />}
      </Button>
      <span className="flex min-w-0 flex-none flex-col gap-0.5">
        <b className={cn("truncate font-medium text-ink", tall ? "text-title" : "text-body")}>
          {template.name}
        </b>
        <span
          className={
            tall
              ? "member-about line-clamp-3 text-meta text-ink-2"
              : "line-clamp-2 text-faint leading-[1.45] text-ink-3"
          }
        >
          {tall ? template.description : does || oneLine(template.description)}
        </span>
        <Tools plugins={template.plugins} />
        <span id={described} className="sr-only">
          {[
            primaryCategory(template),
            countsLine(template),
            template.creator_name && `by ${template.creator_name}`,
            template.description,
          ]
            .filter(Boolean)
            .join(". ")}
        </span>
      </span>
    </article>
  );
}
