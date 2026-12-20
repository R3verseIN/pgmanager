export interface Database {
  name: string;
}

export interface ManagedUser {
  username: string;
  database: string;
}

export class HttpError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "HttpError";
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    const body: unknown = await response.json();
    if (typeof body !== "object" || body === null || !("detail" in body)) {
      throw new HttpError(
        response.status,
        "The server returned an unexpected error response.",
      );
    }
    throw new HttpError(
      response.status,
      String((body as { detail: unknown }).detail),
    );
  }

  return (await response.json()) as T;
}

export function messageOf(cause: unknown): string {
  return cause instanceof Error ? cause.message : String(cause);
}

export function isUnauthorized(cause: unknown): boolean {
  return cause instanceof HttpError && cause.status === 401;
}

export interface Credentials {
  username: string;
  password: string;
}

export function login(credentials: Credentials): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(credentials),
  });
}

export function logout(): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>("/api/auth/logout", { method: "POST" });
}

export function getSession(): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>("/api/auth/session");
}

export interface AppConfig {
  enable_lan: boolean;
  enable_cloudflared: boolean;
  enable_network: boolean;
  cloudflared_host: string | null;
}

export function getConfig(): Promise<AppConfig> {
  return request<AppConfig>("/api/config");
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

export function resetUserPassword(username: string, password: string): Promise<void> {
  return request<void>(`/api/users/${encodeURIComponent(username)}/password`, {
    method: "PATCH",
    body: JSON.stringify({ password }),
  });
}

export function deleteUser(username: string): Promise<void> {
  return request<void>(`/api/users/${encodeURIComponent(username)}`, {
    method: "DELETE",
  });
}
