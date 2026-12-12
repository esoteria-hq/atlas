import { useQuery } from "@tanstack/react-query";
import { router } from "expo-router";
import { View } from "react-native";
import { minorMoney } from "../../../desktop/src/shared/money";
import { useAtlas } from "../runtime";
import { Button, Card, Label, Section } from "../ui";
import { Load } from "../collections";
import { when } from "../library";

const figures = {
  cash: "Cash",
  owed_to_you: "Owed to you",
  overdue: "Overdue",
  spent_this_month: "Spent this month",
};
export function Finances() {
  const { engine, online } = useAtlas();
  const read = useQuery({
    queryKey: ["money", "picture"],
    enabled: online,
    queryFn: () => engine.request("finance.picture", {}),
  });
  const picture = read.data;
  const visible =
    picture &&
    (Object.keys(figures) as (keyof typeof figures)[]).filter(
      (key) => picture[key].amounts.length,
    );
  return (
    <Section title="Account balances">
      <Load read={read} />
      {picture && (
        <>
          <Label size={14} tone="muted">
            Last checked {when(picture.read_at)}
          </Label>
          {picture.failed.length > 0 && (
            <Label tone="error">
              Couldn’t read {picture.failed.join(", ")}.
            </Label>
          )}
          {picture.cut.length > 0 && (
            <Label tone="muted">
              Partial totals from {picture.cut.join(", ")}.
            </Label>
          )}
          {visible?.length ? (
            <View style={{ gap: 10 }}>
              {visible.map((key) => (
                <Card key={key}>
                  <Label tone="secondary">{figures[key]}</Label>
                  {picture[key].amounts.map((amount) => (
                    <View key={amount.currency}>
                      <Label strong size={23}>
                        {minorMoney(amount.amount_minor, amount.currency)}
                      </Label>
                      <Label size={14} tone="muted">
                        {amount.apps.join(" · ")}
                      </Label>
                    </View>
                  ))}
                </Card>
              ))}
            </View>
          ) : (
            <Card>
              <Label>Connect your finance apps to see your balances.</Label>
              <Button
                title="Connected apps"
                onPress={() => router.push("/connectors")}
              />
            </Card>
          )}
          <Button
            title="Refresh balances"
            disabled={!online}
            busy={read.isRefetching}
            onPress={() => void read.refetch()}
          />
        </>
      )}
    </Section>
  );
}
