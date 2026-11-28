"""Common look of the charts (bars, profiles, time series): light and flat.

White background, light horizontal grid lines only, no zero line, muted axis text,
lines 2 px wide and round markers with a white outline. `styled(figure)` applies it
to a Plotly figure given as a dict (traces and every x/y axis of the layout).
"""

import re
from typing import Any

#: Muted colours for the axes and grid.
GRID_COLOR = "#e6e8ec"
AXIS_COLOR = "#c9ced6"
TEXT_COLOR = "#5d6675"
TITLE_COLOR = "#1a1a2e"
FONT = '"Segoe UI", system-ui, -apple-system, sans-serif'

_AXIS = re.compile(r"^[xy]axis\d*$")


def _axis_style(name: str) -> dict[str, Any]:
    vertical = name.startswith("y")
    return {
        "showgrid": vertical,
        "gridcolor": GRID_COLOR,
        "zeroline": False,
        "showline": not vertical,
        "linecolor": AXIS_COLOR,
        "ticks": "",
        "tickfont": {"color": TEXT_COLOR, "size": 12},
        "title": {"font": {"color": TEXT_COLOR, "size": 12}},
    }


def _merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    """`base` updated by `extra`, nested dicts merged (`extra` wins).

    >>> _merge({"a": {"b": 1, "c": 2}}, {"a": {"c": 3}})
    {'a': {'b': 1, 'c': 3}}
    """
    out = dict(base)
    for k, v in extra.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def styled(figure: dict[str, Any]) -> dict[str, Any]:
    """The figure with the common chart style (what the figure sets itself wins).

    >>> f = styled({"data": [{"type": "scatter", "mode": "lines+markers"}],
    ...             "layout": {"yaxis2": {"title": {"text": "K"}}}})
    >>> f["data"][0]["marker"]["line"]["color"], f["layout"]["yaxis2"]["showgrid"]
    ('#ffffff', True)
    >>> f["layout"]["yaxis2"]["title"]["text"], f["layout"]["xaxis"]["showgrid"]
    ('K', False)
    """
    layout = figure.get("layout", {})
    base: dict[str, Any] = {
        "font": {"family": FONT, "color": TEXT_COLOR, "size": 12},
        "paper_bgcolor": "#ffffff",
        "plot_bgcolor": "#ffffff",
        "legend": {"font": {"color": TITLE_COLOR, "size": 13}, "itemwidth": 30},
        "hoverlabel": {"font": {"family": FONT}},
        "xaxis": _axis_style("xaxis"),
        "yaxis": _axis_style("yaxis"),
    }
    for name in layout:
        if _AXIS.match(name):
            base[name] = _axis_style(name)
    data: list[dict[str, Any]] = []
    for trace in figure.get("data", []):
        kind = trace.get("type", "scatter")
        style: dict[str, Any] = {}
        if kind == "scatter":
            style = {"line": {"width": 2}}
            if "markers" in trace.get("mode", ""):
                style["marker"] = {"size": 8, "line": {"color": "#ffffff", "width": 1.5}}
        elif kind == "bar":
            style = {"marker": {"line": {"width": 0}}}
        data.append(_merge(style, trace))
    return {**figure, "data": data, "layout": _merge(base, layout)}
