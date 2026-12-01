"""Plotly chart builders. They only draw numbers computed elsewhere; nothing is calculated here."""

import pandas as pd
import plotly.graph_objects as go

from analyst.anomalies import TracedFinding
from analyst.forecast import ForecastResult
from analyst.trends import TimeSeries

LINE = "#2563eb"
SPIKE = "#dc2626"
DROP = "#d97706"
BAND = "rgba(37, 99, 235, 0.15)"


def _layout(fig: go.Figure, title: str, y_title: str) -> go.Figure:
    fig.update_layout(title=title, yaxis_title=y_title, hovermode="x unified",
                      margin={"l": 10, "r": 10, "t": 50, "b": 10},
                      legend={"orientation": "h", "y": -0.15})
    return fig


def time_series_chart(ts: TimeSeries, findings: list[TracedFinding] | None = None) -> go.Figure:
    """Line of the series; spikes and drops as markers, segment drops as shaded ranges."""
    fig = go.Figure(go.Scatter(x=ts.values.index, y=ts.values.to_numpy(), mode="lines",
                               name=ts.label, line={"color": LINE}))
    for kind, color, symbol in (("spike", SPIKE, "triangle-up"), ("drop", DROP, "triangle-down")):
        hits = [f for f in findings or [] if f.kind == kind]
        if hits:
            fig.add_trace(go.Scatter(
                x=[f.start for f in hits], y=[f.observed for f in hits], mode="markers",
                name=kind.capitalize(), marker={"color": color, "size": 12, "symbol": symbol},
                text=[f.description for f in hits], hovertemplate="%{text}<extra></extra>"))
    for f in findings or []:
        if f.kind == "segment drop":
            fig.add_vrect(x0=f.start, x1=f.end, fillcolor=DROP, opacity=0.15, line_width=0,
                          annotation_text=f.segment, annotation_position="top left")
    return _layout(fig, f"{ts.label.capitalize()} per {ts.grain}", ts.label)


def forecast_chart(result: ForecastResult) -> go.Figure:
    """History, backtest predictions, and (when reliable) the forecast with its 95% band."""
    if result.series is None:
        raise ValueError("No series to draw.")
    ts = result.series
    fig = go.Figure(go.Scatter(x=ts.values.index, y=ts.values.to_numpy(), mode="lines",
                               name="Actual", line={"color": "#334155"}))
    if result.backtest is not None:
        bt = result.backtest
        fig.add_trace(go.Scatter(x=bt["period"], y=bt["model"], mode="lines+markers",
                                 name="Backtest: model", line={"dash": "dot", "color": LINE}))
        fig.add_trace(go.Scatter(x=bt["period"], y=bt["naive"], mode="lines",
                                 name="Backtest: naive", line={"dash": "dot", "color": DROP}))
    if result.ok and result.forecast is not None:
        fc = result.forecast
        fig.add_trace(go.Scatter(
            x=list(fc["period"]) + list(fc["period"][::-1]),
            y=list(fc["upper"]) + list(fc["lower"][::-1]), fill="toself", fillcolor=BAND,
            line={"width": 0}, name="95% interval", hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=fc["period"], y=fc["forecast"], mode="lines+markers",
                                 name="Forecast", line={"color": LINE}))
    return _layout(fig, f"Forecast of {ts.label} per {ts.grain}", ts.label)


def bar_chart(frame: pd.DataFrame, category: str, value: str, title: str) -> go.Figure:
    """Horizontal bars, largest on top."""
    data = frame.sort_values(value)
    fig = go.Figure(go.Bar(x=data[value], y=data[category].astype(str), orientation="h",
                           marker_color=LINE))
    return _layout(fig, title, "")


def distribution_chart(frame: pd.DataFrame, title: str, x_title: str) -> go.Figure:
    """Histogram from pre-computed bins: columns bin_start, bin_end, row_count."""
    fig = go.Figure(go.Bar(x=(frame["bin_start"] + frame["bin_end"]) / 2, y=frame["row_count"],
                           width=(frame["bin_end"] - frame["bin_start"]), marker_color=LINE,
                           customdata=frame[["bin_start", "bin_end"]],
                           hovertemplate="%{customdata[0]:,.2f} to %{customdata[1]:,.2f}: "
                                         "%{y:,} rows<extra></extra>"))
    fig.update_layout(xaxis_title=x_title, bargap=0.02)
    return _layout(fig, title, "rows")


def line_chart(frame: pd.DataFrame, x: str, y: str, title: str, y_title: str) -> go.Figure:
    """Simple line chart of pre-computed values."""
    fig = go.Figure(go.Scatter(x=frame[x], y=frame[y], mode="lines", name=y_title,
                               line={"color": LINE}))
    return _layout(fig, title, y_title)


def auto_chart(frame: pd.DataFrame) -> go.Figure | None:
    """A chart for a 2-column query result when it makes sense: line over dates, else bars."""
    if frame.shape[1] != 2 or not 2 <= len(frame) <= 500:
        return None
    x, y = frame.columns
    if pd.api.types.is_bool_dtype(frame[y]) or not pd.api.types.is_numeric_dtype(frame[y]):
        return None
    title = f"{y} by {x}"
    if pd.api.types.is_datetime64_any_dtype(frame[x]):
        return line_chart(frame.sort_values(x), x, y, title, str(y))
    if len(frame) <= 30:
        return bar_chart(frame.assign(**{x: frame[x].astype(str)}), x, y, title)
    return None
