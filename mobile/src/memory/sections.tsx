import { useState } from "react";
import { router } from "expo-router";
import { View } from "react-native";
import {
  Archive as ArchiveIcon,
  Ban,
  BookOpen,
  CircleUserRound,
  FileText,
  History,
  Layers,
  Mail,
  SlidersHorizontal,
  Target,
} from "lucide-react-native";
import {
  SELLING_LABELS,
  type MemoryFilesResult,
  type MemoryPoint,
  type MemoryMarker,
  type MemoryFile,
} from "../../../desktop/src/contract/generated";
import { Button, Card, Label, Row, Section } from "../ui";
import { type Changes, MemoryCard } from "./actions";
import {
  date,
  fileItem,
  group,
  keys,
  markerText,
  places,
  pointItem,
  titles,
  type Item,
  type Group,
} from "./model";

export function memoryTab(tab: Group) {
  router.push({ pathname: "/memory", params: { tab } });
}

const categories = [
  {
    title: "You and how you work",
    rows: [
      ["about", CircleUserRound],
      ["context", BookOpen],
      ["facts", Layers],
      ["selling", Target],
      ["preferences", SlidersHorizontal],
      ["voice", Mail],
    ],
  },
  {
    title: "What Atlas remembers",
    rows: [
      ["recent", History],
      ["briefs", FileText],
      ["archive", ArchiveIcon],
      ["markers", Ban],
    ],
  },
] as const;

type SectionProps = { actions: Changes; files: MemoryFilesResult };
export function Overview({
  actions,
  points,
  files,
  find,
}: { points: MemoryPoint[]; find: string } & SectionProps) {
  const [limit, more] = useState(6);
  const text = find.trim().toLowerCase();
  if (text) {
    const hits = searchable(files, points).filter(({ item }) =>
      item.shown.toLowerCase().includes(text),
    );
    return (
      <Section title={"Results · " + hits.length}>
        {hits.length === 0 && (
          <Label tone="muted">Nothing matches your search.</Label>
        )}
        {hits.slice(0, limit).map(({ label, item }, i) => (
          <MemoryCard key={i} item={item} label={label} actions={actions} />
        ))}
        {hits.length > limit && (
          <Button title="Show more" onPress={() => more(limit + 20)} />
        )}
      </Section>
    );
  }
  return (
    <>
      {categories.map(({ title, rows }) => (
        <Section key={title} title={title}>
          <Card style={{ paddingVertical: 4, gap: 0 }}>
            {rows.map(([tab, icon]) => (
              <Row
                key={tab}
                icon={icon}
                title={titles[tab]}
                onPress={() => memoryTab(tab)}
              />
            ))}
          </Card>
        </Section>
      ))}
      {!!points.length && (
        <Section title="In memory">
          {points.slice(0, limit).map((point) => (
            <MemoryCard
              key={point.id}
              item={pointItem(point)}
              actions={actions}
            />
          ))}
          {points.length > limit && (
            <Button title="Show more" onPress={() => more(limit + 20)} />
          )}
        </Section>
      )}
    </>
  );
}

function lines(files: MemoryFilesResult, file: MemoryFile): Item[] | undefined {
  if (file === "voice") {
    const voice = files.voice;
    if (!voice) return;
    return [
      ...voice.lines.map((line) => ({ line, at: null })),
      ...voice.learned,
    ].map(({ line, at }) => ({
      ...fileItem("voice", { text: line, shown: line, source: null, at }),
      detail: at ? "Learned from your edits · " + date(at) : undefined,
    }));
  }
  const content =
    file === "about" || file === "business" ? files[file]?.lines : files[file];
  return content?.map((line) => fileItem(file, line));
}

function archived(files: MemoryFilesResult) {
  return files.archived?.map((row): Item => ({
    text: row.text,
    initial: row.shown,
    shown: row.shown,
    detail: titles[group(row.file)] + " · Archived " + date(row.moved_at),
    target: { kind: "archive", undo: row.undo },
  }));
}

function searchable(files: MemoryFilesResult, points: MemoryPoint[]) {
  const found = keys.flatMap((file) =>
    (lines(files, file) ?? []).map((item) => ({
      label: titles[places[file]],
      item,
    })),
  );
  const kept = new Set(found.map((hit) => hit.item.text));
  for (const point of points)
    if (!kept.has(point.text))
      found.push({
        label: point.group === "briefs" ? "Your briefs" : "In memory",
        item: pointItem(point),
      });
  for (const item of archived(files) ?? [])
    found.push({ label: titles.archive, item });
  return found;
}

function Empty({ available }: { available: boolean }) {
  return (
    <Label tone={available ? "muted" : "error"}>
      {available
        ? "Nothing saved here yet."
        : "Atlas couldn’t read this section. Pull down to retry."}
    </Label>
  );
}

export function MemoryFileView({
  actions,
  files,
  file,
}: { file: MemoryFile } & SectionProps) {
  const items = lines(files, file);
  const facts = file === "business" ? files.business : null;
  const voice = file === "voice" ? files.voice : null;
  return (
    <>
      {file === "about" && files.about && (
        <Label tone="muted" size={14}>
          {files.about.used} / {files.about.cap} characters with Context
        </Label>
      )}
      {!!facts?.rewritten_at && (
        <Label tone="muted" size={14}>
          Updated {new Date(facts.rewritten_at * 1000).toLocaleString()}
          {facts.next_at
            ? " · Next " + new Date(facts.next_at * 1000).toLocaleTimeString()
            : ""}
        </Label>
      )}
      {voice && (
        <Row
          title="Refresh voice"
          detail={
            voice.read_from
              ? "Learned from " + voice.read_from + " sent emails"
              : "Learn from sent mail and edited drafts"
          }
          onPress={
            actions.disabled
              ? undefined
              : () => void actions.run({ type: "refresh" })
          }
        />
      )}
      {!items?.length && <Empty available={!!items} />}
      {items?.map((item, i) => (
        <MemoryCard key={i} item={item} actions={actions} />
      ))}
      {!!voice?.said.length && (
        <Section title="You said">
          {voice.said.map((line, i) => (
            <Label key={i}>{line}</Label>
          ))}
        </Section>
      )}
      {!!facts?.dropped.length && (
        <Section title="Earlier facts">
          {facts.dropped.map((item, i) => (
            <Card key={i}>
              <Label tone="muted" size={14}>
                {item.why} · {date(item.at)}
              </Label>
              <Label>{item.shown}</Label>
              {!!item.to_shown && <Label>Now · {item.to_shown}</Label>}
              {item.undo && (
                <Button
                  title="Undo"
                  disabled={actions.disabled}
                  onPress={() =>
                    void actions.run({ type: "restore", undo: item.undo! })
                  }
                />
              )}
              {item.why === "archived" && (
                <Button
                  title="View archive"
                  onPress={() => memoryTab("archive")}
                />
              )}
            </Card>
          ))}
        </Section>
      )}
    </>
  );
}

export function Selling({ files, actions }: SectionProps) {
  if (!files.selling) return <Empty available={false} />;
  return (
    <>
      {Object.entries(SELLING_LABELS).map(([key, label]) => {
        const value = files.selling?.find((field) => field.key === key);
        return (
          <MemoryCard
            key={key}
            label={label}
            actions={actions}
            item={{
              text: value?.value ?? "",
              shown: value?.shown ?? "",
              initial: value?.shown ?? "",
              target: { kind: "selling", key },
            }}
          />
        );
      })}
    </>
  );
}

export function RecentlyLearned({ files, actions }: SectionProps) {
  const learned = files.learned;
  if (!learned) return <Empty available={false} />;
  if (!learned.heard.length && !learned.lines.length)
    return <Empty available />;
  return (
    <>
      {!!learned.heard.length && (
        <Section title="Heard, awaiting review">
          {learned.heard.map((row) => (
            <Card key={row.key}>
              <Label tone="muted" size={14}>
                {[
                  row.heard_from,
                  row.heard_in.replaceAll("_", " "),
                  date(row.at),
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </Label>
              <Label>{row.shown}</Label>
              {!!row.said && (
                <Label size={15} tone="secondary">
                  “{row.said}”
                </Label>
              )}
              <View style={{ flexDirection: "row", gap: 10 }}>
                <Button
                  title="Dismiss"
                  disabled={actions.disabled}
                  style={{ flex: 1 }}
                  onPress={() =>
                    void actions.run({ type: "dismiss", key: row.key })
                  }
                />
                <Button
                  title="Keep"
                  primary
                  disabled={actions.disabled}
                  style={{ flex: 1 }}
                  onPress={() =>
                    void actions.run({ type: "keep", key: row.key })
                  }
                />
              </View>
            </Card>
          ))}
        </Section>
      )}
      {learned.lines.map((row) => {
        const item: Item = row.file
          ? fileItem(row.file, row)
          : {
              text: row.text,
              shown: row.shown,
              initial: row.shown,
              target: { kind: "learned" },
              detail: date(row.at),
            };
        return (
          <MemoryCard
            key={row.key}
            item={item}
            label={[row.file && titles[places[row.file]], row.reader, row.said]
              .filter(Boolean)
              .join(" · ")}
            actions={actions}
          />
        );
      })}
    </>
  );
}

export function Archive({ files, actions }: SectionProps) {
  const [limit, more] = useState(30);
  const items = archived(files);
  return (
    <>
      <Label tone="secondary" size={15}>
        These memories are searchable. Restore a line to use it at the start of
        each chat.
      </Label>
      {!items?.length && <Empty available={!!items} />}
      {items?.slice(0, limit).map((item) => (
        <MemoryCard key={item.text} item={item} actions={actions} />
      ))}
      {items && items.length > limit && (
        <Button title="Show more" onPress={() => more(limit + 30)} />
      )}
    </>
  );
}

export function Markers({
  markers,
  actions,
}: {
  markers: MemoryMarker[];
  actions: Changes;
}) {
  return (
    <>
      <Label tone="secondary">
        Atlas keeps these short topic markers to avoid learning forgotten
        information again.
      </Label>
      {!markers.length && <Empty available />}
      {markers.map((marker) => (
        <Card key={marker.id}>
          <Label>{markerText(marker)}</Label>
          <Label size={14} tone="muted">
            {date(marker.at)}
          </Label>
          <Button
            title="Remove marker"
            disabled={actions.disabled}
            onPress={() =>
              actions.open({
                type: "unmark",
                id: marker.id,
                topic: markerText(marker),
              })
            }
          />
        </Card>
      ))}
    </>
  );
}
