// The window for creating a new persistent Teammate and kickstarting its greeting.
import { type FormEvent, useId, useState } from "react";
import { useCreateTeammate, useTeammates } from "../../api/teammates";
import { Modal } from "../../components/modal";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { freeMark, type TeammateMarkId } from "./teammate-marks";
import { MarkPicker } from "./TeammateAvatar";
import { TeammatePortrait, underTheHand } from "./TeammatePortrait";
import { FIELD_GROUP, FIELD_LOOK } from "../../components/ui/field";

export function NewTeammateDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  return open ? <NewTeammateForm onClose={() => onOpenChange(false)} /> : null;
}

function NewTeammateForm({ onClose }: { onClose: () => void }) {
  const navigator = useNavigator();
  const create = useCreateTeammate();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const { data: team = [] } = useTeammates({ includeHidden: true });
  const [picked, setPicked] = useState<TeammateMarkId | null>(null);
  // Each new teammate starts with a mark nobody on the team wears yet.
  const mark = picked ?? freeMark(team.map((member) => member.avatar_color));
  const [error, setError] = useState<string | null>(null);
  const form = useId();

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
        avatar_color: mark,
        avatar_shape: "circle",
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
    <Modal
      size="sm"
      title="New teammate"
      onClose={onClose}
      foot={
        <>
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            form={form}
            variant="primary"
            disabled={create.isPending || !name.trim()}
          >
            {create.isPending ? "Adding…" : "Add teammate"}
          </Button>
        </>
      }
    >
      <form
        id={form}
        onSubmit={(event) => void submit(event)}
        className="flex flex-none flex-col gap-4"
      >
        {/* The name draws the rosette as it is typed, so whoever it is takes shape on the page. */}
        <div {...underTheHand} className="flex justify-center rounded-paper-2 bg-paper py-5">
          <TeammatePortrait name={name} color={mark} className="size-32" />
        </div>
        <MarkPicker value={mark} onChange={setPicked} />
        <label className={FIELD_GROUP}>
          <span>Name</span>
          <input
            type="text"
            value={name}
            maxLength={80}
            placeholder="Research, Outreach, Ops…"
            onChange={(event) => {
              setName(event.target.value);
              if (error) setError(null);
            }}
            className={`${FIELD_LOOK} h-9 w-full px-3 text-body`}
          />
        </label>

        <label className={FIELD_GROUP}>
          <span>
            Standing instructions <span className="font-normal text-ink-3">(optional)</span>
          </span>
          <textarea
            data-raw="field"
            rows={3}
            value={description}
            maxLength={8000}
            placeholder="What they own, what to watch, how to report back."
            onChange={(event) => setDescription(event.target.value)}
            className={`${FIELD_LOOK} w-full resize-none px-3 py-[7px] text-body`}
          />
        </label>

        {error && (
          <p role="alert" className="m-0 text-faint text-ink">
            {error}
          </p>
        )}
      </form>
    </Modal>
  );
}
