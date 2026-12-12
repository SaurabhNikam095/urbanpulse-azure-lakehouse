# Surge demand model results

**Synthetic data, local run.** The demand pattern was written for this project, so these results show that the pipeline works, not how accurate a model would be on real Pune data.

- Seed 42; test set = the last 3 days (time-based split)
- Rows: 115200 train, 34560 test, 120 zones
- Target: requests in the next 15 minutes in the same zone
- Surge recommendation rule (illustrative, not tuned, not scored as a classifier): demand per idle driver below 1.0 is none, below 2.0 is moderate (1.25x), 2.0 or more is high (1.5x). A forecast of the expected count cannot catch random single-window spikes.
- Experiment tracking: MLflow tracking skipped: The saved sklearn model references untrusted types. If you are sure loading these types is safe, set the 'skops_trusted_types' parameter when calling 'log_model' or 'save_model' to the list of trusted types. Root error: Untrusted types found in the file: ['sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor'].

- sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor: sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor (used by HistGradientBoosting* models) stores raw node indices (left, right, feature_idx) in its nodes array that scikit-learn indexes into without bounds checking. A malicious file can set these to out-of-range values: skops loads the object successfully, but calling .predict() on it can then crash the process (segfault) or read out-of-bounds memory. If you created the file yourself or otherwise fully trust its source, you can load it with trusted=["sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor"].

Only add the specific types you have reviewed and trust to the `trusted` argument; avoid passing everything reported by get_untrusted_types() just to make a file load.

## Test results

| Method | MAE | RMSE | Peak-hours MAE | Poisson deviance | Top-10 zone coverage |
|---|---|---|---|---|---|
| Gradient boosting model | 0.4807 | 0.6960 | 0.6526 | 0.8430 | 0.208 |
| Baseline: average for the zone and hour | 0.4761 | 0.7206 | 0.6399 | 1.0423 | 0.188 |
| Baseline: same time yesterday | 0.5437 | 0.9584 | 0.7770 | 3.4837 | 0.126 |
| Baseline: same as the last window | 0.5469 | 0.9546 | 0.7683 | 3.2831 | 0.136 |
| Perfect ranking (reference) | | | | | 0.510 |

Best baseline by MAE: average for the zone and hour. The model's MAE is -1.0% compared with that baseline (negative means the model is worse by this measure).

Top-10 zone coverage is the share of the next window's real demand that falls in the 10 zones a method ranks highest, averaged over the test windows. MAE alone hides this, because most zone-windows have zero requests.

## Most important features

| Feature | Importance (increase in MAE when shuffled) |
|---|---|
| tgt_hour | 0.04422 |
| req_roll4 | 0.01976 |
| zone_lng | 0.01956 |
| zone_lat | 0.01859 |
| tgt_dow | 0.00539 |
| req_same_slot_yesterday | 0.00151 |
| tgt_slot | 0.00063 |
| req_lag3 | 0.00040 |

![MAE by method](mae-by-method.png)

![Busiest zone](busiest-zone-forecast.png)
