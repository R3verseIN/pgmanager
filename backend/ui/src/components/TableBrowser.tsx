import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { RefreshCw, Search, Table2 } from "lucide-react";
import { useSearchParams } from "react-router-dom";

import {
  listDatabaseTables,
  previewDatabaseTable,
} from "../api/generated";
import type {
  DatabaseTables,
  TablePreview,
} from "../api/generated.schemas";
import ErrorState from "./ErrorState";
import EmptyState from "./EmptyState";
import { SkeletonRows } from "./Skeleton";
import { useAuth } from "../lib/auth";
import { isUnauthorized, messageOf } from "../lib/errors";
import { cardClass, iconBtn, inputClass } from "../lib/ui";

function formatEstimate(value: number): string {
  return new Intl.NumberFormat(undefined, {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);
}

function formatExact(value: number): string {
  return value.toLocaleString();
}

interface TableBrowserProps {
  database: string;
}

export default function TableBrowser({ database }: TableBrowserProps) {
  const { expire } = useAuth();
  const [params, setParams] = useSearchParams();
  const selectedSchema = params.get("schema");
  const selectedTable = params.get("table");
  const selectionKey =
    selectedSchema !== null && selectedTable !== null
      ? `${selectedSchema}\u0000${selectedTable}`
      : null;

  const [tables, setTables] = useState<DatabaseTables | null>(null);
  const [tablesLoading, setTablesLoading] = useState(true);
  const [tablesError, setTablesError] = useState<string | null>(null);
  const [tableFilter, setTableFilter] = useState("");
  const tablesRequestRef = useRef(0);

  const [preview, setPreview] = useState<TablePreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [previewNonce, setPreviewNonce] = useState(0);
  const [rowFilter, setRowFilter] = useState("");
  const previewRequestRef = useRef(0);

  const loadTables = useCallback(async () => {
    const requestId = ++tablesRequestRef.current;
    setTablesLoading(true);
    try {
      const next = await listDatabaseTables(database);
      if (tablesRequestRef.current === requestId) {
        setTables(next);
        setTablesError(null);
      }
    } catch (cause) {
      if (isUnauthorized(cause)) {
        expire();
        return;
      }
      if (tablesRequestRef.current === requestId) {
        setTablesError(messageOf(cause));
      }
    } finally {
      if (tablesRequestRef.current === requestId) {
        setTablesLoading(false);
      }
    }
  }, [database, expire]);

  useEffect(() => {
    void loadTables();
  }, [loadTables]);

  useEffect(() => {
    setRowFilter("");
  }, [selectionKey]);

  useEffect(() => {
    if (
      selectedSchema === null ||
      selectedTable === null ||
      selectedSchema === "" ||
      selectedTable === ""
    ) {
      previewRequestRef.current += 1;
      setPreview(null);
      setPreviewLoading(false);
      setPreviewError(null);
      return;
    }

    const requestId = ++previewRequestRef.current;
    setPreview(null);
    setPreviewLoading(true);
    setPreviewError(null);
    previewDatabaseTable(database, {
      schema: selectedSchema,
      table: selectedTable,
    })
      .then((next) => {
        if (previewRequestRef.current === requestId) {
          setPreview(next);
          setPreviewLoading(false);
        }
      })
      .catch((cause: unknown) => {
        if (isUnauthorized(cause)) {
          expire();
          return;
        }
        if (previewRequestRef.current === requestId) {
          setPreview(null);
          setPreviewError(messageOf(cause));
          setPreviewLoading(false);
        }
      });
  }, [
    database,
    selectedSchema,
    selectedTable,
    previewNonce,
    expire,
  ]);

  const tableCount =
    tables?.schemas.reduce((total, schema) => total + schema.tables.length, 0) ??
    0;

  const filteredSchemas = useMemo(() => {
    const needle = tableFilter.trim().toLowerCase();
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
  }, [tables, tableFilter]);

  const visibleRows = useMemo(() => {
    if (preview === null) return [];
    const needle = rowFilter.trim().toLowerCase();
    const indexed = preview.rows.map((row, index) => ({ row, index }));
    if (needle === "") return indexed;
    return indexed.filter(({ row }) =>
      row.some((cell) => cell !== null && cell.toLowerCase().includes(needle)),
    );
  }, [preview, rowFilter]);

  function selectTable(schema: string, table: string) {
    const next = new URLSearchParams(params);
    next.set("tab", "data");
    next.set("schema", schema);
    next.set("table", table);
    setParams(next, { replace: true });
  }

  const hasSelection =
    selectedSchema !== null &&
    selectedTable !== null &&
    selectedSchema !== "" &&
    selectedTable !== "";

  return (
    <div className="grid gap-4 lg:grid-cols-[270px_minmax(0,1fr)]">
      <aside className={`${cardClass} flex min-w-0 flex-col overflow-hidden`}>
        <div className="flex items-center justify-between border-b border-white/[0.06] px-4 py-3">
          <h2 className="flex items-center gap-2 text-[14px] font-semibold tracking-tight text-zinc-200">
            <Table2 size={15} aria-hidden="true" />
            Tables
            <span className="rounded-md bg-white/[0.06] px-1.5 py-0.5 text-[12px] leading-none font-medium text-zinc-400 tabular-nums">
              {tableCount}
            </span>
          </h2>
          <button
            type="button"
            className={iconBtn}
            aria-label="Refresh tables"
            disabled={tablesLoading}
            onClick={() => void loadTables()}
          >
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={tablesLoading ? "animate-spin" : ""}
            />
          </button>
        </div>

        {tables !== null && tableCount > 0 && (
          <div className="border-b border-white/[0.06] p-3">
            <div className="relative">
              <Search
                size={14}
                aria-hidden="true"
                className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-zinc-500"
              />
              <input
                type="search"
                value={tableFilter}
                onChange={(event) => setTableFilter(event.target.value)}
                aria-label="Search tables"
                placeholder="Search tables"
                className={`${inputClass} pl-9 text-[14px]`}
              />
            </div>
          </div>
        )}

        <div className="max-h-72 min-h-0 flex-1 overflow-y-auto p-2 lg:max-h-[calc(100vh-19rem)]">
          {tablesLoading && tables === null && (
            <div className="space-y-2 p-2" aria-hidden="true">
              {Array.from({ length: 5 }, (_, index) => (
                <div
                  key={index}
                  className="h-7 animate-pulse rounded-md bg-white/[0.06]"
                />
              ))}
            </div>
          )}

          {tablesError !== null && tables === null && !tablesLoading && (
            <ErrorState message={tablesError} onRetry={loadTables} />
          )}

          {!tablesLoading && tablesError === null && tables !== null && tableCount === 0 && (
            <EmptyState
              icon={Table2}
              title="No tables in this database"
              actionLabel="Refresh"
              onAction={() => void loadTables()}
            />
          )}

          {tables !== null && tableCount > 0 && filteredSchemas.length === 0 && (
            <div className="px-3 py-6 text-center text-[13px] text-zinc-500">
              No tables match your search.
              <button
                type="button"
                className="mt-2 block w-full text-accent hover:underline"
                onClick={() => setTableFilter("")}
              >
                Clear search
              </button>
            </div>
          )}

          {filteredSchemas.map((schema) => (
            <div key={schema.name} className="mb-2 last:mb-0">
              <div className="px-2.5 py-1.5 font-mono text-[11px] font-medium tracking-wide text-zinc-500">
                {schema.name}
              </div>
              <div className="space-y-0.5">
                {schema.tables.map((table) => {
                  const selected =
                    schema.name === selectedSchema && table.name === selectedTable;
                  return (
                    <button
                      key={table.name}
                      type="button"
                      onClick={() => selectTable(schema.name, table.name)}
                      title={`${schema.name}.${table.name}`}
                      className={`flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-[13px] transition focus-visible:outline-2 focus-visible:outline-accent ${
                        selected
                          ? "bg-accent/10 text-zinc-50"
                          : "text-zinc-300 hover:bg-white/[0.04] hover:text-zinc-50"
                      }`}
                    >
                      <Table2
                        size={13}
                        aria-hidden="true"
                        className={selected ? "shrink-0 text-accent" : "shrink-0 text-zinc-500"}
                      />
                      <span className="min-w-0 flex-1 truncate font-mono">
                        {table.name}
                      </span>
                      {table.kind === "partitioned table" && (
                        <span className="shrink-0 rounded bg-white/[0.05] px-1 py-0.5 text-[10px] text-zinc-500">
                          part.
                        </span>
                      )}
                      {table.estimated_rows !== null && (
                        <span
                          className="shrink-0 text-[11px] text-zinc-500 tabular-nums"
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

        {tablesError !== null && tables !== null && (
          <p
            role="alert"
            className="border-t border-white/[0.06] px-4 py-2 text-[12px] leading-relaxed text-red-400"
          >
            {tablesError}
          </p>
        )}
      </aside>

      <section className="min-w-0">
        {!hasSelection && (
          <div
            className={`${cardClass} flex min-h-64 flex-col items-center justify-center px-6 py-14 text-center`}
          >
            <span className="grid h-11 w-11 place-items-center rounded-xl bg-white/[0.05] text-zinc-400">
              <Table2 size={20} aria-hidden="true" />
            </span>
            <h2 className="mt-4 text-[15px] font-semibold tracking-tight text-zinc-100">
              Select a table
            </h2>
            <p className="mt-1 max-w-sm text-[14px] leading-relaxed text-zinc-500">
              Choose a table to preview its first 100 rows.
            </p>
          </div>
        )}

        {hasSelection && previewLoading && <SkeletonRows rows={5} />}

        {hasSelection && !previewLoading && previewError !== null && (
          <ErrorState
            message={previewError}
            onRetry={() => setPreviewNonce((value) => value + 1)}
          />
        )}

        {hasSelection && !previewLoading && preview !== null && (
          <div className={`${cardClass} overflow-hidden`}>
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/[0.06] px-5 py-4">
              <div className="min-w-0">
                <h2 className="font-mono text-[16px] leading-tight font-semibold break-all text-zinc-50">
                  <span className="text-zinc-500">{preview.schema}.</span>
                  {preview.table}
                </h2>
                <p className="mt-1 text-[13px] text-zinc-500">
                  {preview.kind} ·{" "}
                  {preview.columns.length === 1
                    ? "1 column"
                    : `${preview.columns.length} columns`}
                  {preview.estimated_rows !== null &&
                    ` · ~${formatExact(preview.estimated_rows)} estimated rows`}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                {preview.kind === "partitioned table" && (
                  <span className="rounded-md bg-white/[0.06] px-2 py-1 text-[12px] font-medium text-zinc-400">
                    Partitioned
                  </span>
                )}
                <button
                  type="button"
                  className={iconBtn}
                  aria-label="Refresh preview"
                  onClick={() => setPreviewNonce((value) => value + 1)}
                >
                  <RefreshCw size={14} aria-hidden="true" />
                </button>
              </div>
            </div>

            {preview.has_more && (
              <p className="border-b border-white/[0.06] bg-white/[0.02] px-5 py-2.5 text-[13px] leading-relaxed text-zinc-400">
                Showing the first 100 rows. Use a SQL client to inspect the rest.
              </p>
            )}

            {preview.columns.length === 0 ? (
              <p className="px-5 py-10 text-center text-[14px] text-zinc-500">
                This table has no columns.
              </p>
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-3 border-b border-white/[0.06] px-5 py-3">
                  <div className="relative min-w-0 flex-1 sm:max-w-xs">
                    <Search
                      size={14}
                      aria-hidden="true"
                      className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-zinc-500"
                    />
                    <input
                      type="search"
                      value={rowFilter}
                      onChange={(event) => setRowFilter(event.target.value)}
                      aria-label="Filter loaded rows"
                      placeholder="Filter loaded rows"
                      className={`${inputClass} pl-9 text-[14px]`}
                    />
                  </div>
                  <span className="text-[13px] text-zinc-500">
                    {rowFilter.trim() === ""
                      ? `${preview.rows.length} loaded ${
                          preview.rows.length === 1 ? "row" : "rows"
                        }`
                      : `${visibleRows.length} of ${preview.rows.length} loaded rows match`}
                  </span>
                </div>

                {visibleRows.length === 0 ? (
                  <p className="px-5 py-10 text-center text-[14px] text-zinc-500">
                    {preview.rows.length === 0
                      ? "This table has no rows."
                      : "No loaded rows match this filter."}
                  </p>
                ) : (
                  <div className="max-h-[65vh] overflow-auto">
                    <table className="min-w-full border-separate border-spacing-0 text-left font-mono text-[13px]">
                      <thead>
                        <tr>
                          <th
                            scope="col"
                            className="sticky top-0 left-0 z-20 w-12 border-r border-b border-white/[0.07] bg-raised px-3 py-2 text-right font-sans text-[11px] font-medium text-zinc-500"
                          >
                            #
                          </th>
                          {preview.columns.map((column) => (
                            <th
                              key={column.name}
                              scope="col"
                              className="sticky top-0 z-10 border-b border-white/[0.07] bg-raised px-3 py-2 align-bottom whitespace-nowrap"
                            >
                              <span className="block text-[13px] font-medium text-zinc-200">
                                {column.name}
                              </span>
                              <span className="mt-0.5 block text-[11px] font-normal text-zinc-500">
                                {column.type}
                              </span>
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {visibleRows.map(({ row, index }) => (
                          <tr key={index} className="hover:bg-white/[0.02]">
                            <td className="sticky left-0 z-10 border-r border-b border-white/[0.05] bg-panel px-3 py-1.5 text-right align-top text-[12px] text-zinc-600 tabular-nums">
                              {index + 1}
                            </td>
                            {row.map((cell, cellIndex) => (
                              <td
                                key={cellIndex}
                                title={
                                  cell === null
                                    ? "NULL"
                                    : cell === ""
                                      ? "Empty string"
                                      : cell
                                }
                                className="max-w-[320px] truncate border-b border-white/[0.05] px-3 py-1.5 align-top whitespace-nowrap text-zinc-300"
                              >
                                {cell === null ? (
                                  <span className="text-zinc-600 italic">NULL</span>
                                ) : cell === "" ? (
                                  <span className="text-zinc-600 italic">""</span>
                                ) : (
                                  cell
                                )}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}

            {preview.truncated && (
              <p className="border-t border-white/[0.06] px-5 py-2.5 text-[13px] text-zinc-500">
                Long cell values are truncated in this preview.
              </p>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
