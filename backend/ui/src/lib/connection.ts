import type { AppConfig } from "../api";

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

/** All enabled connection paths, so the UI can show one string per path. */
export function connectionEndpoints(): ConnectionEndpoint[] {
  const config = currentConfig;
  const endpoints: ConnectionEndpoint[] = [];

  if (config === null) {
    const { host, port } = browserEndpoint();
    return [{ label: "This server", host, port, authority: `${host}:${port}` }];
  }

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

  if (config.enable_cloudflared && config.cloudflared_host) {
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
    const { host, port } = browserEndpoint();
    endpoints.push({
      label: "This server",
      host,
      port,
      authority: `${host}:${port}`,
    });
  }

  return endpoints;
}

function primaryEndpoint(): ConnectionEndpoint {
  const endpoints = connectionEndpoints();
  const first = endpoints[0];
  if (first === undefined) {
    throw new Error("No connection endpoint is available");
  }
  return first;
}

export function buildConnectionString(
  options: { database: string; username?: string; password?: string },
  endpoint: ConnectionEndpoint = primaryEndpoint(),
): string {
  const { authority } = endpoint;
  const username =
    options.username === undefined ? "" : encodeURIComponent(options.username);
  const credentials =
    username === ""
      ? ""
      : `${username}${options.password === undefined ? "" : `:${encodeURIComponent(options.password)}`}@`;
  return `postgresql://${credentials}${authority}/${encodeURIComponent(options.database)}?sslmode=require`;
}

export function buildConnectionTemplate(
  database: string,
  endpoint: ConnectionEndpoint = primaryEndpoint(),
): string {
  const { authority } = endpoint;
  return `postgresql://<user>@${authority}/${encodeURIComponent(database)}?sslmode=require`;
}
