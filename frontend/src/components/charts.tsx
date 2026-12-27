"use client";

import { useId, type ReactNode } from "react";
import {
  Bar, BarChart, CartesianGrid, LabelList, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

import { number } from "@/lib/format";

/** Colours follow the entity, so a series keeps its colour on every chart. */
const COLOURS = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)", "var(--chart-4)"];

type Row = Record<string, string | number>;

export interface Series {
  key: string;
  label: string;
}

interface FrameProps {
  title: string;
  /** Rows for the table view, which carries the same data without relying on sight or hover. */
  rows: Row[];
  columns: Series[];
  legend?: Series[];
  children: ReactNode;
}

function ChartFrame({ title, rows, columns, legend, children }: FrameProps) {
  const id = useId();
  const hasData = rows.some((row) => columns.some((c) => typeof row[c.key] === "number" && row[c.key] !== 0));
  return (
    <figure aria-labelledby={id} className="rounded-lg border bg-chart-surface p-5">
      <figcaption id={id} className="font-semibold">
        {title}
      </figcaption>
      {legend && legend.length > 1 && (
        <ul className="mt-2 flex flex-wrap gap-4 text-sm text-muted-foreground">
          {legend.map((series, index) => (
            <li key={series.key} className="flex items-center gap-2">
              <span aria-hidden className="h-0.5 w-4" style={{ background: COLOURS[index] }} />
              {series.label}
            </li>
          ))}
        </ul>
      )}
      {hasData ? (
        <>
          <div className="mt-4 h-64" aria-hidden>
            <ResponsiveContainer width="100%" height="100%">
              {children}
            </ResponsiveContainer>
          </div>
          <details className="mt-3 text-sm">
            <summary className="w-fit cursor-pointer text-muted-foreground">Show as table</summary>
            <div className="mt-2 max-h-64 overflow-auto" tabIndex={0} role="region" aria-label={`${title}, table`}>
              <table className="w-full">
                <thead className="text-left text-muted-foreground">
                  <tr>
                    {columns.map((c) => (
                      <th key={c.key} scope="col" className="py-1 pr-4 font-medium">
                        {c.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row, index) => (
                    <tr key={index} className="border-t">
                      {columns.map((c) => (
                        <td key={c.key} className="py-1 pr-4 tabular-nums">
                          {row[c.key]}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      ) : (
        <p className="grid h-64 place-items-center text-sm text-muted-foreground">Nothing recorded in this period.</p>
      )}
    </figure>
  );
}

const axis = { stroke: "var(--chart-axis)", fontSize: 12, tickLine: false, axisLine: false } as const;
const tooltip = {
  contentStyle: {
    background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 6, color: "var(--foreground)",
  },
  labelStyle: { color: "var(--muted-foreground)" },
  // Text keeps the text colour; the marker beside it carries the series colour.
  itemStyle: { color: "var(--foreground)" },
} as const;

/**
 * Change over time, for up to four series that share a unit. The drawing is hidden from assistive
 * technology, which gets the table instead, so its own keyboard layer is off.
 */
export function TrendChart({ title, data, series }: { title: string; data: Row[]; series: Series[] }) {
  return (
    <ChartFrame title={title} rows={data} columns={[{ key: "date", label: "Date" }, ...series]} legend={series}>
      <LineChart data={data} margin={{ left: -16, right: 8, top: 8 }} accessibilityLayer={false}>
        <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
        <XAxis dataKey="date" {...axis} minTickGap={32} tickFormatter={(value: string) => value.slice(5)} />
        <YAxis {...axis} allowDecimals={false} />
        <Tooltip {...tooltip} cursor={{ stroke: "var(--chart-axis)" }} />
        {series.map((item, index) => (
          <Line
            key={item.key} dataKey={item.key} name={item.label} stroke={COLOURS[index]} strokeWidth={2}
            dot={false} activeDot={{ r: 5, stroke: "var(--chart-surface)", strokeWidth: 2 }} isAnimationActive={false}
          />
        ))}
      </LineChart>
    </ChartFrame>
  );
}

/** Magnitude by category, for one measure. Used for sources, campaigns and the funnel. */
export function BarsChart({
  title, data, label, format = number,
}: { title: string; data: { name: string; value: number }[]; label: string; format?: (value: number) => string }) {
  return (
    <ChartFrame title={title} rows={data} columns={[{ key: "name", label: "Name" }, { key: "value", label }]}>
      <BarChart data={data} layout="vertical" margin={{ left: 8, right: 56 }} barCategoryGap="30%" accessibilityLayer={false}>
        <CartesianGrid stroke="var(--chart-grid)" horizontal={false} />
        <XAxis type="number" hide />
        <YAxis type="category" dataKey="name" {...axis} width={130} />
        <Tooltip {...tooltip} cursor={{ fill: "var(--muted)", opacity: 0.5 }} formatter={(value) => format(Number(value))} />
        <Bar dataKey="value" name={label} fill="var(--chart-1)" radius={[0, 4, 4, 0]} maxBarSize={24} isAnimationActive={false}>
          <LabelList
            dataKey="value" position="right" fill="var(--foreground)" fontSize={12}
            formatter={(value: unknown) => format(Number(value))}
          />
        </Bar>
      </BarChart>
    </ChartFrame>
  );
}

export function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="border-l-2 border-border pl-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-2xl font-semibold tracking-tight">{value}</dd>
      {hint && <dd className="text-sm text-muted-foreground">{hint}</dd>}
    </div>
  );
}
