import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CircleAlert,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Search,
  Table2,
  X,
} from "lucide-react";
import { useSearchParams } from "react-router-dom";

import {
  listDatabaseTables,
  previewDatabaseTable,
} from "../api/generated";
import type {
  DatabaseSchema,
  DatabaseTables,
  TablePreview,
} from "../api/generated.schemas";
import Overlay from "./Overlay";
import { useAuth } from "../lib/auth";
import { isUnauthorized, messageOf } from "../lib/errors";
import { cardClass, iconBtn } from "../lib/ui";

const TABLES_PANEL_KEY = "pgmanager.table-browser.collapsed";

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

function TableListPanel({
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
  const tablesRequestRef = useRef(0);

  const [preview, setPreview] = useState<TablePreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [previewNonce, setPreviewNonce] = useState(0);
  const [rowFilter, setRowFilter] = useState("");
  const previewRequestRef = useRef(0);

  const [tablesCollapsed, setTablesCollapsed] = useState(
    () => window.localStorage.getItem(TABLES_PANEL_KEY) === "true",
  );
  const [mobileTablesOpen, setMobileTablesOpen] = useState(false);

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
    setMobileTablesOpen(false);
  }

  function toggleTablesPanel() {
    setTablesCollapsed((current) => {
      const next = !current;
      window.localStorage.setItem(TABLES_PANEL_KEY, String(next));
      return next;
    });
  }

  const hasSelection =
    selectedSchema !== null &&
    selectedTable !== null &&
    selectedSchema !== "" &&
    selectedTable !== "";

  return (
    <>
      <div
        className={`${cardClass} flex min-h-[28rem] flex-col overflow-hidden lg:h-[calc(100dvh-15rem)]`}
      >
        <div
          className={`flex min-h-0 flex-1 ${
            tablesCollapsed ? "" : "lg:grid lg:grid-cols-[280px_minmax(0,1fr)]"
          }`}
        >
          {!tablesCollapsed && (
            <aside className="hidden min-h-0 border-r border-white/[0.06] lg:flex lg:flex-col">
              <TableListPanel
                titleId="tables-panel-title"
                tables={tables}
                loading={tablesLoading}
                error={tablesError}
                selectedSchema={selectedSchema}
                selectedTable={selectedTable}
                onSelect={selectTable}
                onRefresh={() => void loadTables()}
                onCollapse={toggleTablesPanel}
              />
            </aside>
          )}

          <section className="flex min-h-0 min-w-0 flex-1 flex-col">
            <header className="flex min-h-11 shrink-0 flex-wrap items-center gap-2 border-b border-white/[0.06] px-3 py-2">
              <button
                type="button"
                className={`${iconBtn} lg:hidden`}
                aria-label="Show tables"
                title="Tables"
                onClick={() => setMobileTablesOpen(true)}
              >
                <Table2 size={15} aria-hidden="true" />
              </button>

              {tablesCollapsed && (
                <button
                  type="button"
                  className="hidden h-8 items-center gap-1.5 rounded-md px-2 text-[12px] font-medium text-zinc-400 transition hover:bg-white/[0.06] hover:text-zinc-100 focus-visible:outline-2 focus-visible:outline-accent lg:inline-flex"
                  aria-label="Show tables"
                  title="Show tables"
                  onClick={toggleTablesPanel}
                >
                  <PanelLeftOpen size={14} aria-hidden="true" />
                  Tables
                </button>
              )}

              <div className="min-w-0 flex-1">
                {hasSelection ? (
                  <div className="flex min-w-0 items-center gap-2">
                    <h2 className="min-w-0 truncate font-mono text-[14px] font-semibold tracking-tight text-zinc-50">
                      <span className="text-zinc-500">{selectedSchema}.</span>
                      {selectedTable}
                    </h2>
                    {preview?.kind === "partitioned table" && (
                      <span className="shrink-0 rounded-md bg-white/[0.06] px-1.5 py-0.5 text-[10px] font-medium text-zinc-400">
                        Partitioned
                      </span>
                    )}
                    {preview?.has_more === true && (
                      <span
                        className="shrink-0 rounded-full border border-white/10 px-2 py-0.5 text-[10px] font-medium text-zinc-400"
                        title="Showing the first 100 rows"
                      >
                        First 100
                      </span>
                    )}
                  </div>
                ) : (
                  <h2 className="text-[14px] font-semibold text-zinc-300">
                    Data
                  </h2>
                )}
              </div>

              {hasSelection &&
                preview !== null &&
                preview.columns.length > 0 && (
                  <div className="relative order-last w-full basis-full sm:order-none sm:w-48 sm:basis-auto">
                    <Search
                      size={13}
                      aria-hidden="true"
                      className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-zinc-500"
                    />
                    <input
                      type="search"
                      value={rowFilter}
                      onChange={(event) => setRowFilter(event.target.value)}
                      aria-label="Filter rows"
                      placeholder="Filter"
                      className="h-8 w-full rounded-md border border-white/[0.08] bg-black/25 pr-2 pl-8 text-[13px] text-zinc-100 transition placeholder:text-zinc-600 focus:border-accent/50 focus:ring-2 focus:ring-accent/20 focus:outline-none"
                    />
                  </div>
                )}

              {hasSelection && (
                <button
                  type="button"
                  className={iconBtn}
                  aria-label="Refresh preview"
                  title="Refresh preview"
                  onClick={() => setPreviewNonce((value) => value + 1)}
                >
                  <RefreshCw size={14} aria-hidden="true" />
                </button>
              )}
            </header>

            <div className="min-h-0 flex-1 overflow-hidden">
              {!hasSelection && (
                <div className="flex h-full min-h-48 flex-col items-center justify-center gap-2.5 px-4 py-12 text-center">
                  <Table2
                    size={20}
                    aria-hidden="true"
                    className="text-zinc-600"
                  />
                  <p className="text-[13px] text-zinc-500">Select a table</p>
                </div>
              )}

              {hasSelection && previewLoading && (
                <div className="space-y-2 p-4" aria-hidden="true">
                  {Array.from({ length: 8 }, (_, index) => (
                    <div
                      key={index}
                      className="h-6 animate-pulse rounded bg-white/[0.04]"
                    />
                  ))}
                </div>
              )}

              {hasSelection && !previewLoading && previewError !== null && (
                <div
                  role="alert"
                  className="flex flex-col items-start gap-3 px-4 py-4 sm:flex-row sm:items-center"
                >
                  <span className="grid h-8 w-8 shrink-0 place-items-center rounded-md bg-red-400/10 text-red-400">
                    <CircleAlert size={15} aria-hidden="true" />
                  </span>
                  <p className="min-w-0 flex-1 text-[13px] leading-relaxed text-zinc-300">
                    {previewError}
                  </p>
                  <button
                    type="button"
                    onClick={() => setPreviewNonce((value) => value + 1)}
                    className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-white/10 bg-white/[0.04] px-2.5 text-[12px] font-medium text-zinc-100 transition hover:bg-white/[0.08] focus-visible:outline-2 focus-visible:outline-accent"
                  >
                    <RefreshCw size={13} aria-hidden="true" />
                    Retry
                  </button>
                </div>
              )}

              {hasSelection && !previewLoading && preview !== null && (
                <>
                  {preview.columns.length === 0 ? (
                    <p className="grid h-full min-h-48 place-items-center px-4 text-center text-[13px] text-zinc-500">
                      No columns
                    </p>
                  ) : preview.rows.length === 0 ? (
                    <p className="grid h-full min-h-48 place-items-center px-4 text-center text-[13px] text-zinc-500">
                      No rows
                    </p>
                  ) : visibleRows.length === 0 ? (
                    <p className="grid h-full min-h-48 place-items-center px-4 text-center text-[13px] text-zinc-500">
                      No matches
                    </p>
                  ) : (
                    <div className="h-full overflow-auto">
                      <table className="w-full border-separate border-spacing-0 text-left font-mono text-[12px]">
                        <thead>
                          <tr>
                            {preview.columns.map((column) => (
                              <th
                                key={column.name}
                                scope="col"
                                className="sticky top-0 z-10 border-b border-white/[0.08] bg-raised px-3 py-2 align-bottom whitespace-nowrap"
                              >
                                <span className="block text-[12px] font-medium text-zinc-200">
                                  {column.name}
                                </span>
                                <span className="mt-0.5 block text-[10px] font-normal text-zinc-500">
                                  {column.type}
                                </span>
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {visibleRows.map(({ row, index }) => (
                            <tr key={index} className="hover:bg-white/[0.025]">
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
                                  className="max-w-[320px] truncate border-b border-white/[0.04] px-3 py-1.5 align-top whitespace-nowrap text-zinc-300"
                                >
                                  {cell === null ? (
                                    <span className="text-zinc-600 italic">
                                      NULL
                                    </span>
                                  ) : cell === "" ? (
                                    <span className="text-zinc-600 italic">
                                      ""
                                    </span>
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
            </div>
          </section>
        </div>
      </div>

      {mobileTablesOpen && (
        <Overlay
          onClose={() => setMobileTablesOpen(false)}
          labelledBy="tables-sheet-title"
          wrapperClassName="flex justify-start"
          panelClassName="anim-drawer-in flex h-full w-full max-w-[320px] flex-col border-r border-white/10 bg-panel shadow-[24px_0_64px_rgba(0,0,0,0.5)]"
        >
          <TableListPanel
            titleId="tables-sheet-title"
            tables={tables}
            loading={tablesLoading}
            error={tablesError}
            selectedSchema={selectedSchema}
            selectedTable={selectedTable}
            onSelect={selectTable}
            onRefresh={() => void loadTables()}
            onClose={() => setMobileTablesOpen(false)}
          />
        </Overlay>
      )}
    </>
  );
}
