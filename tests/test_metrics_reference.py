"""Time-series metrics checked against independent, established Python packages.

Each metric of `TIME_SERIES_METRICS` is computed here a second time with an external
implementation set up to the SAME definition as ours (see the docstrings of
`point_by_point_comparison/time_series.py`):

* DTW       -> dtw-python `dtw.dtw` (port of the R package dtw): step pattern symmetric2
               (the package default), local distance |y_i - x_j| (cityblock), Sakoe-Chiba
               band, raw `distance` (not normalised).
* Frechet   -> similaritymeasures `frechet_dist` (discrete Frechet, Eiter & Mannila 1994)
               on the values only (curves of shape (n, 1)), as our code.
* COR       -> scipy `stats.pearsonr`, then sqrt(2 (1 - r)) (CorDistance of TSdist).
* CORT      -> no package: written from Douzal-Chouakria & Nagabhushan (2007) with scipy's
               Euclidean distance as base distance (as our code).
* HourlyCVRMSE, CVRMSE_24hAmp, RMSE_24hAmp -> blocks made with pandas `resample` (hourly
               means; daily max - min), then HydroErr `nrmse_mean` * 100 / `rmse`.

Every external package is loaded with `pytest.importorskip`, so a test is skipped (not
failed) where its package is missing. The hand-computed cases at the end need none.
"""

import math
from types import ModuleType
from typing import Any

import numpy as np
import pytest

from destest.analysis.point_by_point_comparison.point_by_point_difference import Array, Values
from destest.analysis.point_by_point_comparison.time_series import TIME_SERIES_METRICS

REL = 1e-9  # identical definitions: agreement up to floating-point rounding
ABS = 1e-12  # floor for results that are 0 (e.g. identical series), where rel means nothing
SEED = 20261203

Series = list[float | None]


# ---- external packages (skipped where missing) -------------------------------------------
def need(package: str) -> ModuleType:
    module: ModuleType = pytest.importorskip(package)
    return module


@pytest.fixture
def dtw_pkg() -> ModuleType:
    return need("dtw")  # dtw-python


@pytest.fixture
def similarity() -> ModuleType:
    return need("similaritymeasures")


@pytest.fixture
def scipy_stats() -> ModuleType:
    return need("scipy.stats")


@pytest.fixture
def scipy_distance() -> ModuleType:
    return need("scipy.spatial.distance")


@pytest.fixture
def hydroerr() -> ModuleType:
    return need("HydroErr")


@pytest.fixture
def pd() -> ModuleType:
    return need("pandas")


# ---- helpers ------------------------------------------------------------------------------
def ours(name: str, y: Values, x: Values, time: Values, **params: Any) -> float | None:
    return TIME_SERIES_METRICS[name](y, x, time=time, **params)


def hourly_time(n: int) -> list[float]:
    """Time axis for the elastic metrics (they do not use it)."""
    return [3600.0 * i for i in range(n)]


def paired(y: Values, x: Values) -> tuple[Array, Array]:
    """Our convention for missing values: drop the pairs where y or x is missing."""
    ya = np.array([np.nan if v is None else v for v in y], dtype=float)
    xa = np.array([np.nan if v is None else v for v in x], dtype=float)
    ok = np.isfinite(ya) & np.isfinite(xa)
    return ya[ok], xa[ok]


def random_pair(seed: int, n: int, missing: int = 0) -> tuple[Series, Series]:
    """A reference x (random walk) and a biased, noisy copy y; `missing` None in each."""
    rng = np.random.default_rng(seed)
    x = 20.0 + np.cumsum(rng.normal(0.0, 1.0, n))
    y = x + rng.normal(0.3, 0.8, n)
    ys: Series = [float(v) for v in y]
    xs: Series = [float(v) for v in x]
    for i in rng.choice(n, missing, replace=False):
        ys[int(i)] = None
    for i in rng.choice(n, missing, replace=False):
        xs[int(i)] = None
    return ys, xs


# Fixed, readable cases: (label, y = simulated, x = reference)
FIXED: list[tuple[str, Series, Series]] = [
    ("identical", [1.0, 2.0, 3.0, 4.0, 5.0], [1.0, 2.0, 3.0, 4.0, 5.0]),
    ("constant offset", [1.5, 2.5, 3.5, 4.5, 5.5], [1.0, 2.0, 3.0, 4.0, 5.0]),
    ("lag of one step", [0.0, 0.0, 0.0, 1.0, 2.0, 1.0, 0.0], [0.0, 0.0, 1.0, 2.0, 1.0, 0.0, 0.0]),
    ("spike", [1.0, 1.0, 5.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0, 1.0, 2.0]),
    ("opposite", [3.0, 1.0, 4.0, 1.0, 5.0], [-3.0, -1.0, -4.0, -1.0, -5.0]),
    ("three points", [2.0, 7.0, 1.0], [3.0, 5.0, 2.0]),
]
RANDOM: list[tuple[str, Series, Series]] = [
    (f"random n={n} missing={m}", *random_pair(SEED + n, n, m))
    for n, m in [(5, 0), (17, 0), (64, 0), (150, 0), (20, 3), (80, 10)]
]
CASES = FIXED + RANDOM
CASE_IDS = [c[0] for c in CASES]


# ---- elastic distances ---------------------------------------------------------------------
def reference_dtw(dtw_pkg: ModuleType, ya: Array, xa: Array, window: int | None) -> float:
    band: dict[str, Any] = {}
    if window is not None:
        band = {"window_type": "sakoechiba", "window_args": {"window_size": window}}
    alignment = dtw_pkg.dtw(
        ya,
        xa,
        dist_method="cityblock",  # |y_i - x_j|
        step_pattern="symmetric2",  # ours and the package default (diagonal step x 2)
        distance_only=True,
        **band,
    )
    return float(alignment.distance)  # raw sum of costs, not normalizedDistance


@pytest.mark.parametrize("window", [None, 0, 1, 3])
@pytest.mark.parametrize(("label", "y", "x"), CASES, ids=CASE_IDS)
def test_dtw_matches_dtw_python(
    dtw_pkg: ModuleType, label: str, y: Series, x: Series, window: int | None
) -> None:
    ya, xa = paired(y, x)
    expected = reference_dtw(dtw_pkg, ya, xa, window)
    params = {} if window is None else {"window": window}
    got = ours("DTW", y, x, hourly_time(len(y)), **params)
    assert got == pytest.approx(expected, rel=REL, abs=ABS)


@pytest.mark.parametrize(("label", "y", "x"), CASES, ids=CASE_IDS)
def test_frechet_matches_similaritymeasures(
    similarity: ModuleType, label: str, y: Series, x: Series
) -> None:
    ya, xa = paired(y, x)
    # values only, as our code (not (time, value) curves): one dimension, |y_i - x_j|
    expected = float(similarity.frechet_dist(ya.reshape(-1, 1), xa.reshape(-1, 1)))
    got = ours("Frechet", y, x, hourly_time(len(y)))
    assert got == pytest.approx(expected, rel=REL, abs=ABS)


@pytest.mark.parametrize(("label", "y", "x"), CASES, ids=CASE_IDS)
def test_cor_matches_scipy_pearsonr(
    scipy_stats: ModuleType, label: str, y: Series, x: Series
) -> None:
    ya, xa = paired(y, x)
    r = float(scipy_stats.pearsonr(ya, xa).statistic)
    expected = math.sqrt(max(0.0, 2.0 * (1.0 - r)))
    got = ours("COR", y, x, hourly_time(len(y)))
    # abs 1e-7: for r = 1 (identical, offset) sqrt(2 (1 - r)) turns a rounding of 1e-16 in r
    # into about 1e-8; the two r are computed in different orders of operations.
    assert got == pytest.approx(expected, rel=REL, abs=1e-7)


def reference_cort(distance: ModuleType, ya: Array, xa: Array, k: float) -> float:
    """CORT_k(S1, S2) = f(cort(S1, S2)) * delta(S1, S2), Douzal-Chouakria & Nagabhushan (2007).

    cort = sum (u_(t+1) - u_t)(v_(t+1) - v_t)
           / (sqrt(sum (u_(t+1) - u_t)^2) sqrt(sum (v_(t+1) - v_t)^2)),
    f(u) = 2 / (1 + exp(k u)) (adaptive tuning function), delta = Euclidean distance.
    """
    du = [ya[t + 1] - ya[t] for t in range(ya.size - 1)]
    dv = [xa[t + 1] - xa[t] for t in range(xa.size - 1)]
    num = sum(a * b for a, b in zip(du, dv, strict=True))
    den = math.sqrt(sum(a * a for a in du)) * math.sqrt(sum(b * b for b in dv))
    cort = num / den if den else 0.0  # ours: a flat series has no temporal correlation
    return 2.0 / (1.0 + math.exp(k * cort)) * float(distance.euclidean(ya, xa))


@pytest.mark.parametrize("k", [0.0, 2.0, 5.0])
@pytest.mark.parametrize(("label", "y", "x"), CASES, ids=CASE_IDS)
def test_cort_matches_published_definition(
    scipy_distance: ModuleType, label: str, y: Series, x: Series, k: float
) -> None:
    ya, xa = paired(y, x)
    # Missing values: our convention drops the pairs first, then differences consecutive
    # remaining points (the paper assumes complete series).
    expected = reference_cort(scipy_distance, ya, xa, k)
    got = ours("CORT", y, x, hourly_time(len(y)), k=k)
    assert got == pytest.approx(expected, rel=REL, abs=ABS)


# ---- time-aggregated metrics ---------------------------------------------------------------
def make_day_series(
    seed: int, step: float, n: int, *, irregular: bool = False, missing: int = 0
) -> tuple[list[float], Series, Series]:
    """Daily cycles of 2-3 days: reference x and a shifted, damped, biased, noisy y."""
    rng = np.random.default_rng(seed)
    t = np.sort(rng.uniform(0.0, n * step, n)) if irregular else np.arange(n) * step
    day = 2.0 * np.pi * t / 86400.0
    x = 20.0 + 5.0 * np.sin(day) + rng.normal(0.0, 0.3, n)
    y = 20.5 + 4.0 * np.sin(day - 2.0 * np.pi * 1800.0 / 86400.0) + rng.normal(0.0, 0.3, n)
    ys: Series = [float(v) for v in y]
    xs: Series = [float(v) for v in x]
    if missing:
        for i in rng.choice(n, missing, replace=False):
            ys[int(i)] = None
        for i in rng.choice(n, missing, replace=False):
            xs[int(i)] = None
        for i, ti in enumerate(t):  # a whole hour (2 h to 3 h) of y missing
            if 7200.0 <= ti < 10800.0:
                ys[i] = None
    return [float(v) for v in t], ys, xs


DAY_CASES: list[tuple[str, list[float], Series, Series]] = [
    ("15 min, 2 days", *make_day_series(SEED, 900.0, 192)),
    ("1 h, 3 days", *make_day_series(SEED + 1, 3600.0, 72)),
    ("15 min, 2.5 days (last day incomplete)", *make_day_series(SEED + 2, 900.0, 240)),
    ("15 min, 2 days, missing values", *make_day_series(SEED + 3, 900.0, 192, missing=12)),
    ("irregular steps, 3 days", *make_day_series(SEED + 4, 1200.0, 216, irregular=True)),
]
DAY_IDS = [c[0] for c in DAY_CASES]


def pandas_blocks(pd: ModuleType, values: Series, time: list[float], freq: str, how: str) -> Any:
    """Blocks with pandas: time in s from midnight (t = 0); bins [k p, (k + 1) p)."""
    series = pd.Series(
        np.array([np.nan if v is None else v for v in values], dtype=float),
        index=pd.to_datetime(np.asarray(time), unit="s"),  # t = 0 -> 1970-01-01 00:00
    ).dropna()
    blocks = series.resample(freq, closed="left", label="left")
    return blocks.mean() if how == "mean" else blocks.max() - blocks.min()


def reference_blocked(
    pd: ModuleType, y: Series, x: Series, time: list[float], freq: str, how: str
) -> tuple[Array, Array]:
    by, bx = pandas_blocks(pd, y, time, freq, how).align(
        pandas_blocks(pd, x, time, freq, how), join="inner"
    )
    # empty bins (no data in that block) are NaN: keep the blocks present in both
    ok = by.notna().to_numpy() & bx.notna().to_numpy()
    return by.to_numpy()[ok], bx.to_numpy()[ok]


@pytest.mark.parametrize(("period", "freq"), [(3600.0, "1h"), (1800.0, "30min")])
@pytest.mark.parametrize(("label", "time", "y", "x"), DAY_CASES, ids=DAY_IDS)
def test_hourly_cvrmse_matches_pandas_and_hydroerr(
    pd: ModuleType,
    hydroerr: ModuleType,
    label: str,
    time: list[float],
    y: Series,
    x: Series,
    period: float,
    freq: str,
) -> None:
    by, bx = reference_blocked(pd, y, x, time, freq, "mean")
    expected = float(hydroerr.nrmse_mean(by, bx)) * 100.0  # RMSE / mean(observed), in %
    params = {} if period == 3600.0 else {"period": period}  # 3600 s: the default period
    assert ours("HourlyCVRMSE", y, x, time, **params) == pytest.approx(expected, rel=REL)


@pytest.mark.parametrize(("label", "time", "y", "x"), DAY_CASES, ids=DAY_IDS)
def test_daily_amplitude_metrics_match_pandas_and_hydroerr(
    pd: ModuleType, hydroerr: ModuleType, label: str, time: list[float], y: Series, x: Series
) -> None:
    by, bx = reference_blocked(pd, y, x, time, "1D", "amplitude")
    assert by.size >= 2  # several days, so the check is not trivial
    expected_rmse = float(hydroerr.rmse(by, bx))
    expected_cvrmse = float(hydroerr.nrmse_mean(by, bx)) * 100.0
    assert ours("RMSE_24hAmp", y, x, time) == pytest.approx(expected_rmse, rel=REL)
    assert ours("CVRMSE_24hAmp", y, x, time) == pytest.approx(expected_cvrmse, rel=REL)


# ---- hand-computed cases (no external package) --------------------------------------------
def test_dtw_and_frechet_by_hand_lag_of_one_step() -> None:
    # y = [0, 0, 1], x = [0, 1, 1] (x one step ahead). Local cost d[i][j] = |y_i - x_j|:
    #          x=0  x=1  x=1
    #   y=0  [  0,   1,   1 ]
    #   y=0  [  0,   1,   1 ]
    #   y=1  [  1,   0,   0 ]
    # DTW (symmetric2), D[0][0] = d[0][0],
    # D[i][j] = min(D[i-1][j-1] + 2 d[i][j], D[i][j-1] + d[i][j], D[i-1][j] + d[i][j]):
    #   [0, 1, 2]
    #   [0, 1, 2]
    #   [1, 0, 0]   -> DTW = 0 (the warping path absorbs the lag)
    # With window 0 (diagonal only): |0-0| + 2 |0-1| + 2 |1-1| = 2.
    # Frechet, F[i][j] = max(d[i][j], min(F[i-1][j], F[i][j-1], F[i-1][j-1])):
    #   [0, 1, 1]
    #   [0, 1, 1]
    #   [1, 0, 0]   -> Frechet = 0
    y: Series = [0.0, 0.0, 1.0]
    x: Series = [0.0, 1.0, 1.0]
    t = hourly_time(3)
    assert ours("DTW", y, x, t) == 0.0
    assert ours("DTW", y, x, t, window=0) == 2.0
    assert ours("Frechet", y, x, t) == 0.0


def test_dtw_and_frechet_by_hand_swapped_points() -> None:
    # y = [0, 2, 1], x = [0, 1, 2]. d:
    #   [0, 1, 2]
    #   [2, 1, 0]
    #   [1, 0, 1]
    # DTW (symmetric2) D: [0, 1, 3] / [2, 2, 1] / [3, 2, 2]   -> 2
    #   e.g. D[1][1] = min(D[0][0] + 2*1, D[1][0] + 1, D[0][1] + 1) = min(2, 3, 2) = 2.
    # Diagonal only (window 0): 0 + 2*1 + 2*1 = 4.
    # Frechet F: [0, 1, 2] / [2, 1, 1] / [2, 1, 1]   -> 1
    y: Series = [0.0, 2.0, 1.0]
    x: Series = [0.0, 1.0, 2.0]
    t = hourly_time(3)
    assert ours("DTW", y, x, t) == 2.0
    assert ours("DTW", y, x, t, window=0) == 4.0
    assert ours("Frechet", y, x, t) == 1.0


def test_cor_and_cort_by_hand() -> None:
    # y = [0, 1, 2], x = [0, 1, 0].
    # COR: y - y-bar = [-1, 0, 1], x - x-bar = [-1/3, 2/3, -1/3]; sum of products = 0,
    #      so r = 0 and COR = sqrt(2 (1 - 0)) = sqrt(2).
    # CORT: dy = [1, 1], dx = [1, -1], cort = (1 - 1) / (sqrt(2) sqrt(2)) = 0,
    #       f = 2 / (1 + exp(0)) = 1, Euclidean = sqrt(0 + 0 + 4) = 2, so CORT = 2 for any k.
    y: Series = [0.0, 1.0, 2.0]
    x: Series = [0.0, 1.0, 0.0]
    t = hourly_time(3)
    assert ours("COR", y, x, t) == pytest.approx(math.sqrt(2.0), rel=REL)
    assert ours("CORT", y, x, t, k=2.0) == pytest.approx(2.0, rel=REL)
    # Constant offset of 1 on 4 points: dy = dx so cort = 1, Euclidean = sqrt(4) = 2,
    # CORT = 2 / (1 + exp(k)) * 2; k = 0 gives the Euclidean distance itself.
    y2: Series = [2.0, 4.0, 3.0, 6.0]
    x2: Series = [1.0, 3.0, 2.0, 5.0]
    t2 = hourly_time(4)
    assert ours("CORT", y2, x2, t2, k=2.0) == pytest.approx(4.0 / (1.0 + math.e**2), rel=REL)
    assert ours("CORT", y2, x2, t2, k=0.0) == pytest.approx(2.0, rel=REL)


def test_time_aggregated_metrics_by_hand() -> None:
    # Hourly: t = 0, 30, 60, 90 min; y = [1, 3, 2, 4] -> hourly means [2, 3];
    # x = [2, 2, 2, 2] -> [2, 2]. RMSE = sqrt((0^2 + 1^2) / 2) = sqrt(0.5),
    # CVRMSE = sqrt(0.5) / 2 * 100 = 35.355... %.
    t = [0.0, 1800.0, 3600.0, 5400.0]
    hourly = ours("HourlyCVRMSE", [1.0, 3.0, 2.0, 4.0], [2.0, 2.0, 2.0, 2.0], t)
    assert hourly == pytest.approx(math.sqrt(0.5) / 2.0 * 100.0, rel=REL)
    # Daily: 2 days at 6 h steps. y amplitudes: day 0 = 5 - 1 = 4, day 1 = 9 - 3 = 6;
    # x amplitudes: day 0 = 4 - 1 = 3, day 1 = 7 - 1 = 6. Errors [1, 0]:
    # RMSE = sqrt(1 / 2), CVRMSE = sqrt(0.5) / mean(3, 6) * 100 = sqrt(0.5) / 4.5 * 100.
    td = [6.0 * 3600.0 * i for i in range(8)]
    y: Series = [1.0, 5.0, 2.0, 3.0, 3.0, 9.0, 4.0, 5.0]
    x: Series = [1.0, 4.0, 2.0, 3.0, 1.0, 7.0, 2.0, 3.0]
    assert ours("RMSE_24hAmp", y, x, td) == pytest.approx(math.sqrt(0.5), rel=REL)
    expected = math.sqrt(0.5) / 4.5 * 100.0
    assert ours("CVRMSE_24hAmp", y, x, td) == pytest.approx(expected, rel=REL)
