"use client";

import { Fan, LampDesk, Power, ShieldAlert, Waves } from "lucide-react";

import { api } from "@/lib/api";
import type { DeviceList } from "@/types";

const icons = { "water-pump": Waves, "ventilation-fan": Fan, "grow-light": LampDesk };

export function DeviceControls({ data, onChange }: { data: DeviceList | null; onChange: () => Promise<void> }) {
  const manual = data?.manual_control_enabled ?? false;
  async function toggleMode() {
    const message = manual
      ? "Tắt chế độ thủ công và đưa toàn bộ thiết bị về trạng thái tắt?"
      : "Bật chế độ điều khiển thủ công? Lệnh người vận hành sẽ được ưu tiên.";
    if (!window.confirm(message)) return;
    await api.setManualMode(!manual);
    await onChange();
  }
  async function command(deviceId: string, isOn: boolean) {
    await api.commandDevice(deviceId, isOn ? "OFF" : "ON");
    await onChange();
  }
  return (
    <section className="card p-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="section-title flex items-center gap-2"><Power size={19} className="text-leaf-600" /> Trạng thái thiết bị</h2>
          <p className="muted mt-1">Chức năng chính của hệ thống là giám sát</p>
        </div>
        <button onClick={toggleMode} className={`rounded-lg px-4 py-2.5 text-sm font-semibold transition ${manual ? "bg-amber-100 text-amber-800 hover:bg-amber-200" : "bg-ink text-white hover:bg-slate-700"}`}>
          {manual ? "Tắt điều khiển thủ công" : "Bật chế độ điều khiển thủ công"}
        </button>
      </div>
      {manual && <div className="mt-4 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800"><ShieldAlert size={18} className="mt-0.5 shrink-0" /> Chế độ thủ công sẽ tạm thời ưu tiên lệnh của người vận hành.</div>}
      <div className="mt-4 grid gap-3 md:grid-cols-3">
        {data?.devices.map((device) => {
          const Icon = icons[device.device_id as keyof typeof icons] ?? Power;
          return <div key={device.device_id} className="flex items-center justify-between gap-4 rounded-xl border border-slate-200 p-4">
            <div className="flex items-center gap-3"><span className={`rounded-lg p-2.5 ${device.is_on ? "bg-emerald-100 text-emerald-700" : "bg-slate-100 text-slate-500"}`}><Icon size={19} /></span><div><p className="font-semibold text-ink">{device.name}</p><p className="mt-0.5 text-xs text-slate-500">{device.is_on ? "Đang bật" : "Đang tắt"}</p></div></div>
            <button disabled={!manual} onClick={() => command(device.device_id, device.is_on)} aria-label={`${device.is_on ? "Tắt" : "Bật"} ${device.name}`} className={`relative h-7 w-12 rounded-full transition ${device.is_on ? "bg-leaf-600" : "bg-slate-300"} disabled:cursor-not-allowed disabled:opacity-50`}><span className={`absolute top-1 h-5 w-5 rounded-full bg-white shadow transition ${device.is_on ? "left-6" : "left-1"}`} /></button>
          </div>;
        })}
      </div>
    </section>
  );
}

