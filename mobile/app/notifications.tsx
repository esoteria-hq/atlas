import { useState } from "react";
import { Linking, View } from "react-native";
import { Check, Bell, LockKeyhole } from "lucide-react-native";
import { Page, Label, Row, Card, Button, Section } from "../src/ui";
import { useColors } from "../src/theme";
import { useReminder, useStatus, type Status } from "../src/notifications";
import { supported, permission } from "../src/notifications/device";
import { leads, type Lead } from "../src/notifications/schedule";

const copy: Record<Status, string> = {
  off: "Reminders are off for this profile.",
  pending: "Checking your calendar…",
  ready: "Reminders are up to date.",
  missing: "Connect a calendar in Connectors to get reminders.",
  partial: "Some calendar entries are unavailable. Reminders may be missing.",
  denied: "Allow notifications in iPhone Settings to get reminders.",
  failed: "Couldn’t update reminders. Open Atlas online and try again.",
  cached: "Using the last calendar update. Recent changes may be missing.",
};
export default function NotificationsPage() {
  const { lead, change } = useReminder();
  const status = useStatus();
  const [busy, set] = useState(false);
  const [issue, report] = useState<Status>();
  const c = useColors();
  const select = async (next: Lead) => {
    if (busy || !supported) return;
    set(true);
    report(undefined);
    try {
      if (next && !(await permission(true))) {
        report("denied");
        return;
      }
      change(next);
    } catch {
      report("failed");
    } finally {
      set(false);
    }
  };
  const current = issue ?? status;
  return (
    <Page title="Notifications" back>
      <Card>
        <Row
          icon={Bell}
          title="Meeting reminders"
          detail="A meeting starts soon."
        />
        <Label tone="muted" size={14}>
          {supported
            ? copy[current]
            : "Open Atlas on your iPhone to set local meeting reminders."}
        </Label>
        {supported && current === "denied" && (
          <Button
            title="Open iPhone Settings"
            onPress={() =>
              void Linking.openSettings().catch(() => report("failed"))
            }
          />
        )}
      </Card>
      <Section title="Remind me">
        <Card style={{ paddingVertical: 4, gap: 0 }}>
          {leads.map((n) => (
            <Row
              key={n}
              title={n ? n + " minutes before" : "Off"}
              onPress={supported && !busy ? () => void select(n) : undefined}
              end={lead === n ? <Check size={18} color={c.ink} /> : <View />}
            />
          ))}
        </Card>
      </Section>
      <Section title="On this iPhone">
        <Card>
          <Row
            icon={LockKeyhole}
            title="Private on the lock screen"
            detail="Meeting names, people and locations stay hidden."
          />
          <Label size={14} tone="muted">
            Atlas schedules up to 32 reminders for the next 24 hours. Open the
            app online to refresh them. Schedule changes can be missed while
            Atlas is closed.
          </Label>
          <Label size={14} tone="muted">
            Only the active profile gets reminders. Switching profiles or
            signing out cancels pending reminders.
          </Label>
        </Card>
      </Section>
    </Page>
  );
}
