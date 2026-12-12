import * as Notifications from "expo-notifications";
import { changes, queue } from "./schedule";

export const supported = true;
export async function permission(ask: boolean) {
  const response = ask
    ? await Notifications.requestPermissionsAsync({
        ios: { allowAlert: true, allowSound: true, allowBadge: false },
      })
    : await Notifications.getPermissionsAsync();
  return (
    response.granted ||
    response.ios?.status === Notifications.IosAuthorizationStatus.PROVISIONAL
  );
}

const run = queue();
export function reconcile(times: number[]) {
  return run(async () => {
    const existing = await Notifications.getAllScheduledNotificationsAsync();
    const { cancel, add } = changes(
      existing.map((n) => n.identifier),
      times,
    );
    for (const id of cancel)
      await Notifications.cancelScheduledNotificationAsync(id);
    for (const { id, at } of add) {
      if (at <= Date.now()) continue;
      await Notifications.scheduleNotificationAsync({
        identifier: id,
        content: {
          title: "Atlas",
          body: "A meeting starts soon.",
          sound: "default",
        },
        trigger: {
          type: Notifications.SchedulableTriggerInputTypes.DATE,
          date: new Date(at),
        },
      });
    }
  });
}
