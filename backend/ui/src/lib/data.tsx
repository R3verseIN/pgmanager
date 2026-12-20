import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import {
  createDatabase as apiCreateDatabase,
  createUser as apiCreateUser,
  deleteDatabase as apiDeleteDatabase,
  deleteUser as apiDeleteUser,
  isUnauthorized,
  listDatabases,
  listUsers,
  messageOf,
  resetUserPassword as apiResetUserPassword,
  setFullAccess as apiSetFullAccess,
  type Database,
  type ManagedUser,
  type NewUser,
} from "../api";
import { useAuth } from "./auth";

interface DataValue {
  databases: Database[] | null;
  users: ManagedUser[] | null;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
  createDatabase: (name: string) => Promise<void>;
  deleteDatabase: (name: string) => Promise<void>;
  createUser: (user: NewUser) => Promise<void>;
  resetUserPassword: (username: string, password: string) => Promise<void>;
  deleteUser: (username: string) => Promise<void>;
  setFullAccess: (username: string) => Promise<void>;
}

const DataContext = createContext<DataValue | null>(null);

async function fetchAll(): Promise<{
  databases: Database[];
  users: ManagedUser[];
}> {
  const [databases, users] = await Promise.all([listDatabases(), listUsers()]);
  return { databases, users };
}

export function DataProvider({ children }: { children: ReactNode }) {
  const { expire } = useAuth();
  const [databases, setDatabases] = useState<Database[] | null>(null);
  const [users, setUsers] = useState<ManagedUser[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const next = await fetchAll();
      setDatabases(next.databases);
      setUsers(next.users);
      setError(null);
    } catch (cause) {
      if (isUnauthorized(cause)) {
        expire();
      } else {
        setError(messageOf(cause));
      }
    } finally {
      setLoading(false);
    }
  }, [expire]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const mutate = useCallback(
    async (operation: () => Promise<void>) => {
      try {
        await operation();
        await refresh();
      } catch (cause) {
        if (isUnauthorized(cause)) expire();
        throw cause;
      }
    },
    [expire, refresh],
  );

  const createDatabase = useCallback(
    async (name: string) => {
      await mutate(() => apiCreateDatabase(name));
    },
    [mutate],
  );

  const deleteDatabase = useCallback(
    async (name: string) => {
      await mutate(() => apiDeleteDatabase(name));
    },
    [mutate],
  );

  const createUser = useCallback(
    async (user: NewUser) => {
      await mutate(() => apiCreateUser(user));
    },
    [mutate],
  );

  const resetUserPassword = useCallback(
    async (username: string, password: string) => {
      await mutate(() => apiResetUserPassword(username, password));
    },
    [mutate],
  );

  const deleteUser = useCallback(
    async (username: string) => {
      await mutate(() => apiDeleteUser(username));
    },
    [mutate],
  );

  const setFullAccess = useCallback(
    async (username: string) => {
      await mutate(() => apiSetFullAccess(username));
    },
    [mutate],
  );

  const value = useMemo<DataValue>(
    () => ({
      databases,
      users,
      loading,
      error,
      refresh,
      createDatabase,
      deleteDatabase,
      createUser,
      resetUserPassword,
      deleteUser,
      setFullAccess,
    }),
    [
      databases,
      users,
      loading,
      error,
      refresh,
      createDatabase,
      deleteDatabase,
      createUser,
      resetUserPassword,
      deleteUser,
      setFullAccess,
    ],
  );

  return <DataContext.Provider value={value}>{children}</DataContext.Provider>;
}

export function useData(): DataValue {
  const value = useContext(DataContext);
  if (value === null) {
    throw new Error("useData must be used within DataProvider");
  }
  return value;
}
