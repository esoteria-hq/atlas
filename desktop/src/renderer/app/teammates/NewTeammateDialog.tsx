// Modal dialog for creating a new persistent Teammate and kickstarting its greeting.
import { type FormEvent, useState } from "react";
import { useCreateTeammate } from "../../api/teammates";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { AVATAR_COLORS, AVATAR_SHAPES, TeammateAvatar } from "./TeammateAvatar";

export function NewTeammateDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="top-[18vh] left-1/2 w-[min(440px,calc(100vw-32px))] -translate-x-1/2 rounded-sheet border border-hair bg-paper-2 p-5 shadow-pop">
        {open && <NewTeammateForm onClose={() => onOpenChange(false)} />}
      </DialogContent>
    </Dialog>
  );
}

function NewTeammateForm({ onClose }: { onClose: () => void }) {
  const navigator = useNavigator();
  const create = useCreateTeammate();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [color, setColor] = useState("slate");
  const [shape, setShape] = useState("rounded");
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError("Give this teammate a name.");
      return;
    }
    setError(null);
    try {
      const created = await create.mutateAsync({
        name: trimmed,
        description: description.trim(),
        avatar_color: color,
        avatar_shape: shape,
        kickstart: true,
      });
      onClose();
      navigator.go("session", { id: created.session_id });
    } catch (caught) {
      const message =
        caught instanceof Error ? caught.message : "Could not add this teammate right now.";
      setError(message);
      toast(message);
    }
  };

  return (
    <>
      <div className="flex items-center justify-between gap-2 pb-3">
        <DialogTitle className="m-0 font-display text-[17px] font-medium text-ink">
          New teammate
        </DialogTitle>
        <Button type="button" variant="ghost" size="icon-sm" aria-label="Close" onClick={onClose}>
          <Icon name="x" size="s" />
        </Button>
      </div>
      <form onSubmit={(event) => void submit(event)} className="flex flex-col gap-4">
        <div className="flex items-center gap-3">
          <TeammateAvatar
            name={name || "T"}
            color={color}
            shape={shape}
            size="lg"
            className="flex-none"
          />
          <label className="flex min-w-0 flex-1 flex-col gap-1">
            <span className="text-faint font-medium text-ink-3">Name</span>
            <input
              type="text"
              value={name}
              maxLength={80}
              placeholder="Maya, Devon, Ops…"
              onChange={(event) => {
                setName(event.target.value);
                if (error) setError(null);
              }}
              className="h-9 w-full rounded-[10px] border border-hair bg-paper px-3 text-body text-ink outline-none placeholder:text-ink-3 focus:border-ink"
            />
          </label>
        </div>

        <label className="flex flex-col gap-1">
          <span className="text-faint font-medium text-ink-3">
            Standing instructions <span className="font-normal text-ink-3">(optional)</span>
          </span>
          <textarea
            data-raw="field"
            rows={3}
            value={description}
            maxLength={8000}
            placeholder="What this teammate owns, which accounts to watch, or how they should report back."
            onChange={(event) => setDescription(event.target.value)}
            className="w-full resize-none rounded-[10px] border border-hair bg-paper px-3 py-2 text-body text-ink outline-none placeholder:text-ink-3 focus:border-ink"
          />
        </label>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-1.5" role="group" aria-label="Avatar color">
            {AVATAR_COLORS.map((swatch) => (
              <button
                key={swatch.id}
                type="button"
                data-raw="chip"
                aria-label={swatch.label}
                aria-pressed={color === swatch.id}
                onClick={() => setColor(swatch.id)}
                className={cn(
                  "size-5 rounded-full transition-transform outline-none focus-visible:ring-2 focus-visible:ring-grow-line",
                  swatch.cls,
                  color === swatch.id &&
                    "scale-110 ring-2 ring-ink ring-offset-2 ring-offset-paper-2",
                )}
              />
            ))}
          </div>
          <div
            className="inline-flex items-center gap-1 rounded-[10px] bg-paper p-0.5"
            role="group"
            aria-label="Avatar shape"
          >
            {AVATAR_SHAPES.map((option) => (
              <button
                key={option.id}
                type="button"
                data-raw="chip"
                aria-pressed={shape === option.id}
                onClick={() => setShape(option.id)}
                className={cn(
                  "rounded-[6px] px-2 py-0.5 text-faint font-medium transition-colors",
                  shape === option.id
                    ? "bg-paper-2 text-ink shadow-xs"
                    : "text-ink-3 hover:text-ink",
                )}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>

        {error && (
          <p role="alert" className="m-0 text-faint text-danger">
            {error}
          </p>
        )}

        <div className="flex items-center justify-end gap-2 pt-1">
          <Button type="button" variant="quiet" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={create.isPending}>
            {create.isPending ? "Adding…" : "Add teammate"}
          </Button>
        </div>
      </form>
    </>
  );
}
