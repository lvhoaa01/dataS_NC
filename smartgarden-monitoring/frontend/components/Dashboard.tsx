"use client";

import { useCallback, useEffect, useState } from "react";
import { Droplets, Sprout, Sun, Thermometer, Waves } from "lucide-react";

import { api } from "@/lib/api";
import type { CameraSnapshot, DeviceList, Prediction, SensorHistory, SensorReading, SystemStatus } from "@/types";
import { AppHeader } from "./AppHeader";
import { CameraPanel } from "./CameraPanel";
import { DeviceControls } from "./DeviceControls";
import { EnvironmentCharts } from "./EnvironmentCharts";
import { PredictionPanel } from "./PredictionPanel";
import { SensorCard } from "./SensorCard";
import { SystemStatusPanel } from "./SystemStatusPanel";

export function Dashboard() {
  const [latest, setLatest] = useState<SensorReading | null>(null);
  const [history, setHistory] = useState<SensorHistory | null>(null);
  const [camera, setCamera] = useState<CameraSnapshot | null>(null);
  const [prediction, setPrediction] = useState<Prediction | null>(null);
  const [devices, setDevices] = useState<DeviceList | null>(null);
  const [system, setSystem] = useState<SystemStatus | null>(null);
  const [hours, setHours] = useState(24);
  const [capturing, setCapturing] = useState(false);
  const [error, setError] = useState("");

  const loadDashboard = useCallback(async () => {
    try {
      const [sensorData, historyData, cameraData, predictionData, deviceData, systemData] = await Promise.all([
        api.latestSensor(), api.sensorHistory(hours), api.latestCamera(), api.latestPrediction(), api.devices(), api.systemStatus(),
      ]);
      setLatest(sensorData); setHistory(historyData); setCamera(cameraData); setPrediction(predictionData); setDevices(deviceData); setSystem(systemData); setError("");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Không thể tải dữ liệu hệ thống");
    }
  }, [hours]);

  useEffect(() => {
    void loadDashboard();
    const timer = window.setInterval(() => void loadDashboard(), 30_000);
    return () => window.clearInterval(timer);
  }, [loadDashboard]);

  async function capture() {
    setCapturing(true);
    try { setCamera(await api.captureCamera()); setError(""); }
    catch (caught) { setError(caught instanceof Error ? caught.message : "Không thể chụp ảnh"); }
    finally { setCapturing(false); }
  }

  const previous = history?.readings.at(-2);
  const cards = latest ? [
    { label: "Nhiệt độ không khí", value: latest.air_temperature, previous: previous?.air_temperature, unit: "°C", icon: Thermometer, digits: 1 },
    { label: "Độ ẩm không khí", value: latest.air_humidity, previous: previous?.air_humidity, unit: "%", icon: Droplets, digits: 1 },
    { label: "Nhiệt độ đất", value: latest.soil_temperature, previous: previous?.soil_temperature, unit: "°C", icon: Sprout, digits: 1 },
    { label: "Độ ẩm đất", value: latest.soil_moisture, previous: previous?.soil_moisture, unit: "m³/m³", icon: Waves, digits: 3 },
    { label: "Cường độ ánh sáng", value: latest.light_lux, previous: previous?.light_lux, unit: "lux", icon: Sun, digits: 0 },
  ] : [];

  return <div className="min-h-screen">
    <AppHeader status={system} lastUpdated={latest?.timestamp} />
    <main className="mx-auto w-full min-w-0 max-w-[1440px] space-y-6 overflow-hidden px-5 py-6 sm:px-8 lg:py-8">
      {error && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}. Hệ thống sẽ tự kết nối lại.</div>}
      <section>
        <div className="mb-4"><h2 className="section-title">Giám sát môi trường</h2><p className="muted mt-1">Thông số mới nhất từ khu vực trồng</p></div>
        {latest ? <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">{cards.map((card) => <SensorCard key={card.label} {...card} timestamp={latest.timestamp} />)}</div> : <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">{Array.from({ length: 5 }).map((_, index) => <div key={index} className="card h-40 animate-pulse bg-slate-100" />)}</div>}
      </section>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.65fr)_minmax(390px,1fr)]">
        <CameraPanel snapshot={camera} capturing={capturing} onCapture={capture} />
        <PredictionPanel prediction={prediction} />
      </div>
      <EnvironmentCharts readings={history?.readings ?? []} hours={hours} onHoursChange={setHours} />
      <DeviceControls data={devices} onChange={async () => setDevices(await api.devices())} />
      <SystemStatusPanel data={system} />
      <footer className="pb-2 text-center text-xs text-slate-400">SmartGarden · Hệ thống giám sát môi trường và cây trồng</footer>
    </main>
  </div>;
}
