"""Bộ tích phân lai CasADi CVODES + SciPy BDF dự phòng cho mô hình GreenLight-Gym2.

Sử dụng đúng hệ phương trình ODE gốc của GreenLight-Gym2 (không chỉnh sửa vật lý):
- Bước chính: CasADi CVODES/BDF (tốc độ cao cho >99.9% các bước).
- Dự phòng tự động: SciPy `solve_ivp(..., method="BDF")` (sai phân hữu hạn cho ma trận
  Jacobian) khi CasADi AD gặp điểm kỳ dị tại đạo hàm hàm không trơn `fabs`/`constpow`.
"""

from __future__ import annotations

import casadi as ca
import numpy as np
from scipy.integrate import solve_ivp

from gl_gym.environments.utils import init_state, satVp
from gl_gym.models.GreenLight.ode import ODE


class HybridGreenLightIntegrator:
    """Wrapper tương thích giao diện `self.F(x0=..., u=..., p=...)` của `GreenLightEnv`."""

    def __init__(
        self,
        nx: int = 28,
        nu: int = 6,
        nd: int = 10,
        n_params: int = 208,
        dt: float = 900.0,
    ) -> None:
        self.nx = nx
        self.nu = nu
        self.nd = nd
        self.n_params = n_params
        self.dt = float(dt)
        self.fallback_count = 0

        x = ca.SX.sym("x", nx)
        u = ca.SX.sym("u", nu)
        d = ca.SX.sym("d", nd)
        p = ca.SX.sym("p", n_params)
        p_all = ca.vertcat(d, p)
        dxdt = ODE(x, u, d, p)

        self._ode_fn = ca.Function("ode_rhs", [x, u, p_all], [dxdt])
        self._cvodes = ca.integrator(
            "F",
            "cvodes",
            {"x": x, "u": u, "p": p_all, "ode": dxdt},
            0.0,
            self.dt,
            {"abstol": 1e-4, "reltol": 1e-4, "max_num_steps": 70000},
        )

    def __call__(self, x0, u, p) -> dict[str, ca.DM]:
        try:
            return self._cvodes(x0=x0, u=u, p=p)
        except RuntimeError:
            x0_np = np.asarray(ca.DM(x0).full()).flatten()
            u_dm = ca.DM(u)
            p_dm = ca.DM(p)

            def rhs(_t: float, y: np.ndarray) -> np.ndarray:
                return np.asarray(self._ode_fn(ca.DM(y), u_dm, p_dm).full()).flatten()

            sol = solve_ivp(
                rhs,
                (0.0, self.dt),
                x0_np,
                method="BDF",
                rtol=1e-4,
                atol=1e-4,
            )
            if not sol.success:
                sol = solve_ivp(
                    rhs,
                    (0.0, self.dt),
                    x0_np,
                    method="Radau",
                    rtol=1e-4,
                    atol=1e-4,
                )
            if not sol.success:
                raise RuntimeError(f"Cả CVODES và SciPy BDF/Radau đều thất bại: {sol.message}")
            self.fallback_count += 1
            return {"xf": ca.DM(sol.y[:, -1])}


def build_safe_greenlight_integrator(
    nx: int = 28,
    nu: int = 6,
    nd: int = 10,
    n_params: int = 208,
    dt: float = 900.0,
) -> HybridGreenLightIntegrator:
    return HybridGreenLightIntegrator(nx=nx, nu=nu, nd=nd, n_params=n_params, dt=dt)


def init_tropical_state(d0: np.ndarray, time_in_days: float = 0.0) -> np.ndarray:
    """Khởi tạo vector 28 trạng thái từ thời tiết ban đầu của Nha Trang,
    tránh bước nhảy lạnh 16.5 degC mặc định của khí hậu ôn đới.
    """
    state = init_state(d0, time_in_days=time_in_days)
    t_out0 = float(d0[1])
    vp_out0 = float(d0[2])
    t_soil_out0 = float(d0[6])

    for idx in [2, 3, 4, 5, 6, 7, 8, 9, 17, 18, 19, 20, 21]:
        state[idx] = t_out0
    state[4] = t_out0 + 0.5  # tCan
    state[21] = state[4]     # tCan24

    state[10] = t_out0
    state[11] = 0.25 * (3.0 * t_out0 + t_soil_out0)
    state[12] = 0.25 * (2.0 * t_out0 + 2.0 * t_soil_out0)
    state[13] = 0.25 * (t_out0 + 3.0 * t_soil_out0)
    state[14] = t_soil_out0

    sat_vp0 = float(satVp(t_out0))
    vp0 = min(max(vp_out0, 0.3 * sat_vp0), 0.95 * sat_vp0)
    state[15] = vp0
    state[16] = vp0
    return state
