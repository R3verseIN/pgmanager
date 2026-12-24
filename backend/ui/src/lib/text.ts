export function accountCountLabel(count: number): string {
  return count === 1 ? "1 account" : `${count} accounts`;
}

export function backupCountLabel(count: number): string {
  return count === 1 ? "1 backup" : `${count} backups`;
}

export function connectionCountLabel(count: number): string {
  return count === 1 ? "1 connection" : `${count} connections`;
}

export function formatDateTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KiB", "MiB", "GiB", "TiB"];
  let value = bytes / 1024;
  let unitIndex = 0;
  while (value >= 1024 && unitIndex < units.length - 1) {
    value /= 1024;
    unitIndex += 1;
  }
  return `${value.toFixed(1)} ${units[unitIndex]}`;
}
