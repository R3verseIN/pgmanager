import { useState } from "react";

import type { CreateKind } from "../lib/useCreateDrawer";
import { useToast } from "./Toast";
import Drawer from "./Drawer";
import CreateDatabaseForm from "./forms/CreateDatabaseForm";
import CreateUserForm from "./forms/CreateUserForm";

interface CreateDrawerProps {
  kind: CreateKind | null;
  presetDatabase: string | undefined;
  onClose: () => void;
  onSwitch: (kind: CreateKind) => void;
}

export default function CreateDrawer({
  kind,
  presetDatabase,
  onClose,
  onSwitch,
}: CreateDrawerProps) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);

  if (kind === null) return null;

  const isDatabase = kind === "database";

  return (
    <Drawer
      title={isDatabase ? "New database" : "New user"}
      description={
        isDatabase
          ? "Create an empty PostgreSQL database."
          : "Create a login that connects to one database through PgBouncer."
      }
      busy={busy}
      onClose={onClose}
    >
      {isDatabase ? (
        <CreateDatabaseForm
          onCancel={onClose}
          onBusyChange={setBusy}
          onDone={(name) => {
            toast.success(`Database ${name} created.`);
            onClose();
          }}
        />
      ) : (
        <CreateUserForm
          presetDatabase={presetDatabase}
          onCancel={onClose}
          onBusyChange={setBusy}
          onSwitchToCreateDatabase={() => onSwitch("database")}
          onDone={(username, database) => {
            toast.success(`User ${username} created for ${database}.`);
            onClose();
          }}
        />
      )}
    </Drawer>
  );
}
