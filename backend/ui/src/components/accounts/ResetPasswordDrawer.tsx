import { useEffect, useState } from "react";

import type { ManagedUser } from "../../api/generated.schemas";
import type { AccountCredentials } from "../../lib/account";
import CredentialsPanel from "../databases/CredentialsPanel";
import Drawer from "../ui/Drawer";
import ResetPasswordForm from "./forms/ResetPasswordForm";
import { useToast } from "../ui/Toast";

interface ResetPasswordDrawerProps {
  account: ManagedUser | null;
  onClose: () => void;
}

export default function ResetPasswordDrawer({
  account,
  onClose,
}: ResetPasswordDrawerProps) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<AccountCredentials | null>(null);

  useEffect(() => {
    if (account === null) setResult(null);
  }, [account]);

  if (account === null) return null;

  return (
    <Drawer
      title={result === null ? "Reset password" : "Password reset"}
      busy={busy}
      onClose={onClose}
    >
      {result === null ? (
        <ResetPasswordForm
          username={account.username}
          database={account.database}
          onCancel={onClose}
          onBusyChange={setBusy}
          onDone={setResult}
        />
      ) : (
        <CredentialsPanel
          credentials={result}
          onDone={() => {
            toast.success(`Password reset for ${account.username}.`);
            setResult(null);
            onClose();
          }}
        />
      )}
    </Drawer>
  );
}
