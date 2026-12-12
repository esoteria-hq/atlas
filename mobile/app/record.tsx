import { useState } from "react";
import { View, ActivityIndicator } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { useQuery } from "@tanstack/react-query";
import {
  History as HistoryIcon,
  Merge as MergeIcon,
  Clock,
  Pencil,
  MessageSquare,
} from "lucide-react-native";
import type {
  RolodexPage,
  PageLink,
} from "../../desktop/src/contract/generated";
import { useAtlas } from "../src/runtime";
import { Card, Button, Row, Label, Page, Problem, Section } from "../src/ui";
import { Avatar, Chips, compose, openRecord } from "../src/records/shared";
import { nameOf, dealLine, recordPath } from "../src/records/model";
import { Sections, Source, isTouch, Note } from "../src/records/Notes";
import { History, Merge } from "../src/records/Changes";

export default function RecordRoute() {
  const { path = "", view } = useLocalSearchParams<{
    path?: string;
    view?: string;
  }>();
  const target = recordPath(path);
  if (view === "history" && (!path || target)) return <History path={target} />;
  if (!target)
    return (
      <Page title="Rolodex" back>
        <Label>This link doesn’t point to an Atlas record.</Label>
      </Page>
    );
  if (target.startsWith("raw/")) return <Source path={target} />;
  return <Read key={target} path={target} merge={view === "merge"} />;
}

function Read({ path, merge }: { path: string; merge: boolean }) {
  const { engine, online } = useAtlas();
  const read = useQuery({
    queryKey: ["rolodex", "record", path],
    enabled: online,
    meta: { cache: true },
    queryFn: () => engine.request("rolodex.page", { path }),
  });
  const page = read.data?.page;
  if (
    page &&
    merge &&
    (page.entry.kind === "person" || page.entry.kind === "company")
  )
    return <Merge keep={page.entry} />;
  const title = page?.entry.kind || "rolodex";
  return (
    <Page
      title={title.charAt(0).toUpperCase() + title.slice(1)}
      back
      refresh={() => void read.refetch()}
      refreshing={read.isRefetching}
    >
      <Problem error={read.error} retry={() => void read.refetch()} />
      {read.isLoading && <ActivityIndicator />}
      {page ? (
        <Profile page={page} />
      ) : (
        !read.isLoading &&
        !read.error && (
          <Label>
            {online
              ? "Atlas couldn’t find this page. It may have been merged or removed."
              : "Connect to Atlas to load this page."}
          </Label>
        )
      )}
    </Page>
  );
}

const sections = [
  { id: "overview", label: "Overview" },
  { id: "touches", label: "Touches" },
  { id: "details", label: "Details" },
] as const;
function Profile({ page }: { page: RolodexPage }) {
  const { entry, overview } = page;
  const [tab, pick] = useState<(typeof sections)[number]["id"]>("overview");
  const links = [...page.links_to, ...page.linked_from];
  const names = new Map(links.map((link) => [link.path, nameOf(link)]));
  const notes = page.sections.filter((s) => !isTouch(s));
  const touches = page.sections.filter(isTouch);
  const who = [
    entry.title,
    entry.company_name,
    entry.relationship?.replaceAll("_", " "),
  ]
    .filter(Boolean)
    .join(" · ");
  const context = entry.name + " (Rolodex page " + entry.path + ")";
  const ask = (request: string) => compose(request + " " + context + ". ");
  const deal = entry.deal || entry.open_deal;
  const dealPath =
    deal &&
    links.find(
      (link) => link.path.startsWith("deals/") && link.name === deal.name,
    )?.path;
  return (
    <>
      <View style={{ alignItems: "center", gap: 6 }}>
        <Avatar {...entry} big />
        <Label strong size={23} style={{ textAlign: "center" }}>
          {entry.name}
        </Label>
        {!!who && (
          <Label tone="muted" size={15} style={{ textAlign: "center" }}>
            {who}
          </Label>
        )}
        {!!entry.last_touch && (
          <Label size={14} tone="muted">
            Last in touch · {entry.last_touch}
          </Label>
        )}
      </View>
      <Chips selected={tab} change={pick} items={[...sections]} />
      {tab === "overview" && (
        <>
          {overview && (
            <Card>
              <Note markdown={overview.who} names={names} />
              {overview.standing.map((item, i) => (
                <View key={i} style={{ gap: 4 }}>
                  {item.move !== "none" && (
                    <Label size={14} strong>
                      {item.move === "user" ? "Your move" : "Their move"}
                    </Label>
                  )}
                  <Note markdown={item.text} names={names} />
                </View>
              ))}
              {!!overview.next && (
                <Section title="Next step">
                  <Note markdown={overview.next} names={names} />
                </Section>
              )}
            </Card>
          )}
          {!!page.owes.length && (
            <Section title="Who owes what">
              <Card>
                {page.owes.map((item, i) => (
                  <Row
                    key={i}
                    title={item.what}
                    detail={[
                      item.who === "user" ? "You owe" : "They owe",
                      item.due,
                      item.lapsed ? "Overdue" : "",
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                    onPress={() =>
                      ask("Help me follow up on “" + item.what + "” for")
                    }
                  />
                ))}
              </Card>
            </Section>
          )}
          {deal && (
            <Card>
              <Row
                title={deal.name}
                detail={dealLine(deal)}
                onPress={
                  dealPath && dealPath !== entry.path
                    ? () => openRecord(dealPath)
                    : undefined
                }
              />
            </Card>
          )}
          {!overview && (
            <Sections
              items={notes.length ? notes : touches.slice(0, 1)}
              names={names}
            />
          )}
          <Linked page={page} />
        </>
      )}
      {tab === "touches" &&
        (touches.length ? (
          <Sections items={touches} names={names} />
        ) : (
          <Label tone="muted">No recorded touches yet.</Label>
        ))}
      {tab === "details" && (
        <>
          <Card>
            {[
              ...new Set(
                [
                  ...page.handles,
                  ...page.domains,
                  page.website,
                  ...entry.labels,
                ].filter(Boolean),
              ),
            ].map((item) => (
              <Label key={item} selectable>
                {item}
              </Label>
            ))}
            <Label size={14} tone="muted">
              Updated {entry.updated}
            </Label>
          </Card>
          <Sections items={notes} names={names} />
          <Linked page={page} />
        </>
      )}
      <Button
        title="Ask Atlas"
        primary
        icon={MessageSquare}
        onPress={() => ask("Tell me about")}
      />
      {entry.kind === "person" && (
        <Row
          title="Draft a check-in"
          onPress={() =>
            ask("Draft a check-in for my review. Do not send it. Write to")
          }
        />
      )}
      <Section title="Page options">
        <Row
          icon={Pencil}
          title="Fix something"
          onPress={() =>
            compose("Update " + context + " with this correction: ")
          }
        />
        <Row
          icon={Clock}
          title="Ask for a reminder"
          onPress={() => ask("Remind me to follow up with")}
        />
        {(entry.kind === "person" || entry.kind === "company") && (
          <Row
            icon={MergeIcon}
            title="Merge pages"
            onPress={() => openRecord(entry.path, "merge")}
          />
        )}
        <Row
          icon={HistoryIcon}
          title="Change history"
          onPress={() => openRecord(entry.path, "history")}
        />
      </Section>
    </>
  );
}

function Linked({ page }: { page: RolodexPage }) {
  const { entry } = page;
  const direct: PageLink[] = [
    ...page.people,
    ...entry.people,
    ...page.companies,
  ];
  if (entry.company)
    direct.push({ name: entry.company_name, path: entry.company });
  const seen = new Set([entry.path, ...page.deals.map((d) => d.page)]);
  const related = [...direct, ...page.links_to, ...page.linked_from].filter(
    (link) => {
      if (seen.has(link.path)) return false;
      seen.add(link.path);
      return true;
    },
  );
  return (
    <>
      {!!page.deals.length && (
        <Section title="Deals">
          {page.deals.map((deal, i) => (
            <Row
              key={i}
              title={deal.name}
              detail={dealLine(deal)}
              onPress={deal.page ? () => openRecord(deal.page!) : undefined}
            />
          ))}
        </Section>
      )}
      {!!related.length && (
        <Section title="Related pages">
          {related.map((link) => (
            <Row
              key={link.path}
              title={nameOf(link)}
              detail={
                page.people.find((p) => p.path === link.path)?.title ||
                undefined
              }
              onPress={() => openRecord(link.path)}
            />
          ))}
        </Section>
      )}
    </>
  );
}
