"""Bộ điều khiển nhà kính nhiệt đới Nha Trang cho GreenLight-Gym2
và hàm tính bức xạ PAR trong nhà nhất quán với mô hình GreenLight.
"""

from __future__ import annotations

import numpy as np
from gl_gym.environments.utils import co2dens2ppm, satVp, vaporPres2rh


def tau12(tau1: float, tau2: float, rho1_dn: float, rho2_up: float) -> float:
    return float(tau1 * tau2 / (1.0 - rho1_dn * rho2_up))


def rho_up(tau1: float, rho1_up: float, rho1_dn: float, rho2_up: float) -> float:
    return float(rho1_up + (tau1 * tau1 * rho2_up) / (1.0 - rho1_dn * rho2_up))


def rho_dn(tau2: float, rho1_dn: float, rho2_up: float, rho2_dn: float) -> float:
    return float(rho2_dn + (tau2 * tau2 * rho1_dn) / (1.0 - rho1_dn * rho2_up))


def compute_indoor_par_w_m2(
    u_th_scr: float,
    u_lamp: float,
    u_bl_scr: float,
    i_glob: float,
    p: np.ndarray,
) -> float:
    """Tính bức xạ PAR trên tán cây [W m^-2] từ mặt trời truyền qua mái và đèn bổ sung.

    Khớp công thức đại số a[39] + a[40] trong `gl_gym/models/GreenLight/aux_states.py`.
    """
    a0 = 1.0 - u_th_scr * (1.0 - float(p[80]))
    a1 = u_th_scr * float(p[77])
    a2 = tau12(float(p[69]), a0, float(p[66]), a1)
    a3 = rho_up(float(p[69]), float(p[66]), float(p[66]), a1)
    a4 = rho_dn(a0, float(p[66]), a1, a1)

    a10 = 1.0 - u_bl_scr * (1.0 - float(p[90]))
    a11 = u_bl_scr * float(p[88])
    a12 = tau12(a2, a10, a4, a11)
    a14 = rho_dn(a10, a4, a11, a11)

    tau_cov_par = tau12(a12, float(p[176]), a14, float(p[179]))
    r_par_sun = (1.0 - float(p[44])) * tau_cov_par * float(p[6]) * max(float(i_glob), 0.0)
    lamp_elec = float(p[172]) * float(u_lamp)
    r_par_lamp = float(p[174]) * lamp_elec
    return float(max(r_par_sun + r_par_lamp, 0.0))


def _ramp(val: float, start: float, end: float, low: float = 0.0, high: float = 1.0) -> float:
    if end == start:
        return high if val >= end else low
    frac = (val - start) / (end - start)
    frac = float(np.clip(frac, 0.0, 1.0))
    return low + (high - low) * frac


class TropicalGreenhouseController:
    """Bộ điều khiển tỷ lệ theo luật nông học cho nhà kính tại Nha Trang.

    Điều khiển 4 cơ cấu chấp hành chính trong [0, 1]:
      - u[3] (uVent): thông gió mái để hạ nhiệt và thoát ẩm khi cần.
      - u[2] (uThScr): màn che giảm nắng gắt giữa trưa (> 600 W/m^2) hoặc giữ ấm nhẹ ban đêm (< 21 degC).
      - u[4] (uLamp): đèn chiếu sáng bổ sung ban ngày khi trời âm u/mưa (iGlob < 160 W/m^2, 06:00-18:00).
      - u[1] (uCO2): châm CO2 ban ngày khi đóng thông gió đủ kín để tối ưu quang hợp.
    Cố định u[0] (uBoil = 0) và u[5] (uBlScr = 0) phù hợp khí hậu nhiệt đới Nha Trang.
    """

    def __init__(
        self,
        temp_vent_start: float = 25.5,
        temp_vent_full: float = 30.0,
        rh_vent_start: float = 84.0,
        rh_vent_full: float = 92.0,
        shade_rad_start: float = 550.0,
        shade_rad_full: float = 900.0,
        shade_max_closure: float = 0.55,
        lamp_rad_off: float = 160.0,
        lamp_dli_limit: float = 14.0,
        co2_target_ppm: float = 800.0,
    ) -> None:
        self.temp_vent_start = temp_vent_start
        self.temp_vent_full = temp_vent_full
        self.rh_vent_start = rh_vent_start
        self.rh_vent_full = rh_vent_full
        self.shade_rad_start = shade_rad_start
        self.shade_rad_full = shade_rad_full
        self.shade_max_closure = shade_max_closure
        self.lamp_rad_off = lamp_rad_off
        self.lamp_dli_limit = lamp_dli_limit
        self.co2_target_ppm = co2_target_ppm

    def predict(self, x: np.ndarray, d_row: np.ndarray, hour_of_day: float) -> np.ndarray:
        t_air = float(x[2])
        vp_air = float(x[15])
        rh_air = float(vaporPres2rh(t_air, vp_air))
        co2_ppm = float(co2dens2ppm(t_air, float(x[0]) * 1e-6))

        i_glob = float(d_row[0])
        t_out = float(d_row[1])
        vp_out = float(d_row[2])
        dli = float(d_row[7])

        # 1. Thông gió mái (uVent = u[3])
        vent_heat = _ramp(t_air, self.temp_vent_start, self.temp_vent_full, 0.0, 1.0)
        # Chỉ tăng thông gió để hút ẩm khi ngoài trời khô hơn trong nhà hoặc RH quá cao (> 88%)
        can_dehumidify = (vp_out < vp_air) or (rh_air > 88.0)
        vent_rh = _ramp(rh_air, self.rh_vent_start, self.rh_vent_full, 0.0, 0.85) if can_dehumidify else 0.0
        # Đóng thông gió về 0.0 vào đêm mát và tăng dần khi không khí đủ ấm
        vent_cold_guard = _ramp(t_air, 19.0, 22.0, 0.0, 1.0)
        u_vent = float(np.clip(min(vent_cold_guard, max(vent_heat, vent_rh)), 0.0, 1.0))

        # 2. Màn che nắng / giữ nhiệt (uThScr = u[2])
        # Ban ngày nắng gắt và nóng: che bớt một phần (tối đa shade_max_closure để không bít luồng đối lưu mái)
        is_daytime = 6.0 <= hour_of_day <= 18.0
        if is_daytime and t_air > 27.5 and i_glob > self.shade_rad_start:
            u_th_scr = _ramp(i_glob, self.shade_rad_start, self.shade_rad_full, 0.0, self.shade_max_closure)
        elif (not is_daytime) and t_air < 21.0 and rh_air < 86.0:
            # Đêm mát nhẹ ở tháng 12-1: đóng màn một phần giữ ấm nhẹ
            u_th_scr = _ramp(t_air, 21.0, 17.5, 0.0, 0.6)
        else:
            u_th_scr = 0.0

        # 3. Đèn bổ sung quang hợp (uLamp = u[4])
        # Chỉ bật vào khung ban ngày 06:00-17:45 khi trời âm u/mưa, DLI ngày thấp và không bị quá nhiệt
        in_lamp_window = 6.0 <= hour_of_day < 17.75
        if in_lamp_window and i_glob < self.lamp_rad_off and dli < self.lamp_dli_limit and t_air < 30.5:
            u_lamp = _ramp(i_glob, self.lamp_rad_off, 30.0, 0.0, 1.0)
        else:
            u_lamp = 0.0

        # 4. Châm CO2 (uCO2 = u[1])
        # Chỉ châm ban ngày khi có ánh sáng (mặt trời hoặc đèn), CO2 dưới ngưỡng và cửa mái chưa mở to (< 0.70)
        has_light = (i_glob > 60.0) or (u_lamp > 0.2)
        if is_daytime and has_light and u_vent < 0.70 and co2_ppm < self.co2_target_ppm:
            vent_factor = 1.0 - _ramp(u_vent, 0.20, 0.70, 0.0, 1.0)
            co2_need = _ramp(co2_ppm, self.co2_target_ppm, 400.0, 0.0, 1.0)
            u_co2 = float(np.clip(co2_need * vent_factor, 0.0, 1.0))
        else:
            u_co2 = 0.0

        # uBoil=0, uCO2, uThScr, uVent, uLamp, uBlScr=0
        return np.array([0.0, u_co2, u_th_scr, u_vent, u_lamp, 0.0], dtype=np.float32)
