"""Forecast a measure with Holt-Winters exponential smoothing, but only if it beats a naive guess.

Steps: hold back the last periods, fit on the rest, compare the model's error (MAPE) with a
naive forecast (repeat the last known value). Only when the model wins is it refitted on all
data and shown, with a 95% prediction interval. Otherwise the result says why not.
"""

import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
from statsmodels.tsa.exponential_smoothing.ets import ETSModel

from analyst.trends import (
    SEASON,
    START_FREQ,
    AnalysisError,
    TimeSeries,
    aggregate,
    choose_grain,
    fmt_period,
)

HOLDOUT = {"day": 14, "week": 8, "month": 6}  # periods held back; also the forecast horizon
MIN_TRAIN = 12
MIN_MONTHS_FOR_MONTHLY = 18
ALPHA = 0.05  # 95% prediction interval


@dataclass
class ForecastResult:
    """A forecast (only if reliable) and the backtest that decided it."""

    ok: bool
    message: str
    series: TimeSeries | None = None
    model: str | None = None
    horizon: int = 0
    mape: float | None = None
    naive_mape: float | None = None
    backtest: pd.DataFrame | None = None  # period, actual, model, naive
    forecast: pd.DataFrame | None = None  # period, forecast, lower, upper


def forecast_grain(df: pd.DataFrame, date_col: str) -> str:
    """Monthly when there are at least 18 months of data, else the trend grain."""
    dates = df[date_col].dropna()
    months = (dates.max().to_period("M") - dates.min().to_period("M")).n + 1
    return "month" if months >= MIN_MONTHS_FOR_MONTHLY else choose_grain(dates)


def mape(actual: np.ndarray, predicted: np.ndarray) -> float | None:
    """Mean absolute percentage error over periods whose actual value is not 0."""
    a, p = np.asarray(actual, float), np.asarray(predicted, float)
    keep = a != 0
    return float(100 * np.mean(np.abs(a[keep] - p[keep]) / np.abs(a[keep]))) if keep.any() \
        else None


def run_forecast(df: pd.DataFrame, date_col: str | None, measure: str | None = None,
                 grain: str | None = None) -> ForecastResult:
    """Backtest, then forecast `measure` (or the row count) if the model beats naive."""
    try:
        ts = aggregate(df, date_col, measure, grain or (
            forecast_grain(df, date_col) if date_col in df.columns else None))
    except AnalysisError as exc:
        return ForecastResult(False, f"No forecast: {exc}")
    y = ts.values.astype(float)
    h = HOLDOUT[ts.grain]
    need = h + MIN_TRAIN
    if len(y) < need:
        return ForecastResult(False, f"No forecast: there are only {len(y)} complete "
                              f"{ts.grain}s. At least {need} are needed ({MIN_TRAIN} to learn "
                              f"from and {h} to test the forecast on).", ts)
    if np.ptp(y) == 0:
        return ForecastResult(False, f"No forecast: {ts.label} is the same in every "
                              f"{ts.grain} ({y.iloc[0]:,.2f}), so a model adds nothing.", ts)
    train, test = y.iloc[:-h], y.iloc[-h:]
    try:
        name, predicted, _ = _fit(train, h, ts.grain)
    except (ValueError, np.linalg.LinAlgError) as exc:
        return ForecastResult(False, f"No forecast: the model could not be fitted ({exc}).", ts)
    naive = np.repeat(train.iloc[-1], h)
    err, naive_err = mape(test.to_numpy(), predicted), mape(test.to_numpy(), naive)
    backtest = pd.DataFrame({"period": test.index, "actual": test.to_numpy(),
                             "model": predicted, "naive": naive})
    result = ForecastResult(False, "", ts, name, h, err, naive_err, backtest)
    if err is None or naive_err is None:
        result.message = "No forecast: the test periods are all 0, so the error is undefined."
        return result
    test_span = f"{fmt_period(test.index[0], ts.grain)} to {fmt_period(test.index[-1], ts.grain)}"
    if err >= naive_err:
        result.message = (f"No reliable forecast: on the last {h} {ts.grain}s ({test_span}) "
                          f"the {name} model was off by {err:.1f}% on average, no better than "
                          f"simply repeating the last value ({naive_err:.1f}%).")
        return result
    name, mean, interval = _fit(y, h, ts.grain, only=name)  # same model as tested
    future = pd.date_range(y.index[-1], periods=h + 1, freq=START_FREQ[ts.grain])[1:]
    lower, upper = interval
    if y.min() >= 0:
        lower = np.maximum(lower, 0)
    result.forecast = pd.DataFrame({"period": future, "forecast": mean, "lower": lower,
                                    "upper": upper})
    result.ok, result.model = True, name
    result.message = (f"Forecast for the next {h} {ts.grain}s with {name}. Tested on the last "
                      f"{h} {ts.grain}s ({test_span}): average error {err:.1f}%, versus "
                      f"{naive_err:.1f}% for simply repeating the last value.")
    return result


def _fit(y: pd.Series, h: int, grain: str,
         only: str | None = None) -> tuple[str, np.ndarray, tuple[np.ndarray, np.ndarray]]:
    """Fit Holt-Winters (seasonal when there are 2+ full cycles), else damped Holt, else SES.

    `only` restricts the choice to one model name. Returns (model name, point forecast,
    (lower, upper) 95% prediction interval).
    """
    season = SEASON[grain]
    options = []
    if len(y) >= 2 * season:
        options.append((f"Holt-Winters (damped trend, {season}-{grain} season)",
                        {"trend": "add", "damped_trend": True, "seasonal": "add",
                         "seasonal_periods": season}))
    options += [("Holt (damped trend)", {"trend": "add", "damped_trend": True}),
                ("simple exponential smoothing", {})]
    options = [o for o in options if only in (None, o[0])]
    values = y.reset_index(drop=True)
    last_error: Exception | None = None
    for name, kwargs in options:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                fit = ETSModel(values, error="add", **kwargs).fit(disp=False)
                frame = fit.get_prediction(start=len(values),
                                           end=len(values) + h - 1).summary_frame(alpha=ALPHA)
            mean = frame["mean"].to_numpy()
            if np.isfinite(mean).all():
                return name, mean, (frame["pi_lower"].to_numpy(), frame["pi_upper"].to_numpy())
        except (ValueError, np.linalg.LinAlgError) as exc:
            last_error = exc
    raise ValueError(str(last_error or "no finite forecast"))
