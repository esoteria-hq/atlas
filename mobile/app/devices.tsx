import { useState } from "react";
import { router } from "expo-router";
import { useMutation } from "@tanstack/react-query";
import { Globe, Monitor, Smartphone } from "lucide-react-native";
import { useAtlas } from "../src/runtime";
import { Button, Card, Label, Page, Problem, Row, Section } from "../src/ui";
import { account, type Device } from "../src/cloud/account";
import { day, useAccountView } from "../src/cloud/common";

export default function Devices() {
  const { profile } = useAtlas();
  const api = account(profile);
  const local = profile.kind === "paired";
  const { data, refresh, status } = useAccountView("devices", api.devices);
  const [selected, ask] = useState<Device | "others" | null>(null);
  const signOut = useMutation({
    mutationFn: (id: string) => api.signOut(id),
    onSuccess: () => {
      ask(null);
      refresh();
    },
  });
  const others = data?.devices.filter((d) => !d.here) ?? [];
  const here = data?.devices.find((d) => d.here);
  if (selected) {
    const all = selected === "others";
    return (
      <Page back title="Devices">
        <Label strong size={23}>
          {all
            ? "Sign out all other devices?"
            : "Sign out " + selected.label + "?"}
        </Label>
        <Label>
          {all
            ? "You’ll need to sign in again on every other device."
            : "You’ll need to sign in again on that device."}{" "}
          This iPhone stays signed in.
        </Label>
        <Problem error={signOut.error} />
        <Button
          destructive
          busy={signOut.isPending}
          title="Sign out"
          onPress={() => signOut.mutate(all ? "others" : selected.id)}
        />
        <Button
          disabled={signOut.isPending}
          title="Cancel"
          onPress={() => ask(null)}
        />
      </Page>
    );
  }
  function choose(d: Device | "others") {
    signOut.reset();
    ask(d);
  }
  return (
    <Page back title="Devices" refresh={refresh}>
      {status}
      {!!data && (
        <>
          <Card>
            <Row
              icon={Smartphone}
              title="This iPhone"
              detail={data.email || profile.name}
            />
            {!!here?.since && (
              <Label tone="muted" size={14}>
                Connected {day(here.since)}
              </Label>
            )}
            <Button
              title="Manage this iPhone"
              onPress={() => router.push("/account")}
            />
          </Card>
          {signOut.isSuccess && (
            <Label accessibilityRole="alert">
              {signOut.data === 0
                ? "Already signed out."
                : signOut.data === 1
                  ? "One device signed out."
                  : signOut.data + " devices signed out."}
            </Label>
          )}
          <Section
            title={local ? "Other paired devices" : "Other signed-in devices"}
          >
            {others.length === 0 ? (
              <Label tone="muted">No other devices.</Label>
            ) : (
              <Card>
                {others.map((d) => (
                  <Row
                    key={d.id}
                    icon={
                      d.website
                        ? Globe
                        : d.label.toLowerCase().includes("iphone")
                          ? Smartphone
                          : Monitor
                    }
                    title={d.label}
                    detail={
                      d.seen
                        ? "Last active " + day(d.seen)
                        : d.since
                          ? "Connected " + day(d.since)
                          : undefined
                    }
                    onPress={local ? undefined : () => choose(d)}
                  />
                ))}
              </Card>
            )}
          </Section>
          {!local && others.length > 1 && (
            <Button
              title="Sign out all other devices"
              destructive
              onPress={() => choose("others")}
            />
          )}
          {local && (
            <Label tone="muted" size={15}>
              To connect or remove another phone, open Settings → Where Atlas
              runs → Connect a phone on your computer.
            </Label>
          )}
          {data.shared && (
            <Label tone="muted">
              A shared key also has access. Signing out a device won’t disable
              that key.
            </Label>
          )}
        </>
      )}
    </Page>
  );
}
