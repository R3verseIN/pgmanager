interface ApiError extends Error {
  status?: unknown;
  info?: unknown;
}

function asApiError(cause: unknown): ApiError | null {
  return cause instanceof Error ? (cause as ApiError) : null;
}

function errorStatus(cause: unknown): number | undefined {
  const status = asApiError(cause)?.status;
  return typeof status === "number" ? status : undefined;
}

export function isUnauthorized(cause: unknown): boolean {
  return errorStatus(cause) === 401;
}

export function isNotFound(cause: unknown): boolean {
  return errorStatus(cause) === 404;
}

export function messageOf(cause: unknown): string {
  const error = asApiError(cause);
  if (error === null) return String(cause);

  const info = error.info;
  if (info !== null && typeof info === "object" && "detail" in info) {
    const detail = (info as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (detail !== undefined) return JSON.stringify(detail);
  }
  if (error.message !== "") return error.message;
  const status = errorStatus(cause);
  return status !== undefined
    ? `Request failed with status ${status}`
    : "Request failed";
}
