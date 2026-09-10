import type { LucideIcon } from "lucide-react";
import { ArrowDownRight, ArrowRight, ArrowUpRight } from "lucide-react";

import { formatTime, number } from "@/lib/format";

type Props = {
  label: string;
  value: number;
  previous?: number;
  unit: string;
  digits?: number;
  timestamp: string;
  icon: LucideIcon;
};

export function SensorCard({ label, value, previous, unit, digits = 1, timestamp, icon: Icon }: Props) {
  const delta = previous === undefined ? 0 : value - previous;
  const stable = Math.abs(delta) < (digits === 3 ? 0.0005 : 0.05);
  const Trend = stable ? ArrowRight : delta > 0 ? ArrowUpRight : ArrowDownRight;
  return (
    <article className="card min-w-0 p-4 sm:p-5">
      <div className="mb-4 flex items-start justify-between gap-3">
        <p className="text-sm font-medium leading-snug text-slate-600">{label}</p>
        <span className="rounded-lg bg-leaf-50 p-2 text-leaf-600"><Icon size={19} /></span>
      </div>
      <div className="flex items-end gap-1.5">
        <strong className="text-2xl font-semibold tabular-nums tracking-tight text-ink">{number(value, digits)}</strong>
        <span className="pb-0.5 text-sm text-slate-500">{unit}</span>
      </div>
      <div className="mt-3 flex items-center justify-between gap-2 text-xs text-slate-500">
        <span className={`flex items-center gap-1 ${stable ? "text-slate-500" : delta > 0 ? "text-emerald-600" : "text-blue-600"}`}>
          <Trend size={14} /> {stable ? "Ổn định" : `${delta > 0 ? "+" : ""}${number(delta, digits)}`}
        </span>
        <span>{formatTime(timestamp)}</span>
      </div>
    </article>
  );
}

