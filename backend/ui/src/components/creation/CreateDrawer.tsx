import { useEffect, useState } from "react";

import type { AccountCredentials } from "../../lib/account";
import type { CreateKind } from "../../hooks/useCreateDrawer";
import CredentialsPanel from "../databases/CredentialsPanel";
import { useToast } from "../ui/Toast";
import Drawer from "../ui/Drawer";
import CreateDatabaseForm from "./forms/CreateDatabaseForm";
import CreateUserForm from "./forms/CreateUserForm";

interface CreateDrawerProps {
  kind: CreateKind | null;
  presetDatabase: string | undefined;
  lockDatabase?: boolean;
  onClose: () => void;
  onSwitch: (kind: CreateKind) => void;
  onDatabaseCreated?: (name: string) => void;
}

export default function CreateDrawer({
  kind,
  presetDatabase,
  lockDatabase = false,
  onClose,
  onSwitch,
  onDatabaseCreated,
}: CreateDrawerProps) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [createdAccount, setCreatedAccount] =
    useState<AccountCredentials | null>(null);

  useEffect(() => {
    if (kind === null) setCreatedAccount(null);
  }, [kind]);

  if (kind === null) return null;

  const isDatabase = kind === "database";
  const title =
    createdAccount !== null
      ? "Account created"
      : isDatabase
        ? "New database"
        : "New account";

  return (
    <Drawer title={title} busy={busy} onClose={onClose}>
      {isDatabase ? (
        <CreateDatabaseForm
          onCancel={onClose}
          onBusyChange={setBusy}
          onDone={(name) => {
            toast.success(`Database ${name} created.`);
            if (onDatabaseCreated !== undefined) {
              onDatabaseCreated(name);
            } else {
              onClose();
            }
          }}
        />
      ) : createdAccount !== null ? (
        <CredentialsPanel
          credentials={createdAccount}
          onDone={() => {
            setCreatedAccount(null);
            onClose();
          }}
        />
      ) : (
        <CreateUserForm
          presetDatabase={presetDatabase}
          lockDatabase={lockDatabase}
          onCancel={onClose}
          onBusyChange={setBusy}
          onSwitchToCreateDatabase={() => onSwitch("database")}
          onDone={setCreatedAccount}
        />
      )}
    </Drawer>
  );
}
