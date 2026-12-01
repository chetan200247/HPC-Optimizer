# Carbon-Aware Scheduling for Data Centres

**IS6611 — Applied Research in Business Analytics · Group 11 · University College Cork**

---

## 1. The Problem

Data centres are one of the fastest-growing sources of electricity demand in the world. They consumed an estimated 415 TWh of electricity in 2024 — around 1.5% of global consumption — and this is projected to more than double to approximately 945 TWh by 2030, driven largely by the growth of artificial intelligence workloads (IEA, 2025). In the United States, data centres already accounted for 4.4% of national electricity use in 2023, and this share is projected to reach between 6.7% and 12% by 2028 (Shehabi et al., 2024).

This electricity demand carries a climate cost. Because most grids still generate a substantial share of their electricity from fossil fuels, the ICT sector as a whole is estimated to contribute 2.1–3.9% of global greenhouse gas emissions — a share comparable to the aviation industry (Freitag et al., 2021). Historically, emissions growth was held back by remarkable efficiency gains: between 2010 and 2018, data centre computing output grew more than sixfold while energy use grew only 6% (Masanet et al., 2020). However, those hardware-efficiency gains are slowing while demand accelerates, which means further emission reductions must increasingly come from *how and when* electricity is used, not just how efficiently.

One important and underused lever is timing. The carbon intensity of grid electricity — the grams of CO2 emitted per kilowatt-hour consumed — is not constant. It varies hour by hour as the mix of generation sources changes: it falls when solar, wind, hydro, and nuclear output is high, and rises when fossil-fuel plants are dispatched to meet demand. Running the same computation at a different time of day can therefore produce materially different emissions, without any change to the hardware or the work performed (Wiesner et al., 2021; Radovanović et al., 2023).

## 2. Problem Statement

Data centres schedule computational workloads based on queue priority without considering the carbon intensity of the electricity grid (Verma et al., 2015; Radovanović et al., 2023). This means delay-tolerant jobs are frequently run during periods of high fossil fuel dispatch, even when cleaner energy windows exist within the same day (Radovanović et al., 2023).

## 3. The Solution

This project addresses this gap by:

a. **Forecasting** when the electricity grid powering the data centre will be cleanest — that is, when carbon intensity is low because more energy is coming from cleaner sources — over the next 48 hours; and

b. **Recommending** optimal start times for flexible, delay-tolerant workloads, so they run inside those low-carbon windows and reduce carbon emissions.

This aligns directly with SDG 13 (Climate Action) and SDG 7 (Affordable and Clean Energy).

## 4. Model Selection: Why XGBoost, Not ARIMA/SARIMA

ARIMA and its seasonal extension, SARIMA, are the classical benchmark for univariate time series forecasting (Box et al., 2015), and any forecasting project should be able to justify a departure from them. This project did not skip that benchmark — SARIMA was implemented, fitted, and evaluated head-to-head against XGBoost using the identical rolling-origin protocol (122 forecast origins, 48-hour horizon, 24-hour step) applied to every other model, so the comparison below is like-for-like.

| Model | MAE (gCO2/kWh) | RMSE | MAPE | vs. 24h-naive baseline |
|---|---|---|---|---|
| **XGBoost** | **17.95** | **23.81** | **6.80%** | **−6.8% (best)** |
| Random Forest | 19.16 | 25.43 | 7.19% | −0.6% |
| Naive (same hour, 24h ago) | 19.27 | 25.41 | 7.35% | — |
| SARIMA(2,0,1)(1,1,1,24) | 20.60 | 26.36 | 7.95% | **+6.9% (worse than naive)** |
| k-Nearest Neighbours | 23.46 | 29.49 | 8.78% | +21.8% |
| Prophet | 30.39 | 37.94 | 11.49% | +57.7% |
| Linear Regression | 52.64 | 68.19 | 19.76% | +173.2% |

SARIMA does not beat a naive persistence forecast on this problem. This is not a coincidental result particular to one dataset — it reflects a structural mismatch between what SARIMA can model and what actually drives grid carbon intensity:

- **SARIMA is univariate.** It forecasts carbon intensity purely from its own past values and a fixed seasonal period. It cannot ingest the variables that actually explain *why* carbon intensity moves — which fuel is on the margin, hour-of-day, day-of-week, or month. XGBoost was trained on 27 engineered features, including lagged carbon intensity at eight horizons (1h–168h), rolling volatility, cyclical hour/day/month encodings, and lagged nuclear/coal/gas generation shares — a genuinely multivariate model of the grid's dispatch behaviour, not just its own history.
- **Grid carbon intensity is not linear-additive seasonal.** SARIMA assumes the series decomposes into a fixed seasonal pattern plus a linear autoregressive residual. In practice, which generator is dispatched at a given hour depends on nonlinear interactions between demand, time of year, and fuel availability — exactly the kind of structure gradient-boosted trees are built to capture and linear/ARIMA-family models are not.
- **This is consistent with the wider forecasting literature.** In the M5 forecasting competition — the most recent large-scale, rigorously judged benchmark of forecasting methods — the top-performing entries were overwhelmingly gradient-boosted tree ensembles (predominantly LightGBM), which outperformed classical statistical methods precisely when rich exogenous/explanatory data was available (Makridakis et al., 2022). The same pattern holds specifically for electricity forecasting: Lago et al. (2018) found machine learning and deep learning approaches consistently outperformed ARIMA-family models for electricity price forecasting once exogenous drivers (weather, load, fuel prices) were included. CarbonCast, the closest published analogue to this project's forecasting task, likewise uses tree/neural architectures rather than ARIMA for grid carbon intensity forecasting (Maji et al., 2022).
- **Practical scalability.** Fitting SARIMA on the full ~35,000-hour training series was computationally prohibitive, so it was fit on a trailing 90-day window at each rolling origin and updated via Kalman-filter state updates rather than refitting — already a compromise relative to using the model's full univariate history. XGBoost trains on the entire training set in seconds and predicts in milliseconds, which matters for a system intended to regenerate a 48-hour forecast on every refresh.

SARIMA was retained in the evaluation deliberately, as the classical baseline the production model must be shown to beat — not because it was expected to win. XGBoost was selected because it did win, on the same protocol, on real data, against SARIMA and five other candidates. Model selection in this project followed the standard empirical-comparison practice recommended by the forecasting literature (Hyndman and Athanasopoulos, 2021; Makridakis et al., 2018): test the classical benchmark properly, then let out-of-sample accuracy — not convention — decide.

---

## References

Box, G.E.P., Jenkins, G.M., Reinsel, G.C. and Ljung, G.M. (2015) *Time Series Analysis: Forecasting and Control*. 5th edn. Hoboken, NJ: Wiley.

Freitag, C., Berners-Lee, M., Widdicks, K., Knowles, B., Blair, G.S. and Friday, A. (2021) 'The real climate and transformative impact of ICT: a critique of estimates, trends, and regulations', *Patterns*, 2(9), 100340.

Hyndman, R.J. and Athanasopoulos, G. (2021) *Forecasting: Principles and Practice*. 3rd edn. Melbourne: OTexts.

IEA (2025) *Energy and AI*. Paris: International Energy Agency. Available at: https://www.iea.org/reports/energy-and-ai

Lago, J., De Ridder, F. and De Schutter, B. (2018) 'Forecasting spot electricity prices: Deep learning approaches and empirical comparison of traditional algorithms', *Applied Energy*, 221, pp. 386–405.

Maji, S., Suresh, T. and Irwin, D. (2022) 'CarbonCast: Multi-day forecasting of grid carbon intensity', *Proceedings of the 9th ACM International Conference on Systems for Energy-Efficient Buildings, Cities, and Transportation (BuildSys '22)*, pp. 198–207.

Makridakis, S., Spiliotis, E. and Assimakopoulos, V. (2018) 'Statistical and Machine Learning forecasting methods: Concerns and ways forward', *PLOS ONE*, 13(3), e0194889.

Makridakis, S., Spiliotis, E. and Assimakopoulos, V. (2022) 'M5 accuracy competition: Results, findings, and conclusions', *International Journal of Forecasting*, 38(4), pp. 1346–1364.

Masanet, E., Shehabi, A., Lei, N., Smith, S. and Koomey, J. (2020) 'Recalibrating global data center energy-use estimates', *Science*, 367(6481), pp. 984–986.

Radovanović, A., Koningstein, R., Schneider, I., Chen, B., Duarte, A., Roy, B., Xiao, D., Haridasan, M., Hung, P., Care, N., Talukdar, S., Mullen, E., Smith, K., Cottman, M. and Cirne, W. (2023) 'Carbon-aware computing for datacenters', *IEEE Transactions on Power Systems*, 38(2), pp. 1270–1280.

Shehabi, A., Smith, S.J., Hubbard, A., Newkirk, A., Lei, N., Siddik, M.A.B., Holecek, B., Koomey, J., Masanet, E. and Sartor, D. (2024) *2024 United States Data Center Energy Usage Report*. Berkeley, CA: Lawrence Berkeley National Laboratory.

Verma, A., Pedrosa, L., Korupolu, M., Oppenheimer, D., Tune, E. and Wilkes, J. (2015) 'Large-scale cluster management at Google with Borg', *Proceedings of the 10th European Conference on Computer Systems (EuroSys '15)*, Bordeaux, France, pp. 1–17.

Wiesner, P., Behnke, I., Scheinert, D., Gontarska, K. and Thamsen, L. (2021) 'Let's wait awhile: how temporal workload shifting can reduce carbon emissions in the cloud', *Proceedings of the 22nd International Middleware Conference (Middleware '21)*, pp. 260–272.
