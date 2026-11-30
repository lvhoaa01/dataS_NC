"""Tính 19 đặc trưng miền vật lý nhà kính nhân quả 100% (tầng E2 -> base_domain_splits/).

Mọi đặc trưng tại mốc t trong một `episode_id` chỉ sử dụng dữ liệu tại các mốc <= t,
bảo đảm tương thích tuyệt đối giữa huấn luyện ngoại tuyến và suy luận thời gian thực.
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
BASE_SPLITS_DIR = REPO_ROOT / "dataset" / "base_splits"
DOMAIN_SPLITS_DIR = REPO_ROOT / "dataset" / "base_domain_splits"
DATA_DICTIONARY_PATH = REPO_ROOT / "dataset" / "DATA_DICTIONARY.csv"

CO2_AMBIENT_PPM = 420.0

E2_COLUMNS = [
    "vpd_inside_kpa",
    "dew_point_inside_c",
    "condensation_margin_c",
    "delta_t_in_out",
    "delta_vp_in_out_kpa",
    "co2_excess_ambient_ppm",
    "par_sum_24h_mj_m2",
    "temp_change_1h",
    "temp_change_3h",
    "rh_change_1h",
    "rh_change_3h",
    "co2_change_1h",
    "temp_anom_24h",
    "temp_std_24h",
    "rh_anom_24h",
    "hour_sin",
    "hour_cos",
    "doy_sin",
    "doy_cos",
]


def _saturation_vapor_pressure_kpa(temp_c: np.ndarray) -> np.ndarray:
    """Áp suất hơi bão hòa FAO-56 [kPa]."""
    return 0.6108 * np.exp((17.27 * temp_c) / (temp_c + 237.3))


def _dew_point_magnus_c(temp_c: np.ndarray, rh_pct: np.ndarray) -> np.ndarray:
    """Điểm sương Magnus-Tetens [degC]."""
    a = 17.27
    b = 237.3
    rh_safe = np.clip(rh_pct, 1e-3, 100.0)
    gamma = np.log(rh_safe / 100.0) + (a * temp_c) / (b + temp_c)
    return (b * gamma) / (a - gamma)


def _causal_diff(series: pd.Series, lag: int) -> np.ndarray:
    """Sai phân nhân quả với mốc t - lag; điền 0.0 cho các mốc đầu chuỗi."""
    diff = series - series.shift(lag)
    return diff.fillna(0.0).to_numpy(dtype=np.float64)


def add_causal_domain_features(df: pd.DataFrame) -> pd.DataFrame:
    """Bổ sung 19 đặc trưng miền nhân quả theo từng episode_id."""
    out = df.copy()
    t_in = out["air_temperature"].to_numpy(dtype=np.float64)
    rh_in = out["air_humidity"].to_numpy(dtype=np.float64)
    t_out = out["outdoor_temperature"].to_numpy(dtype=np.float64)
    rh_out = out["outdoor_humidity"].to_numpy(dtype=np.float64)
    co2_in = out["co2_air"].to_numpy(dtype=np.float64)

    es_in = _saturation_vapor_pressure_kpa(t_in)
    ea_in = es_in * (rh_in / 100.0)
    es_out = _saturation_vapor_pressure_kpa(t_out)
    ea_out = es_out * (rh_out / 100.0)

    vpd_in = np.maximum(es_in - ea_in, 0.0)
    dew_in = _dew_point_magnus_c(t_in, rh_in)
    cond_margin = t_in - dew_in

    out["vpd_inside_kpa"] = np.round(vpd_in, 6)
    out["dew_point_inside_c"] = np.round(dew_in, 6)
    out["condensation_margin_c"] = np.round(cond_margin, 6)
    out["delta_t_in_out"] = np.round(t_in - t_out, 6)
    out["delta_vp_in_out_kpa"] = np.round(ea_in - ea_out, 6)
    out["co2_excess_ambient_ppm"] = np.round(co2_in - CO2_AMBIENT_PPM, 6)

    # Các đặc trưng chuỗi thời gian tính độc lập trong từng episode_id (100% nhân quả, chỉ nhìn <= t)
    par_sum_parts = []
    tc1_parts, tc3_parts, rc1_parts, rc3_parts, cc1_parts = [], [], [], [], []
    ta24_parts, ts24_parts, ra24_parts = [], [], []

    for _ep_id, grp in out.groupby("episode_id", sort=False):
        par_mj = grp["indoor_par"] * (900.0 / 1e6)
        par_sum = par_mj.rolling(window=96, min_periods=1).sum()
        par_sum_parts.append(par_sum)

        tc1_parts.append(pd.Series(_causal_diff(grp["air_temperature"], 4), index=grp.index))
        tc3_parts.append(pd.Series(_causal_diff(grp["air_temperature"], 12), index=grp.index))
        rc1_parts.append(pd.Series(_causal_diff(grp["air_humidity"], 4), index=grp.index))
        rc3_parts.append(pd.Series(_causal_diff(grp["air_humidity"], 12), index=grp.index))
        cc1_parts.append(pd.Series(_causal_diff(grp["co2_air"], 4), index=grp.index))

        t_mean_24 = grp["air_temperature"].rolling(window=96, min_periods=1).mean()
        t_std_24 = grp["air_temperature"].rolling(window=96, min_periods=1).std(ddof=0).fillna(0.0)
        rh_mean_24 = grp["air_humidity"].rolling(window=96, min_periods=1).mean()

        ta24_parts.append(grp["air_temperature"] - t_mean_24)
        ts24_parts.append(t_std_24)
        ra24_parts.append(grp["air_humidity"] - rh_mean_24)

    out["par_sum_24h_mj_m2"] = np.round(pd.concat(par_sum_parts).sort_index().to_numpy(dtype=np.float64), 6)
    out["temp_change_1h"] = np.round(pd.concat(tc1_parts).sort_index().to_numpy(dtype=np.float64), 6)
    out["temp_change_3h"] = np.round(pd.concat(tc3_parts).sort_index().to_numpy(dtype=np.float64), 6)
    out["rh_change_1h"] = np.round(pd.concat(rc1_parts).sort_index().to_numpy(dtype=np.float64), 6)
    out["rh_change_3h"] = np.round(pd.concat(rc3_parts).sort_index().to_numpy(dtype=np.float64), 6)
    out["co2_change_1h"] = np.round(pd.concat(cc1_parts).sort_index().to_numpy(dtype=np.float64), 6)
    out["temp_anom_24h"] = np.round(pd.concat(ta24_parts).sort_index().to_numpy(dtype=np.float64), 6)
    out["temp_std_24h"] = np.round(pd.concat(ts24_parts).sort_index().to_numpy(dtype=np.float64), 6)
    out["rh_anom_24h"] = np.round(pd.concat(ra24_parts).sort_index().to_numpy(dtype=np.float64), 6)

    ts = pd.to_datetime(out["timestamp"])
    hour_float = ts.dt.hour.to_numpy(dtype=np.float64) + ts.dt.minute.to_numpy(dtype=np.float64) / 60.0
    doy = ts.dt.dayofyear.to_numpy(dtype=np.float64)
    out["hour_sin"] = np.round(np.sin(2.0 * np.pi * hour_float / 24.0), 6)
    out["hour_cos"] = np.round(np.cos(2.0 * np.pi * hour_float / 24.0), 6)
    out["doy_sin"] = np.round(np.sin(2.0 * np.pi * doy / 365.25), 6)
    out["doy_cos"] = np.round(np.cos(2.0 * np.pi * doy / 365.25), 6)

    return out


def write_data_dictionary() -> None:
    rows = [
        ("timestamp", "E1", "string", "ISO-8601 (UTC+7)", "Generated", "Metadata", "Mốc thời gian lưới 15 phút tại Nha Trang."),
        ("episode_id", "E1", "string", "none", "Generated", "Metadata", "Mã quỹ đạo mô phỏng theo từng năm (ep_2018..ep_2025)."),
        ("split", "E1", "string", "none", "Generated", "Metadata", "Phân tập thời gian cứng: train (2018-2022), val (2023-2024), test (2025)."),
        ("air_temperature", "E1", "float64", "degC", "GreenLight-Gym2", "State", "Nhiệt độ không khí trong nhà kính (tAir)."),
        ("air_humidity", "E1", "float64", "percent", "GreenLight-Gym2", "State", "Độ ẩm tương đối không khí trong nhà kính (rhAir)."),
        ("co2_air", "E1", "float64", "ppm", "GreenLight-Gym2", "State", "Nồng độ CO2 trong nhà kính quy đổi từ co2Air."),
        ("soil_temperature", "E1", "float64", "degC", "GreenLight-Gym2", "State", "Nhiệt độ lớp đất mặt trong nhà kính (tSo1)."),
        ("canopy_temperature", "E1", "float64", "degC", "GreenLight-Gym2", "State", "Nhiệt độ tán cây trồng (tCan)."),
        ("indoor_par", "E1", "float64", "W/m2", "GreenLight-Gym2", "State", "Bức xạ quang hợp PAR trên tán từ mặt trời truyền qua mái và đèn."),
        ("outdoor_temperature", "E1", "float64", "degC", "Open-Meteo", "Weather", "Nhiệt độ không khí ngoài trời (tOut)."),
        ("outdoor_humidity", "E1", "float64", "percent", "Open-Meteo", "Weather", "Độ ẩm tương đối ngoài trời (rhOut)."),
        ("outdoor_solar_radiation", "E1", "float64", "W/m2", "Open-Meteo", "Weather", "Tổng bức xạ mặt trời ngoài trời (iGlob)."),
        ("outdoor_wind_speed", "E1", "float64", "m/s", "Open-Meteo", "Weather", "Tốc độ gió ngoài trời (wind)."),
        ("outdoor_sky_temperature", "E1", "float64", "degC", "Open-Meteo + Physics", "Weather", "Nhiệt độ bức xạ bầu trời ước lượng theo Berdahl-Martin (tSky)."),
        ("u_roof_vent", "E1", "float64", "fraction_0_1", "Controller", "Action", "Mức mở cửa thông gió mái (uVent) áp dụng cho bước 15 phút."),
        ("u_thermal_screen", "E1", "float64", "fraction_0_1", "Controller", "Action", "Mức đóng màn che nắng/giữ nhiệt (uThScr) áp dụng cho bước 15 phút."),
        ("u_lamp", "E1", "float64", "fraction_0_1", "Controller", "Action", "Mức công suất đèn chiếu sáng bổ sung (uLamp) áp dụng cho bước 15 phút."),
        ("u_co2", "E1", "float64", "fraction_0_1", "Controller", "Action", "Mức van châm CO2 (uCO2) áp dụng cho bước 15 phút."),
        ("climate_in_optimal_band", "E1", "int64", "bool_0_1", "GreenLight-Gym2", "Eval", "Cờ vi khí hậu đạt vùng tối ưu (15<=T<=34, 50<=RH<=85, 300<=CO2<=1600)."),
        ("heat_stress_flag", "E1", "int64", "bool_0_1", "GreenLight-Gym2", "Eval", "Cờ cảnh báo quá nhiệt (air_temperature > 34 degC)."),
        ("humidity_stress_flag", "E1", "int64", "bool_0_1", "GreenLight-Gym2", "Eval", "Cờ cảnh báo độ ẩm quá cao (air_humidity > 85%)."),
        ("energy_cost", "E1", "float64", "EUR/m2/step", "GreenLight-Gym2", "Eval", "Chi phí tài nguyên (điện đèn và CO2) trong bước 15 phút."),
        ("step_reward", "E1", "float64", "dimensionless", "GreenLight-Gym2", "Eval", "Hàm thưởng kinh tế-vi khí hậu chuẩn của GreenLightEnv."),
        ("fruit_dry_weight", "E1", "float64", "mg/m2", "GreenLight-Gym2", "Eval", "Sinh khối khô tích lũy của quả cà chua (cFruit)."),
        ("vpd_inside_kpa", "E2", "float64", "kPa", "Causal Formula", "DomainFeature", "Thiếu hụt áp suất hơi bão hòa trong nhà theo FAO-56."),
        ("dew_point_inside_c", "E2", "float64", "degC", "Causal Formula", "DomainFeature", "Nhiệt độ điểm sương trong nhà theo Magnus-Tetens."),
        ("condensation_margin_c", "E2", "float64", "degC", "Causal Formula", "DomainFeature", "Biên an toàn ngưng tụ sương T_in - T_dew_in."),
        ("delta_t_in_out", "E2", "float64", "degC", "Causal Formula", "DomainFeature", "Chênh lệch nhiệt độ trong nhà và ngoài trời."),
        ("delta_vp_in_out_kpa", "E2", "float64", "kPa", "Causal Formula", "DomainFeature", "Chênh lệch áp suất hơi riêng phần trong nhà và ngoài trời."),
        ("co2_excess_ambient_ppm", "E2", "float64", "ppm", "Causal Formula", "DomainFeature", "Độ chênh CO2 trong nhà so với nền khí quyển 420 ppm."),
        ("par_sum_24h_mj_m2", "E2", "float64", "MJ/m2", "Causal Formula", "DomainFeature", "Tích lũy bức xạ PAR trong 24 giờ gần nhất (cửa sổ trượt nhân quả 96 bước)."),
        ("temp_change_1h", "E2", "float64", "degC", "Causal Formula", "DomainFeature", "Biến thiên nhiệt độ không khí trong nhà sau 1 giờ (4 bước)."),
        ("temp_change_3h", "E2", "float64", "degC", "Causal Formula", "DomainFeature", "Biến thiên nhiệt độ không khí trong nhà sau 3 giờ (12 bước)."),
        ("rh_change_1h", "E2", "float64", "percent", "Causal Formula", "DomainFeature", "Biến thiên độ ẩm không khí trong nhà sau 1 giờ (4 bước)."),
        ("rh_change_3h", "E2", "float64", "percent", "Causal Formula", "DomainFeature", "Biến thiên độ ẩm không khí trong nhà sau 3 giờ (12 bước)."),
        ("co2_change_1h", "E2", "float64", "ppm", "Causal Formula", "DomainFeature", "Biến thiên nồng độ CO2 trong nhà sau 1 giờ (4 bước)."),
        ("temp_anom_24h", "E2", "float64", "degC", "Causal Formula", "DomainFeature", "Dị thường nhiệt độ hiện tại so với trung bình trượt 24 giờ nhân quả."),
        ("temp_std_24h", "E2", "float64", "degC", "Causal Formula", "DomainFeature", "Độ lệch chuẩn trượt 24 giờ nhân quả của nhiệt độ trong nhà."),
        ("rh_anom_24h", "E2", "float64", "percent", "Causal Formula", "DomainFeature", "Dị thường độ ẩm hiện tại so với trung bình trượt 24 giờ nhân quả."),
        ("hour_sin", "E2", "float64", "dimensionless", "Causal Formula", "DomainFeature", "Thành phần sin chu kỳ 24 giờ trong ngày."),
        ("hour_cos", "E2", "float64", "dimensionless", "Causal Formula", "DomainFeature", "Thành phần cos chu kỳ 24 giờ trong ngày."),
        ("doy_sin", "E2", "float64", "dimensionless", "Causal Formula", "DomainFeature", "Thành phần sin chu kỳ năm (365.25 ngày)."),
        ("doy_cos", "E2", "float64", "dimensionless", "Causal Formula", "DomainFeature", "Thành phần cos chu kỳ năm (365.25 ngày)."),
    ]
    dd = pd.DataFrame(rows, columns=["column", "layer", "dtype", "unit", "source", "role", "description"])
    dd.to_csv(DATA_DICTIONARY_PATH, index=False)
    print(f"Wrote data dictionary ({len(dd)} columns) -> {DATA_DICTIONARY_PATH}")


def build_all_domain_splits() -> None:
    DOMAIN_SPLITS_DIR.mkdir(parents=True, exist_ok=True)
    for split_name in ("train", "val", "test"):
        in_csv = BASE_SPLITS_DIR / f"{split_name}.csv"
        df = pd.read_csv(in_csv)
        dom_df = add_causal_domain_features(df)
        out_csv = DOMAIN_SPLITS_DIR / f"{split_name}.csv"
        out_pq = DOMAIN_SPLITS_DIR / f"{split_name}.parquet"
        dom_df.to_csv(out_csv, index=False)
        dom_df.to_parquet(out_pq, index=False)
        print(f"Saved E2 {split_name}: {dom_df.shape} -> {out_csv} & {out_pq}")
    write_data_dictionary()


if __name__ == "__main__":
    build_all_domain_splits()
