"use client";

import { useMemo, useState } from "react";
import { Activity } from "lucide-react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { formatChartTime, number } from "@/lib/format";
import type { SensorReading } from "@/types";

type ChartKey = "temperature" | "humidity" | "soil" | "light";

const tabs: { key: ChartKey; label: string }[] = [
  { key: "temperature", label: "Nhiệt độ" },
  { key: "humidity", label: "Độ ẩm không khí" },
  { key: "soil", label: "Độ ẩm đất" },
  { key: "light", label: "Ánh sáng" },
];

export function EnvironmentCharts({ readings, hours, onHoursChange }: { readings: SensorReading[]; hours: number; onHoursChange: (hours: number) => void }) {
  const [active, setActive] = useState<ChartKey>("temperature");
  const data = useMemo(() => readings.map((item) => ({ ...item, label: formatChartTime(item.timestamp, hours > 24) })), [readings, hours]);
  const common = { type: "monotone" as const, strokeWidth: 2.2, dot: false, activeDot: { r: 4 } };
  return (
    <section className="card p-5 sm:p-6">
      <div className="flex flex-col gap-4 xl:flex-row xl:items-center xl:justify-between">
        <div>
          <h2 className="section-title flex items-center gap-2"><Activity size={19} className="text-leaf-600" /> Diễn biến môi trường</h2>
          <p className="muted mt-1">Theo dõi lịch sử theo từng nhóm đơn vị đo</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {[6, 12, 24, 168].map((value) => (
            <button key={value} onClick={() => onHoursChange(value)} className={`rounded-lg px-3 py-2 text-xs font-semibold transition ${hours === value ? "bg-ink text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"}`}>
              {value === 168 ? "7 ngày" : `${value} giờ`}
            </button>
          ))}
        </div>
      </div>
      <div className="mt-5 flex gap-1 overflow-x-auto border-b border-slate-200">
        {tabs.map((tab) => <button key={tab.key} onClick={() => setActive(tab.key)} className={`whitespace-nowrap border-b-2 px-4 py-2.5 text-sm font-medium ${active === tab.key ? "border-leaf-600 text-leaf-700" : "border-transparent text-slate-500 hover:text-ink"}`}>{tab.label}</button>)}
      </div>
      <div className="mt-5 h-[310px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 16, bottom: 4, left: 0 }}>
            <CartesianGrid stroke="#e7ece9" strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="label" tick={{ fontSize: 12, fill: "#64748b" }} minTickGap={32} axisLine={false} tickLine={false} />
            <YAxis tick={{ fontSize: 12, fill: "#64748b" }} axisLine={false} tickLine={false} width={48} tickFormatter={(value) => number(Number(value), active === "soil" ? 2 : 0)} />
            <Tooltip contentStyle={{ borderRadius: 12, borderColor: "#dbe4df", boxShadow: "0 8px 24px rgba(15,42,28,.1)" }} labelStyle={{ color: "#17231d", fontWeight: 600 }} formatter={(value, name) => [number(Number(value ?? 0), String(name).includes("đất") && active === "soil" ? 3 : 1), String(name)]} />
            {active === "temperature" && <><Legend /><Line {...common} dataKey="air_temperature" name="Không khí (°C)" stroke="#d97706" /><Line {...common} dataKey="soil_temperature" name="Đất (°C)" stroke="#3f7d58" /></>}
            {active === "humidity" && <Line {...common} dataKey="air_humidity" name="Độ ẩm không khí (%)" stroke="#3984a8" />}
            {active === "soil" && <Line {...common} dataKey="soil_moisture" name="Độ ẩm đất (m³/m³)" stroke="#8b6f47" />}
            {active === "light" && <Line {...common} dataKey="light_lux" name="Ánh sáng (lux)" stroke="#d4a72c" />}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </section>
  );
}
