import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  PanelLeftOpen,
  RefreshCw,
  Search,
  Table2,
} from "lucide-react";
import { useSearchParams } from "react-router-dom";

import {
  listDatabaseTables,
  previewDatabaseTable,
} from "../../api/generated";
import type {
  DatabaseTables,
  TablePreview,
} from "../../api/generated.schemas";
import { useAuth } from "../../lib/auth";
import { isUnauthorized, messageOf } from "../../lib/errors";
import { cardClass, iconBtn } from "../../lib/ui";
import Overlay from "../ui/Overlay";
import TableListPanel from "./TableListPanel";
import TablePreviewBody from "./TablePreviewBody";

const TABLES_PANEL_KEY = "pgmanager.table-browser.collapsed";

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
              <TablePreviewBody
                hasSelection={hasSelection}
                loading={previewLoading}
                error={previewError}
                preview={preview}
                visibleRows={visibleRows}
                onRetry={() => setPreviewNonce((value) => value + 1)}
              />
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
