import { useState } from "react";
import { ActivityIndicator, Switch, View } from "react-native";
import { useQuery, useMutation } from "@tanstack/react-query";
import type {
  BriefConfigureParams,
  BriefSettings,
} from "../../../desktop/src/contract/generated";
import { useAtlas } from "../runtime";
import { answerOf } from "../engine";
import { Button, Card, Field, Label, Problem } from "../ui";
import { useRefresh } from "./api";

const options: Array<[BriefSettings["pre_lead"], string]> = [
  ["15_minutes", "15 minutes"],
  ["30_minutes", "30 minutes"],
  ["60_minutes", "One hour"],
  ["day_before", "Day before"],
];
export function Brief({ id }: { id: string }) {
  const { online, engine } = useAtlas();
  const refresh = useRefresh();
  const [time, edit] = useState<string>();
  const q = useQuery({
    queryKey: ["routines", "briefs"],
    enabled: online,
    queryFn: () => engine.request("brief.settings", {}),
  });
  const set = useMutation({
    mutationFn: (params: BriefConfigureParams) =>
      engine.once("brief.configure", params).then(answerOf),
    onSuccess: async () => {
      await refresh();
      edit(undefined);
    },
  });
  const b = q.data;
  if (!b)
    return q.isLoading ? (
      <ActivityIndicator />
    ) : (
      <Problem error={q.error} retry={() => void q.refetch()} />
    );
  const value = time ?? b.morning_time;
  const locked = !online || set.isPending;
  const pre = id === "brief:pre";
  const field = pre ? "pre_meetings" : "post_meetings";
  return (
    <Card>
      {id === "brief:morning" ? (
        <>
          <Label strong>
            Delivery time{b.timezone ? " · " + b.timezone : ""}
          </Label>
          <View style={{ flexDirection: "row", gap: 10 }}>
            <Field
              value={value}
              onChangeText={edit}
              accessibilityLabel="Morning brief time"
              maxLength={5}
              style={{ flex: 1 }}
            />
            <Button
              title="Save time"
              primary
              disabled={
                locked ||
                value === b.morning_time ||
                !/^([01]\d|2[0-3]):[0-5]\d$/.test(value)
              }
              onPress={() => set.mutate({ morning_time: value })}
            />
          </View>
        </>
      ) : (
        <>
          {pre && (
            <>
              <Label strong>Before the meeting</Label>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                {options.map(([key, title]) => (
                  <Button
                    key={key}
                    title={title}
                    primary={b.pre_lead === key}
                    disabled={locked}
                    onPress={() => set.mutate({ pre_lead: key })}
                  />
                ))}
              </View>
            </>
          )}
          <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
            <View style={{ flex: 1, gap: 3 }}>
              <Label>External meetings only</Label>
              <Label tone="muted" size={14}>
                Skip meetings with just your team.
              </Label>
            </View>
            <Switch
              accessibilityLabel="External meetings only"
              value={b[field] === "external"}
              disabled={locked}
              onValueChange={(v) =>
                set.mutate({ [field]: v ? "external" : "all" })
              }
            />
          </View>
        </>
      )}
      <Problem error={set.error} />
      {set.isSuccess && !time && (
        <Label tone="muted" size={14}>
          Saved
        </Label>
      )}
    </Card>
  );
}
