import type { ManagedUser } from "../../api/generated.schemas";
import ConfirmDialog from "../ui/ConfirmDialog";
import InlineCode from "../ui/InlineCode";

interface DeleteAccountDialogProps {
  account: ManagedUser | null;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}

export default function DeleteAccountDialog({
  account,
  busy,
  onCancel,
  onConfirm,
}: DeleteAccountDialogProps) {
  if (account === null) return null;

  return (
    <ConfirmDialog
      title="Delete account?"
      description={
        <>
          The login <InlineCode>{account.username}</InlineCode> will be removed.
          Applications using it will lose access immediately.
          {account.is_owner && (
            <>
              {" "}Ownership of <InlineCode>{account.database}</InlineCode> and
              its objects passes to another full-access account if one exists,
              otherwise back to pgmanager.
            </>
          )}
        </>
      }
      confirmLabel="Delete account"
      busy={busy}
      onCancel={onCancel}
      onConfirm={onConfirm}
    />
  );
}
