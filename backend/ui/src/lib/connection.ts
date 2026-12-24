import type { AppConfig } from "../api/generated.schemas";

export interface ConnectionEndpoint {
  label: string;
  host: string;
  port: string;
  authority: string;
  note?: string;
}

let currentConfig: AppConfig | null = null;

export function setAppConfig(config: AppConfig): void {
  currentConfig = config;
}

function parseHost(value: string): { host: string; port: string } {
  // Accept host:port, bracketed IPv6 [::1]:port, or bare host.
  const bracketed = value.match(/^\[([^\]]+)\](?::(\d+))?$/);
  if (bracketed) {
    return { host: `[${bracketed[1]}]`, port: bracketed[2] ?? "5432" };
  }
  const lastColon = value.lastIndexOf(":");
  if (lastColon !== -1 && /^\d+$/.test(value.slice(lastColon + 1))) {
    return { host: value.slice(0, lastColon), port: value.slice(lastColon + 1) };
  }
  return { host: value, port: "5432" };
}

function browserEndpoint(): { host: string; port: string } {
  const url = new URL(window.location.href);
  const port = url.port || (url.protocol === "https:" ? "443" : "80");
  const rawHost = url.hostname;
  const host =
    rawHost.includes(":") && !rawHost.startsWith("[") ? `[${rawHost}]` : rawHost;
  return { host, port };
}

/** All enabled connection paths. Config is loaded before render. */
export function connectionEndpoints(): ConnectionEndpoint[] {
  const config = currentConfig;
  if (config === null) {
    throw new Error("Connection config has not been loaded");
  }

  const endpoints: ConnectionEndpoint[] = [];

  if (config.enable_lan) {
    const { host, port } = browserEndpoint();
    endpoints.push({
      label: "LAN",
      host,
      port,
      authority: `${host}:${port}`,
      note: "Reachable on your local network via HAProxy.",
    });
  }

  if (config.enable_internal) {
    const { host, port } = browserEndpoint();
    endpoints.push({
      label: "Internal only",
      host,
      port,
      authority: `${host}:${port}`,
      note: "Bound to localhost only. Use an SSH tunnel or Tailscale Serve to reach it from another machine.",
    });
  }

  if (config.enable_cloudflared) {
    if (!config.cloudflared_host) {
      throw new Error("cloudflared profile is active but PGMANAGER_HOST is not configured");
    }
    const { host, port } = parseHost(config.cloudflared_host);
    endpoints.push({
      label: "Cloudflare Tunnel",
      host,
      port,
      authority: `${host}:${port}`,
      note: "Run cloudflared access tcp to this host, then connect locally.",
    });
  }

  if (config.enable_network) {
    endpoints.push({
      label: "Docker network",
      host: "pgbouncer",
      port: "6432",
      authority: "pgbouncer:6432",
      note: "From another container on the pgmanager network.",
    });
  }

  if (endpoints.length === 0) {
    throw new Error("No access path is enabled in .env");
  }

  return endpoints;
}

function encodeComponent(value: string): string {
  return encodeURIComponent(value).replace(
    /[!'()*]/g,
    (char) => `%${char.charCodeAt(0).toString(16).toUpperCase()}`,
  );
}

export function buildConnectionString(
  options: { database: string; username?: string; password?: string },
  endpoint: ConnectionEndpoint,
): string {
  const { authority } = endpoint;
  const username =
    options.username === undefined ? "" : encodeComponent(options.username);
  const credentials =
    username === ""
      ? ""
      : `${username}${options.password === undefined ? "" : `:${encodeComponent(options.password)}`}@`;
  return `postgresql://${credentials}${authority}/${encodeComponent(options.database)}?sslmode=require`;
}

export function buildConnectionTemplate(
  database: string,
  endpoint: ConnectionEndpoint,
): string {
  const { authority } = endpoint;
  return `postgresql://<user>@${authority}/${encodeComponent(database)}?sslmode=require`;
}
