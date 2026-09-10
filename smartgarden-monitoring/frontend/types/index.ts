export type EnvironmentValues = {
  air_temperature: number;
  air_humidity: number;
  soil_temperature: number;
  soil_moisture: number;
  light_lux: number;
};

export type SensorReading = EnvironmentValues & {
  id: number;
  timestamp: string;
  source: string;
};

export type SensorHistory = {
  hours: number;
  count: number;
  readings: SensorReading[];
};

export type CameraSnapshot = {
  id: number;
  filename: string;
  filepath: string;
  image_url: string;
  captured_at: string;
  capture_type: "AUTO" | "MANUAL" | "UPLOAD";
  camera_id: string;
};

export type CameraHistory = {
  date_filter: string | null;
  count: number;
  snapshots: CameraSnapshot[];
};

export type Prediction = {
  generated_at: string;
  provider: string;
  history_hours: number;
  horizon_1h: EnvironmentValues;
  horizon_3h: EnvironmentValues;
};

export type Device = {
  device_id: string;
  name: string;
  is_on: boolean;
  updated_at: string;
};

export type DeviceList = {
  manual_control_enabled: boolean;
  devices: Device[];
};

export type SystemNode = {
  node_id: string;
  name: string;
  status: "ACTIVE" | "DISCONNECTED" | "WAITING";
  last_active_at: string | null;
  last_data_at: string | null;
};

export type SystemStatus = {
  status: "ACTIVE" | "DEGRADED" | "WAITING";
  updated_at: string;
  nodes: SystemNode[];
};

