import { useMemo, useState } from "react";
import { PanelLeftClose, RefreshCw, Search, X } from "lucide-react";

import type { DatabaseSchema, DatabaseTables } from "../../api/generated.schemas";
import { iconBtn } from "../../lib/ui";

function formatEstimate(value: number): string {
  return new Intl.NumberFormat(undefined, {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);
}

function formatExact(value: number): string {
  return value.toLocaleString();
}

interface TableListPanelProps {
  titleId: string;
  tables: DatabaseTables | null;
  loading: boolean;
  error: string | null;
  selectedSchema: string | null;
  selectedTable: string | null;
  onSelect: (schema: string, table: string) => void;
  onRefresh: () => void;
  onCollapse?: () => void;
  onClose?: () => void;
}

export default function TableListPanel({
  titleId,
  tables,
  loading,
  error,
  selectedSchema,
  selectedTable,
  onSelect,
  onRefresh,
  onCollapse,
  onClose,
}: TableListPanelProps) {
  const [filter, setFilter] = useState("");

  const tableCount =
    tables?.schemas.reduce((total, schema) => total + schema.tables.length, 0) ??
    0;

  const filteredSchemas = useMemo<DatabaseSchema[]>(() => {
    const needle = filter.trim().toLowerCase();
    return (tables?.schemas ?? [])
      .map((schema) => ({
        name: schema.name,
        tables: schema.tables.filter((table) => {
          if (needle === "") return true;
          return (
            table.name.toLowerCase().includes(needle) ||
            `${schema.name}.${table.name}`.toLowerCase().includes(needle)
          );
        }),
      }))
      .filter((schema) => schema.tables.length > 0);
  }, [tables, filter]);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex h-11 shrink-0 items-center justify-between border-b border-white/[0.06] px-3">
        <div className="flex items-center gap-2">
          <span
            id={titleId}
            className="text-[12px] font-medium tracking-[0.12em] text-zinc-500 uppercase"
          >
            Tables
          </span>
          <span className="rounded bg-white/[0.06] px-1.5 py-0.5 text-[10px] leading-none font-medium text-zinc-400 tabular-nums">
            {tableCount}
          </span>
        </div>
        <div className="flex items-center gap-0.5">
          <button
            type="button"
            className={iconBtn}
            aria-label="Refresh tables"
            title="Refresh tables"
            disabled={loading}
            onClick={onRefresh}
          >
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={loading ? "animate-spin" : ""}
            />
          </button>
          {onCollapse !== undefined && (
            <button
              type="button"
              className={iconBtn}
              aria-label="Hide tables panel"
              title="Hide tables panel"
              onClick={onCollapse}
            >
              <PanelLeftClose size={15} aria-hidden="true" />
            </button>
          )}
          {onClose !== undefined && (
            <button
              type="button"
              className={iconBtn}
              aria-label="Close tables"
              title="Close"
              onClick={onClose}
            >
              <X size={15} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      <div className="shrink-0 border-b border-white/[0.06] p-2">
        <div className="relative">
          <Search
            size={13}
            aria-hidden="true"
            className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-zinc-500"
          />
          <input
            type="search"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
            aria-label="Search tables"
            placeholder="Search"
            className="h-8 w-full rounded-md border border-white/[0.08] bg-black/25 pr-7 pl-8 text-[13px] text-zinc-100 transition placeholder:text-zinc-600 focus:border-accent/50 focus:ring-2 focus:ring-accent/20 focus:outline-none"
          />
          {filter !== "" && (
            <button
              type="button"
              aria-label="Clear search"
              onClick={() => setFilter("")}
              className="absolute top-1/2 right-1.5 inline-flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded text-zinc-500 transition hover:bg-white/[0.06] hover:text-zinc-200"
            >
              <X size={12} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-1.5">
        {loading && tables === null && (
          <div className="space-y-1.5 p-1.5" aria-hidden="true">
            {Array.from({ length: 7 }, (_, index) => (
              <div
                key={index}
                className="h-6 animate-pulse rounded bg-white/[0.05]"
              />
            ))}
          </div>
        )}

        {error !== null && tables === null && !loading && (
          <div
            role="alert"
            className="flex flex-col items-start gap-2 px-2 py-4 text-[12px] leading-relaxed text-red-300"
          >
            <span>{error}</span>
            <button
              type="button"
              className="text-zinc-400 underline underline-offset-2 transition hover:text-zinc-100"
              onClick={onRefresh}
            >
              Retry
            </button>
          </div>
        )}

        {tables !== null && tableCount === 0 && (
          <p className="px-2 py-6 text-center text-[13px] text-zinc-500">
            No tables
          </p>
        )}

        {tables !== null && tableCount > 0 && filteredSchemas.length === 0 && (
          <p className="px-2 py-6 text-center text-[13px] text-zinc-500">
            No matches
          </p>
        )}

        {filteredSchemas.map((schema) => (
          <div key={schema.name} className="mb-1.5 last:mb-0">
            <div className="px-2 pt-2 pb-1 font-mono text-[10px] font-medium tracking-wider text-zinc-600 uppercase">
              {schema.name}
            </div>
            <div className="space-y-px">
              {schema.tables.map((table) => {
                const selected =
                  schema.name === selectedSchema && table.name === selectedTable;
                return (
                  <button
                    key={table.name}
                    type="button"
                    onClick={() => onSelect(schema.name, table.name)}
                    title={`${schema.name}.${table.name}`}
                    className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px] transition focus-visible:outline-2 focus-visible:outline-accent ${
                      selected
                        ? "bg-accent/[0.12] text-zinc-50"
                        : "text-zinc-300 hover:bg-white/[0.04] hover:text-zinc-50"
                    }`}
                  >
                    <span
                      aria-hidden="true"
                      className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                        selected ? "bg-accent" : "bg-zinc-700"
                      }`}
                    />
                    <span className="min-w-0 flex-1 truncate font-mono">
                      {table.name}
                    </span>
                    {table.estimated_rows !== null && (
                      <span
                        className="shrink-0 text-[10px] text-zinc-600 tabular-nums"
                        title={`~${formatExact(table.estimated_rows)} estimated rows`}
                      >
                        ~{formatEstimate(table.estimated_rows)}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      {error !== null && tables !== null && (
        <p
          role="alert"
          className="shrink-0 border-t border-white/[0.06] px-3 py-2 text-[12px] leading-relaxed text-red-400"
        >
          {error}
        </p>
      )}
    </div>
  );
}
