import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { NotNow } from "./decision-controls";
import { btn, actions } from "./parts";
export const claire = atom({
  to: "claire@bennett.example",
  subject: "Pricing for today’s review",
  mail: "Hi Claire,\n\nCan we use the first ten minutes today to confirm the seat count? I’ll bring both pricing options so you have the numbers for the board.\n\nHannah",
});
export const ben = atom({
  to: "ben@alvarez.example",
  subject: "Alvarez pilot dates",
  mail: "Hi Ben,\n\nWould either Tuesday or Thursday work for a pilot kickoff? I can bring our implementation lead to walk through the first week.\n\nHannah",
});
export function DraftActions({ pilot = false }: { pilot?: boolean }) {
  const { subject } = useStore(pilot ? ben : claire);
  return actions(
    <NotNow title={subject} returnTo={pilot ? "second" : "review"} />,
    btn("Edit", pilot ? "pilot-edit" : "edit", false, "pen"),
    btn("Send", pilot ? "pilot-undo" : "undo", true),
  );
}
