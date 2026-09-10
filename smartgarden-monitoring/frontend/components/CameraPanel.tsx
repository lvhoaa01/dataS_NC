import Image from "next/image";
import Link from "next/link";
import { Camera, Clock3, History, RefreshCw } from "lucide-react";

import { formatDateTime } from "@/lib/format";
import { mediaUrl } from "@/lib/api";
import type { CameraSnapshot } from "@/types";

type Props = {
  snapshot: CameraSnapshot | null;
  capturing: boolean;
  onCapture: () => void;
};

export function CameraPanel({ snapshot, capturing, onCapture }: Props) {
  return (
    <section className="card overflow-hidden">
      <div className="flex items-center justify-between gap-4 px-5 py-4">
        <div>
          <h2 className="section-title flex items-center gap-2"><Camera size={19} className="text-leaf-600" /> Camera nhà kính</h2>
          <p className="muted mt-1">Góc quan sát khu vực cây trồng</p>
        </div>
        <span className="flex items-center gap-2 rounded-full bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700">
          <span className="h-2 w-2 rounded-full bg-emerald-500" /> Hoạt động
        </span>
      </div>
      <div className="relative aspect-[16/7] min-h-[270px] bg-slate-100">
        {snapshot ? (
          <Image src={mediaUrl(snapshot.image_url)} alt="Hình ảnh mới nhất từ camera nhà kính" fill unoptimized priority className="object-cover" sizes="(max-width: 1024px) 100vw, 65vw" />
        ) : (
          <div className="grid h-full place-items-center text-sm text-slate-500">Đang kết nối camera...</div>
        )}
        <div className="absolute bottom-3 left-3 flex items-center gap-2 rounded-lg bg-slate-950/70 px-3 py-2 text-xs text-white backdrop-blur-sm">
          <Clock3 size={14} /> {snapshot ? formatDateTime(snapshot.captured_at) : "Đang cập nhật"}
        </div>
      </div>
      <div className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="text-sm text-slate-600">
          <span className="font-medium text-ink">Nguồn:</span> Camera nhà kính 01
          <span className="mx-2 text-slate-300">•</span>
          {snapshot?.capture_type === "MANUAL" ? "Chụp thủ công" : "Tự động"}
        </div>
        <div className="flex gap-2">
          <button onClick={onCapture} disabled={capturing} className="inline-flex items-center gap-2 rounded-lg bg-leaf-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-leaf-700 disabled:cursor-wait disabled:opacity-60">
            <RefreshCw size={16} className={capturing ? "animate-spin" : ""} /> {capturing ? "Đang chụp..." : "Chụp ảnh"}
          </button>
          <Link href="/camera" className="inline-flex items-center gap-2 rounded-lg border border-slate-200 px-4 py-2.5 text-sm font-semibold text-ink transition hover:border-leaf-500">
            <History size={16} /> Xem lịch sử
          </Link>
        </div>
      </div>
    </section>
  );
}
