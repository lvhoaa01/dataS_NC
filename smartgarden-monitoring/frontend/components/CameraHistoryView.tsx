"use client";

import Image from "next/image";
import Link from "next/link";
import { ArrowLeft, CalendarDays, Camera, Clock3, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api, mediaUrl } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { CameraSnapshot } from "@/types";

export function CameraHistoryView() {
  const [date, setDate] = useState("");
  const [snapshots, setSnapshots] = useState<CameraSnapshot[]>([]);
  const [selected, setSelected] = useState<CameraSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try { const result = await api.cameraHistory(date || undefined); setSnapshots(result.snapshots); setError(""); }
    catch (caught) { setError(caught instanceof Error ? caught.message : "Không thể tải lịch sử ảnh"); }
    finally { setLoading(false); }
  }, [date]);
  useEffect(() => { void load(); }, [load]);

  async function capture() {
    try { await api.captureCamera(); await load(); }
    catch (caught) { setError(caught instanceof Error ? caught.message : "Không thể chụp ảnh"); }
  }

  return <main className="min-h-screen bg-[#f5f7f5]">
    <div className="border-b border-slate-200 bg-white"><div className="mx-auto flex max-w-[1440px] items-center justify-between gap-4 px-5 py-5 sm:px-8"><div className="flex items-center gap-4"><Link href="/" aria-label="Quay lại trang tổng quan" className="rounded-lg border border-slate-200 p-2.5 text-slate-600 transition hover:border-leaf-500 hover:text-leaf-700"><ArrowLeft size={19} /></Link><div><p className="text-xs font-semibold uppercase tracking-[0.18em] text-leaf-600">SmartGarden</p><h1 className="text-2xl font-semibold tracking-tight text-ink">Lịch sử ảnh camera</h1></div></div><button onClick={capture} className="inline-flex items-center gap-2 rounded-lg bg-leaf-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-leaf-700"><Camera size={17} /> Chụp ảnh</button></div></div>
    <div className="mx-auto max-w-[1440px] px-5 py-7 sm:px-8">
      <div className="mb-6 flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-4 sm:flex-row sm:items-center sm:justify-between"><div><h2 className="font-semibold text-ink">Kho ảnh nhà kính</h2><p className="mt-1 text-sm text-slate-500">{snapshots.length} ảnh được hiển thị</p></div><label className="flex items-center gap-2 text-sm font-medium text-slate-600"><CalendarDays size={17} /><span>Lọc theo ngày</span><input type="date" value={date} onChange={(event) => setDate(event.target.value)} className="rounded-lg border border-slate-200 px-3 py-2 text-ink" />{date && <button onClick={() => setDate("")} className="rounded-lg px-2 py-2 text-slate-500 hover:bg-slate-100">Xóa lọc</button>}</label></div>
      {error && <div className="mb-5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}
      {loading ? <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">{Array.from({ length: 8 }).map((_, index) => <div key={index} className="card aspect-[4/3] animate-pulse bg-slate-100" />)}</div> : snapshots.length ? <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">{snapshots.map((snapshot) => <button key={snapshot.id} onClick={() => setSelected(snapshot)} className="card overflow-hidden text-left transition hover:-translate-y-0.5 hover:border-leaf-300 hover:shadow-lg"><div className="relative aspect-[16/10]"><Image src={mediaUrl(snapshot.image_url)} alt={`Ảnh camera lúc ${formatDateTime(snapshot.captured_at)}`} fill unoptimized className="object-cover" /></div><div className="flex items-center justify-between gap-3 p-4"><div><p className="font-semibold text-ink">{new Intl.DateTimeFormat("vi-VN", { dateStyle: "medium" }).format(new Date(snapshot.captured_at))}</p><p className="mt-1 flex items-center gap-1.5 text-xs text-slate-500"><Clock3 size={13} /> {new Intl.DateTimeFormat("vi-VN", { timeStyle: "short" }).format(new Date(snapshot.captured_at))}</p></div><span className="rounded-full bg-leaf-50 px-2.5 py-1 text-xs font-medium text-leaf-700">{snapshot.capture_type === "MANUAL" ? "Chụp thủ công" : "Tự động"}</span></div></button>)}</div> : <div className="card grid min-h-72 place-items-center text-center text-slate-500"><div><Camera className="mx-auto mb-3 text-slate-300" size={36} /><p>Không có ảnh trong ngày đã chọn.</p></div></div>}
    </div>
    {selected && <div role="dialog" aria-modal="true" aria-label="Chi tiết ảnh camera" onClick={() => setSelected(null)} className="fixed inset-0 z-50 grid place-items-center bg-slate-950/80 p-5 backdrop-blur-sm"><div onClick={(event) => event.stopPropagation()} className="relative w-full max-w-5xl overflow-hidden rounded-2xl bg-white shadow-2xl"><button onClick={() => setSelected(null)} aria-label="Đóng ảnh" className="absolute right-3 top-3 z-10 rounded-full bg-slate-950/70 p-2 text-white"><X size={20} /></button><div className="relative aspect-video"><Image src={mediaUrl(selected.image_url)} alt="Chi tiết ảnh camera nhà kính" fill unoptimized className="object-cover" /></div><div className="flex flex-wrap items-center justify-between gap-3 p-5"><div><p className="font-semibold text-ink">Camera nhà kính 01</p><p className="mt-1 text-sm text-slate-500">{formatDateTime(selected.captured_at)}</p></div><span className="rounded-full bg-leaf-50 px-3 py-1.5 text-sm font-medium text-leaf-700">{selected.capture_type === "MANUAL" ? "Chụp thủ công" : "Tự động"}</span></div></div></div>}
  </main>;
}

