export interface ConnectionEndpoint {
  host: string;
  port: string;
  authority: string;
}

export function connectionEndpoint(): ConnectionEndpoint {
  const url = new URL(window.location.href);
  const port = url.port || (url.protocol === "https:" ? "443" : "80");
  const rawHost = url.hostname;
  const host =
    rawHost.includes(":") && !rawHost.startsWith("[") ? `[${rawHost}]` : rawHost;
  return {
    host,
    port,
    authority: `${host}:${port}`,
  };
}

export function buildConnectionString(options: {
  database: string;
  username?: string;
  password?: string;
}): string {
  const { authority } = connectionEndpoint();
  const username =
    options.username === undefined ? "" : encodeURIComponent(options.username);
  const credentials =
    username === ""
      ? ""
      : `${username}${options.password === undefined ? "" : `:${encodeURIComponent(options.password)}`}@`;
  return `postgresql://${credentials}${authority}/${encodeURIComponent(options.database)}?sslmode=disable`;
}

export function buildConnectionTemplate(database: string): string {
  const { authority } = connectionEndpoint();
  return `postgresql://<user>@${authority}/${encodeURIComponent(database)}?sslmode=disable`;
}
