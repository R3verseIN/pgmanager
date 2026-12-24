import { CircleAlert, RefreshCw, Table2 } from "lucide-react";

import type { TablePreview } from "../../api/generated.schemas";

interface TablePreviewBodyProps {
  hasSelection: boolean;
  loading: boolean;
  error: string | null;
  preview: TablePreview | null;
  visibleRows: { row: (string | null)[]; index: number }[];
  onRetry: () => void;
}

export default function TablePreviewBody({
  hasSelection,
  loading,
  error,
  preview,
  visibleRows,
  onRetry,
}: TablePreviewBodyProps) {
  return (
    <>
      {!hasSelection && (
        <div className="flex h-full min-h-48 flex-col items-center justify-center gap-2.5 px-4 py-12 text-center">
          <Table2 size={20} aria-hidden="true" className="text-zinc-600" />
          <p className="text-[13px] text-zinc-500">Select a table</p>
        </div>
      )}

      {hasSelection && loading && (
        <div className="space-y-2 p-4" aria-hidden="true">
          {Array.from({ length: 8 }, (_, index) => (
            <div
              key={index}
              className="h-6 animate-pulse rounded bg-white/[0.04]"
            />
          ))}
        </div>
      )}

      {hasSelection && !loading && error !== null && (
        <div
          role="alert"
          className="flex flex-col items-start gap-3 px-4 py-4 sm:flex-row sm:items-center"
        >
          <span className="grid h-8 w-8 shrink-0 place-items-center rounded-md bg-red-400/10 text-red-400">
            <CircleAlert size={15} aria-hidden="true" />
          </span>
          <p className="min-w-0 flex-1 text-[13px] leading-relaxed text-zinc-300">
            {error}
          </p>
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-white/10 bg-white/[0.04] px-2.5 text-[12px] font-medium text-zinc-100 transition hover:bg-white/[0.08] focus-visible:outline-2 focus-visible:outline-accent"
          >
            <RefreshCw size={13} aria-hidden="true" />
            Retry
          </button>
        </div>
      )}

      {hasSelection && !loading && preview !== null && (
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
    </>
  );
}
