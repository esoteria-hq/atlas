// Confirmation modal when a message looks like an accidental hardware security key (YubiKey) press.
import { useRef } from "react";
import { Modal } from "../../components/modal";
import { Button } from "../../components/ui/button";

export function SecurityKeyConfirmModal({
  onCancel,
  onSendAnyway,
}: {
  onCancel: () => void;
  onSendAnyway: () => void;
}) {
  const cancelRef = useRef<HTMLButtonElement | null>(null);
  return (
    <Modal
      size="sm"
      title="Looks like a security key press"
      onClose={onCancel}
      initialFocusRef={cancelRef}
      foot={
        <>
          <Button type="button" variant="quiet" onClick={onSendAnyway}>
            Send anyway
          </Button>
          <Button ref={cancelRef} type="button" variant="primary" onClick={onCancel}>
            Don&apos;t send
          </Button>
        </>
      }
    >
      <p className="m-0 text-body text-ink-2">
        This message looks like a one-time code from a hardware security key.
      </p>
    </Modal>
  );
}
