"""Kiểm thử đơn vị cho pipeline chuyển đổi GreenLight-Gym2 và đặc trưng nhân quả E2."""

from __future__ import annotations

import unittest
import numpy as np
import pandas as pd

from gl_gym.configs.default_params import init_default_params
from gl_gym.environments.utils import co2ppm2dens, rh2vaporDens, vaporDens2pres

from scripts.build_domain_splits import E2_COLUMNS, add_causal_domain_features
from scripts.controller import TropicalGreenhouseController, compute_indoor_par_w_m2
from scripts.weather_adapter import compute_sky_temp_kasten_brunt


class TestGreenLightPipeline(unittest.TestCase):
    def test_controller_outputs_within_unit_interval(self) -> None:
        ctrl = TropicalGreenhouseController()
        for t_air, rh_air, i_glob, hour in [
            (20.0, 70.0, 0.0, 2.0),
            (26.0, 75.0, 100.0, 7.0),
            (35.0, 45.0, 900.0, 13.0),
            (24.0, 90.0, 80.0, 17.0),
        ]:
            x = np.zeros(28, dtype=np.float64)
            x[0] = float(co2ppm2dens(t_air, 420.0) * 1e6)
            x[2] = t_air
            x[15] = float(vaporDens2pres(t_air, rh2vaporDens(t_air, rh_air)))

            d = np.zeros(10, dtype=np.float64)
            d[0] = i_glob
            d[1] = t_air - 2.0
            d[2] = float(vaporDens2pres(d[1], rh2vaporDens(d[1], 75.0)))
            d[7] = 6.0

            u = ctrl.predict(x, d, hour)
            self.assertEqual(u.shape, (6,))
            self.assertTrue(np.all(u >= 0.0) and np.all(u <= 1.0))
            self.assertEqual(float(u[0]), 0.0)
            self.assertEqual(float(u[5]), 0.0)

    def test_indoor_par_is_nonnegative(self) -> None:
        p = np.asarray(init_default_params(208), dtype=np.float64)
        self.assertEqual(compute_indoor_par_w_m2(0.0, 0.0, 0.0, 0.0, p), 0.0)
        par_day = compute_indoor_par_w_m2(0.3, 0.5, 0.0, 600.0, p)
        self.assertGreater(par_day, 0.0)

    def test_sky_temperature_physical_range(self) -> None:
        t_sky = compute_sky_temp_kasten_brunt(
            np.array([22.0, 32.0]),
            np.array([18.0, 24.0]),
            np.array([0.0, 850.0]),
            np.array([0.0, 650.0]),
        )
        self.assertTrue(np.all(t_sky > -10.0) and np.all(t_sky < 35.0))
        self.assertTrue(np.all(t_sky < np.array([22.0, 32.0])))

    def test_domain_features_are_strictly_causal(self) -> None:
        n = 120
        ts = pd.date_range("2024-01-01 00:00:00", periods=n, freq="15min").strftime("%Y-%m-%dT%H:%M:%S")
        base = pd.DataFrame(
            {
                "timestamp": ts,
                "episode_id": ["ep_test"] * n,
                "split": ["val"] * n,
                "air_temperature": np.linspace(24.0, 34.0, n),
                "air_humidity": np.linspace(80.0, 55.0, n),
                "co2_air": np.linspace(420.0, 600.0, n),
                "outdoor_temperature": np.linspace(22.0, 30.0, n),
                "outdoor_humidity": np.linspace(85.0, 65.0, n),
                "indoor_par": np.linspace(0.0, 180.0, n),
            }
        )
        perturbed = base.copy()
        # Biến đổi mạnh các dòng tương lai từ mốc 100 trở đi
        perturbed.loc[100:, "air_temperature"] += 12.0
        perturbed.loc[100:, "air_humidity"] -= 25.0
        perturbed.loc[100:, "co2_air"] += 300.0
        perturbed.loc[100:, "indoor_par"] += 150.0

        f_base = add_causal_domain_features(base)
        f_pert = add_causal_domain_features(perturbed)
        for col in E2_COLUMNS:
            np.testing.assert_allclose(
                f_base.loc[:99, col].to_numpy(),
                f_pert.loc[:99, col].to_numpy(),
                atol=1e-12,
                err_msg=f"Rò rỉ tương lai ở đặc trưng {col}",
            )


if __name__ == "__main__":
    unittest.main()
