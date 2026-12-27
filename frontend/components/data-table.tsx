"use client";

import { Download } from "lucide-react";
import { useState } from "react";
import { download, formatValue, tableToCsv } from "@/lib/format";
import type { Table } from "@/lib/types";

const PREVIEW = 10;

export function DataTable({ table }: { table: Table }) {
  const [all, setAll] = useState(false);
  const rows = all ? table.rows : table.rows.slice(0, PREVIEW);
  return (
    <figure className="panel overflow-hidden">
      <figcaption className="flex items-center justify-between gap-3 border-b border-line px-3 py-2 text-sm font-bold">
        {table.title}
        <button
          type="button"
          className="no-print flex items-center gap-1 text-xs font-normal text-accent hover:underline"
          onClick={() => download(`${table.id}.csv`, tableToCsv(table), "text/csv")}
        >
          <Download aria-hidden size={14} /> CSV
        </button>
      </figcaption>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-line text-left text-xs text-soft">
              {table.columns.map((c) => (
                <th key={c.key} scope="col" className={`px-3 py-1.5 font-normal ${c.numeric ? "text-right" : ""}`}>
                  {c.label}
                  {c.unit && ` (${c.unit})`}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} className="border-b border-line last:border-0">
                {table.columns.map((c) => (
                  <td key={c.key} className={`px-3 py-1.5 ${c.numeric ? "text-right tabular-nums" : ""}`}>
                    {formatValue(row[c.key])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {table.rows.length > PREVIEW && (
        <button
          type="button"
          className="no-print w-full border-t border-line py-1.5 text-xs text-accent hover:underline"
          onClick={() => setAll(!all)}
        >
          {all ? "Show fewer rows" : `Show all ${table.rows.length} rows`}
        </button>
      )}
      {table.note && <p className="border-t border-line px-3 py-2 text-xs text-soft">{table.note}</p>}
    </figure>
  );
}
