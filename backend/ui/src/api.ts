export interface Database {
  name: string;
}

export interface ManagedUser {
  username: string;
  database: string;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    const body: unknown = await response.json();
    if (typeof body !== "object" || body === null || !("detail" in body)) {
      throw new Error("The server returned an unexpected error response.");
    }
    throw new Error(String((body as { detail: unknown }).detail));
  }

  return (await response.json()) as T;
}

export function messageOf(cause: unknown): string {
  return cause instanceof Error ? cause.message : String(cause);
}

export function listDatabases(): Promise<Database[]> {
  return request<Database[]>("/api/databases");
}

export function listUsers(): Promise<ManagedUser[]> {
  return request<ManagedUser[]>("/api/users");
}

export function createDatabase(name: string): Promise<void> {
  return request<void>("/api/databases", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

export function deleteDatabase(name: string): Promise<void> {
  return request<void>(`/api/databases/${encodeURIComponent(name)}`, {
    method: "DELETE",
  });
}

export interface NewUser {
  username: string;
  password: string;
  database: string;
}

export function createUser(user: NewUser): Promise<void> {
  return request<void>("/api/users", {
    method: "POST",
    body: JSON.stringify(user),
  });
}

export function deleteUser(username: string): Promise<void> {
  return request<void>(`/api/users/${encodeURIComponent(username)}`, {
    method: "DELETE",
  });
}
