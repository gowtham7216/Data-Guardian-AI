import React, { useId, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, Search } from "lucide-react";

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

const DataTable = ({ data, title = "Dataset Preview" }) => {
  const [currentPage, setCurrentPage] = useState(1);
  const [searchTerm, setSearchTerm] = useState("");
  const [sortConfig, setSortConfig] = useState({ key: null, direction: "ascending" });
  const [sortAnnouncement, setSortAnnouncement] = useState("");
  const rowsPerPage = 10;
  const captionId = useId();

  const allColumns = useMemo(() => {
    if (!data || data.length === 0) return [];
    return [...new Set(data.flatMap((row) => Object.keys(row)))];
  }, [data]);

  const filteredData = useMemo(() => {
    if (!data) return [];
    if (!searchTerm.trim()) return data;
    const query = searchTerm.toLowerCase();
    return data.filter((row) =>
      Object.values(row).some((val) =>
        String(val ?? "").toLowerCase().includes(query)
      )
    );
  }, [data, searchTerm]);

  const sortedData = useMemo(() => {
    if (!sortConfig.key) return filteredData;
    const factor = sortConfig.direction === "ascending" ? 1 : -1;
    const key = sortConfig.key;
    return [...filteredData].sort((a, b) => {
      const aVal = a[key] ?? "";
      const bVal = b[key] ?? "";
      return factor * collator.compare(String(aVal), String(bVal));
    });
  }, [filteredData, sortConfig]);

  if (!data || data.length === 0) {
    return (
      <div className="ui-card rounded-2xl p-10 text-center">
        <p className="text-sm font-medium ui-text-muted">No dataset preview available.</p>
      </div>
    );
  }

  const totalPages = Math.max(1, Math.ceil(sortedData.length / rowsPerPage));
  const safePage = Math.min(currentPage, totalPages);
  const startIndex = (safePage - 1) * rowsPerPage;
  const endIndex = startIndex + rowsPerPage;
  const paginatedData = sortedData.slice(startIndex, endIndex);

  const handleSort = (key) => {
    const nextDirection =
      sortConfig.key === key && sortConfig.direction === "ascending"
        ? "descending"
        : "ascending";
    setSortConfig({ key, direction: nextDirection });
    setSortAnnouncement(`Sorted by ${key}, ${nextDirection}, ${sortedData.length} rows`);
  };

  return (
    <div className="ui-card rounded-2xl shadow-xs overflow-hidden animate-fadeIn">
      <div role="status" className="sr-only-live">
        {sortAnnouncement}
      </div>

      {/* Clean Header & Search */}
      <div className="px-6 py-4 border-b ui-border ui-subtle flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h3 id={captionId} className="text-base font-bold ui-text">
            {title}
          </h3>
          <p className="text-xs font-mono ui-text-muted mt-0.5">
            Showing {sortedData.length === 0 ? 0 : startIndex + 1}–
            {Math.min(endIndex, sortedData.length)} of {sortedData.length} rows
          </p>
        </div>

        <div className="relative w-full sm:w-80">
          <Search
            className="absolute left-3 top-1/2 -translate-y-1/2 ui-text-muted w-4 h-4"
            aria-hidden="true"
          />
          <input
            type="search"
            aria-label="Search across all columns"
            placeholder="Search across columns..."
            value={searchTerm}
            onChange={(e) => {
              setSearchTerm(e.target.value);
              setCurrentPage(1);
            }}
            className="w-full pl-9 pr-3 py-2 rounded-xl ui-input text-sm"
          />
        </div>
      </div>

      {/* Scrollable Table Region */}
      <div
        role="region"
        aria-labelledby={captionId}
        tabIndex={0}
        className="overflow-x-auto custom-scrollbar"
      >
        <table className="w-full text-left border-collapse min-w-[640px]">
          <caption className="sr-only">{title}</caption>
          <thead className="ui-subtle border-b ui-border sticky top-0 z-10">
            <tr>
              <th
                scope="col"
                className="px-4 py-3 text-[11px] font-bold uppercase tracking-wider ui-text-muted sticky left-0 z-20 ui-subtle border-r ui-border w-14"
              >
                #
              </th>
              {allColumns.map((col) => {
                const isSorted = sortConfig.key === col;
                return (
                  <th
                    key={col}
                    scope="col"
                    aria-sort={isSorted ? sortConfig.direction : undefined}
                    className="p-0 min-w-[140px]"
                  >
                    <button
                      type="button"
                      aria-description="Sortable"
                      onClick={() => handleSort(col)}
                      className="w-full h-full px-4 py-3 flex items-center justify-between gap-2 text-[11px] font-bold uppercase tracking-wider ui-text-secondary hover:bg-indigo-500/5 transition-colors cursor-pointer text-left"
                    >
                      <span className="truncate">{col}</span>
                      <span aria-hidden="true" className="shrink-0 ui-text-muted">
                        {isSorted ? (
                          sortConfig.direction === "ascending" ? (
                            <ArrowUp size={13} className="text-indigo-500" />
                          ) : (
                            <ArrowDown size={13} className="text-indigo-500" />
                          )
                        ) : (
                          <ArrowUpDown size={12} className="opacity-45" />
                        )}
                      </span>
                    </button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody className="divide-y ui-border">
            {paginatedData.map((row, rowIdx) => (
              <tr key={rowIdx} className="hover:bg-indigo-500/5 transition-colors">
                <td className="px-4 py-3 whitespace-nowrap text-xs font-mono ui-text-muted ui-subtle sticky left-0 z-10 border-r ui-border">
                  {startIndex + rowIdx + 1}
                </td>
                {allColumns.map((col) => {
                  const val = row[col];
                  const isMissing =
                    val === null || val === undefined || String(val).trim() === "";
                  return (
                    <td key={col} className="px-4 py-3 text-sm ui-text whitespace-nowrap">
                      <div className="max-w-xs truncate" title={String(val ?? "")}>
                        {isMissing ? (
                          <span className="inline-block px-1.5 py-0.5 rounded bg-rose-500/10 text-rose-600 font-mono text-[11px]">
                            null
                          </span>
                        ) : (
                          String(val)
                        )}
                      </div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Pagination */}
      <div className="ui-subtle px-6 py-3.5 flex flex-wrap items-center justify-between gap-3 border-t ui-border">
        <div className="text-xs font-mono ui-text-muted">
          Page {safePage} of {totalPages}
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setCurrentPage((prev) => Math.max(1, prev - 1))}
            disabled={safePage === 1}
            className="px-3 py-1.5 rounded-lg text-xs font-semibold disabled:opacity-40 disabled:cursor-not-allowed transition-colors inline-flex items-center gap-1 ui-card hover:border-indigo-400 cursor-pointer"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
            Previous
          </button>

          {[...Array(Math.min(5, totalPages))].map((_, idx) => {
            let pageNum;
            if (totalPages <= 5) pageNum = idx + 1;
            else if (safePage <= 3) pageNum = idx + 1;
            else if (safePage >= totalPages - 2) pageNum = totalPages - 4 + idx;
            else pageNum = safePage - 2 + idx;

            return (
              <button
                key={pageNum}
                type="button"
                onClick={() => setCurrentPage(pageNum)}
                className={`w-8 h-8 rounded-lg text-xs font-mono font-bold transition-colors cursor-pointer ${
                  safePage === pageNum
                    ? "bg-indigo-600 text-white"
                    : "ui-card ui-text-secondary hover:border-indigo-400"
                }`}
              >
                {pageNum}
              </button>
            );
          })}

          <button
            type="button"
            onClick={() => setCurrentPage((prev) => Math.min(totalPages, prev + 1))}
            disabled={safePage === totalPages}
            className="px-3 py-1.5 rounded-lg text-xs font-semibold disabled:opacity-40 disabled:cursor-not-allowed transition-colors inline-flex items-center gap-1 ui-card hover:border-indigo-400 cursor-pointer"
          >
            Next
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
};

export default DataTable;
