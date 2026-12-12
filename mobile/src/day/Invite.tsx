import { useRef, useState } from "react";
import { ActivityIndicator, Pressable, Switch, View } from "react-native";
import { CalendarDays, Check, X } from "lucide-react-native";
import { randomUUID } from "expo-crypto";
import { router } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  BusySpan,
  CalendarAccount,
} from "../../../desktop/src/contract/generated";
import { answerOf } from "../engine";
import { useAtlas } from "../runtime";
import { useColors } from "../theme";
import {
  Button,
  Card,
  Field,
  IconButton,
  Label,
  Page,
  Problem,
  Row,
} from "../ui";
import {
  addressValid,
  available,
  clock,
  dateLabel,
  dayKey,
  invitation,
  meetingRoute,
  overlaps,
  parseGuests,
  wallTime,
  windowFor,
} from "./time";
import { Week } from "./Week";

export function Invite({
  date,
  accounts,
  selected,
}: {
  date: Date;
  accounts: CalendarAccount[];
  selected?: string | null;
}) {
  const { online, engine } = useAtlas();
  const c = useColors();
  const q = useQueryClient();
  const [chosen, setChosen] = useState(selected || accounts[0]?.id || "");
  const [day, changeDay] = useState(date);
  const [minutes, duration] = useState(30);
  const [title, name] = useState("");
  const [entry, type] = useState("");
  const [guests, invite] = useState<string[]>([]);
  const [agenda, notes] = useState("");
  const [location, locate] = useState("");
  const [conference, toggle] = useState(true);
  const [picked, pick] = useState<BusySpan[]>([]);
  const [manual, time] = useState("");
  const [review, check] = useState(false);
  const request = useRef<{ identity: string; id: string } | null>(null);
  const account = accounts.find((a) => a.id === chosen);
  const range = windowFor(day, 1);
  const free = useQuery({
    queryKey: ["calendar", "busy", range.start, guests, chosen],
    enabled: online && !!account,
    queryFn: () =>
      engine.request("calendar.free_busy", {
        ...range,
        attendees: guests,
        connection_id: chosen,
      }),
  });
  const info =
    free.data && available(day, minutes, guests, free.data, Date.now());
  const start = wallTime(dayKey(day), manual);
  const custom = start && {
    start: start.toISOString(),
    end: new Date(start.getTime() + minutes * 60000).toISOString(),
  };
  const selections = manual ? (custom ? [custom] : []) : picked;
  const choice = invitation(
    { title, guests, agenda, location, conference, account: chosen, minutes },
    selections,
  );
  const past = selections.some((s) => Date.parse(s.start) < Date.now());
  const clashes = info?.busy.some((b) =>
    selections.some((s) => overlaps(s, b)),
  );
  const pending = parseGuests(entry);
  const canAdd =
    pending.length > 0 &&
    pending.every(addressValid) &&
    new Set([...guests, ...pending]).size <= 20;
  const editGuests = (list: string[]) => {
    invite(list);
    type("");
    pick([]);
  };
  const submit = useMutation({
    mutationFn: async () => {
      if (!choice || !online || !account || entry.trim())
        throw new Error("Check the invitation details.");
      if (selections.some((s) => Date.parse(s.start) < Date.now()))
        throw new Error("Choose a future time.");
      if (choice.kind === "offer") {
        const { card } = await engine
          .once("calendar.offer", choice.params)
          .then(answerOf);
        return { pathname: "/approval", params: { id: card.id } };
      }
      const identity = JSON.stringify(choice.params);
      if (request.current?.identity !== identity)
        request.current = { identity, id: randomUUID() };
      const result = await engine.request("calendar.create", {
        ...choice.params,
        request_id: request.current.id,
        by: "pressed",
      });
      if (result.meeting) return meetingRoute(result.meeting);
      if (result.card)
        return { pathname: "/approval", params: { id: result.card.id } };
      throw new Error("Check Calendar before trying again.");
    },
    onSuccess: (route) => {
      void q.invalidateQueries({ queryKey: ["calendar"] });
      void q.invalidateQueries({ queryKey: ["approvals"] });
      router.replace(route);
    },
  });
  const disabled =
    !online ||
    !choice ||
    !account ||
    !!entry.trim() ||
    past ||
    (free.isFetching && !review);
  const offer = selections.length > 1;
  const warning =
    free.data?.incomplete || free.data?.mine === null || free.error;
  const times = selections.map((slot) => (
    <Row
      key={slot.start}
      title={dateLabel(new Date(slot.start))}
      detail={clock(slot.start) + " – " + clock(slot.end)}
      end={
        !review && !manual ? (
          <IconButton
            variant="secondary"
            icon={X}
            label={"Remove " + clock(slot.start)}
            onPress={() => pick(picked.filter((p) => p.start !== slot.start))}
          />
        ) : undefined
      }
    />
  ));
  return (
    <Page
      back
      title={review ? "Review meeting" : "New meeting"}
      footer={
        <>
          <Problem error={submit.error} />
          <View style={{ flexDirection: "row", gap: 10 }}>
            {review && (
              <Button
                title="Edit"
                disabled={submit.isPending}
                onPress={() => {
                  check(false);
                  submit.reset();
                }}
              />
            )}
            <Button
              style={{ flex: 1 }}
              primary
              disabled={disabled}
              busy={submit.isPending}
              title={
                review
                  ? offer
                    ? "Draft offer for review"
                    : guests.length
                      ? "Send invitation"
                      : "Add to calendar"
                  : "Review"
              }
              onPress={() => (review ? submit.mutate() : check(true))}
            />
          </View>
        </>
      }
    >
      {review ? (
        <>
          <Label strong size={23}>
            {title.trim()}
          </Label>
          <Card>
            <Label tone="muted" size={14}>
              From {account?.address}
            </Label>
            {times}
            <Label>{guests.join(", ") || "Just you"}</Label>
            {!!agenda && <Label selectable>{agenda}</Label>}
            {!offer && (
              <Label tone="secondary">
                {[location, conference ? "Video call" : "In person"]
                  .filter(Boolean)
                  .join(" · ")}
              </Label>
            )}
          </Card>
          <Label tone="secondary">
            {offer
              ? "Everyone must agree on a time. Review the message in Needs you before sending."
              : guests.length
                ? "Sending this invitation emails the guests immediately."
                : "Only your calendar will change."}
          </Label>
        </>
      ) : (
        <>
          <Field
            placeholder="Meeting name"
            accessibilityLabel="Meeting name"
            value={title}
            onChangeText={name}
            maxLength={300}
          />
          {accounts.map((a) => (
            <Row
              key={a.id}
              icon={CalendarDays}
              title={a.address}
              detail={"From · " + a.provider}
              onPress={() => {
                setChosen(a.id);
                pick([]);
              }}
              end={
                chosen === a.id ? <Check color={c.ink} size={19} /> : undefined
              }
            />
          ))}
          <View style={{ flexDirection: "row", gap: 8 }}>
            <Field
              style={{ flex: 1 }}
              accessibilityLabel="Guest emails"
              placeholder="Add guests by email"
              value={entry}
              onChangeText={type}
              autoCapitalize="none"
              keyboardType="email-address"
            />
            <Button
              title="Add"
              disabled={!canAdd}
              onPress={() => editGuests([...new Set([...guests, ...pending])])}
            />
          </View>
          {!!entry && (
            <Label tone="muted" size={14}>
              {canAdd
                ? "Tap Add to check availability."
                : "Use up to 20 email addresses, separated by commas."}
            </Label>
          )}
          {guests.map((g) => (
            <Row
              key={g}
              title={g}
              end={
                <IconButton
                  variant="secondary"
                  label={"Remove " + g}
                  icon={X}
                  onPress={() => editGuests(guests.filter((x) => x !== g))}
                />
              }
            />
          ))}
          <Week
            day={day}
            change={(d) => {
              changeDay(d);
              time("");
            }}
          />
          <View style={{ flexDirection: "row", gap: 5 }}>
            {[15, 30, 45, 60].map((n) => (
              <Pressable
                key={n}
                accessibilityRole="button"
                accessibilityState={{ selected: n === minutes }}
                style={{
                  flex: 1,
                  minHeight: 44,
                  borderRadius: 24,
                  justifyContent: "center",
                  alignItems: "center",
                  backgroundColor: n === minutes ? c.ink : c.fill,
                }}
                onPress={() => {
                  duration(n);
                  pick([]);
                }}
              >
                <Label
                  size={14}
                  style={{ color: n === minutes ? c.bg : c.ink }}
                >
                  {n} min
                </Label>
              </Pressable>
            ))}
          </View>
          <Label size={14} tone="muted">
            {Intl.DateTimeFormat().resolvedOptions().timeZone} · Choose one time
            to book or two to three times to offer.
          </Label>
          <Problem error={free.error} retry={() => void free.refetch()} />
          {free.isFetching && <ActivityIndicator />}
          {info && (
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
              {info.blocks.map((s) => {
                const active = picked.some((b) => b.start === s.start);
                return (
                  <Button
                    key={s.start}
                    primary={active}
                    disabled={!active && picked.length >= 3}
                    title={clock(s.start)}
                    onPress={() => {
                      time("");
                      pick(
                        active
                          ? picked.filter((b) => b.start !== s.start)
                          : [...picked, s],
                      );
                    }}
                  />
                );
              })}
              {!info.blocks.length && !warning && (
                <Label tone="muted">No more open times on this day.</Label>
              )}
            </View>
          )}
          <Field
            value={manual}
            onChangeText={(s) => {
              time(s);
              pick([]);
            }}
            placeholder="Set a time by hand · HH:MM"
            accessibilityLabel="Start time"
            maxLength={5}
          />
          {!!manual && !custom && (
            <Label tone="muted" size={14}>
              Use a 24-hour time, like 14:30.
            </Label>
          )}
          {times}
          {offer && (!guests.length || guests.length > 10) && (
            <Label tone="error">
              Add one to ten guests to offer these times.
            </Label>
          )}
          <Field
            value={agenda}
            onChangeText={notes}
            placeholder={offer ? "Note for guests" : "Agenda"}
            accessibilityLabel="Agenda"
            multiline
            maxLength={2000}
          />
          {!offer && (
            <>
              <Field
                accessibilityLabel="Location"
                value={location}
                onChangeText={locate}
                placeholder="Location"
              />
              <Row
                title="Include a video call"
                end={
                  <Switch
                    accessibilityLabel="Include a video call"
                    value={conference}
                    onValueChange={toggle}
                  />
                }
              />
            </>
          )}
        </>
      )}
      {!!warning && (
        <Label tone="error">
          Atlas couldn’t check all of your calendars. Verify availability before
          sending.
        </Label>
      )}
      {!!info?.unknown.length && (
        <Label tone="muted" size={14}>
          Calendar unavailable for {info.unknown.join(", ")}.
        </Label>
      )}
      {clashes && (
        <Label tone="error">This time overlaps an existing event.</Label>
      )}
      {past && <Label tone="error">Choose a time in the future.</Label>}
    </Page>
  );
}
