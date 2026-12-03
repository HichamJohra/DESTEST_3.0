"""Point-by-point metrics (Technical Report 314) checked against independent references.

Each metric of `POINT_METRICS` is computed a second time, independently of our code:

* with HydroErr where it has the same definition (me, mae, mse, rmse, nrmse_*, nse, d,
  rmsle, ed, mape), with a one-line commented transformation where only the scaling
  differs (x 100 for %, 1 - nse = RSS/TSS, ...);
* with scipy (pearsonr, spearmanr, kendalltau) or the standard `statistics` module
  (variance, stdev, covariance);
* otherwise with the equation of the report written out in plain Python.

These are OUR definitions (see the `note` of each metric): MaxAPE and MedianAPE in %,
IA = Willmott's d in %, R2 = 1 - RSS/TSS (HydroErr's r_squared is r^2: not used), Var and
Cov with n - 1, Theil's proportions with population standard deviations, MANMAE as printed
(same as NMAE), tau as printed (1 - 2 * discordant / (n (n - 1) / 2)).

Missing values: HydroErr drops the pairs with a NaN itself; the written-out equations drop
them with `paired`. "Undefined" = a division by zero or a non-finite result: the reference
then gives None, and so must our metric.
"""

import math
import statistics
import warnings
from collections.abc import Callable
from types import ModuleType
from typing import Any

import numpy as np
import pytest

from destest.analysis.point_by_point_comparison.point_by_point_difference import (
    POINT_METRICS,
    Array,
    Values,
)

REL = 1e-9  # identical definitions: agreement up to floating-point rounding
ABS = 1e-12  # floor for results that are 0 up to rounding (e.g. Uc of an offset copy)
SEED = 20261203
NAN = math.nan

Series = list[float | None]
Reference = Callable[..., float | None]


# ---- external packages (skipped where missing) -------------------------------------------
def need(package: str) -> ModuleType:
    module: ModuleType = pytest.importorskip(package)
    return module


def hydro(function: str, y: Values, x: Values) -> float:
    """A HydroErr function on y (simulated) and x (observed); NaN pairs dropped by HydroErr."""
    ya, xa = as_array(y), as_array(x)
    if not (np.isfinite(ya) & np.isfinite(xa)).any():
        return NAN  # no pair: undefined
    return float(getattr(need("HydroErr"), function)(ya, xa))


# ---- helpers ------------------------------------------------------------------------------
def as_array(values: Values) -> Array:
    return np.array([NAN if v is None else v for v in values], dtype=float)


def paired(y: Values, x: Values) -> tuple[list[float], list[float]]:
    """The pairs where both y and x are present (as plain floats)."""
    kept = [
        (float(a), float(b))
        for a, b in zip(y, x, strict=True)
        if a is not None and b is not None and math.isfinite(a) and math.isfinite(b)
    ]
    return [a for a, _ in kept], [b for _, b in kept]


def div(num: float, den: float) -> float:
    """num / den, NaN (= undefined) for den = 0."""
    return num / den if den != 0 else NAN


def percent(num: float, den: float) -> float:
    return div(num, den) * 100.0


def mean_x(y: Values, x: Values) -> float:
    _, xp = paired(y, x)
    return statistics.fmean(xp) if xp else NAN


def range_x(y: Values, x: Values) -> float:
    _, xp = paired(y, x)
    return max(xp) - min(xp) if xp else NAN


def sd(values: list[float], ddof: int) -> float:
    if len(values) <= ddof:
        return NAN
    return statistics.stdev(values) if ddof == 1 else statistics.pstdev(values)


def evaluate(reference: Reference, y: Values, x: Values, **params: Any) -> float | None:
    """Run a reference; a division by zero or a non-finite result means undefined (None)."""
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")  # HydroErr warns for each NaN pair it drops
        value = reference(y, x, **params)
    return value if value is not None and math.isfinite(value) else None


# ---- references, one per metric -----------------------------------------------------------
def ref_max_ae(y: Values, x: Values) -> float:
    yp, xp = paired(y, x)
    return max(abs(a - b) for a, b in zip(yp, xp, strict=True)) if yp else NAN


def ref_threshold_error(y: Values, x: Values, *, threshold: float = 0.5) -> float:
    yp, xp = paired(y, x)
    return div(sum(abs(a - b) > threshold for a, b in zip(yp, xp, strict=True)), len(yp))


def ref_nmae(y: Values, x: Values) -> float:
    return percent(hydro("mae", y, x), mean_x(y, x))  # MAE / x-bar * 100


def ref_rnmae(y: Values, x: Values) -> float:
    return percent(hydro("mae", y, x), range_x(y, x))  # MAE / (max x - min x) * 100


def ref_zmae(y: Values, x: Values, *, ddof: int = 1) -> float:
    return percent(hydro("mae", y, x), sd(paired(y, x)[1], ddof))  # MAE / sigma_x * 100


def ref_rmae(y: Values, x: Values, *, baseline: Values | None = None) -> float | None:
    if baseline is None:
        return None  # needs a baseline model
    return div(hydro("mae", y, x), hydro("mae", baseline, x))  # MAE(model) / MAE(baseline)


def ref_nmbe(y: Values, x: Values) -> float:
    return percent(hydro("me", y, x), mean_x(y, x))  # HydroErr me = mean(y - x)


def ref_rnmbe(y: Values, x: Values) -> float:
    return percent(hydro("me", y, x), range_x(y, x))


def ape(y: Values, x: Values) -> list[float]:
    """|y_i - x_i| / |x_i| * 100, points with x_i = 0 left out (our choice)."""
    yp, xp = paired(y, x)
    return [abs(a - b) / abs(b) * 100.0 for a, b in zip(yp, xp, strict=True) if b != 0]


def ref_max_ape(y: Values, x: Values) -> float:
    e = ape(y, x)
    return max(e) if e else NAN


def ref_median_ape(y: Values, x: Values) -> float:
    e = ape(y, x)
    return statistics.median(e) if e else NAN


def ref_mape(y: Values, x: Values) -> float:
    yp, xp = paired(y, x)
    keep = [i for i, b in enumerate(xp) if b != 0]
    # x_i = 0 left out by hand: HydroErr's remove_zero would also drop the pairs with y_i = 0
    return hydro("mape", [yp[i] for i in keep], [xp[i] for i in keep])  # already in %


def ref_nmse(y: Values, x: Values) -> float:
    return (1.0 - hydro("nse", y, x)) * 100.0  # 1 - NSE = sum (y - x)^2 / sum (x - x-bar)^2


def ref_ia(y: Values, x: Values) -> float:
    return hydro("d", y, x) * 100.0  # Willmott's d (1981), in %


def ref_ef(y: Values, x: Values) -> float:
    return hydro("nse", y, x) * 100.0  # Nash-Sutcliffe efficiency, in %


def theil(y: Values, x: Values) -> tuple[float, float, float]:
    """Theil's (Um, Us, Uc) with population standard deviations (Um + Us + Uc = 1)."""
    yp, xp = paired(y, x)
    if len(yp) < 2:
        return NAN, NAN, NAN
    mse = hydro("mse", y, x)
    sy, sx = statistics.pstdev(yp), statistics.pstdev(xp)
    um = div((statistics.fmean(yp) - statistics.fmean(xp)) ** 2, mse)
    us = div((sy - sx) ** 2, mse)
    if sy * sx == 0:  # a flat series: r undefined but the covariance term is 0
        return um, us, div(0.0, mse)
    r = hydro("pearson_r", y, x)
    uc = div(2.0 * (1.0 - r) * sy * sx, mse)
    return um, us, uc


def ref_rmsep(y: Values, x: Values) -> float:
    yp, xp = paired(y, x)
    rel = [((a - b) / b) ** 2 for a, b in zip(yp, xp, strict=True) if b != 0]
    return math.sqrt(statistics.fmean(rel)) * 100.0 if rel else NAN


def ref_rmsle(y: Values, x: Values) -> float:
    yp, xp = paired(y, x)
    if yp and min(yp + xp) <= -1:
        return NAN  # log(1 + v) undefined
    return hydro("rmsle", y, x)


def ref_zrmse(y: Values, x: Values, *, ddof: int = 1) -> float:
    return percent(hydro("rmse", y, x), sd(paired(y, x)[1], ddof))


def ref_nrmse(y: Values, x: Values) -> float:
    return math.sqrt(1.0 - hydro("nse", y, x)) * 100.0  # sqrt(RSS) / sqrt(TSS) * 100


def ref_var(y: Values, x: Values) -> float:
    yp, _ = paired(y, x)
    return statistics.variance(yp) if len(yp) > 1 else NAN  # n - 1


def ref_sd_ratio(y: Values, x: Values) -> float:
    yp, xp = paired(y, x)
    return div(sd(yp, 1), sd(xp, 1))


def ref_sd_error(y: Values, x: Values, *, metric: str = "MBE", period: int = 24) -> float:
    """sd of the metric on consecutive blocks of `period` points (n - 1)."""
    reference = REFERENCES[metric][0]
    blocks = [
        evaluate(reference, y[i : i + period], x[i : i + period]) for i in range(0, len(x), period)
    ]
    values = [v for v in blocks if v is not None]
    return statistics.stdev(values) if len(values) > 1 else NAN


def ref_cov(y: Values, x: Values) -> float:
    yp, xp = paired(y, x)
    return statistics.covariance(xp, yp) if len(yp) > 1 else NAN  # n - 1


def ref_r(y: Values, x: Values) -> float:
    yp, xp = paired(y, x)
    if len(yp) < 2:
        return NAN
    return float(need("scipy.stats").pearsonr(yp, xp).statistic)  # NaN if a series is flat


def ref_rs(y: Values, x: Values) -> float:
    yp, xp = paired(y, x)
    if len(yp) < 2:
        return NAN
    return float(need("scipy.stats").spearmanr(yp, xp).statistic)  # ties: average ranks


def ref_tau(y: Values, x: Values) -> float:
    """As printed in the report: 1 - 2 * discordant / (n (n - 1) / 2), all pairs counted."""
    yp, xp = paired(y, x)
    n = len(yp)
    if n < 2:
        return NAN
    discordant = sum(
        (xp[i] - xp[j]) * (yp[i] - yp[j]) < 0 for i in range(n) for j in range(i + 1, n)
    )
    return 1.0 - 2.0 * discordant / (n * (n - 1) / 2)


def ref_crm(y: Values, x: Values) -> float:
    yp, xp = paired(y, x)
    return div(math.fsum(yp) - math.fsum(xp), math.fsum(xp)) if yp else NAN


def ref_sse(y: Values, x: Values) -> float:
    return hydro("ed", y, x) ** 2  # HydroErr ed = Euclidean distance = sqrt(SSE)


def ref_gof(
    y: Values, x: Values, *, w_cvrmse: float = 1.0, w_bias: float = 1.0, bias: str = "NMBE"
) -> float:
    cv = hydro("nrmse_mean", y, x) * 100.0  # CVRMSE in %
    b = ref_nmbe(y, x) if bias == "NMBE" else hydro("me", y, x)
    return math.sqrt(div(w_cvrmse**2 * cv**2 + w_bias**2 * b**2, w_cvrmse**2 + w_bias**2))


def ref_acf(y: Values, x: Values, *, lag: int = 1) -> float:
    """Sample autocorrelation of the residuals e = y - x at `lag` (Box & Jenkins)."""
    yp, xp = paired(y, x)
    e = [a - b for a, b in zip(yp, xp, strict=True)]
    if lag < 1 or len(e) <= lag:
        return NAN
    m = statistics.fmean(e)
    num = math.fsum((e[t] - m) * (e[t + lag] - m) for t in range(len(e) - lag))
    return div(num, math.fsum((v - m) ** 2 for v in e))


BASELINE = "persistence"  # stands for a baseline series built from the case's x
REFERENCES: dict[str, tuple[Reference, list[dict[str, Any]]]] = {
    # name: (reference, parameter sets to test; {} = defaults)
    "MaxAE": (ref_max_ae, [{}]),
    "ThresholdError": (ref_threshold_error, [{}, {"threshold": 2.0}]),
    "MAE": (lambda y, x: hydro("mae", y, x), [{}]),
    "NMAE": (ref_nmae, [{}]),
    "MANMAE": (ref_nmae, [{}]),  # the report prints the NMAE equation: kept as printed
    "RNMAE": (ref_rnmae, [{}]),
    "ZMAE": (ref_zmae, [{}, {"ddof": 0}]),
    "rMAE": (ref_rmae, [{}, {"baseline": BASELINE}]),
    "MBE": (lambda y, x: hydro("me", y, x), [{}]),
    "NMBE": (ref_nmbe, [{}]),
    "RNMBE": (ref_rnmbe, [{}]),
    "MaxAPE": (ref_max_ape, [{}]),
    "MedianAPE": (ref_median_ape, [{}]),
    "MAPE": (ref_mape, [{}]),
    "MSE": (lambda y, x: hydro("mse", y, x), [{}]),
    "NMSE": (ref_nmse, [{}]),
    "IA": (ref_ia, [{}]),
    "EF": (ref_ef, [{}]),
    "TheilUm": (lambda y, x: theil(y, x)[0], [{}]),
    "TheilUv": (lambda y, x: theil(y, x)[1], [{}]),
    "TheilUc": (lambda y, x: theil(y, x)[2], [{}]),
    "RMSE": (lambda y, x: hydro("rmse", y, x), [{}]),
    "RMSEP": (ref_rmsep, [{}]),
    "RNRMSE": (lambda y, x: hydro("nrmse_range", y, x) * 100.0, [{}]),
    "CVRMSE": (lambda y, x: hydro("nrmse_mean", y, x) * 100.0, [{}]),
    "RMSEIQR": (lambda y, x: hydro("nrmse_iqr", y, x) * 100.0, [{}]),
    "RMSLE": (ref_rmsle, [{}]),
    "ZRMSE": (ref_zrmse, [{}, {"ddof": 0}]),
    "NRMSE": (ref_nrmse, [{}]),
    "Var": (ref_var, [{}]),
    "sd_ratio": (ref_sd_ratio, [{}]),
    "sd_error": (ref_sd_error, [{}, {"period": 2}, {"metric": "RMSE", "period": 3}]),
    "Cov": (ref_cov, [{}]),
    "r": (ref_r, [{}]),
    "rs": (ref_rs, [{}]),
    "tau": (ref_tau, [{}]),
    "CRM": (ref_crm, [{}]),
    "SSE": (ref_sse, [{}]),
    "R2": (lambda y, x: hydro("nse", y, x), [{}]),  # 1 - RSS/TSS; NOT HydroErr's r_squared
    "GOF": (ref_gof, [{}, {"bias": "MBE"}, {"w_cvrmse": 2.0, "w_bias": 0.5}]),
    "ACF": (ref_acf, [{}, {"lag": 3}]),
}


# ---- cases --------------------------------------------------------------------------------
X0: list[float] = [10.0, 12.0, 15.0, 11.0, 9.0, 13.0, 14.0, 16.0]  # no ties
NOISE: list[float] = [0.3, -0.5, 0.8, 0.1, -0.2, 0.6, -0.4, 0.2]


def random_pair(seed: int, n: int, missing: int = 0) -> tuple[Series, Series]:
    """A daily-like reference x and a damped, biased, noisy y; `missing` None in each."""
    rng = np.random.default_rng(seed)
    x = 20.0 + 5.0 * np.sin(np.arange(n) * 2.0 * np.pi / 24.0) + rng.normal(0.0, 1.0, n)
    y = 0.9 * x + 2.5 + rng.normal(0.0, 0.7, n)
    ys: Series = [float(v) for v in y]
    xs: Series = [float(v) for v in x]
    for i in rng.choice(n, missing, replace=False):
        ys[int(i)] = None
    for i in rng.choice(n, missing, replace=False):
        xs[int(i)] = None
    return ys, xs


# (label, y = simulated, x = reference)
CASES: list[tuple[str, Series, Series]] = [
    ("offset", [v + 1.5 for v in X0], list(X0)),
    ("scaled copy", [1.2 * v for v in X0], list(X0)),
    ("noisy copy", [v + e for v, e in zip(X0, NOISE, strict=True)], list(X0)),
    ("opposite sign", [-v for v in X0], list(X0)),
    ("zero in x", [0.5, 2.5, 3.0, 6.0, 3.0, 0.2], [0.0, 2.0, 4.0, 5.0, 3.0, 0.0]),
    (
        "missing values",
        [10.0, None, 15.5, 11.0, 9.0, None, 14.0, 10.5],
        [10.5, 12.0, None, 11.5, 9.0, 13.0, 13.0, 10.0],
    ),
    ("ties", [1.0, 3.0, 2.0, 2.0, 4.0, 3.0, 4.0], [1.0, 2.0, 2.0, 3.0, 3.0, 3.0, 4.0]),
    ("flat reference", [4.0, 5.0, 6.0, 5.0, 5.0], [5.0, 5.0, 5.0, 5.0, 5.0]),
    *[
        (f"random n={n} missing={m}", *random_pair(SEED + n + m, n, m))
        for n, m in [(5, 0), (24, 0), (200, 0), (24, 3)]
    ],
]


def persistence(x: Series) -> Series:
    """Baseline model for rMAE: the previous reference value (first: the value itself)."""
    return [x[0], *x[:-1]]


def with_baseline(params: dict[str, Any], x: Series) -> dict[str, Any]:
    return {k: persistence(x) if v == BASELINE else v for k, v in params.items()}


def check(got: float | None, expected: float | None, rel: float = REL) -> None:
    if expected is None:
        assert got is None
    else:
        assert got == pytest.approx(expected, rel=rel, abs=ABS)


# Differences found and reported, pending a decision (the metric is not changed meanwhile).
# None at the moment (3 Dec: Theil's proportions with a flat series fixed: Um, Uv defined
# without r, Uc = 0).
PENDING: dict[tuple[str, str], str] = {}


def pending(name: str, label: str) -> list[pytest.MarkDecorator]:
    reason = PENDING.get((name, label))
    return [] if reason is None else [pytest.mark.xfail(reason=reason, strict=True)]


COMBINATIONS = [
    pytest.param(
        name, params, label, y, x, id=f"{name}{params or ''}-{label}", marks=pending(name, label)
    )
    for name, (_, param_sets) in REFERENCES.items()
    for params in param_sets
    for label, y, x in CASES
]


# ---- tests --------------------------------------------------------------------------------
def test_every_metric_has_a_reference() -> None:
    missing = sorted(set(POINT_METRICS) - set(REFERENCES))
    assert not missing, f"add a reference check in REFERENCES for: {', '.join(missing)}"
    unknown = sorted(set(REFERENCES) - set(POINT_METRICS))
    assert not unknown, f"REFERENCES has metrics that do not exist: {', '.join(unknown)}"


@pytest.mark.parametrize(("name", "params", "label", "y", "x"), COMBINATIONS)
def test_metric_matches_reference(
    name: str, params: dict[str, Any], label: str, y: Series, x: Series
) -> None:
    params = with_baseline(params, x)
    expected = evaluate(REFERENCES[name][0], y, x, **params)
    check(POINT_METRICS[name](y, x, **params), expected)


# Metrics that are undefined for a perfect fit y = x (division by MSE = 0 or by sum e^2 = 0).
UNDEFINED_AT_OPTIMUM = {"TheilUm", "TheilUv", "TheilUc", "ACF"}
OPTIMUM_PARAMS: dict[str, dict[str, Any]] = {
    "rMAE": {"baseline": BASELINE},
    "sd_error": {"period": 4},
}


@pytest.mark.parametrize("name", list(POINT_METRICS))
@pytest.mark.parametrize("label", ["noisy copy", "random n=24 missing=3"])
def test_perfect_fit_gives_declared_optimum(name: str, label: str) -> None:
    x = next(c[2] for c in CASES if c[0] == label)
    metric = POINT_METRICS[name]
    got = metric(x, x, **with_baseline(OPTIMUM_PARAMS.get(name, {}), x))
    if name in UNDEFINED_AT_OPTIMUM:
        assert got is None
    else:
        expected = metric.ideal(x)  # declared optimum (Var, Cov: Var(x))
        assert expected is not None
        assert got == pytest.approx(expected, rel=REL, abs=ABS)


@pytest.mark.parametrize(("label", "y", "x"), CASES, ids=[c[0] for c in CASES])
def test_tau_equals_scipy_kendalltau_without_ties(label: str, y: Series, x: Series) -> None:
    yp, xp = paired(y, x)
    if len(set(yp)) < len(yp) or len(set(xp)) < len(xp):
        pytest.skip("with ties the printed formula is neither tau-a nor tau-b")
    expected = float(need("scipy.stats").kendalltau(yp, xp).statistic)
    check(POINT_METRICS["tau"](y, x), expected)


# ---- hand-computed cases (no external package) --------------------------------------------
def test_main_metrics_by_hand() -> None:
    # x = [2, 4, 6], y = [3, 4, 8]: errors e = y - x = [1, 0, 2], x-bar = 4.
    # MBE = (1 + 0 + 2) / 3 = 1;  NMBE = 1 / 4 * 100 = 25 %.
    # MSE = (1 + 0 + 4) / 3 = 5/3;  RMSE = sqrt(5/3);  CVRMSE = sqrt(5/3) / 4 * 100 %.
    # RSS = 5, TSS = (2-4)^2 + 0 + (6-4)^2 = 8;  R2 = 1 - 5/8 = 0.375.
    # IA: |y - x-bar| = [1, 0, 4], |x - x-bar| = [2, 0, 2], sum of (sum)^2 = 9 + 0 + 36 = 45;
    #     IA = (1 - 5/45) * 100 = 88.89 %.
    y: Series = [3.0, 4.0, 8.0]
    x: Series = [2.0, 4.0, 6.0]
    check(POINT_METRICS["MBE"](y, x), 1.0)
    check(POINT_METRICS["NMBE"](y, x), 25.0)
    check(POINT_METRICS["RMSE"](y, x), math.sqrt(5.0 / 3.0))
    check(POINT_METRICS["CVRMSE"](y, x), math.sqrt(5.0 / 3.0) / 4.0 * 100.0)
    check(POINT_METRICS["R2"](y, x), 0.375)
    check(POINT_METRICS["IA"](y, x), (1.0 - 5.0 / 45.0) * 100.0)


def test_r2_is_not_the_squared_correlation() -> None:
    # x = [2, 4, 6], y = [6, 4, 2] (reversed): r = -1 so r^2 = 1, but
    # RSS = 16 + 0 + 16 = 32, TSS = 8: R2 = 1 - 32/8 = -3.
    # IA: |y - 4| = [2, 0, 2], |x - 4| = [2, 0, 2], sum of (sum)^2 = 16 + 0 + 16 = 32;
    #     IA = (1 - 32/32) * 100 = 0 %.  MBE = 0 although the fit is poor.
    y: Series = [6.0, 4.0, 2.0]
    x: Series = [2.0, 4.0, 6.0]
    check(POINT_METRICS["R2"](y, x), -3.0)
    check(POINT_METRICS["r"](y, x), -1.0)
    check(POINT_METRICS["IA"](y, x), 0.0)
    check(POINT_METRICS["MBE"](y, x), 0.0)


def test_missing_values_by_hand() -> None:
    # y = [3, None, 8, 1], x = [2, 4, 6, None]: pairs kept (3, 2) and (8, 6).
    # e = [1, 2], x-bar = 4: MBE = 1.5, NMBE = 37.5 %, RMSE = sqrt((1 + 4) / 2) = sqrt(2.5),
    # CVRMSE = sqrt(2.5) / 4 * 100 %. TSS = 4 + 4 = 8, RSS = 5: R2 = 0.375.
    # IA: |y - 4| = [1, 4], |x - 4| = [2, 2], (3)^2 + (6)^2 = 45: IA = (1 - 5/45) * 100.
    y: Series = [3.0, None, 8.0, 1.0]
    x: Series = [2.0, 4.0, 6.0, None]
    check(POINT_METRICS["MBE"](y, x), 1.5)
    check(POINT_METRICS["NMBE"](y, x), 37.5)
    check(POINT_METRICS["RMSE"](y, x), math.sqrt(2.5))
    check(POINT_METRICS["CVRMSE"](y, x), math.sqrt(2.5) / 4.0 * 100.0)
    check(POINT_METRICS["R2"](y, x), 0.375)
    check(POINT_METRICS["IA"](y, x), (1.0 - 5.0 / 45.0) * 100.0)
