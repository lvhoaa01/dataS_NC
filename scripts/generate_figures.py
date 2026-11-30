"""Tính toán thống kê mô tả và sinh 5 biểu đồ minh họa chuẩn học thuật
cho bộ dữ liệu GreenLight-Gym2 Nha Trang (E1 + E2).
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

import matplotlib.pyplot as plt
from scripts.plot_style import (
    BLUE,
    GREEN,
    INK,
    INK2,
    ORANGE,
    PURPLE,
    SKY,
    SPLIT_COLOR,
    VERMILION,
    panel,
    save,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DOMAIN_DIR = REPO_ROOT / "dataset" / "base_domain_splits"
OUT_DIR = REPO_ROOT / "artifacts" / "dataset"

STAT_COLS = [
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
    "u_roof_vent",
    "u_thermal_screen",
    "u_lamp",
    "u_co2",
    "vpd_inside_kpa",
    "dew_point_inside_c",
    "condensation_margin_c",
    "delta_t_in_out",
    "delta_vp_in_out_kpa",
    "par_sum_24h_mj_m2",
    "energy_cost",
    "step_reward",
]

ACTUATORS = ["u_roof_vent", "u_thermal_screen", "u_lamp", "u_co2"]
ACTUATOR_LABELS = {
    "u_roof_vent": "Thông gió mái (u_roof_vent)",
    "u_thermal_screen": "Màn che nắng/nhiệt (u_thermal_screen)",
    "u_lamp": "Đèn bổ sung (u_lamp)",
    "u_co2": "Châm CO2 (u_co2)",
}
ACTUATOR_COLORS = {
    "u_roof_vent": BLUE,
    "u_thermal_screen": ORANGE,
    "u_lamp": PURPLE,
    "u_co2": GREEN,
}


def load_all() -> pd.DataFrame:
    dfs = []
    for sp in ("train", "val", "test"):
        df = pd.read_parquet(DOMAIN_DIR / f"{sp}.parquet")
        dfs.append(df)
    full = pd.concat(dfs, ignore_index=True)
    full["dt"] = pd.to_datetime(full["timestamp"])
    full["month"] = full["dt"].dt.month
    full["hour"] = full["dt"].dt.hour + full["dt"].dt.minute / 60.0
    return full


def write_summary_csvs(df: pd.DataFrame) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. split_summary.csv
    split_rows = []
    for sp_name, grp in [("all", df)] + [(s, df[df["split"] == s]) for s in ("train", "val", "test")]:
        split_rows.append(
            {
                "split": sp_name,
                "rows": len(grp),
                "episodes": grp["episode_id"].nunique(),
                "start_timestamp": grp["timestamp"].iloc[0],
                "end_timestamp": grp["timestamp"].iloc[-1],
                "optimal_band_pct": round(grp["climate_in_optimal_band"].mean() * 100.0, 2),
                "heat_stress_pct": round(grp["heat_stress_flag"].mean() * 100.0, 2),
                "humidity_stress_pct": round(grp["humidity_stress_flag"].mean() * 100.0, 2),
                "mean_energy_cost_eur": round(grp["energy_cost"].mean(), 6),
                "mean_step_reward": round(grp["step_reward"].mean(), 4),
            }
        )
    pd.DataFrame(split_rows).to_csv(OUT_DIR / "split_summary.csv", index=False)

    # 2. feature_stats.csv
    stat_rows = []
    for sp_name, grp in [("all", df)] + [(s, df[df["split"] == s]) for s in ("train", "val", "test")]:
        for col in STAT_COLS:
            s = grp[col].to_numpy(dtype=np.float64)
            stat_rows.append(
                {
                    "split": sp_name,
                    "column": col,
                    "mean": round(float(np.mean(s)), 4),
                    "std": round(float(np.std(s, ddof=0)), 4),
                    "min": round(float(np.min(s)), 4),
                    "p05": round(float(np.percentile(s, 5)), 4),
                    "median": round(float(np.median(s)), 4),
                    "p95": round(float(np.percentile(s, 95)), 4),
                    "max": round(float(np.max(s)), 4),
                }
            )
    pd.DataFrame(stat_rows).to_csv(OUT_DIR / "feature_stats.csv", index=False)

    # 3. monthly_summary.csv
    monthly = (
        df.groupby("month", as_index=False)
        .agg(
            outdoor_temp_mean=("outdoor_temperature", "mean"),
            outdoor_temp_p05=("outdoor_temperature", lambda x: np.percentile(x, 5)),
            outdoor_temp_p95=("outdoor_temperature", lambda x: np.percentile(x, 95)),
            outdoor_rh_mean=("outdoor_humidity", "mean"),
            outdoor_rad_mean=("outdoor_solar_radiation", "mean"),
            air_temp_mean=("air_temperature", "mean"),
            air_rh_mean=("air_humidity", "mean"),
            co2_air_mean=("co2_air", "mean"),
            vpd_inside_mean=("vpd_inside_kpa", "mean"),
            optimal_band_pct=("climate_in_optimal_band", lambda x: x.mean() * 100.0),
            u_roof_vent_mean=("u_roof_vent", "mean"),
            u_thermal_screen_mean=("u_thermal_screen", "mean"),
            u_lamp_mean=("u_lamp", "mean"),
            u_co2_mean=("u_co2", "mean"),
        )
        .round(4)
    )
    monthly.to_csv(OUT_DIR / "monthly_summary.csv", index=False)

    # 4. actuator_summary.csv
    act_rows = []
    day_mask = (df["hour"] >= 6.0) & (df["hour"] < 18.0)
    for sp_name, grp, dmask in [("all", df, day_mask)] + [
        (s, df[df["split"] == s], day_mask[df["split"] == s]) for s in ("train", "val", "test")
    ]:
        for act in ACTUATORS:
            v = grp[act].to_numpy(dtype=np.float64)
            vd = grp.loc[dmask, act].to_numpy(dtype=np.float64)
            vn = grp.loc[~dmask, act].to_numpy(dtype=np.float64)
            act_rows.append(
                {
                    "split": sp_name,
                    "actuator": act,
                    "mean_duty": round(float(np.mean(v)), 4),
                    "active_gt_005_pct": round(float(np.mean(v > 0.05) * 100.0), 2),
                    "active_gt_050_pct": round(float(np.mean(v > 0.50) * 100.0), 2),
                    "day_mean_duty": round(float(np.mean(vd)), 4),
                    "night_mean_duty": round(float(np.mean(vn)), 4),
                }
            )
    pd.DataFrame(act_rows).to_csv(OUT_DIR / "actuator_summary.csv", index=False)


def fig_01_weather(df: pd.DataFrame) -> None:
    m = pd.read_csv(OUT_DIR / "monthly_summary.csv")
    months = m["month"].to_numpy()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 3.6))

    ax1.fill_between(months, m["outdoor_temp_p05"], m["outdoor_temp_p95"], color=SKY, alpha=0.28, label="Khoảng P5–P95")
    ax1.plot(months, m["outdoor_temp_mean"], color=BLUE, marker="o", markersize=4, label="Nhiệt độ ngoài trời TB")
    ax1.plot(months, m["air_temp_mean"], color=VERMILION, linestyle="--", marker="s", markersize=3.5, label="Nhiệt độ trong nhà TB")
    ax1.set_xticks(months)
    ax1.set_xlabel("Tháng trong năm")
    ax1.set_ylabel("Nhiệt độ (°C)")
    ax1.set_ylim(20.0, 34.5)
    ax1.legend(loc="lower right")
    panel(ax1, "a", "Chế độ nhiệt theo tháng tại Nha Trang (2018–2025)")

    ax2_r = ax2.twinx()
    ax2_r.spines["top"].set_visible(False)
    l1 = ax2.plot(months, m["outdoor_rad_mean"], color=ORANGE, marker="o", markersize=4, label="Bức xạ ngắn TB (W/m²)")
    l2 = ax2_r.plot(months, m["outdoor_rh_mean"], color=GREEN, linestyle="--", marker="^", markersize=4, label="Độ ẩm ngoài trời TB (%)")
    ax2.set_xticks(months)
    ax2.set_xlabel("Tháng trong năm")
    ax2.set_ylabel("Bức xạ mặt trời (W/m²)")
    ax2_r.set_ylabel("Độ ẩm tương đối (%)")
    ax2_r.set_ylim(60, 95)
    lines = l1 + l2
    labels = [l.get_label() for l in lines]
    ax2.legend(lines, labels, loc="upper right")
    panel(ax2, "b", "Bức xạ mặt trời và độ ẩm ngoài trời theo tháng")

    fig.tight_layout()
    save(fig, OUT_DIR / "fig_01_weather_nhatrang_seasonal.png")


def fig_02_trajectories(df: pd.DataFrame) -> None:
    hot = df[(df["timestamp"] >= "2024-06-10T00:00:00") & (df["timestamp"] < "2024-06-17T00:00:00")].copy()
    cool = df[(df["timestamp"] >= "2024-11-18T00:00:00") & (df["timestamp"] < "2024-11-25T00:00:00")].copy()

    fig, axes = plt.subplots(4, 2, figsize=(10.5, 8.5), sharex="col")
    cases = [(hot, "Mùa khô nóng (10–16/06/2024)"), (cool, "Mùa mưa mát (18–24/11/2024)")]
    letters = [("a", "b"), ("c", "d"), ("e", "f"), ("g", "h")]

    for col_i, (sub, title_suffix) in enumerate(cases):
        x_days = np.arange(len(sub)) / 96.0
        # Row 0: Temperature
        ax = axes[0, col_i]
        ax.axhspan(15.0, 34.0, color=GREEN, alpha=0.08, label="Vùng tối ưu (15–34°C)")
        ax.plot(x_days, sub["air_temperature"], color=VERMILION, label="Trong nhà (tAir)")
        ax.plot(x_days, sub["outdoor_temperature"], color=BLUE, linestyle="--", linewidth=1.0, label="Ngoài trời (tOut)")
        ax.set_ylabel("Nhiệt độ (°C)")
        ax.set_ylim(18, 48.5)
        if col_i == 0:
            ax.legend(loc="upper right", ncol=3, fontsize=7.2)
        panel(ax, letters[0][col_i], f"Nhiệt độ — {title_suffix}")

        # Row 1: Humidity & VPD
        ax = axes[1, col_i]
        ax_r = ax.twinx()
        ax_r.spines["top"].set_visible(False)
        l1 = ax.plot(x_days, sub["air_humidity"], color=BLUE, label="RH trong nhà (%)")
        l2 = ax.plot(x_days, sub["outdoor_humidity"], color=SKY, linestyle=":", linewidth=1.0, label="RH ngoài trời (%)")
        l3 = ax_r.plot(x_days, sub["vpd_inside_kpa"], color=ORANGE, linewidth=1.1, label="VPD (kPa)")
        ax.set_ylabel("Độ ẩm (%)")
        ax.set_ylim(20, 108)
        ax_r.set_ylabel("VPD (kPa)")
        ax_r.set_ylim(0, 6.2)
        if col_i == 0:
            ls = l1 + l2 + l3
            ax.legend(ls, [l.get_label() for l in ls], loc="upper right", ncol=3, fontsize=7.0)
        panel(ax, letters[1][col_i], "Độ ẩm tương đối và VPD trong nhà")

        # Row 2: CO2 & PAR
        ax = axes[2, col_i]
        ax_r = ax.twinx()
        ax_r.spines["top"].set_visible(False)
        l1 = ax.plot(x_days, sub["co2_air"], color=GREEN, label="CO2 (ppm)")
        l2 = ax_r.plot(x_days, sub["indoor_par"], color=ORANGE, alpha=0.85, linewidth=1.0, label="PAR trong nhà (W/m²)")
        ax.set_ylabel("CO2 (ppm)")
        ax.set_ylim(360, 880)
        ax_r.set_ylabel("PAR (W/m²)")
        ax_r.set_ylim(0, 260)
        if col_i == 0:
            ls = l1 + l2
            ax.legend(ls, [l.get_label() for l in ls], loc="upper right", ncol=2, fontsize=7.5)
        panel(ax, letters[2][col_i], "Nồng độ CO2 và bức xạ PAR")

        # Row 3: Actuators
        ax = axes[3, col_i]
        for act in ACTUATORS:
            ax.plot(x_days, sub[act], color=ACTUATOR_COLORS[act], label=act, linewidth=1.1)
        ax.set_ylabel("Mức điều khiển [0–1]")
        ax.set_xlabel("Thời gian trong tuần (ngày)")
        ax.set_ylim(-0.05, 1.30)
        ax.set_yticks([0.0, 0.25, 0.50, 0.75, 1.0])
        ax.set_xticks(np.arange(0, 8, 1))
        if col_i == 0:
            ax.legend(loc="upper right", ncol=4, fontsize=6.8)
        panel(ax, letters[3][col_i], "Tín hiệu điều khiển thiết bị ngoại vi")

    fig.tight_layout()
    save(fig, OUT_DIR / "fig_02_greenlight_7day_trajectories.png")


def fig_03_diel_profiles(df: pd.DataFrame) -> None:
    dry = df[df["month"].isin([5, 6, 7, 8])]
    wet = df[df["month"].isin([11, 12, 1])]
    vars_info = [
        ("air_temperature", "Nhiệt độ không khí (°C)", "a", "Chu kỳ ngày–đêm nhiệt độ trong nhà"),
        ("air_humidity", "Độ ẩm tương đối (%)", "b", "Chu kỳ ngày–đêm độ ẩm tương đối"),
        ("vpd_inside_kpa", "VPD trong nhà (kPa)", "c", "Chu kỳ ngày–đêm thiếu hụt áp suất hơi"),
        ("co2_air", "Nồng độ CO2 (ppm)", "d", "Chu kỳ ngày–đêm nồng độ CO2"),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(9.5, 6.2), sharex=True)
    for ax, (col, ylabel, letter, title) in zip(axes.flat, vars_info):
        for label, sub, color, ls in [
            ("Mùa khô nóng (tháng 5–8)", dry, VERMILION, "-"),
            ("Mùa mưa mát (tháng 11–1)", wet, BLUE, "--"),
        ]:
            g = sub.groupby("hour")[col]
            hrs = g.mean().index.to_numpy()
            med = g.median().to_numpy()
            q25 = g.quantile(0.25).to_numpy()
            q75 = g.quantile(0.75).to_numpy()
            ax.fill_between(hrs, q25, q75, color=color, alpha=0.16)
            ax.plot(hrs, med, color=color, linestyle=ls, label=f"{label} (trung vị & IQR)")
        ax.set_ylabel(ylabel)
        ax.set_xticks([0, 4, 8, 12, 16, 20, 24])
        if letter in ("c", "d"):
            ax.set_xlabel("Giờ trong ngày (UTC+7)")
        if letter == "a":
            ax.legend(loc="upper left", fontsize=7.5)
        panel(ax, letter, title)

    fig.tight_layout()
    save(fig, OUT_DIR / "fig_03_diel_profiles_by_season.png")


def fig_04_actuators(df: pd.DataFrame) -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.8, 3.8))
    by_hr = df.groupby("hour")[ACTUATORS].mean()
    hrs = by_hr.index.to_numpy()
    for act in ACTUATORS:
        ax1.plot(hrs, by_hr[act], color=ACTUATOR_COLORS[act], label=ACTUATOR_LABELS[act])
    ax1.set_xlabel("Giờ trong ngày (UTC+7)")
    ax1.set_ylabel("Mức điều khiển trung bình [0–1]")
    ax1.set_xticks([0, 4, 8, 12, 16, 20, 24])
    ax1.set_ylim(-0.02, 1.05)
    ax1.legend(loc="upper left", fontsize=7.5)
    panel(ax1, "a", "Biên dạng kích hoạt thiết bị theo giờ trong ngày")

    by_m = df.groupby("month")[ACTUATORS].apply(lambda g: (g > 0.05).mean() * 100.0)
    months = by_m.index.to_numpy()
    for act, marker in zip(ACTUATORS, ["o", "s", "^", "D"]):
        ax2.plot(months, by_m[act], color=ACTUATOR_COLORS[act], marker=marker, markersize=3.8, label=act)
    ax2.set_xlabel("Tháng trong năm")
    ax2.set_ylabel("Tỉ lệ thời gian kích hoạt (> 0.05) (%)")
    ax2.set_xticks(months)
    ax2.set_ylim(-2, 105)
    ax2.legend(loc="center right", fontsize=7.5)
    panel(ax2, "b", "Tỉ lệ kích hoạt thiết bị theo 12 tháng")

    fig.tight_layout()
    save(fig, OUT_DIR / "fig_04_actuator_behavior_analysis.png")


def fig_05_splits_and_corr(df: pd.DataFrame) -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.2, 4.0), gridspec_kw={"width_ratios": [1.05, 1.15]})

    # (a) Phân phối các biến chuẩn hóa hoặc boxplot theo split cho 4 biến chính (dạng z-score trên train để đặt chung 1 trục)
    key_vars = ["air_temperature", "air_humidity", "co2_air", "vpd_inside_kpa"]
    var_names = ["T_air", "RH_air", "CO2", "VPD"]
    train_df = df[df["split"] == "train"]
    means = {v: train_df[v].mean() for v in key_vars}
    stds = {v: train_df[v].std(ddof=0) for v in key_vars}

    positions = np.arange(len(key_vars))
    width = 0.24
    for offset, sp_name, label in [
        (-width, "train", "Train (2018–2022)"),
        (0.0, "val", "Val (2023–2024)"),
        (width, "test", "Test (2025)"),
    ]:
        sub = df[df["split"] == sp_name]
        data = [((sub[v] - means[v]) / stds[v]).to_numpy() for v in key_vars]
        bp = ax1.boxplot(
            data,
            positions=positions + offset,
            widths=width * 0.85,
            patch_artist=True,
            showfliers=False,
            medianprops={"color": INK, "linewidth": 1.1},
        )
        for patch in bp["boxes"]:
            patch.set_facecolor(SPLIT_COLOR[sp_name])
            patch.set_alpha(0.72)
        ax1.plot([], [], color=SPLIT_COLOR[sp_name], linewidth=6, alpha=0.72, label=label)

    ax1.axhline(0.0, color=INK2, linestyle=":", linewidth=0.8)
    ax1.set_xticks(positions)
    ax1.set_xticklabels(var_names)
    ax1.set_ylabel("Giá trị chuẩn hóa theo tập Train (z-score)")
    ax1.legend(loc="upper right", fontsize=7.5)
    panel(ax1, "a", "So sánh phân phối biến chính giữa Train / Val / Test")

    # (b) Ma trận tương quan giữa đặc trưng E2 và trạng thái / hành động trên Train
    corr_cols = [
        "air_temperature",
        "air_humidity",
        "vpd_inside_kpa",
        "condensation_margin_c",
        "delta_t_in_out",
        "par_sum_24h_mj_m2",
        "u_roof_vent",
        "u_thermal_screen",
        "u_lamp",
        "u_co2",
    ]
    short_labels = ["T_air", "RH", "VPD", "T_dew_m", "dT_io", "PAR24h", "uVent", "uThScr", "uLamp", "uCO2"]
    corr = train_df[corr_cols].corr().to_numpy()
    im = ax2.imshow(corr, cmap="RdBu_r", vmin=-1.0, vmax=1.0, aspect="auto")
    ax2.set_xticks(np.arange(len(short_labels)))
    ax2.set_yticks(np.arange(len(short_labels)))
    ax2.set_xticklabels(short_labels, rotation=40, ha="right", fontsize=7.2)
    ax2.set_yticklabels(short_labels, fontsize=7.2)
    ax2.grid(False)
    for i in range(len(short_labels)):
        for j in range(len(short_labels)):
            val = corr[i, j]
            txt_color = "white" if abs(val) > 0.55 else INK
            ax2.text(j, i, f"{val:.2f}", ha="center", va="center", fontsize=6.0, color=txt_color)
    cbar = fig.colorbar(im, ax=ax2, fraction=0.046, pad=0.04)
    cbar.ax.tick_params(labelsize=7)
    panel(ax2, "b", "Tương quan Pearson đặc trưng E2, trạng thái và thiết bị (Train)")

    fig.tight_layout()
    save(fig, OUT_DIR / "fig_05_split_consistency_and_domain_corr.png")


def main() -> None:
    df = load_all()
    write_summary_csvs(df)
    fig_01_weather(df)
    fig_02_trajectories(df)
    fig_03_diel_profiles(df)
    fig_04_actuators(df)
    fig_05_splits_and_corr(df)
    print(f"Generated CSVs and 5 figures in {OUT_DIR}")


if __name__ == "__main__":
    main()
