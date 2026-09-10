import { CloudSun, Droplets, Sprout, Sun, Thermometer } from "lucide-react";

import { number } from "@/lib/format";
import type { EnvironmentValues, Prediction } from "@/types";

const fields = [
  { key: "air_temperature", label: "Nhiệt độ không khí", unit: "°C", icon: Thermometer, digits: 1 },
  { key: "air_humidity", label: "Độ ẩm không khí", unit: "%", icon: Droplets, digits: 1 },
  { key: "soil_temperature", label: "Nhiệt độ đất", unit: "°C", icon: Sprout, digits: 1 },
  { key: "soil_moisture", label: "Độ ẩm đất", unit: "m³/m³", icon: Droplets, digits: 3 },
  { key: "light_lux", label: "Ánh sáng", unit: "lux", icon: Sun, digits: 0 },
] as const;

function ForecastColumn({ title, values }: { title: string; values: EnvironmentValues }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
      <h3 className="mb-3 font-semibold text-ink">{title}</h3>
      <div className="space-y-3">
        {fields.map(({ key, label, unit, icon: Icon, digits }) => (
          <div key={key} className="flex items-center justify-between gap-3 text-sm">
            <span className="flex min-w-0 items-center gap-2 text-xs leading-tight text-slate-600"><Icon size={15} className="shrink-0 text-leaf-600" /><span>{label}</span></span>
            <span className="whitespace-nowrap text-xs font-semibold tabular-nums text-ink">{number(values[key], digits)} <small className="font-normal text-slate-500">{unit}</small></span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function PredictionPanel({ prediction }: { prediction: Prediction | null }) {
  return (
    <section className="card p-5">
      <div className="mb-4">
        <h2 className="section-title flex items-center gap-2"><CloudSun size={19} className="text-leaf-600" /> Dự báo môi trường</h2>
        <p className="muted mt-1">Ước tính từ 24 giờ dữ liệu gần nhất</p>
      </div>
      {prediction ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
          <ForecastColumn title="Sau 1 giờ" values={prediction.horizon_1h} />
          <ForecastColumn title="Sau 3 giờ" values={prediction.horizon_3h} />
        </div>
      ) : <div className="h-64 animate-pulse rounded-xl bg-slate-100" />}
      <p className="mt-3 text-xs leading-relaxed text-slate-500">Kết quả hỗ trợ theo dõi xu hướng và không tự động phát lệnh điều khiển.</p>
    </section>
  );
}
