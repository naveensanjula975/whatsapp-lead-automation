"use client";

import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { ErrorState, Loading } from "@/components/ui/display";
import { cn } from "@/lib/utils";

export interface Column<T> {
  header: string;
  cell: (row: T) => ReactNode;
  /** Right-aligned, with digits that line up. */
  numeric?: boolean;
  /** Hidden on small screens. */
  secondary?: boolean;
}

interface DataTableProps<T> {
  caption: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  empty: ReactNode;
  loading?: boolean;
  error?: Error | null;
  onRetry?: () => void;
  hasMore?: boolean;
  onMore?: () => void;
  loadingMore?: boolean;
}

export function DataTable<T>({
  caption, columns, rows, rowKey, empty, loading, error, onRetry, hasMore, onMore, loadingMore,
}: DataTableProps<T>) {
  if (loading) return <Loading />;
  if (error && !rows.length) return <ErrorState error={error} onRetry={onRetry} />;
  if (!rows.length) return empty;
  const alignment = (column: Column<T>) =>
    cn("px-4 py-3", column.numeric && "text-right tabular-nums", column.secondary && "hidden md:table-cell");

  return (
    <div>
      {/* Focusable, so that keyboard users can scroll a wide table. */}
      <div className="overflow-x-auto rounded-lg border bg-surface" tabIndex={0} role="region" aria-label={caption}>
        <table className="w-full text-sm">
          <caption className="sr-only">{caption}</caption>
          <thead className="border-b text-left text-muted-foreground">
            <tr>
              {columns.map((column) => (
                <th key={column.header} scope="col" className={cn(alignment(column), "font-medium whitespace-nowrap")}>
                  {column.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y">
            {rows.map((row) => (
              <tr key={rowKey(row)} className="hover:bg-muted/50">
                {columns.map((column) => (
                  <td key={column.header} className={alignment(column)}>
                    {column.cell(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {hasMore && (
        <div className="mt-4 text-center">
          <Button variant="outline" onClick={onMore} disabled={loadingMore}>
            {loadingMore ? "Loading" : "Load more"}
          </Button>
        </div>
      )}
    </div>
  );
}

interface PagesLike<T> {
  items: T[];
  isPending: boolean;
  error: Error | null;
  refetch: () => unknown;
  hasNextPage: boolean;
  fetchNextPage: () => unknown;
  isFetchingNextPage: boolean;
}

/** Maps a paginated query to the table's props. */
export function pagesProps<T>(query: PagesLike<T>) {
  return {
    rows: query.items,
    loading: query.isPending,
    error: query.error,
    onRetry: () => void query.refetch(),
    hasMore: query.hasNextPage,
    onMore: () => void query.fetchNextPage(),
    loadingMore: query.isFetchingNextPage,
  };
}
