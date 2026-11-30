"""Adapter chuyển đổi dữ liệu thời tiết Open-Meteo Nha Trang (2018-2025)
sang định dạng đầu vào chuẩn của GreenLight-Gym2.
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd
from scipy.interpolate import PchipInterpolator

from gl_gym.environments.utils import (
    co2ppm2dens,
    computeisDay,
    dailLightSum,
    rh2vaporDens,
    vaporDens2pres,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW_WEATHER_CSV = REPO_ROOT / "dataset" / "raw" / "nha_trang_weather_2018_2025.csv"
WEATHER_OUT_DIR = REPO_ROOT / "dataset" / "weather_greenlight"
LOCATION_NAME = "NhaTrang"
CO2_OUTDOOR_PPM = 420.0


def compute_sky_temp_kasten_brunt(
    air_temp_c: np.ndarray,
    dew_point_c: np.ndarray,
    shortwave_w_m2: np.ndarray,
    direct_w_m2: np.ndarray,
) -> np.ndarray:
    """Ước lượng nhiệt độ bầu trời tSky [degC] nhất quán với vật lý GreenLight.

    Sử dụng độ phát xạ bầu trời quang theo Berdahl & Martin (1984) từ điểm sương
    kết hợp suy giảm mây ước lượng từ tỉ số bức xạ trực tiếp/tổng xạ vào ban ngày.
    """
    sigma = 5.67e-8
    c2k = 273.15
    t_k = air_temp_c + c2k

    # Độ phát xạ bầu trời quang Berdahl & Martin (1984) theo điểm sương
    eps_clear = np.clip(
        0.711 + 0.56 * (dew_point_c / 100.0) + 0.73 * (dew_point_c / 100.0) ** 2,
        0.55,
        0.95,
    )

    # Ước lượng độ phủ mây [0, 1] khi có bức xạ mặt trời; ban đêm dùng giá trị trung bình 0.4
    cloud_frac = np.full_like(air_temp_c, 0.4, dtype=np.float64)
    day_mask = shortwave_w_m2 > 20.0
    direct_ratio = np.zeros_like(air_temp_c, dtype=np.float64)
    direct_ratio[day_mask] = np.clip(
        direct_w_m2[day_mask] / np.maximum(shortwave_w_m2[day_mask], 1e-6),
        0.0,
        1.0,
    )
    # Trời càng quang thì direct_ratio càng cao (~0.75-0.85)
    cloud_frac[day_mask] = np.clip(1.0 - direct_ratio[day_mask] / 0.8, 0.0, 1.0)

    eps_sky = np.clip((1.0 - 0.84 * cloud_frac) * eps_clear + 0.84 * cloud_frac, 0.60, 0.99)
    ld_sky = eps_sky * sigma * (t_k ** 4)
    return (ld_sky / sigma) ** 0.25 - c2k


def build_nha_trang_weather_files(
    raw_csv: Path = RAW_WEATHER_CSV,
    out_dir: Path = WEATHER_OUT_DIR,
    location: str = LOCATION_NAME,
) -> dict[int, Path]:
    """Chuyển đổi CSV Open-Meteo 1 giờ thành các tệp 5 phút theo từng năm cho gl_gym."""
    df = pd.read_csv(raw_csv)
    df["dt"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values("dt").reset_index(drop=True)

    # Kiểm tra tính liên tục chuỗi 1 giờ gốc
    diffs = df["dt"].diff().dropna()
    if not (diffs == pd.Timedelta(hours=1)).all():
        raise ValueError("Dữ liệu Open-Meteo Nha Trang không liên tục theo lưới 1 giờ.")

    df["sky_temperature"] = compute_sky_temp_kasten_brunt(
        df["temperature_2m"].to_numpy(dtype=np.float64),
        df["dew_point_2m"].to_numpy(dtype=np.float64),
        df["shortwave_radiation"].to_numpy(dtype=np.float64),
        df["direct_radiation"].to_numpy(dtype=np.float64),
    )

    loc_dir = out_dir / location
    loc_dir.mkdir(parents=True, exist_ok=True)
    written: dict[int, Path] = {}

    years = sorted(df["dt"].dt.year.unique())
    for yr in years:
        sub = df[df["dt"].dt.year == yr].copy()
        # Lấy thêm điểm 00:00 của năm kế tiếp (nếu có) để nội suy mượt giờ cuối 23:00 -> 23:55
        next_first = df[df["dt"] == pd.Timestamp(f"{yr + 1}-01-01 00:00:00")]
        if not next_first.empty:
            sub_interp = pd.concat([sub, next_first], ignore_index=True)
        else:
            # Năm cuối 2025: lặp lại điểm 23:00 làm biên 24:00 để phủ hết 23:45
            last_row = sub.iloc[[-1]].copy()
            last_row["dt"] = last_row["dt"] + pd.Timedelta(hours=1)
            sub_interp = pd.concat([sub, last_row], ignore_index=True)

        t_orig = (sub_interp["dt"] - pd.Timestamp(f"{yr}-01-01 00:00:00")).dt.total_seconds().to_numpy()
        n_5min = len(sub) * 12  # 12 mốc 5 phút mỗi giờ -> đủ 24h * 365/366 ngày
        t_5min = np.arange(n_5min, dtype=np.float64) * 300.0

        def interp_col(col: str, low: float | None = None, high: float | None = None) -> np.ndarray:
            pchip = PchipInterpolator(t_orig, sub_interp[col].to_numpy(dtype=np.float64))
            vals = pchip(t_5min)
            if low is not None or high is not None:
                vals = np.clip(vals, low, high)
            return vals

        i_glob = interp_col("shortwave_radiation", low=0.0)
        # Chặn các giá trị bức xạ nội suy cực nhỏ ban đêm
        i_glob[i_glob < 1e-3] = 0.0
        wind = interp_col("wind_speed_10m", low=0.0)
        t_air = interp_col("temperature_2m")
        t_sky = interp_col("sky_temperature")
        rh = interp_col("relative_humidity_2m", low=0.0, high=100.0)
        t_soil_ext = interp_col("soil_temperature_0_to_7cm")

        day_num = np.floor(t_5min / 86400.0)
        out = pd.DataFrame(
            {
                "time": t_5min,
                "global radiation": i_glob,
                "wind speed": wind,
                "air temperature": t_air,
                "sky temperature": t_sky,
                "??": np.zeros(n_5min, dtype=np.float64),
                "CO2 concentration": np.full(n_5min, CO2_OUTDOOR_PPM, dtype=np.float64),
                "day number": day_num,
                "RH": rh,
                "soil_temp_ext": t_soil_ext,
            }
        )
        out_path = loc_dir / f"{yr}.csv"
        out.to_csv(out_path, index=False)
        written[int(yr)] = out_path

    return written


def load_nha_trang_weather(
    weather_data_dir: str | Path,
    location: str,
    growth_year: int,
    start_day: int,
    n_days: int,
    pred_horizon: int,
    h: float,
    nd: int,
    warmup_days: int = 0,
) -> np.ndarray:
    """Nạp dữ liệu thời tiết Nha Trang vào mảng disturbance 10 cột của GreenLight-Gym2.

    Thay thế `soilTempNl` (Hà Lan) bằng nhiệt độ đất ngoài trời thực tế tại Nha Trang
    từ cột `soil_temp_ext` của Open-Meteo ERA5.
    """
    path = Path(weather_data_dir) / location / f"{growth_year}.csv"
    raw = pd.read_csv(path)
    time = raw["time"].to_numpy(dtype=np.float64)
    dt_raw = float(np.mean(np.diff(time)))
    c = 86400.0

    # Nếu có warmup_days > 0, lặp lại ngày đầu tiên để cân bằng nhiệt độ & hơi ẩm
    # mà tuyệt đối không đọc dữ liệu từ năm trước (tránh rò rỉ xuyên biên tập train/val/test).
    if warmup_days > 0:
        day_samples = int(round(c / dt_raw))
        first_day = raw.iloc[:day_samples].copy()
        warm_blocks = []
        for w in range(warmup_days):
            blk = first_day.copy()
            blk["time"] = blk["time"] + w * c
            warm_blocks.append(blk)
        shifted_raw = raw.copy()
        shifted_raw["time"] = shifted_raw["time"] + warmup_days * c
        raw = pd.concat([*warm_blocks, shifted_raw], ignore_index=True)
        time = raw["time"].to_numpy(dtype=np.float64)

    n0 = int(round(start_day * c / dt_raw))
    ns_raw = int(round(n_days * c / dt_raw))
    np_raw = int(round(pred_horizon * c / dt_raw)) + 1

    # Đệm điểm cuối nếu cần cho biên nội suy mà không đọc sang năm sau
    needed_end = n0 + ns_raw + np_raw
    if needed_end > len(raw):
        pad_count = needed_end - len(raw)
        last_rows = pd.concat([raw.iloc[[-1]]] * pad_count, ignore_index=True)
        last_rows["time"] = raw["time"].iloc[-1] + dt_raw * np.arange(1, pad_count + 1)
        raw = pd.concat([raw, last_rows], ignore_index=True)
        time = raw["time"].to_numpy(dtype=np.float64)

    sl = slice(n0, needed_end)
    t_seg = time[sl]
    w = np.zeros((len(t_seg), nd), dtype=np.float64)
    w[:, 0] = raw["global radiation"].to_numpy(dtype=np.float64)[sl]
    w[:, 1] = raw["air temperature"].to_numpy(dtype=np.float64)[sl]
    rh_seg = raw["RH"].to_numpy(dtype=np.float64)[sl]
    vp_dens = rh2vaporDens(w[:, 1], rh_seg)
    w[:, 2] = vaporDens2pres(w[:, 1], vp_dens)
    w[:, 3] = co2ppm2dens(w[:, 1], CO2_OUTDOOR_PPM) * 1e6
    w[:, 4] = raw["wind speed"].to_numpy(dtype=np.float64)[sl]
    w[:, 5] = raw["sky temperature"].to_numpy(dtype=np.float64)[sl]
    w[:, 6] = raw["soil_temp_ext"].to_numpy(dtype=np.float64)[sl]
    w[:, 7] = dailLightSum(t_seg, w[:, 0], int(c))
    w[:, 8], w[:, 9] = computeisDay(w[:, 0], dt_raw)

    # Tái lấy mẫu đúng lưới solver h giây (mặc định 900s = 15 phút)
    total_steps = int(round((t_seg[-1] - t_seg[0]) / h)) + 1
    time_res = t_seg[0] + np.arange(total_steps, dtype=np.float64) * h
    interp = PchipInterpolator(t_seg, w)
    w_res = interp(time_res)
    w_res[:, 0] = np.maximum(w_res[:, 0], 0.0)
    w_res[:, 0][w_res[:, 0] < 1e-6] = 0.0
    w_res[:, 4] = np.maximum(w_res[:, 4], 0.0)
    w_res[:, 8] = np.clip(w_res[:, 8], 0.0, 1.0)
    w_res[:, 9] = np.clip(w_res[:, 9], 0.0, 1.0)
    return w_res


if __name__ == "__main__":
    files = build_nha_trang_weather_files()
    for yr, p in files.items():
        print(f"Year {yr}: wrote {p}")
