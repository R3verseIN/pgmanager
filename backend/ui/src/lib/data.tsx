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
  listDatabases,
  listUsers,
  messageOf,
  type Database,
  type ManagedUser,
  type NewUser,
} from "../api";

interface DataValue {
  databases: Database[] | null;
  users: ManagedUser[] | null;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
  createDatabase: (name: string) => Promise<void>;
  deleteDatabase: (name: string) => Promise<void>;
  createUser: (user: NewUser) => Promise<void>;
  deleteUser: (username: string) => Promise<void>;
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
      setError(messageOf(cause));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const createDatabase = useCallback(
    async (name: string) => {
      await apiCreateDatabase(name);
      await refresh();
    },
    [refresh],
  );

  const deleteDatabase = useCallback(
    async (name: string) => {
      await apiDeleteDatabase(name);
      await refresh();
    },
    [refresh],
  );

  const createUser = useCallback(
    async (user: NewUser) => {
      await apiCreateUser(user);
      await refresh();
    },
    [refresh],
  );

  const deleteUser = useCallback(
    async (username: string) => {
      await apiDeleteUser(username);
      await refresh();
    },
    [refresh],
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
      deleteUser,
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
      deleteUser,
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
