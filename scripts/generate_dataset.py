"""Sinh bộ dữ liệu E1 (base_splits/) từ GreenLight-Gym2 trên thời tiết Nha Trang 2018-2025.

- Mỗi năm dương lịch chạy 1 episode độc lập (có 3 ngày warm-up trên ngày đầu năm, loại bỏ trước khi ghi)
  để bảo đảm 100% không rò rỉ xuyên biên tập train / val / test.
- Chia tập cứng theo năm:
    train: 2018-2022
    val:   2023-2024
    test:  2025
- Sử dụng song song đa tiến trình theo từng năm và bộ tích phân lai CVODES + SciPy BDF dự phòng.
"""

from __future__ import annotations

import calendar
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
import time
import yaml

import numpy as np
import pandas as pd

from gl_gym.environments.greenlight_env import GreenLightEnv
from gl_gym.components.weather import WeatherRepository
from gl_gym.environments.utils import co2dens2ppm, vaporPres2rh

from scripts.controller import TropicalGreenhouseController, compute_indoor_par_w_m2
from scripts.integrator import HybridGreenLightIntegrator, init_tropical_state
from scripts.weather_adapter import LOCATION_NAME, WEATHER_OUT_DIR, load_nha_trang_weather

REPO_ROOT = Path(__file__).resolve().parent.parent
ENV_CFG_PATH = (
    REPO_ROOT
    / "external"
    / "GreenLight-Gym2"
    / "gl_gym"
    / "configs"
    / "envs"
    / "GreenLightEnv.yml"
)
BASE_SPLITS_DIR = REPO_ROOT / "dataset" / "base_splits"

SPLIT_YEARS = {
    "train": [2018, 2019, 2020, 2021, 2022],
    "val": [2023, 2024],
    "test": [2025],
}

WARMUP_DAYS = 3

E1_COLUMNS = [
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


def _year_split(year: int) -> str:
    for split_name, yrs in SPLIT_YEARS.items():
        if year in yrs:
            return split_name
    raise ValueError(f"Năm {year} không nằm trong cấu hình chia tập.")


def simulate_year(year: int) -> tuple[int, pd.DataFrame, dict]:
    """Mô phỏng trọn 1 năm dương lịch tại Nha Trang ở lưới 15 phút."""
    t0 = time.perf_counter()
    with open(ENV_CFG_PATH, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)["GreenLightEnv"]

    days_in_year = 366 if calendar.isleap(year) else 365
    steps_per_day = 96
    warmup_steps = WARMUP_DAYS * steps_per_day
    recorded_steps = days_in_year * steps_per_day
    total_days = days_in_year + WARMUP_DAYS

    env = GreenLightEnv(
        num_params=cfg["num_params"],
        nx=cfg["nx"],
        nu=cfg["nu"],
        nd=cfg["nd"],
        dt=cfg["dt"],
        u_min=cfg["u_min"],
        u_max=cfg["u_max"],
        delta_u_max=cfg["delta_u_max"],
        season_length=total_days,
        pred_horizon=0,
        observation_modules=cfg["observation_modules"],
        constraints=cfg["constraints"],
        reward_fn=cfg["reward_fn"],
        reward_kwargs=cfg["reward_kwargs"],
        weather_scenario_sampler="fixed",
        weather_scenario_sampler_kwargs={
            "location": LOCATION_NAME,
            "growth_year": year,
            "start_day": 0,
        },
        weather_repository=WeatherRepository(
            weather_data_dir=WEATHER_OUT_DIR,
            load_weather_data_fn=lambda **kw: load_nha_trang_weather(**kw, warmup_days=WARMUP_DAYS),
        ),
        normalize_actions=False,
    )
    integrator = HybridGreenLightIntegrator(
        nx=cfg["nx"], nu=cfg["nu"], nd=cfg["nd"], n_params=cfg["num_params"], dt=float(cfg["dt"])
    )
    env.F = integrator
    ctrl = TropicalGreenhouseController()

    env.reset(seed=202600 + year)
    env.x = init_tropical_state(env.weather_data[0])
    env.x_prev = env.x.copy()

    split_name = _year_split(year)
    episode_id = f"ep_{year}"
    start_dt = datetime(year, 1, 1, 0, 0, 0)
    step_delta = timedelta(minutes=15)

    records: list[dict] = []
    solver_fails = 0

    for step_idx in range(warmup_steps + recorded_steps):
        d_row = env.weather_data[env.timestep]
        u_act = ctrl.predict(env.x, d_row, env.hour_of_day)

        if step_idx >= warmup_steps:
            rec_idx = step_idx - warmup_steps
            ts = (start_dt + rec_idx * step_delta).strftime("%Y-%m-%dT%H:%M:%S")

            t_air = float(env.x[2])
            rh_air = float(vaporPres2rh(t_air, float(env.x[15])))
            co2_ppm = float(co2dens2ppm(t_air, float(env.x[0]) * 1e-6))
            t_soil = float(env.x[10])
            t_can = float(env.x[4])
            par_in = compute_indoor_par_w_m2(
                float(u_act[2]), float(u_act[4]), float(u_act[5]), float(d_row[0]), env.p
            )
            fruit_dm = float(env.x[25])

            t_out = float(d_row[1])
            rh_out = float(vaporPres2rh(t_out, float(d_row[2])))
            i_glob = float(d_row[0])
            wind = float(d_row[4])
            t_sky = float(d_row[5])

            heat_flag = int(t_air > 34.0)
            hum_flag = int(rh_air > 85.0)
            opt_flag = int((15.0 <= t_air <= 34.0) and (50.0 <= rh_air <= 85.0) and (300.0 <= co2_ppm <= 1600.0))

        _obs, reward, terminated, truncated, info = env.step(u_act)
        if info.get("solver_failed", False):
            solver_fails += 1

        if step_idx >= warmup_steps:
            records.append(
                {
                    "timestamp": ts,
                    "episode_id": episode_id,
                    "split": split_name,
                    "air_temperature": round(t_air, 6),
                    "air_humidity": round(rh_air, 6),
                    "co2_air": round(co2_ppm, 6),
                    "soil_temperature": round(t_soil, 6),
                    "canopy_temperature": round(t_can, 6),
                    "indoor_par": round(par_in, 6),
                    "outdoor_temperature": round(t_out, 6),
                    "outdoor_humidity": round(rh_out, 6),
                    "outdoor_solar_radiation": round(i_glob, 6),
                    "outdoor_wind_speed": round(wind, 6),
                    "outdoor_sky_temperature": round(t_sky, 6),
                    "u_roof_vent": round(float(u_act[3]), 6),
                    "u_thermal_screen": round(float(u_act[2]), 6),
                    "u_lamp": round(float(u_act[4]), 6),
                    "u_co2": round(float(u_act[1]), 6),
                    "climate_in_optimal_band": opt_flag,
                    "heat_stress_flag": heat_flag,
                    "humidity_stress_flag": hum_flag,
                    "energy_cost": round(float(info["variable_costs"]), 8),
                    "step_reward": round(float(reward), 8),
                    "fruit_dry_weight": round(fruit_dm, 6),
                }
            )

        if terminated or truncated:
            break

    env.close()
    if solver_fails > 0:
        raise RuntimeError(f"Năm {year} có {solver_fails} bước lỗi bộ giải ODE.")
    if len(records) != recorded_steps:
        raise RuntimeError(f"Năm {year} thiếu số dòng: {len(records)} != {recorded_steps}")

    df = pd.DataFrame(records, columns=E1_COLUMNS)
    meta = {
        "year": year,
        "split": split_name,
        "rows": len(df),
        "bdf_fallbacks": integrator.fallback_count,
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }
    return year, df, meta


def generate_all_splits(max_workers: int = 4) -> None:
    BASE_SPLITS_DIR.mkdir(parents=True, exist_ok=True)
    all_years = [y for yrs in SPLIT_YEARS.values() for y in yrs]

    t_start = time.perf_counter()
    results: dict[int, pd.DataFrame] = {}
    with ProcessPoolExecutor(max_workers=max_workers) as pool:
        for yr, df, meta in pool.map(simulate_year, all_years):
            results[yr] = df
            print(
                f"[Year {yr} | {meta['split']}] rows={meta['rows']}, "
                f"bdf_fallbacks={meta['bdf_fallbacks']}, elapsed={meta['elapsed_s']}s",
                flush=True,
            )

    for split_name, yrs in SPLIT_YEARS.items():
        split_df = pd.concat([results[y] for y in yrs], ignore_index=True)
        csv_path = BASE_SPLITS_DIR / f"{split_name}.csv"
        pq_path = BASE_SPLITS_DIR / f"{split_name}.parquet"
        split_df.to_csv(csv_path, index=False)
        split_df.to_parquet(pq_path, index=False)
        print(f"Saved {split_name}: {len(split_df)} rows -> {csv_path} & {pq_path}", flush=True)

    print(f"Done all 8 years in {time.perf_counter() - t_start:.2f}s", flush=True)


if __name__ == "__main__":
    generate_all_splits(max_workers=4)
