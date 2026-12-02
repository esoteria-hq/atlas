// Billing's Update your card: Stripe's card box (window.atlas.account.cardBox) in a sheet on
// Atlas's own page, where the card number goes to Stripe and never to Atlas
// (docs/adr/2026-10-21-the-card-box-is-stripes-own-frame.md); Save card makes it the Plan's.
import { useEffect, useState } from "react";
import type { CardBox } from "../../../preload/bridge";
import { dayOf } from "../../api/plan";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";

export function CardSheet({
  until,
  owed,
  onClose,
  onSaved,
}: {
  until: number | null;
  /** A renewal's payment failed: saving pays what's owed with the new card. */
  owed: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  // A state, not a ref: the dialog's portal puts the host in after the first render.
  const [host, setHost] = useState<HTMLDivElement | null>(null);
  const [box, setBox] = useState<CardBox | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // eslint-disable-next-line effect-reads/no-restricted-syntax -- mounts the card box main hosts and closes it after: a widget, not a read
  useEffect(() => {
    let opened: CardBox | null = null;
    let gone = false;
    const mount = window.atlas.account.cardBox;
    if (!host || !mount) return;
    void mount(host)
      .then((answer) => {
        if (typeof answer === "string") return setSaid(answer);
        if (gone) return answer.close();
        opened = answer;
        setBox(answer);
      })
      .catch(() => setSaid("Atlas couldn't open the card box. Try again."));
    return () => {
      gone = true;
      opened?.close();
    };
  }, [host]);

  const save = async () => {
    if (!box) return;
    setSaving(true);
    const refused = await box.save();
    setSaving(false);
    if (refused) return setSaid(refused);
    onSaved();
  };

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="inset-x-0 top-[22vh] mx-auto flex w-[min(440px,calc(100vw-32px))] flex-col gap-3.5 rounded-sheet bg-paper p-5 shadow-pop">
        <DialogTitle className="m-0 text-title">Update your card</DialogTitle>
        <p className="m-0 text-body text-ink-2">
          {owed
            ? "Saving also tries the payment that's owed with the new card."
            : until
              ? `The new card is charged from your next renewal on ${dayOf(until)}.`
              : "The new card is charged from your next renewal."}
        </p>
        <div ref={setHost} className="min-h-[44px]" />
        {said && (
          <p role="alert" className="m-0 text-meta text-save">
            {said}
          </p>
        )}
        <p className="m-0 text-faint text-ink-3">
          Stripe holds the card number. It never reaches Atlas.
        </p>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="quiet" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={!box || saving} onClick={() => void save()}>
            Save card
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
