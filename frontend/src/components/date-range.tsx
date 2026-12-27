"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/form";
import { isoDate } from "@/lib/format";

export interface Range {
  start: string;
  end: string;
}

const PRESETS = [7, 30, 90] as const;

export function lastDays(days: number, timezone?: string, now = new Date()): Range {
  return { start: isoDate(new Date(now.getTime() - (days - 1) * 86_400_000), timezone), end: isoDate(now, timezone) };
}

/** Until someone picks dates, the range is the last 30 days in the business's timezone. */
export function useDateRange(timezone?: string) {
  const [chosen, setRange] = useState<Range | null>(null);
  return { range: chosen ?? lastDays(30, timezone), setRange };
}

export function DateRange({ range, onChange, timezone }: { range: Range; onChange: (range: Range) => void; timezone?: string }) {
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Date range">
      {PRESETS.map((days) => {
        const preset = lastDays(days, timezone);
        const active = preset.start === range.start && preset.end === range.end;
        return (
          <Button key={days} size="sm" variant={active ? "default" : "outline"} aria-pressed={active} onClick={() => onChange(preset)}>
            {days} days
          </Button>
        );
      })}
      <Input
        type="date" aria-label="From" className="h-8 w-auto" value={range.start} max={range.end}
        onChange={(event) => event.target.value && onChange({ ...range, start: event.target.value })}
      />
      <span aria-hidden>to</span>
      <Input
        type="date" aria-label="To" className="h-8 w-auto" value={range.end} min={range.start}
        onChange={(event) => event.target.value && onChange({ ...range, end: event.target.value })}
      />
    </div>
  );
}
