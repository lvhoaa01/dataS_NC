import type {
  CameraHistory,
  CameraSnapshot,
  DeviceList,
  Prediction,
  SensorHistory,
  SensorReading,
  SystemStatus,
} from "@/types";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...options?.headers,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: "Không thể kết nối máy chủ" }));
    throw new Error(body.detail ?? "Yêu cầu không thành công");
  }
  return response.json() as Promise<T>;
}

export const mediaUrl = (path: string) => `${API_URL}${path}`;

export const api = {
  latestSensor: () => request<SensorReading>("/api/sensors/latest"),
  sensorHistory: (hours: number) =>
    request<SensorHistory>(`/api/sensors/history?hours=${hours}`),
  latestCamera: () => request<CameraSnapshot>("/api/camera/latest"),
  cameraHistory: (date?: string) =>
    request<CameraHistory>(
      `/api/camera/history${date ? `?captured_date=${encodeURIComponent(date)}` : ""}`,
    ),
  captureCamera: () =>
    request<CameraSnapshot>("/api/camera/capture", { method: "POST" }),
  latestPrediction: () => request<Prediction>("/api/predictions/latest"),
  devices: () => request<DeviceList>("/api/devices"),
  setManualMode: (enabled: boolean) =>
    request<{ manual_control_enabled: boolean }>("/api/devices/manual-mode", {
      method: "POST",
      body: JSON.stringify({ enabled, confirmed: true }),
    }),
  commandDevice: (deviceId: string, command: "ON" | "OFF") =>
    request(`/api/devices/${deviceId}/command`, {
      method: "POST",
      body: JSON.stringify({ command }),
    }),
  systemStatus: () => request<SystemStatus>("/api/system/status"),
};

