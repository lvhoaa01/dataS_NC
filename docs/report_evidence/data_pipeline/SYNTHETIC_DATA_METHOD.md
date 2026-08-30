# Synthetic Data Method

## 1. Scope and Classification

Dataset nhà kính được tạo bởi reduced, lumped, physics-informed simulator E0–E10. Bốn state động là:

\[
x(t)=[T_i(t),\rho_{v,i}(t),T_s(t),\theta(t)]
\]

với temperature không khí trong nhà `T_i`, mật độ hơi nước `rho_v,i`, nhiệt độ vùng rễ `T_s`, và volumetric water content `theta`. Các state không phải sensor reading. Forcing thời tiết ngoài trời đến từ Open-Meteo; action là plan deterministic. Không có stochastic noise trong B3/release.

Implementation orchestration: `physics.simulator.evaluate_system()`, `rk4_step()`, `run_simulation()`. Parameter loader: `physics.config.ParameterConfig.to_model_parameters()`.

## 2. Numerical Time Semantics

- Raw forcing spacing: 3.600 s.
- Internal step: 60 s.
- Integrator: classical RK4, bốn derivative evaluation/step.
- Weather tại RK4 stages: linear interpolation giữa hai forcing hours; RH clipped `[0,100]`, radiation/wind/VPD/ET0 clipped nonnegative.
- Output: state tại boundary đầu mỗi hourly interval; final state giữ riêng.
- Initial state: `T_i(0)=T_out(0)`, `T_s(0)=T_out(0)`, `theta(0)=0.4`, và `rho_v,i(0)` được tính từ outdoor T/RH.

Source: `physics/simulator.py::{interpolate_weather,rk4_step,create_initial_state,run_simulation}`; `config/greenhouse_parameters.yaml::simulation`.

## 3. E0 — Atmospheric Relationships

### 3.1 Saturation vapor pressure

Implementation-equivalent equation:

\[
e_s(T)=a\exp\left(\frac{bT}{T+c}\right)
\]

- Meaning: saturation vapor pressure.
- Variables: `T` in °C; output `e_s` in kPa.
- Parameters: `a=0.6108 kPa`, `b=17.27`, `c=237.3°C`.
- Source: `physics.atmosphere.saturation_vapor_pressure_kpa()`; config keys `physical_constants.svp_*`.
- Assumption: FAO-56 relation; domain guard `T+c>0`.

### 3.2 Actual vapor pressure and density

\[
e_a(T,RH)=\frac{RH}{100}e_s(T)
\]

\[
\rho_v(T,e)=\frac{1000e}{R_v(T+273.15)}
\]

- Variables: RH in %, `rho_v` in kg/m³, `R_v=461.5 J/(kg K)`.
- Source: `actual_vapor_pressure_kpa()`, `vapor_density_kg_m3()`.
- Assumptions: `0<=RH<=100`, nonnegative vapor pressure.

### 3.3 Derived indoor RH and VPD

\[
e_i=\frac{\rho_{v,i}R_v(T_i+273.15)}{1000}
\]

\[
RH_i=\operatorname{clip}\left(100\frac{e_i}{e_s(T_i)},0,100\right)
\]

\[
VPD_i=\max(e_s(T_i)-e_i,0)
\]

- Source: `relative_humidity_from_state()`, `vapor_pressure_deficit_kpa()`.
- Assumption: RH cap is an explicit derived-output bound, not sensor saturation noise.

### 3.4 Dry-air density

\[
\rho_a=\frac{P}{R_d(T_i+273.15)}
\]

- `P` in Pa; raw `surface_pressure` is converted hPa→Pa in `_row_to_forcing()`.
- `R_d=287.05 J/(kg K)`.
- Source: `dry_air_density_kg_m3()`.

## 4. E1 — Cover Shortwave Transmission

\[
I_{sw,i}=\tau_{sw}\max(I_{sw,o},0)
\]

- Meaning: shortwave radiation transmitted through cover.
- Variables/unit: outdoor/indoor irradiance W/m².
- Parameter: `tau_sw=0.85` for base config; unchanged across eight active scenarios.
- Source: `physics.radiation.greenhouse_solar_radiation()`; config `cover.shortwave_transmittance`.
- Assumption: single constant effective transmittance; no angle/soiling dynamics.

## 5. E2 — Ventilation

\[
D=C_w v^2+\frac{2gH|T_i-T_o|}{T_i+273.15}
\]

\[
Q_{nat}=C_d A_v\operatorname{clip}(u_{vent},0,1)\sqrt{\max(D,0)}
\]

\[
Q_{fan}=Q_{fan,nom}\eta_{fan}u_{fan}
\]

\[
Q_{vent}=\max(Q_{leak}+Q_{nat}+Q_{fan},0)
\]

- Meaning: combined leakage, wind/stack natural ventilation and fan flow.
- Units: m³/s; wind `v` m/s; temperatures °C/K difference-equivalent.
- Fixed base parameters: `C_w=0.09`, `A_v=0.01 m²`, `H=1.2 m`, `g=9.80665 m/s²`, `Q_leak=0`, `Q_fan,nom=0.0013889 m³/s`, `eta_fan=1`.
- Scenario parameter: `C_d` varies by active config from 0.3625812888 to 0.6224913463.
- Source: `physics.ventilation.ventilation_rate_m3_s()`; active values in `final_approved_parameter_sets_v2.csv::C_d`.
- Assumption: fan effective-flow factor and natural-flow coefficients are priors requiring calibration.

## 6. E3 — Root-Zone Water Stress

Define:

\[
\theta_{thr}=\theta_{fc}-p(\theta_{fc}-\theta_{wp})
\]

\[
K_s(\theta)=
\begin{cases}
1,&\theta\ge\theta_{thr}\\
0,&\theta\le\theta_{wp}\\
\operatorname{clip}\left(\frac{\theta-\theta_{wp}}{(1-p)(\theta_{fc}-\theta_{wp})},0,1\right),&\text{otherwise}
\end{cases}
\]

- Parameters: field capacity `theta_fc=0.42`, wilting point `theta_wp=0.15`, depletion fraction `p=0.4`.
- Unit: theta in m³/m³; `K_s` dimensionless.
- Source: `physics.crop.water_stress_coefficient()`; config `soil_water`.
- Assumption: FAO-adapted heuristic stress response.

## 7. E4 — Reduced Evapotranspiration

\[
I_{grow}=\frac{f_{rad}P_{grow}u_{grow}}{A_c}
\]

\[
\dot m_{ET}=\max\left(A_cK_s\left[k_R\max(I_{sw,i}+I_{grow},0)+k_D\max(VPD_i,0)\right],0\right)
\]

- Meaning: crop/pot evapotranspiration water mass flow.
- Output unit: kg/s.
- Fixed parameters: crop effective area `A_c=0.3 m²`, grow power `18 W`, radiant fraction `f_rad=0.25`.
- Base coefficients: `k_R=1.5e-7 kg/(m² s)/(W/m²)`, `k_D=2.0e-6 kg/(m² s kPa)`.
- Scenario parameter: `ET_scale` multiplies both base coefficients together; active range 1.0000191616–1.2064146641.
- Source: `physics.crop.evapotranspiration_rate()`; `generate_final_parameter_sets.py::build_parameter_config()` lines applying `ET_scale`.
- Assumptions: reduced linear radiation+VPD response, stress multiplier, no explicit leaf energy balance.

## 8. E5 — Indoor Vapor Mass Balance

\[
\frac{d\rho_{v,i}}{dt}=\frac{\dot m_{ET}+Q_{vent}(\rho_{v,o}-\rho_{v,i})-\max(\dot m_{cond},0)}{V_g}
\]

- Meaning: water-vapor density dynamics.
- Units: kg/m³/s.
- Parameter: greenhouse volume `V_g=0.96 m³`.
- Source: `physics.greenhouse.vapor_density_derivative()` called by `physics.simulator.evaluate_system()`.
- Implementation fact: ordinary calls use default `condensation_rate_kg_s=0`. Supersaturation is handled after RK4 by state projection described in Section 12, rather than as a coupled nonzero derivative term.

## 9. E7 — Indoor Air Energy Balance

Power terms:

\[
q_{solar}=f_{air,solar}A_f\max(I_{sw,i},0)
\]

\[
q_{cover}=UA_c(T_o-T_i)
\]

\[
q_{vent}=\rho_ac_pQ_{vent}(T_o-T_i)
\]

\[
q_{soil}=h_sA_s(T_s-T_i)
\]

\[
q_{latent}=L_v\max(\dot m_{ET},0)
\]

\[
q_{grow}=f_{heat}P_{grow}u_{grow},\qquad q_{cond}=L_v\max(\dot m_{cond},0)
\]

\[
\frac{dT_i}{dt}=\frac{q_{solar}+q_{cover}+q_{vent}+q_{soil}-q_{latent}+q_{grow}+q_{cond}}{C_{air,eff}}
\]

- Units: q in W, derivative °C/s.
- Parameters: `f_air,solar=0.35`, floor `A_f=0.64 m²`, cover U `6.4 W/(m²K)`, cover area `5.44 m²`, `c_p=1005 J/(kg K)`, soil h `8 W/(m²K)`, soil area `0.0707 m²`, latent heat `2.45e6 J/kg`, grow heat fraction `0.65`, effective air capacity `60,000 J/K`.
- Source: `physics.greenhouse.indoor_temperature_derivative()`.
- Assumptions: lumped effective thermal capacity; `q_cond` is zero during current derivative evaluation as noted above.

## 10. E8 — Root-Zone Thermal State

\[
q_{air-s}=h_sA_s(T_i-T_s)
\]

\[
q_{solar-s}=\eta_sA_s\max(I_{sw,i},0)
\]

\[
q_{base}=U_bA_s(T_s-T_b)
\]

\[
\frac{dT_s}{dt}=\frac{q_{air-s}+q_{solar-s}-q_{base}}{C_s}
\]

- Units: derivative °C/s.
- Fixed: `h_s=8 W/(m²K)`, `A_s=0.0707 m²`, `U_b=2 W/(m²K)`, `T_b=27°C`.
- Scenario parameters: `eta_s` active range 0.1266883995–0.1946931549; `C_s` 64,453.453–88,923.591 J/K.
- Source: `physics.soil.soil_temperature_derivative()`; active manifest `eta_s`, `C_s_J_K`.
- Assumption: effective root-zone lump, not literal soil surface absorptivity or measured pot thermal response.

## 11. E9 — Root-Zone Water Balance

\[
Q_{drain}=V_rk_{drain}\max(\theta-\theta_{fc},0)
\]

\[
Q_{ET}=\frac{\max(\dot m_{ET},0)}{\rho_w}
\]

\[
\frac{d\theta}{dt}=\frac{Q_{irr}u_{pump}-Q_{ET}-Q_{drain}}{V_r}
\]

- Units: derivative 1/s; flows m³/s.
- Fixed: root volume `V_r=0.02 m³`, drainage coefficient `4.62962962962963e-5 1/s`, water density `1000 kg/m³`.
- Scenario `Q_irr`: active design 7.537618–12.656788 L/h, converted to m³/s by division by 3,600,000 in `generate_final_parameter_sets.py::build_parameter_config()`.
- Source: `physics.soil::{drainage_rate_m3_s,soil_moisture_derivative}`.
- Assumption: pump effective delivery is a simulator prior, not nominal pump free-flow and not measured at emitter.

## 12. State Bounds and Closure

After RK4 candidate state:

\[
\rho_{v,i}^{new}=\min(\rho_{v,i}^{candidate},\rho_{v,sat}(T_i^{candidate}))
\]

\[
m_{cond}=\max(\rho_{v,i}^{candidate}-\rho_{v,sat},0)V_g
\]

\[
\theta^{new}=\min(\theta^{candidate},0.55)
\]

\[
V_{overflow}=\max(\theta^{candidate}-0.55,0)V_r
\]

There is no lower clipping: `theta<0.05` raises `NumericalSimulationError`. Guards also reject `T_i` outside −50..100°C, `T_s` outside −20..80°C, negative vapor density and non-finite state. Source: `physics.simulator.rk4_step()`.

RH released target is derived after closure and thus can equal the exact 100% cap. B6 flags 23 such scored target rows; no jitter/imputation/reconstruction is applied.

## 13. E10 — Indoor Illuminance

\[
L_{direct}=K_{dir}\max(I_{dir},0),\quad L_{diffuse}=K_{dif}\max(I_{dif},0)
\]

\[
L_i=\max\left(\tau_{vis}(L_{direct}+L_{diffuse})+L_{grow}u_{grow},0\right)
\]

- Output unit: lux.
- Parameters: `K_dir=100 lm/W`, `K_dif=139.98 lm/W`, `tau_vis=0.88`, `L_grow=5000 lux`.
- Source: `physics.radiation.indoor_illuminance_lux()`.
- Assumptions: constant luminous efficacies and fixed grow-light canopy gain; `TO_MEASURE/TO_CALIBRATE` in config.

For `light_lux_interval_mean`, `targeted_intervention_generation_v2.interval_mean_lux()` evaluates E10 at 60 weather midpoints `(minute+0.5)/60` and averages. Start/end light use `boundary_lux()` with the pre-command action convention encoded by timestamps one minute before the command boundary.

## 14. Active Scenario Parameters

Only five approved axes vary across release scenarios; all other model values inherit the relevant verified config.

| Scenario | Split | C_d | eta_s | C_s (J/K) | Irrigation (L/h) | ET_scale |
|---|---|---:|---:|---:|---:|---:|
| pa1_full_002 | TRAIN | 0.5937707314 | 0.1910605573 | 83,328.414 | 10.457225 | 1.050935 |
| pa1_full_004 | TRAIN | 0.5238725618 | 0.1672017904 | 86,310.345 | 12.656788 | 1.206415 |
| pa1_full_018 | TRAIN | 0.4441514834 | 0.1648155123 | 88,923.591 | 7.537618 | 1.000019 |
| pa1_full_021 | TRAIN | 0.5009150841 | 0.1946931549 | 72,838.068 | 8.127594 | 1.014037 |
| pa1_full_003 | VALIDATION | 0.3625812888 | 0.1794706587 | 64,453.453 | 9.720685 | 1.036394 |
| pa1_full_005 | VALIDATION | 0.6224913463 | 0.1405866387 | 69,530.197 | 9.242218 | 1.080342 |
| pa1_v2_replacement_002 | VALIDATION | 0.4759891815 | 0.1699235632 | 74,261.277 | 8.002400 | 1.164684 |
| pa1_v2_replacement_005 | VALIDATION | 0.6033436019 | 0.1266883995 | 86,584.615 | 9.242039 | 1.044109 |

Source: `final_approved_parameter_sets_v2.csv` rows indexed by `targeted_intervention_v2.yaml::active_scenario_membership`; exact config integrity checked by `targeted_intervention_generation.load_verified_parameters()`.

## 15. Control Equations and Timing

Reference policy:

\[
u_{pump}(t)=1 \text{ trong 60 s từ 06:00 hoặc 18:00; ngược lại 0}
\]

\[
u_{fan}(t)=\mathbb{1}[T_i\ge30 \land T_i\ge T_o+0.5]
\]

\[
u_{grow}(t)=0,\qquad u_{vent}(t)=1
\]

Source: `physics.simulator.actuator_schedule()` và config `controls`.

Intervention policy for active episode/hour with duty `d`:

\[
u_a(t+s)=\max\left(u_{a,ref}(t+s),\mathbb{1}[s<round(3600d)]\right),\quad 0\le s<3600
\]

Source: `targeted_intervention_generation_v2.AssignedDutyPolicy.planned_states()`. All terms deterministic; `state`, `weather` are explicitly discarded in paired open-loop `__call__()`.

## 16. Randomness, Seed and Noise Audit

| Component | Finding | Evidence |
|---|---|---|
| Physics state integration | No RNG | no RNG call in `physics/`; deterministic RK4 |
| Sensor noise | Disabled/not applied | `targeted_intervention_v2.yaml::sensor_noise_enabled=false`; `observation_mode=physics_true_state` |
| Action schedule | Deterministic | `AssignedDutyPolicy`; four explicit events/level/context |
| Parameter universe sampling | Seed 20260816 | `generate_final_parameter_sets.py::SAMPLING_SEED`; manifest `sampling_seed` |
| Target V2 config seed | 20260823 present | `targeted_intervention_v2.yaml::seed`; generation path itself does not consume RNG for state/action |
| B6 annotations | Deterministic threshold/rules | `audit_targeted_v2_b6.py`; schema contract |

There is no epsilon/noise term in the equations. Therefore a report must not claim simulated sensor uncertainty, stochastic environmental disturbance, sensor bias, drift or quantization.

## 17. Assumption and Calibration Status

The repository itself labels many coefficients `PROJECT_DESIGN_ASSUMPTION`, `LITERATURE_PRIOR`, `INITIAL_PRIOR_TO_CALIBRATE`, `TO_MEASURE` or `TO_CALIBRATE` in `config/greenhouse_parameters.yaml`. The equations are executable and audited for internal behavior; they are not evidence that every coefficient is scientifically validated for a physical PA1 greenhouse.

Particularly unresolved: effective pump delivery, fan flow factor, grow-light radiant/heat/lux response, condensation fidelity, soil-probe percent adapter and external validation. These are methodological limitations, not terms to be silently added to the equations.
