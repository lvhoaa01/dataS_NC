import Link from "next/link";
import { Camera, Leaf, Wifi } from "lucide-react";

import { formatTime } from "@/lib/format";
import type { SystemStatus } from "@/types";

type Props = {
  status: SystemStatus | null;
  lastUpdated?: string;
};

export function AppHeader({ status, lastUpdated }: Props) {
  const active = status?.status === "ACTIVE";
  const edge = status?.nodes.find((node) => node.node_id === "edge-node");
  return (
    <header className="border-b border-slate-200 bg-white/95">
      <div className="mx-auto flex max-w-[1440px] flex-col gap-4 px-5 py-4 sm:px-8 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex min-w-0 items-center gap-3">
          <span className="grid h-11 w-11 place-items-center rounded-xl bg-leaf-600 text-white">
            <Leaf size={23} strokeWidth={2.2} />
          </span>
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-leaf-600">SmartGarden</p>
            <h1 className="text-lg font-semibold tracking-tight text-ink sm:text-2xl">Hệ thống giám sát SmartGarden</h1>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-slate-600">
          <div className="flex items-center gap-2 font-medium text-ink">
            <span className={`h-2.5 w-2.5 rounded-full ${active ? "bg-emerald-500" : "bg-amber-500"}`} />
            {active ? "Hệ thống hoạt động" : "Hệ thống cần kiểm tra"}
          </div>
          <div className="flex items-center gap-2"><Wifi size={16} /> Edge Node: {edge?.status === "ACTIVE" ? "Đã kết nối" : "Chờ dữ liệu"}</div>
          <div>Cập nhật lần cuối: <strong className="font-semibold text-ink">{formatTime(lastUpdated)}</strong></div>
          <Link href="/camera" className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 font-medium text-ink transition hover:border-leaf-500 hover:text-leaf-700">
            <Camera size={16} /> Lịch sử ảnh
          </Link>
        </div>
      </div>
    </header>
  );
}
