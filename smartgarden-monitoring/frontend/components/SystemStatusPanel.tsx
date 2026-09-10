import { Camera, CircleGauge, Server, Wifi } from "lucide-react";

import { formatTime } from "@/lib/format";
import type { SystemStatus } from "@/types";

const icons = { camera: Camera, "edge-node": Wifi, sensors: CircleGauge, server: Server };

export function SystemStatusPanel({ data }: { data: SystemStatus | null }) {
  return (
    <section className="card p-5">
      <h2 className="section-title">Trạng thái hệ thống</h2>
      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {data?.nodes.map((node) => {
          const Icon = icons[node.node_id as keyof typeof icons] ?? Server;
          const active = node.status === "ACTIVE";
          return <div key={node.node_id} className="flex items-center gap-3 rounded-xl bg-slate-50 p-3.5"><span className="rounded-lg bg-white p-2 text-leaf-600 shadow-sm"><Icon size={18} /></span><div className="min-w-0"><p className="font-medium text-ink">{node.name}</p><p className={`mt-0.5 flex items-center gap-1.5 text-xs ${active ? "text-emerald-700" : "text-amber-700"}`}><span className={`h-1.5 w-1.5 rounded-full ${active ? "bg-emerald-500" : "bg-amber-500"}`} /> {active ? "Hoạt động" : "Chờ dữ liệu"} · {formatTime(node.last_active_at)}</p></div></div>;
        })}
      </div>
    </section>
  );
}

