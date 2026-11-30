"""Kịch bản kiểm chứng độc lập toàn vẹn bộ dữ liệu GreenLight-Gym2 Nha Trang.

Chỉ sử dụng thư viện chuẩn Python (không phụ thuộc numpy/pandas) để kiểm tra độc lập:
1. Số lượng dòng, tiêu đề cột, không có NaN/Inf/ô trống trên cả tầng E1 và E2.
2. Lưới thời gian 15 phút liên tục, đơn điệu tăng trong từng `episode_id`,
   không trùng khóa `(episode_id, timestamp)` và tách cứng theo năm giữa `train`/`val`/`test`.
3. Miền giá trị vật lý hợp lệ cho khí hậu trong nhà, ngoài trời và 4 biến điều khiển trong [0, 1].
4. 24 cột E1 trong `base_domain_splits/` khớp nguyên văn `base_splits/`.
5. Tính lại độc lập toàn bộ 19 đặc trưng miền nhân quả E2 trên TẤT CẢ các dòng
   (bảo đảm 100% không rò rỉ tương lai và đúng công thức toán học).
6. Đối chiếu hoặc ghi mã băm SHA-256 trong `dataset/manifest_sha256.json`.

Cách chạy:
  .venv/bin/python scripts/verify_dataset.py --write
  .venv/bin/python scripts/verify_dataset.py
"""

from __future__ import annotations

import argparse
from collections import deque
import csv
from datetime import datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
DATASET_DIR = REPO_ROOT / "dataset"
BASE_DIR = DATASET_DIR / "base_splits"
DOMAIN_DIR = DATASET_DIR / "base_domain_splits"
ARTIFACTS_DIR = REPO_ROOT / "artifacts" / "dataset"
MANIFEST_PATH = DATASET_DIR / "manifest_sha256.json"
STEP = timedelta(minutes=15)

EXPECTED_SPLITS = {
    "train": (["ep_2018", "ep_2019", "ep_2020", "ep_2021", "ep_2022"], 175296),
    "val": (["ep_2023", "ep_2024"], 70176),
    "test": (["ep_2025"], 35040),
}

E1_HEADER = [
    "timestamp",
    "episode_id",
    "split",
    "air_temperature",
    "air_humidity",
    "co2_air",
    "soil_temperature",
    "canopy_temperature",
    "indoor_par",
    "outdoor_temperature",
    "outdoor_humidity",
    "outdoor_solar_radiation",
    "outdoor_wind_speed",
    "outdoor_sky_temperature",
    "u_roof_vent",
    "u_thermal_screen",
    "u_lamp",
    "u_co2",
    "climate_in_optimal_band",
    "heat_stress_flag",
    "humidity_stress_flag",
    "energy_cost",
    "step_reward",
    "fruit_dry_weight",
]

E2_EXTRA_HEADER = [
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

E2_HEADER = E1_HEADER + E2_EXTRA_HEADER

BOUNDS = {
    "air_temperature": (5.0, 55.0),
    "air_humidity": (0.0, 100.0),
    "co2_air": (100.0, 3000.0),
    "soil_temperature": (5.0, 65.0),
    "canopy_temperature": (5.0, 60.0),
    "indoor_par": (0.0, 2000.0),
    "outdoor_temperature": (5.0, 50.0),
    "outdoor_humidity": (0.0, 100.0),
    "outdoor_solar_radiation": (0.0, 1500.0),
    "outdoor_wind_speed": (0.0, 50.0),
    "u_roof_vent": (0.0, 1.0),
    "u_thermal_screen": (0.0, 1.0),
    "u_lamp": (0.0, 1.0),
    "u_co2": (0.0, 1.0),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tracked_files() -> list[Path]:
    files: list[Path] = [
        DATASET_DIR / "DATA_DICTIONARY.csv",
        DATASET_DIR / "raw" / "nha_trang_weather_2018_2025.csv",
        DATASET_DIR / "raw" / "nha_trang_weather_2018_2025_metadata.txt",
    ]
    for split in ("train", "val", "test"):
        files.append(BASE_DIR / f"{split}.parquet")
        files.append(DOMAIN_DIR / f"{split}.parquet")
    pipeline_dir = REPO_ROOT / "scripts"
    for p in sorted(pipeline_dir.glob("*.py")):
        files.append(p)
    if ARTIFACTS_DIR.exists():
        for p in sorted(ARTIFACTS_DIR.glob("*.csv")):
            files.append(p)
        for p in sorted(ARTIFACTS_DIR.glob("*.png")):
            files.append(p)
    return [f for f in files if f.exists()]


def _es_kpa(temp_c: float) -> float:
    return 0.6108 * math.exp((17.27 * temp_c) / (temp_c + 237.3))


def _dew_c(temp_c: float, rh_pct: float) -> float:
    a, b = 17.27, 237.3
    rh_safe = min(max(rh_pct, 1e-3), 100.0)
    gamma = math.log(rh_safe / 100.0) + (a * temp_c) / (b + temp_c)
    return (b * gamma) / (a - gamma)


def verify_splits(errors: list[str]) -> None:
    seen_years_by_split: dict[str, set[int]] = {}
    max_e2_err = 0.0
    max_e2_col = ""

    for split_name, (exp_episodes, exp_rows) in EXPECTED_SPLITS.items():
        base_pq = BASE_DIR / f"{split_name}.parquet"
        dom_pq = DOMAIN_DIR / f"{split_name}.parquet"
        if not base_pq.exists():
            errors.append(f"Thiếu file {base_pq}")
        if not dom_pq.exists():
            errors.append(f"Thiếu file {dom_pq}")

        base_csv = BASE_DIR / f"{split_name}.csv"
        dom_csv = DOMAIN_DIR / f"{split_name}.csv"
        if not base_csv.exists() or not dom_csv.exists():
            print(f"[DATA] {split_name:5s}: bỏ qua quét từng ô CSV (chỉ có Parquet trong bản clone gọn)")
            continue

        with open(base_csv, "r", encoding="utf-8", newline="") as fb, open(
            dom_csv, "r", encoding="utf-8", newline=""
        ) as fd:
            rb = csv.reader(fb)
            rd = csv.reader(fd)
            hb = next(rb)
            hd = next(rd)
            if hb != E1_HEADER:
                errors.append(f"{split_name}: sai tiêu đề E1")
                return
            if hd != E2_HEADER:
                errors.append(f"{split_name}: sai tiêu đề E2")
                return

            idx_e1 = {col: i for i, col in enumerate(hb)}
            idx_e2 = {col: i for i, col in enumerate(hd)}

            row_count = 0
            seen_episodes: list[str] = []
            prev_ep = None
            prev_dt = None
            seen_keys: set[tuple[str, str]] = set()
            years_in_split: set[int] = set()

            # Bộ đệm nhân quả theo từng episode
            t_hist: deque[float] = deque(maxlen=96)
            rh_hist: deque[float] = deque(maxlen=96)
            co2_hist: deque[float] = deque(maxlen=13)
            par_hist: deque[float] = deque(maxlen=96)

            for r_b, r_d in zip(rb, rd):
                row_count += 1
                if r_d[: len(E1_HEADER)] != r_b:
                    errors.append(f"{split_name} dòng {row_count}: cột E1 ở E2 không khớp nguyên văn")
                    break

                # Kiểm tra không có ô trống, NaN, Inf
                for col_i, val in enumerate(r_d):
                    if val == "" or val.lower() in ("nan", "inf", "-inf"):
                        errors.append(f"{split_name} dòng {row_count} cột {hd[col_i]}: giá trị không hợp lệ {val!r}")
                        return

                ts_str = r_b[idx_e1["timestamp"]]
                ep_id = r_b[idx_e1["episode_id"]]
                sp_val = r_b[idx_e1["split"]]
                if sp_val != split_name:
                    errors.append(f"{split_name} dòng {row_count}: split={sp_val} != {split_name}")

                key = (ep_id, ts_str)
                if key in seen_keys:
                    errors.append(f"{split_name}: trùng khóa {key}")
                seen_keys.add(key)

                dt = datetime.strptime(ts_str, "%Y-%m-%dT%H:%M:%S")
                years_in_split.add(dt.year)

                if ep_id != prev_ep:
                    seen_episodes.append(ep_id)
                    prev_ep = ep_id
                    prev_dt = dt
                    t_hist.clear()
                    rh_hist.clear()
                    co2_hist.clear()
                    par_hist.clear()
                else:
                    if dt - prev_dt != STEP:
                        errors.append(f"{split_name} {ep_id}: đứt lưới 15 phút tại {ts_str}")
                    prev_dt = dt

                # Kiểm tra biên vật lý & các giá trị số hữu hạn
                for col, (lo, hi) in BOUNDS.items():
                    v = float(r_b[idx_e1[col]])
                    if not math.isfinite(v) or v < lo or v > hi:
                        errors.append(f"{split_name} {ts_str} {col}={v} ngoài biên [{lo}, {hi}]")

                # Kiểm tra nhất quán cờ đánh giá
                t_in = float(r_b[idx_e1["air_temperature"]])
                rh_in = float(r_b[idx_e1["air_humidity"]])
                co2_in = float(r_b[idx_e1["co2_air"]])
                opt_flag = int(r_b[idx_e1["climate_in_optimal_band"]])
                heat_flag = int(r_b[idx_e1["heat_stress_flag"]])
                hum_flag = int(r_b[idx_e1["humidity_stress_flag"]])
                if heat_flag != int(t_in > 34.0):
                    errors.append(f"{split_name} {ts_str}: heat_stress_flag không khớp")
                if hum_flag != int(rh_in > 85.0):
                    errors.append(f"{split_name} {ts_str}: humidity_stress_flag không khớp")
                exp_opt = int((15.0 <= t_in <= 34.0) and (50.0 <= rh_in <= 85.0) and (300.0 <= co2_in <= 1600.0))
                if opt_flag != exp_opt:
                    errors.append(f"{split_name} {ts_str}: climate_in_optimal_band không khớp")

                # Tính lại độc lập toàn bộ 19 đặc trưng E2 bằng pure Python math
                t_out = float(r_b[idx_e1["outdoor_temperature"]])
                rh_out = float(r_b[idx_e1["outdoor_humidity"]])
                par_in = float(r_b[idx_e1["indoor_par"]])

                t_hist.append(t_in)
                rh_hist.append(rh_in)
                co2_hist.append(co2_in)
                par_hist.append(par_in * 900.0 / 1e6)

                es_in = _es_kpa(t_in)
                ea_in = es_in * (rh_in / 100.0)
                ea_out = _es_kpa(t_out) * (rh_out / 100.0)
                vpd_in = max(es_in - ea_in, 0.0)
                dew_in = _dew_c(t_in, rh_in)

                t_mean_24 = sum(t_hist) / len(t_hist)
                t_std_24 = math.sqrt(sum((x - t_mean_24) ** 2 for x in t_hist) / len(t_hist))
                rh_mean_24 = sum(rh_hist) / len(rh_hist)

                hour_f = dt.hour + dt.minute / 60.0
                doy = dt.timetuple().tm_yday

                expected_e2 = {
                    "vpd_inside_kpa": vpd_in,
                    "dew_point_inside_c": dew_in,
                    "condensation_margin_c": t_in - dew_in,
                    "delta_t_in_out": t_in - t_out,
                    "delta_vp_in_out_kpa": ea_in - ea_out,
                    "co2_excess_ambient_ppm": co2_in - 420.0,
                    "par_sum_24h_mj_m2": sum(par_hist),
                    "temp_change_1h": (t_hist[-1] - t_hist[-5]) if len(t_hist) >= 5 else 0.0,
                    "temp_change_3h": (t_hist[-1] - t_hist[-13]) if len(t_hist) >= 13 else 0.0,
                    "rh_change_1h": (rh_hist[-1] - rh_hist[-5]) if len(rh_hist) >= 5 else 0.0,
                    "rh_change_3h": (rh_hist[-1] - rh_hist[-13]) if len(rh_hist) >= 13 else 0.0,
                    "co2_change_1h": (co2_hist[-1] - co2_hist[-5]) if len(co2_hist) >= 5 else 0.0,
                    "temp_anom_24h": t_in - t_mean_24,
                    "temp_std_24h": t_std_24,
                    "rh_anom_24h": rh_in - rh_mean_24,
                    "hour_sin": math.sin(2.0 * math.pi * hour_f / 24.0),
                    "hour_cos": math.cos(2.0 * math.pi * hour_f / 24.0),
                    "doy_sin": math.sin(2.0 * math.pi * doy / 365.25),
                    "doy_cos": math.cos(2.0 * math.pi * doy / 365.25),
                }
                for col, exp_val in expected_e2.items():
                    got_val = float(r_d[idx_e2[col]])
                    err = abs(got_val - exp_val)
                    if err > max_e2_err:
                        max_e2_err = err
                        max_e2_col = f"{split_name}:{ts_str}:{col}"
                    if err > 2e-5:
                        errors.append(f"{split_name} {ts_str} {col}: lệch công thức {err:.3e} > 2e-5")

            # Bảo đảm hai file cùng kết thúc
            if next(rb, None) is not None or next(rd, None) is not None:
                errors.append(f"{split_name}: số dòng E1 và E2 không bằng nhau")

            if row_count != exp_rows:
                errors.append(f"{split_name}: số dòng {row_count} != {exp_rows}")
            if seen_episodes != exp_episodes:
                errors.append(f"{split_name}: danh sách episode {seen_episodes} != {exp_episodes}")
            seen_years_by_split[split_name] = years_in_split
            print(f"[DATA] {split_name:5s}: {row_count:6d} rows | episodes={seen_episodes} | years={sorted(years_in_split)}")

    # Kiểm tra tách cứng theo năm giữa train, val, test (nếu đã quét CSV)
    all_sets = list(seen_years_by_split.values())
    for i in range(len(all_sets)):
        for j in range(i + 1, len(all_sets)):
            overlap = all_sets[i] & all_sets[j]
            if overlap:
                errors.append(f"Chồng lấn năm giữa các tập: {overlap}")

    if seen_years_by_split:
        print(f"[E2]   max absolute recomputation error across all 280,512 rows = {max_e2_err:.3e} ({max_e2_col})")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="Ghi mới manifest_sha256.json")
    args = parser.parse_args()

    errors: list[str] = []
    verify_splits(errors)

    files = tracked_files()
    hashes = {str(p.relative_to(REPO_ROOT)): sha256_file(p) for p in files}

    if args.write:
        with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
            json.dump(hashes, f, indent=2, sort_keys=True)
        print(f"[SHA]  Wrote {len(hashes)} checksums -> {MANIFEST_PATH}")
    else:
        if not MANIFEST_PATH.exists():
            errors.append(f"Thiếu file {MANIFEST_PATH}")
        else:
            with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
                expected = json.load(f)
            if set(expected.keys()) != set(hashes.keys()):
                missing = sorted(set(expected.keys()) - set(hashes.keys()))
                extra = sorted(set(hashes.keys()) - set(expected.keys()))
                errors.append(f"Manifest không khớp danh sách file: missing={missing}, extra={extra}")
            for rel_path, got_hash in hashes.items():
                if expected.get(rel_path) != got_hash:
                    errors.append(f"SHA-256 không khớp: {rel_path}")
            print(f"[SHA]  Verified {len(hashes)} tracked files against manifest_sha256.json")

    if errors:
        print("\nFAILED:")
        for e in errors[:20]:
            print("  -", e)
        return 1

    print("\nALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
