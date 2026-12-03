"""Tests for destest.results and destest.analysis (comparisons, grade, visuals, dashboards)."""

import json
from datetime import date
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
import yaml

from destest.analysis import (
    GENERAL_FUNCTIONS,
    VISUALS,
    Table,
    build_context,
    build_dashboard,
    render_html,
)
from destest.analysis.accuracy_grade import closeness_grade, closeness_scores
from destest.analysis.colors import cme_colors, tool_colors
from destest.analysis.context import ResultItem, result_items
from destest.analysis.figure_style import styled
from destest.analysis.general_comparison import VALUE_DIFFERENCES
from destest.analysis.general_comparison.physics_check import (
    heat_balance_error,
    relative_difference,
    temperature_difference,
    time_steps_below,
)
from destest.analysis.maps import contributions_pie, exercises_map
from destest.analysis.point_by_point_comparison import POINT_METRICS, reference_time_series
from destest.analysis.point_by_point_comparison.catalogue import metrics_catalogue_markdown
from destest.analysis.point_by_point_comparison.data_profiles import (
    point_value,
    profile_metric,
    profile_values,
)
from destest.analysis.point_by_point_comparison.reference_data_profiles import (
    reference_data_profile,
)
from destest.analysis.point_by_point_comparison.time_series import (
    TIME_SERIES_METRICS,
    block_values,
    series_metric,
)
from destest.analysis.timeline import Timeline, submission_timeline
from destest.analysis.visuals import Choice, rank_color
from destest.cli import main
from destest.results import (
    Submission,
    _number,
    load_cme_submissions,
    load_submission,
    read_series,
)
from destest.specs import (
    SpecError,
    cme_spec_path,
    load_cme_spec,
    load_cme_spec_file,
    load_locations_file,
)
from destest.specs.schema import DeviationLimits

RESULT_DATA = Path(__file__).resolve().parents[1] / "Result data"
CME_FOLDER = RESULT_DATA / "CME_DHN_1"
SPEC = load_cme_spec("DHN", 1)

needs_results = pytest.mark.skipif(not CME_FOLDER.is_dir(), reason="no Result data folder")


@pytest.fixture(scope="module")
def subs() -> list[Submission]:
    return load_cme_submissions(CME_FOLDER)


# ---- general comparison and metrics -----------------------------------------------------------
@pytest.mark.parametrize(
    ("name", "values", "params", "expected"),
    [
        ("steady_state", [1.0, None, 3.0, 5.0], {}, 3.0),
        ("steady_state", [1.0, 3.0, 5.0], {"last_n": 2}, 4.0),
        ("mean", [2.0, 4.0], {}, 3.0),
        ("minimum", [2.0, None, -1.0], {}, -1.0),
        ("maximum", [2.0, 7.0], {}, 7.0),
        ("final_value", [2.0, 7.0, None], {}, 7.0),
        ("total", [1.0, 2.0], {"factor": 10.0}, 30.0),
        ("integral", [0.0, 2.0, 2.0], {}, 3.0),  # time 0, 1, 2
        ("mean", [None, None], {}, None),
    ],
)
def test_data_aggregates(
    name: str, values: list[float | None], params: dict[str, Any], expected: float | None
) -> None:
    time = [float(i) for i in range(len(values))]
    assert GENERAL_FUNCTIONS[name].evaluate({"values": values}, time, params) == expected


def test_integral_in_kwh() -> None:
    f = GENERAL_FUNCTIONS["integral"]
    assert f.evaluate({"values": [1000.0, 1000.0]}, [0.0, 3600.0], {"to_unit": "kWh"}) == 1.0
    with pytest.raises(ValueError, match="to_unit"):
        f.evaluate({"values": [1.0, 1.0]}, [0.0, 1.0], {"to_unit": "kcal"})


def test_physics_checks() -> None:
    hb = GENERAL_FUNCTIONS["heat_balance_error"]
    assert hb.inputs == ["power", "m_flow", "T_hot", "T_cold"]
    data = {"power": [43890.0], "m_flow": [3600.0], "T_hot": [70.0], "T_cold": [60.0]}
    assert hb.evaluate(data, [0.0], {}) == pytest.approx(5.0)  # 41.8 kW ideal, 43.89 reported
    dt = GENERAL_FUNCTIONS["temperature_difference"]
    assert dt.optional_inputs == ["m_flow"]
    data = {"T_hot": [70.0, 40.0], "T_cold": [40.0, 38.0], "m_flow": [100.0, 0.0]}
    assert dt.evaluate(data, [0.0, 1.0], {"min_flow": 5.6}) == 30.0  # no-flow row left out
    sym = GENERAL_FUNCTIONS["relative_difference"]
    assert sym.evaluate({"a": [110.0], "b": [90.0]}, [0.0], {}) == pytest.approx(20.0)
    below = GENERAL_FUNCTIONS["time_steps_below"]
    assert below.required_parameters == {"threshold"}
    data = {"values": [27.0, 27.95, 30.0, 15.0], "m_flow": [10.0, 10.0, 10.0, 0.0]}
    assert below.evaluate(data, [0.0, 1.0, 2.0, 3.0], {"threshold": 28, "min_flow": 5.6}) == 1


def test_value_differences() -> None:
    assert VALUE_DIFFERENCES["relative_deviation"](110.0, 100.0) == pytest.approx(10.0)
    assert VALUE_DIFFERENCES["relative_deviation"](1.0, 0.0) is None
    assert VALUE_DIFFERENCES["absolute_deviation"](110.0, 100.0) == 10.0


def test_point_by_point_metrics() -> None:
    y, ref = [1.0, 3.0, None], [2.0, 2.0, 2.0]
    assert POINT_METRICS["MBE"](y, ref) == pytest.approx(0.0)
    assert POINT_METRICS["NMBE"](y, ref) == pytest.approx(0.0)
    assert POINT_METRICS["CVRMSE"](y, ref) == pytest.approx(50.0)
    assert POINT_METRICS["RMSE"](y, ref) == pytest.approx(1.0)
    assert POINT_METRICS["MAE"](y, ref) == pytest.approx(1.0)
    assert POINT_METRICS["MaxAE"](y, ref) == pytest.approx(1.0)


@pytest.mark.parametrize("name", sorted(POINT_METRICS))
def test_every_metric_is_ideal_for_a_perfect_fit(name: str) -> None:
    x = [10.0, 12.0, 15.0, 11.0, 13.0, 14.0]
    metric = POINT_METRICS[name]
    value = metric(x, x)
    if name in {"TheilUm", "TheilUv", "TheilUc", "ACF", "rMAE", "sd_error"}:
        assert value is None  # undefined for a perfect fit, no baseline, or a single period
    else:
        assert value == pytest.approx(metric.ideal(x))
    assert metric.full_name
    assert metric.unit in {"X", "X^2", "%", "-"}


def test_tr314_corrections() -> None:
    y, x = [1.0, 2.0, 4.0], [1.0, 2.0, 3.0]
    assert POINT_METRICS["MedianAPE"](y, x) == pytest.approx(0.0)
    assert POINT_METRICS["MaxAPE"](y, x) == pytest.approx(100 / 3)
    assert POINT_METRICS["IA"](x, x) == 100.0  # Willmott: 1 - ..., optimum 100 %
    assert POINT_METRICS["R2"](y, x) == pytest.approx(1 - 1 / 2)  # 1 - RSS / TSS
    theil = [POINT_METRICS[k](y, x) for k in ("TheilUm", "TheilUv", "TheilUc")]
    assert sum(t or 0.0 for t in theil) == pytest.approx(1.0)
    assert POINT_METRICS["Cov"].ideal(x) == pytest.approx(1.0)  # Var(x)


def test_metrics_catalogue_page_is_current() -> None:
    # docs/comparison-metrics.md is written by scripts/make_metrics_doc.py from the code
    doc = Path(__file__).resolve().parents[1] / "docs" / "comparison-metrics.md"
    assert doc.read_text(encoding="utf-8") == metrics_catalogue_markdown(), (
        "run: uv run python scripts/make_metrics_doc.py"
    )
    for name in POINT_METRICS:
        assert f"`{name}`" in doc.read_text(encoding="utf-8")


def test_reference_time_series_uses_the_most_common_length() -> None:
    ref = reference_time_series([[1.0, 2.0], [3.0, 4.0], [5.0, 6.0], [9.0]], "median")
    assert ref == [3.0, 4.0]


# ---- loading submissions -------------------------------------------------------------------
@needs_results
def test_load_submissions(subs: list[Submission]) -> None:
    assert len(subs) == 7
    trnsys = next(s for s in subs if s.label.startswith("TRNSYS 2022"))
    assert trnsys.label == "TRNSYS 2022 - C. Felsmann (TUD)"
    assert trnsys.series["time"] == [float(t) for t in range(10)]
    assert trnsys.metadata["modeller"]["institution_city"] == "Dresden"


def test_load_submission_refuses_invalid_files(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Not a valid ResultData file name"):
        load_submission(tmp_path / "results.csv")
    folder = tmp_path / "CME_DHN_1"
    folder.mkdir()
    bad = folder / "ResultData_DESTEST_CME_DHN_1_T_1_I_A_B_2022_01_01_12_00_00.csv"
    bad.write_text("Elapsed time [s]\n0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="content errors"):
        load_submission(bad)
    assert load_submission(bad, require_valid=False).series["time"] == [0.0]


# ---- context: the numbers behind every dashboard ---------------------------------------------
@needs_results
def test_context_items_and_reference(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs)
    # 18 steady-state values + 3 physics checks + 2 profiles x 2 metrics
    assert len(ctx.items) == 25
    assert ctx.reference["T_supply_i"] == pytest.approx(70.0, abs=0.01)
    assert ctx.reference["heat_balance_source"] == 0  # target, not the median
    assert ctx.reference["supply_temperature_profile:MBE"] == 0  # ideal value of MBE
    laluce = next(s for s in subs if "Laluce" in s.label)
    assert ctx.values[laluce.id]["Q_supplied"] == pytest.approx(308203)
    assert ctx.values[laluce.id]["heat_balance_source"] == pytest.approx(-1.74, abs=0.01)
    vicus = next(s for s in subs if s.label.startswith("SIM VICUS"))
    assert ctx.metric("relative_deviation", vicus, "Q_loss_supply_i_h") == pytest.approx(
        31.6, abs=0.1
    )
    # steady state: deviation of the value equals the NMBE of the time series
    assert ctx.metric("NMBE", vicus, "Q_loss_supply_i_h") == pytest.approx(
        ctx.metric("relative_deviation", vicus, "Q_loss_supply_i_h"), abs=0.01
    )
    trnsys = next(s for s in subs if s.label.startswith("TRNSYS 2022"))
    assert ctx.values[trnsys.id]["pressure_drop_symmetry"] == pytest.approx(-7.89, abs=0.01)
    assert len({ctx.colors[s.id] for s in subs}) == 7


# ---- visuals -----------------------------------------------------------------------------------
@needs_results
@pytest.mark.parametrize("name", sorted(VISUALS))
def test_every_visual_builds_and_is_json(subs: list[Submission], name: str) -> None:
    ctx = build_context(SPEC, subs)
    per_visual: dict[str, dict[str, Any]] = {
        "profile": {"items": ["T_supply_i", "T_supply_h"], "x_labels": ["i", "h"]},
        "time_series": {"columns": ["T_supply_i"], "show_reference": True},
        "carpet": {"column": "Q_supplied", "period": 5},
        "value_bar": {"items": ["Q_supplied"]},
    }
    options = per_visual.get(name, {})
    result = VISUALS[name].builder(ctx, **options)
    if isinstance(result, Table):
        assert result.rows
        assert all(len(r) == len(result.headers) for r in result.rows)
    elif isinstance(result, Choice):
        assert result.options
        for option in result.options.values():
            assert isinstance(option, Timeline) or (option["data"] and "layout" in option)
    elif isinstance(result, Timeline):
        assert result.months
        assert result.cells
    else:
        assert result["data"]
        assert "layout" in result
    json.dumps(result.to_dict() if isinstance(result, Table | Choice | Timeline) else result)


@needs_results
def test_results_table_marks_large_deviations(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs)
    table = VISUALS["results_table"].builder(ctx, items=["Q_loss_supply_i_h"])
    assert isinstance(table, Table)
    assert table.headers[:5] == [
        "Compared item",
        "Weight",
        "Target",
        "Acceptable deviation",
        "Critical deviation",
    ]
    assert table.rows[0][0] == "Closeness to target [0-100]"
    # weights of all items, also those not shown: 6 values + 3 checks + 4 profile metrics
    assert table.rows[0][1] == "13 (sum)"
    row = table.rows[1]
    assert row[1] == "1"
    assert row[2].endswith("(reference: median of 7)")
    assert row[3:5] == ["±5 %", "±20 %"]  # default_limits of CME_DHN_1
    assert table.classes[1][3:5] == ["warn", "bad"]  # limit cells in the highlight colours
    assert "bad" in table.classes[1][5:]  # SIM VICUS and TRNSYS 2021 are > 20 % off
    assert table.classes[0][2] == "ref score"  # closeness row: shaded under "Target"
    assert table.filter_columns == [0]  # filter on the compared items, no sorting
    assert not table.sortable
    assert table.role(0) == "pin"  # the grade row stays when filtering
    n = len(table.headers)
    assert table.column_filter == list(range(5, n))  # the submission columns can be hidden
    assert table.row_filters  # ... also by the values of a row (range, highlighted)
    checks = VISUALS["results_table"].builder(ctx, items=["substation_temperature_difference"])
    assert isinstance(checks, Table)
    assert checks.rows[1][2:5] == ["30 (target)", "±0.1 K", "±0.5 K"]
    assert "%" not in checks.rows[1][5]  # no deviation in % for a target
    vicus = next(i for i, h in enumerate(checks.headers) if h.startswith("SIM VICUS"))
    old = next(i for i, h in enumerate(checks.headers) if h.startswith("TRNSYS 2021"))
    assert checks.classes[1][vicus] == "warn"  # 29.59 K: 0.41 K from 30 (0.1 < 0.41 < 0.5)
    assert checks.classes[1][old] == "bad"  # 29.48 K: 0.52 K from 30
    metric = VISUALS["results_table"].builder(ctx, items=["supply_temperature_profile:MBE"])
    assert isinstance(metric, Table)
    assert metric.rows[1][2:5] == ["0 (ideal)", "±0.1 °C", "±0.3 °C"]
    no_weights = VISUALS["results_table"].builder(ctx, weights=False, limits=False)
    assert isinstance(no_weights, Table)
    assert no_weights.headers[1] == "Target"


@needs_results
def test_item_selections(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs)
    assert len(ctx.item_keys("all")) == 25
    assert len(ctx.item_keys("general")) == 21  # 18 values + 3 physics checks
    aggregates = ctx.item_keys("aggregates")
    assert len(aggregates) == 18
    assert "heat_balance_source" not in aggregates


@needs_results
def test_tables_are_ordered_by_grade(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs)
    by_grade = sorted(subs, key=lambda s: -(ctx.closeness[s.id] or 0.0))
    table = VISUALS["results_table"].builder(ctx)
    assert isinstance(table, Table)
    assert table.headers[5:] == [s.label for s in by_grade]  # best on the left
    assert table.headers[5].startswith("Modelica Buildings - M. Frandsen")
    contributions = VISUALS["data_check_table"].builder(ctx)
    assert isinstance(contributions, Table)
    assert [r[0] for r in contributions.rows] == [s.label for s in by_grade]  # best on top
    plain = VISUALS["data_check_table"].builder(ctx, ranked=False)
    assert isinstance(plain, Table)
    assert [r[0] for r in plain.rows] == [s.label for s in ctx.focus]


@needs_results
def test_results_table_puts_zero_weight_items_last(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs)
    table = VISUALS["results_table"].builder(ctx)
    assert isinstance(table, Table)
    labels = [r[0] for r in table.rows]
    sep = next(i for i, x in enumerate(labels) if x.startswith("Not counted in the grade"))
    assert sep == 1 + 13  # closeness row + the 13 counted items
    assert all(r[1] == "0" for r in table.rows[sep + 1 :])  # then the 12 temperatures
    assert table.role(sep) == "group"  # hidden by the filters when none of its rows is shown
    assert len(table.rows) == sep + 1 + 12
    assert all(len(r) == len(table.headers) for r in table.rows)
    plain = VISUALS["results_table"].builder(ctx, zero_weight_last=False)
    assert isinstance(plain, Table)
    assert len(plain.rows) == 1 + 25  # spec order, no separator


# ---- closeness to target ---------------------------------------------------------------
def test_closeness_scores_and_grade() -> None:
    scores = closeness_scores({"a": 1.0, "b": 3.0, "c": 2.0, "d": None}, 1.0)
    assert scores == {"a": 100.0, "b": 0.0, "c": 50.0, "d": None}
    assert closeness_scores({"a": 2.0, "b": 2.0}, 1.0) == {"a": 100.0, "b": 100.0}
    assert closeness_scores({"a": 2.0}, None) == {"a": None}
    assert closeness_grade([100.0, 0.0, None]) == 50.0
    assert closeness_grade([None]) is None
    assert closeness_grade([100.0, 0.0], [3.0, 1.0]) == 75.0
    assert closeness_grade([100.0, 0.0], [1.0, 0.0]) == 100.0  # weight 0: not counted
    with pytest.raises(ValueError, match="one weight per score"):
        closeness_grade([100.0], [1.0, 1.0])


@needs_results
def test_closeness_of_cme_dhn_1(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs)
    grades = {s.label: ctx.closeness[s.id] for s in subs}
    assert all(g is not None and 0 <= g <= 100 for g in grades.values())
    worst = min(subs, key=lambda s: ctx.closeness[s.id] or 0.0)
    # TRNSYS 2021 (heat loss +37 %, dp asymmetry) and SIM VICUS (heat loss +32 %) are last
    assert worst.label.startswith(("TRNSYS 2021", "SIM VICUS"))
    assert ctx.closeness_rank(worst) == (7, 7)
    # the grade is the weighted mean of the item scores (12 temperatures weight 0)
    weights = {i.key: i.weight for i in ctx.items}
    assert weights["T_supply_h"] == 0
    assert weights["T_return_district"] == 0
    assert weights["m_flow_supply_i"] == 1
    assert weights["dp_return_i_h"] == 1
    assert weights["supply_temperature_profile:CVRMSE"] == 1
    counted = [k for k, w in weights.items() if w > 0]
    assert len(counted) == 13
    expected = sum(ctx.scores[worst.id][k] or 0 for k in counted) / len(counted)
    assert ctx.closeness[worst.id] == pytest.approx(expected)


@needs_results
def test_weights_change_the_grade(subs: list[Submission]) -> None:
    assert SPEC.analysis is not None
    first = SPEC.analysis.general_comparison[0].key
    general = [
        g.model_copy(update={"weight": 1.0 if g.key == first else 0.0})
        for g in SPEC.analysis.general_comparison
    ]
    analysis = SPEC.analysis.model_copy(
        update={"general_comparison": general, "point_by_point_comparison": None}
    )
    ctx = build_context(SPEC.model_copy(update={"analysis": analysis}), subs)
    for s in subs:  # only the first item counts
        assert ctx.closeness[s.id] == ctx.scores[s.id][first]


@needs_results
def test_submission_table_has_dates_issues_and_closeness(subs: list[Submission]) -> None:
    renamed = VISUALS["data_check_table"].builder(build_context(SPEC, subs), first_column="X")
    assert isinstance(renamed, Table)
    assert renamed.headers[0] == "X"
    table = VISUALS["data_check_table"].builder(build_context(SPEC, subs))
    assert isinstance(table, Table)
    assert table.headers == [
        "Submission",
        "Created",
        "Data file",
        "Metadata file",
        "Closeness to target [0-100]",
        "Errors",
        "Warnings",
    ]
    # a filter in every header but the closeness grade (sorted instead)
    assert table.filter_columns == [0, 1, 2, 3, 5, 6]
    assert table.sortable
    assert table.column_filter == [1, 2, 3, 4, 5, 6]  # columns button: all but the first
    plain = VISUALS["data_check_table"].builder(build_context(SPEC, subs), filters=False)
    assert isinstance(plain, Table)
    assert plain.filter_columns is None
    assert plain.column_filter is None
    laluce = next(r for r in table.rows if "Laluce" in r[0])
    assert laluce[1] == "2022-01-01 12:00"
    assert "(rank" in laluce[4]
    assert laluce[5] == "-"
    assert "content/consistency: Heat supplied" in laluce[6]
    # one line per issue; a warning found in both files is shown once, marked with both
    lines = laluce[6].split("\n")
    assert "[data + metadata] name/tool_version: Modelling tool version 'Buildings'" in lines[0]
    assert any(line.startswith("[data] content/consistency: Heat supplied") for line in lines)
    assert table.full_width
    assert table.alignment(1) == "center"
    best = next(r for r in table.rows if "(rank 1 of" in r[4])
    assert table.color(table.rows.index(best), 4) == rank_color(1, 7) == "#8fd19e"


@needs_results
def test_closeness_bar_ranks_best_first(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs)
    fig = VISUALS["closeness_bar"].builder(ctx, colors="rank")
    assert isinstance(fig, dict)
    bar = fig["data"][0]
    assert bar["y"] == sorted(bar["y"], reverse=True)
    assert bar["marker"]["color"][0] == rank_color(1, 7)
    assert bar["marker"]["color"][-1] == rank_color(7, 7)
    assert bar["x"][0].startswith("Modelica Buildings<br>M. Frandsen")  # grade 94.2


@needs_results
def test_closeness_bar_selected_keeps_the_overall_rank(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs, [subs[0], subs[1]])
    fig = VISUALS["closeness_bar"].builder(ctx, colors="rank", submissions="selected")
    assert isinstance(fig, dict)
    bar = fig["data"][0]
    assert len(bar["x"]) == 2
    ranks = [int(r.split()[1]) for r in bar["customdata"]]
    assert ranks == sorted(ranks)
    assert all(r.endswith("of 7") for r in bar["customdata"])
    assert bar["marker"]["color"] == [rank_color(r, 7) for r in ranks]
    with pytest.raises(ValueError, match="submissions must be"):
        VISUALS["closeness_bar"].builder(ctx, submissions="some")


def test_rank_colors_go_from_green_to_pale_red() -> None:
    colors = [rank_color(r, 4) for r in range(1, 5)]
    assert colors[0] == "#8fd19e"
    assert colors[-1] == "#f7c6c5"
    assert len(set(colors)) == 4
    assert rank_color(1, 1) == "#8fd19e"


@needs_results
def test_bars_have_readable_labels_and_a_reference_legend(subs: list[Submission]) -> None:
    fig = VISUALS["value_bar"].builder(build_context(SPEC, subs), items=["Q_supplied"])
    assert isinstance(fig, dict)
    bars = [t for t in fig["data"] if t["type"] == "bar"]
    assert bars[0]["x"][0].count("<br>") == 2  # tool + version / modeller / institution
    ref = [t for t in fig["data"] if t["type"] == "scatter"]
    assert ref[0]["name"] == "Reference (median of 7) (dashed line)"
    assert ref[0]["line"]["dash"] == "dash"


@needs_results
def test_exercises_map_colours_by_cme(subs: list[Submission]) -> None:
    fig = exercises_map({"CME_DHN_1": subs, "CME_DHN_2": subs[:1]})
    assert [t["name"] for t in fig["data"]] == ["CME_DHN_1", "CME_DHN_2"]
    assert all(t["type"] == "scattermap" for t in fig["data"])
    assert "updatemenus" not in fig["layout"]  # one colour field only: no menu
    assert fig["layout"]["map"]["style"] == "carto-positron"
    one = exercises_map({"CME_DHN_1": subs})
    assert one["layout"]["showlegend"] is True  # legend shown even with a single exercise


@needs_results
def test_exercises_map_series_shades_and_tools(subs: list[Submission]) -> None:
    fig = exercises_map({"CME_DHN_2": subs[:1], "CME_DHN_1": subs, "CME_DCN_1": subs[:1]})
    colors = {t["name"]: t["marker"]["color"] for t in fig["data"]}
    assert list(colors) == ["CME_DCN_1", "CME_DHN_1", "CME_DHN_2"]  # series, then number
    assert colors == cme_colors(colors)
    by_tool = exercises_map({"CME_DHN_1": subs}, color_by="tool")
    names = [t["name"] for t in by_tool["data"]]
    assert {"Modelica", "TRNSYS"} <= set(names)
    assert by_tool["layout"]["legend"]["title"]["text"] == "Modelling tool"
    with pytest.raises(ValueError, match="color_by"):
        exercises_map({"CME_DHN_1": subs}, color_by="city")


@needs_results
def test_contributions_pie_counts_and_colours(subs: list[Submission]) -> None:
    pie = contributions_pie({"CME_DHN_1": subs, "CME_DHN_2": subs[:2]})["data"][0]
    assert pie["labels"] == ["CME_DHN_1", "CME_DHN_2"]
    assert pie["values"] == [7, 2]
    assert pie["marker"]["colors"] == list(cme_colors(["CME_DHN_1", "CME_DHN_2"]).values())
    by_tool = contributions_pie({"CME_DHN_1": subs}, color_by="tool")["data"][0]
    assert dict(zip(by_tool["labels"], by_tool["values"], strict=True))["Modelica"] == 3
    country = contributions_pie({"CME_DHN_1": subs}, color_by="country")
    assert country["layout"]["legend"]["title"]["text"] == "Country"


@needs_results
def test_contributions_pie_visual_of_one_cme(subs: list[Submission]) -> None:
    choice = VISUALS["contributions_pie"].builder(build_context(SPEC, subs))
    assert isinstance(choice, Choice)
    assert list(choice.options) == ["Modelling tool", "Institution", "Country"]  # no Exercise
    by_tool = choice.options["Modelling tool"]
    assert isinstance(by_tool, dict)
    assert sum(by_tool["data"][0]["values"]) == 7
    one = VISUALS["contributions_pie"].builder(build_context(SPEC, subs), color_by=["country"])
    assert isinstance(one, dict)  # a single option: a plain figure, no switch


def test_cme_colors_light_to_dark_per_series() -> None:
    c = cme_colors(["CME_DHN_3", "CME_DHN_1", "CME_DHN_2", "CME_XYZ_1"])
    lightness = [sum(int(c[n][i : i + 2], 16) for i in (1, 3, 5)) for n in sorted(c)[:3]]
    assert lightness == sorted(lightness, reverse=True)  # DHN_1 lightest, DHN_3 darkest
    assert list(c.values()).count(c["CME_XYZ_1"]) == 1  # unknown series: its own colour


@needs_results
def test_submission_timeline_months_up_to_today(subs: list[Submission]) -> None:
    tl = submission_timeline({"CME_DHN_1": subs}, today=date(2026, 11, 24))
    first, last = tl.months[0], tl.months[-1]
    assert (first.year, first.month) == (2021, 1)  # oldest submission (TRNSYS 2021)
    assert (last.year, last.month) == (2026, 11)  # the current month is the last column
    assert len(tl.months) == 6 * 12 - 1
    jan_2022 = next(m for m in tl.months if (m.year, m.month) == (2022, 1))
    assert len(jan_2022.cells) == 5
    assert tl.height == 5
    assert sum(len(m.cells) for m in tl.months) == len(subs)
    empty = submission_timeline({}, today=date(2026, 11, 24))
    assert len(empty.months) == 24
    assert empty.height == 0


@needs_results
def test_metadata_table_all_sections(subs: list[Submission]) -> None:
    table = VISUALS["metadata_table"].builder(build_context(SPEC, subs, [subs[0]]), sections="all")
    assert isinstance(table, Table)
    fields = [r[0] for r in table.rows]
    assert "submission_info.result_data_file" in fields
    assert "modeller.institution_city" in fields
    assert "deviations" in fields
    assert "metadata_format_version" not in fields


@needs_results
def test_contributions_map(subs: list[Submission]) -> None:
    choice = VISUALS["contributions_map"].builder(
        build_context(SPEC, subs), color_by=["modelling_tool.name", "modeller.institution"]
    )
    assert isinstance(choice, Choice)
    assert choice.label == "Colour by"
    assert list(choice.options) == ["Modelling tool", "Institution"]  # one map per field
    fig = choice.options["Modelling tool"]
    assert isinstance(fig, dict)
    assert sum(len(t["lat"]) for t in fig["data"]) == 7  # every submission placed once
    assert {t["name"] for t in fig["data"]} == {"CitySim", "Modelica", "SIM VICUS", "TRNSYS"}
    assert "updatemenus" not in fig["layout"]  # the switch is outside the figure
    assert fig["layout"]["legend"]["title"]["text"] == "Modelling tool"
    tools = tool_colors(["CitySim", "Modelica", "SIM VICUS", "TRNSYS"])
    assert {t["name"]: t["marker"]["color"] for t in fig["data"]} == tools  # as on home page
    # markers sharing a city (3 x TUD in Dresden) are spread apart
    by_institution = choice.options["Institution"]
    assert isinstance(by_institution, dict)
    tud = next(t for t in by_institution["data"] if t["name"] == "TUD")
    assert len(set(zip(tud["lat"], tud["lon"], strict=True))) == 3


@needs_results
def test_contributions_timeline(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs)
    tl = VISUALS["contributions_timeline"].builder(ctx, color_by=["tool"])
    assert isinstance(tl, Timeline)  # a single option: no switch
    assert tl.color_by == "tool"
    assert len(tl.cells) == 7
    assert tl.months[-1].year == date.today().year  # ends at the current month
    assert set(tl.colors()) == {"CitySim", "Modelica", "SIM VICUS", "TRNSYS"}
    choice = VISUALS["contributions_timeline"].builder(ctx)  # default: tool, institution, country
    assert isinstance(choice, Choice)
    assert list(choice.options) == ["Modelling tool", "Institution", "Country"]
    by_institution = choice.options["Institution"]
    assert isinstance(by_institution, Timeline)
    assert set(by_institution.colors()) == {"AAU", "Idiap", "TUD"}
    # same colours as the map, for the same values
    map_choice = VISUALS["contributions_map"].builder(ctx, color_by=["modeller.institution"])
    assert isinstance(map_choice, Choice)
    map_fig = map_choice.options["Institution"]
    assert isinstance(map_fig, dict)
    assert {t["name"]: t["marker"]["color"] for t in map_fig["data"]} == by_institution.colors()
    overview = build_dashboard(SPEC, subs, "overview")
    panel = next(p for p in overview.panels if p.visual == "contributions_timeline")
    assert panel.choice is not None
    assert panel.figure is None
    page = render_html(overview)
    assert 'class="tl-scroll"' in page
    assert "Colour by: Modelling tool" in page
    json.dumps(overview.to_dict())


def test_locations_file_is_checked(tmp_path: Path) -> None:
    p = tmp_path / "l.yaml"
    p.write_text("schema_version: 1\ncities:\n  Dresden:\n    lat: 51\n    lon: 13\n")
    with pytest.raises(SpecError, match="City, Country"):
        load_locations_file(p)
    p.write_text("schema_version: 1\ncountries:\n  X:\n    lat: 91\n    lon: 0\n")
    with pytest.raises(SpecError, match="lat"):
        load_locations_file(p)


def test_carpet_cuts_the_series_into_periods() -> None:
    sub = Submission(
        path=Path("x.csv"),
        cme="CME_DHN_1",
        name_parts={},
        series={"Q_supplied": [float(i) for i in range(48)], "time": [float(i) for i in range(48)]},
    )
    fig = VISUALS["carpet"].builder(build_context(SPEC, [sub]), column="Q_supplied", period=24)
    assert isinstance(fig, dict)
    z = fig["data"][0]["z"]
    assert len(z) == 2
    assert z[1][0] == 24.0


@needs_results
def test_deviation_table_groups_and_scale(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs)
    groups = {"Heat": ["Q_supplied", "Q_loss_supply_i_h"], "Hydraulics": ["m_flow_supply_i"]}
    table = VISUALS["deviation_table"].builder(ctx, groups=groups)
    assert isinstance(table, Table)
    assert table.headers[0] == "Variable"
    assert len(table.headers) == 1 + len(subs)
    pairs = zip(table.rows, table.classes, strict=True)
    group_rows = [row[0] for row, cls in pairs if "group" in cls]
    assert group_rows == ["HEAT", "HYDRAULICS"]
    assert len(table.rows) == 2 + 3
    assert table.header_dots[0] == ""
    assert all(d.startswith("#") for d in table.header_dots[1:])
    # default colour scale: up to the largest deviation shown (here > 20 %, the heat loss)
    devs = [abs(v) for row in table.data for v in row[1:] if isinstance(v, float)]
    assert table.scale is not None
    assert table.scale["high"] == f"+{max(devs):.3g} %"
    assert max(devs) > 20
    fixed = VISUALS["deviation_table"].builder(ctx, groups=groups, limit=5)
    assert isinstance(fixed, Table)
    assert fixed.scale is not None
    assert fixed.scale["low"] == "\u22125 %"
    overview = build_dashboard(SPEC, subs, "overview")
    titles = [p.title for p in overview.panels if p.visual == "deviation_table"]
    assert titles == [
        "Aggregated data: Deviation from the target (median of 7 submissions)",
        "Physics validity: Deviation from the target",  # physics checks: their own targets
    ]
    sections = list(dict.fromkeys(p.section for p in overview.panels if p.section))
    assert sections == [
        "Aggregated data analysis",
        "Physics validity analysis",
        "Time series analysis",  # steady-state check only (no point-by-point metrics)
        "Data profile analysis",
    ]
    # the metric bars of each profile: in the card of their graph
    panels = overview.panels
    attached = [(a.visual, b.visual) for a, b in pairwise(panels) if b.same_card]
    assert attached == [("profile", "value_bar")] * 2
    assert "Comparison with the reference profile" in render_html(overview)


@needs_results
def test_deviation_table_of_physics_checks_in_their_units(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs)
    keys = ["heat_balance_source", "substation_temperature_difference"]
    table = VISUALS["deviation_table"].builder(ctx, items=keys)
    assert isinstance(table, Table)
    assert table.rows[1][0].endswith("[K]")  # deviation from 30 K, in K
    assert table.scale is not None
    assert table.scale["high"] == "+critical limit"
    vicus = next(i for i, h in enumerate(table.headers) if h.startswith("SIM VICUS"))
    assert table.rows[1][vicus] == "\u22120.41"  # 29.59 K against 30 K


@needs_results
def test_label_leaves_out_an_unknown_tool_version(subs: list[Submission]) -> None:
    vicus = next(s for s in subs if s.name_parts.get("tool") == "SIM VICUS")
    assert vicus.label == "SIM VICUS - H. Hirsch (TUD)"  # version "-" in the file name
    assert vicus.tick_label.startswith("SIM VICUS<br>")


@needs_results
def test_value_table_for_one_submission(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs, [subs[0]])
    groups = {"Heat": ["Q_supplied"], "Physics checks": ["substation_temperature_difference"]}
    table = VISUALS["value_table"].builder(ctx, groups=groups)
    assert isinstance(table, Table)
    assert table.headers == ["Variable", subs[0].label, "Target"]
    assert [r[0] for r in table.rows] == [
        "HEAT",
        ctx.item_label("Q_supplied"),
        "PHYSICS CHECKS",
        ctx.item_label("substation_temperature_difference"),
    ]
    assert table.rows[1][2].endswith("(median of 7)")
    assert table.rows[3][2] == "30 (target)"
    detail = build_dashboard(SPEC, subs, "detail", [subs[0]])
    assert detail.panels[0].visual == "metadata_table"  # right below the CME description
    assert "value_bar" not in {p.visual for p in detail.panels}  # tables instead of bars
    sections = list(dict.fromkeys(p.section for p in detail.panels if p.section))
    assert sections == [
        "Aggregated data analysis",
        "Physics validity analysis",
        "Time series analysis",
        "Data profile analysis",
    ]


@needs_results
def test_profile_switch_values_and_difference_from_reference(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs)
    keys = ["T_supply_i", "T_supply_h"]
    result = VISUALS["profile"].builder(ctx, items=keys, x_labels=["i", "h"])
    assert isinstance(result, Choice)
    assert list(result.options) == ["Values", "Difference from reference"]
    values, diff = result.options["Values"], result.options["Difference from reference"]
    assert isinstance(values, dict)
    assert isinstance(diff, dict)
    first = subs[0]
    v = ctx.values[first.id]["T_supply_h"]
    r = ctx.reference["T_supply_h"]
    assert v is not None
    assert r is not None
    assert diff["data"][0]["y"][1] == pytest.approx(v - r)
    assert diff["data"][-1]["y"] == [0.0, 0.0]  # the reference: 0 everywhere
    assert diff["layout"]["yaxis"]["title"]["text"] == "\u0394 [°C]"  # no y_title given here
    plain = VISUALS["profile"].builder(ctx, items=keys, difference=False)
    assert isinstance(plain, dict)


@needs_results
def test_time_series_switch_values_and_difference(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs)
    result = VISUALS["time_series"].builder(ctx, columns=["T_return_i"], show_reference=True)
    assert isinstance(result, Choice)
    diff = result.options["Difference from reference"]
    assert isinstance(diff, dict)
    ref = ctx.series_reference("T_return_i")
    first = subs[0].series["T_return_i"]
    assert first[0] is not None
    assert ref[0] is not None
    assert diff["data"][0]["y"][0] == pytest.approx(first[0] - ref[0])
    assert diff["layout"]["yaxis"]["title"]["text"].startswith("\u0394 ")
    plain = VISUALS["time_series"].builder(ctx, columns=["T_return_i"], difference=False)
    assert isinstance(plain, dict)


@needs_results
def test_value_bars_by_family(subs: list[Submission]) -> None:
    ctx = build_context(SPEC, subs)
    groups = {"Supply temperatures": ["T_supply_i", "T_supply_h"], "Heat": ["Q_supplied"]}
    fig = VISUALS["value_bar"].builder(ctx, groups=groups)
    assert isinstance(fig, dict)
    bars = [t for t in fig["data"] if t["type"] == "bar"]
    assert len(bars) == 3
    texts = [a["text"] for a in fig["layout"]["annotations"]]
    assert "<b>SUPPLY TEMPERATURES</b>" in texts
    assert "<b>HEAT</b>" in texts
    # temperatures close together: y axis zoomed around them, not from 0
    assert fig["layout"]["yaxis"]["range"][0] > 60
    legend = [t["name"] for t in fig["data"] if t["type"] == "scatter"]
    assert len(legend) == len(subs) + 1  # the submissions and the dashed reference
    # one chart above the other, wide enough for the bars (scrolls when there are many)
    assert fig["layout"]["xaxis"]["domain"] == fig["layout"]["xaxis3"]["domain"]
    assert fig["layout"]["meta"]["min_width"] == 70 * len(subs) + 140


def test_figure_style_keeps_the_figure_settings() -> None:
    figure = {
        "data": [{"type": "scatter", "mode": "lines", "line": {"color": "#123456"}}],
        "layout": {"yaxis": {"title": {"text": "°C"}}, "legend": {"orientation": "h"}},
    }
    out = styled(figure)
    assert out["data"][0]["line"] == {"width": 2, "color": "#123456"}
    assert out["layout"]["yaxis"]["title"]["text"] == "°C"
    assert out["layout"]["yaxis"]["gridcolor"]
    assert out["layout"]["legend"]["orientation"] == "h"
    assert out["layout"]["plot_bgcolor"] == "#ffffff"


# ---- dashboards ----------------------------------------------------------------------------------
@needs_results
def test_dashboards_of_cme_dhn_1(subs: list[Submission]) -> None:
    assert SPEC.analysis is not None
    overview = build_dashboard(SPEC, subs, "overview")
    assert len(overview.panels) == len(SPEC.analysis.dashboards.overview)
    assert len(overview.submissions) == 7
    detail = build_dashboard(SPEC, subs, "detail", [subs[0]])
    assert detail.submissions == [subs[0].label]
    assert detail.title.endswith(subs[0].label)
    comparison = build_dashboard(SPEC, subs, "comparison", subs[:2])
    page = render_html(comparison)
    assert page.startswith("<!DOCTYPE html>")
    assert "Plotly.newPlot" in page
    assert "Reference: Median of all valid submissions (currently 7)" in page
    json.dumps(comparison.to_dict())


@needs_results
def test_dashboard_needs_the_right_selection(subs: list[Submission]) -> None:
    with pytest.raises(ValueError, match="exactly one"):
        build_dashboard(SPEC, subs, "detail", subs[:2])
    with pytest.raises(ValueError, match="at least one"):
        build_dashboard(SPEC, subs, "comparison", [])
    with pytest.raises(ValueError, match="kind must be"):
        build_dashboard(SPEC, subs, "summary")


@needs_results
def test_cli_dashboard(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "o.html"
    assert main(["dashboard", "CME_DHN_1", "--folder", str(CME_FOLDER), "-o", str(out)]) == 0
    assert "<table>" in out.read_text(encoding="utf-8")
    js = tmp_path / "d.json"
    args = ["dashboard", "CME_DHN_1", "--folder", str(CME_FOLDER), "--kind", "detail"]
    assert main([*args, "--submission", "Laluce", "-o", str(js)]) == 0
    assert json.loads(js.read_text(encoding="utf-8"))["kind"] == "detail"
    assert main([*args, "--submission", "Modelica"]) == 2  # matches 3
    assert "matches 3" in capsys.readouterr().err


# ---- the analysis section of a spec file is checked on load ----------------------------------------
def panel(analysis: dict[str, Any], dashboard: str, visual: str) -> dict[str, Any]:
    """The first panel of a dashboard with this visual (by name, so adding panels is safe)."""
    return next(p for p in analysis["dashboards"][dashboard] if p["visual"] == visual)


def general(analysis: dict[str, Any], key: str) -> dict[str, Any]:
    """The general-comparison entry with this key."""
    return next(g for g in analysis["general_comparison"] if g["key"] == key)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda a: a["general_comparison"][0].update(function="median"), "unknown 'median'"),
        (lambda a: a["general_comparison"][0].update(params={"last": 2}), "has no parameter last"),
        (lambda a: a["general_comparison"][0].update(column="T_x"), "'T_x' is not a column"),
        (
            lambda a: a["general_comparison"].append(dict(a["general_comparison"][0])),
            "key used more than once",
        ),
        (lambda a: a["general_comparison"][0].update(weight=-1), "greater than or equal to 0"),
        (lambda a: general(a, "heat_balance_source")["inputs"].pop("power"), "needs the input"),
        (
            lambda a: general(a, "heat_balance_source")["inputs"].update(x="T_supply_i"),
            "no input x",
        ),
        (lambda a: a["general_comparison"][0].update(inputs={"a": "T_supply_i"}), "either"),
        (lambda a: a["point_by_point_comparison"]["metrics"].append("XYZ"), "unknown metric"),
        (
            lambda a: a["point_by_point_comparison"]["metrics"].append("HourlyCVRMSE"),
            "unknown metric",  # time-series metric, but CME_DHN_1 compares profiles only
        ),
        (
            lambda a: a["point_by_point_comparison"]["data_profiles"][0]["points"].__setitem__(
                0, "T_x"
            ),
            "'T_x' is not a column",
        ),
        (
            lambda a: panel(a, "overview", "contributions_map").update(visual="pie"),
            "unknown 'pie'",
        ),
        (
            lambda a: panel(a, "overview", "contributions_map")["options"].update(colour="red"),
            "has no option colour",
        ),
        (
            lambda a: panel(a, "overview", "deviation_table")["options"].update(items=["Q_los"]),
            "not a compared item key: Q_los",
        ),
        (
            lambda a: panel(a, "detail", "time_series")["options"].update(columns=["T_x"]),
            "not a column key: T_x",
        ),
    ],
)
def test_analysis_section_is_checked(tmp_path: Path, change: Any, expected: str) -> None:
    data: dict[str, Any] = yaml.safe_load(cme_spec_path("DHN", 1).read_text(encoding="utf-8"))
    change(data["analysis"])
    p = tmp_path / "CME_DHN_1.yaml"
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(SpecError, match=expected):
        load_cme_spec_file(p)


# ---- CME_DHN_2 (dynamic network, old Network_1) --------------------------------------------------
DHN_2 = RESULT_DATA / "CME_DHN_2"


@pytest.mark.skipif(not DHN_2.is_dir(), reason="no CME_DHN_2 results")
def test_cme_dhn_2_comparison_and_dashboards() -> None:
    spec = load_cme_spec("DHN", 2)
    assert spec.analysis is not None
    subs = load_cme_submissions(DHN_2)
    assert len(subs) == 1
    sub = subs[0]
    assert len(sub.series["T_supply_district"]) == 673
    ctx = build_context(spec, subs)
    v = ctx.values[sub.id]
    assert v["E_delivered_district"] == pytest.approx(866.0, abs=0.5)  # kWh in the week
    assert v["E_loss_total"] == pytest.approx(739.5, abs=0.5)
    assert v["m_flow_return_district"] == pytest.approx(148.4, abs=0.5)  # kg/h
    assert v["outlet_below_28C"] == 10  # the 28 C limit is not applied (see the metadata)
    assert v["substation_temperature_difference"] == pytest.approx(29.2, abs=0.05)
    # 9 columns x MBE, CVRMSE against the reference time series (itself: perfect fit)
    assert v["T_supply_district:MBE"] == 0.0
    assert v["dp_substation_district:CVRMSE"] is None  # all zero: mean of reference = 0
    assert ctx.closeness[sub.id] == 100.0  # alone: it is the reference
    for kind, focus in (("overview", None), ("detail", subs), ("comparison", subs)):
        board = build_dashboard(spec, subs, kind, focus)
        assert len(board.panels) == len(getattr(spec.analysis.dashboards, kind))
        json.dumps(board.to_dict())


# ---- data profiles: one value per column, reference profile -----------------------------------
@pytest.mark.parametrize(
    ("values", "aggregate", "expected"),
    [
        ([60.0, 70.0], "mean", 65.0),
        ([60.0, 70.0], "last", 70.0),
        ([60.0, 70.0, None], "last", 70.0),  # missing after: last value present
        ([None, 60.0, 70.0], "last", 70.0),  # missing before
        ([60.0, float("nan"), 70.0, float("nan")], "last", 70.0),
        ([None, float("nan")], "mean", None),  # all missing
        ([None, None], "last", None),
        ([], "last", None),
    ],
)
def test_point_value(values: list[float | None], aggregate: str, expected: float | None) -> None:
    assert point_value(values, aggregate) == expected


def test_point_value_unknown_aggregate() -> None:
    with pytest.raises(ValueError, match="aggregate must be one of mean, last"):
        point_value([1.0], "median")


def test_profile_values_and_metric() -> None:
    series: dict[str, list[float | None]] = {"T_i": [60.0, 70.0], "T_h": [None, 69.0]}
    # T_e is not a column of this submission: None at that point
    assert profile_values(series, ["T_i", "T_e", "T_h"], "last") == [70.0, None, 69.0]
    assert profile_values(series, ["T_i", "T_e", "T_h"]) == [65.0, None, 69.0]
    assert profile_metric("MBE") is POINT_METRICS["MBE"]
    with pytest.raises(KeyError, match="unknown data-profile metric 'HourlyCVRMSE'"):
        profile_metric("HourlyCVRMSE")  # a time-series metric, not a point-by-point one


def test_reference_data_profile() -> None:
    assert reference_data_profile([]) == []
    with pytest.raises(ValueError, match="all profiles must have the same points"):
        reference_data_profile([[70.0, 69.0], [70.0]])
    profiles: list[list[float | None]] = [[70.0, 69.0], [72.0, None], [71.0, 66.0]]
    # point 1: median(70, 72, 71) = 71, mean = 71; point 2: None left out,
    # median(69, 66) = mean(69, 66) = 67.5
    assert reference_data_profile(profiles) == [71.0, 67.5]
    assert reference_data_profile(profiles, "mean") == [71.0, 67.5]
    skewed: list[list[float | None]] = [[70.0], [70.0], [76.0]]
    assert reference_data_profile(skewed) == [70.0]  # median
    assert reference_data_profile(skewed, "mean") == [72.0]  # (70 + 70 + 76) / 3


def _profile_submission(sid: str, first: float, last: float) -> Submission:
    points = ["T_supply_i", "T_supply_h", "T_supply_g", "T_supply_f", "T_supply_e"]
    return Submission(
        path=Path(f"{sid}.csv"),
        cme="CME_DHN_1",
        name_parts={"tool": sid, "first_name": "A", "last_name": sid, "institution": "X"},
        series={"time": [0.0, 1.0], **{p: [first, last] for p in [*points, "T_supply_district"]}},
    )


@pytest.mark.parametrize(
    ("aggregate", "expected_mbe"),
    [
        # mean: profiles a = 60, b = 71, c = 69 at every point; reference = median = 69
        (None, {"a": -9.0, "b": 2.0, "c": 0.0}),
        # last: profiles a = 70, b = 71, c = 69; reference = median = 70
        ("last", {"a": 0.0, "b": 1.0, "c": -1.0}),
    ],
)
def test_data_profile_aggregate_in_cme_spec(
    tmp_path: Path, aggregate: str | None, expected_mbe: dict[str, float]
) -> None:
    data: dict[str, Any] = yaml.safe_load(cme_spec_path("DHN", 1).read_text(encoding="utf-8"))
    profile = data["analysis"]["point_by_point_comparison"]["data_profiles"][0]
    assert profile["key"] == "supply_temperature_profile"
    if aggregate is not None:
        profile["aggregate"] = aggregate
    p = tmp_path / "CME_DHN_1.yaml"
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    spec = load_cme_spec_file(p)
    subs = [
        _profile_submission("a", 50.0, 70.0),  # mean 60, last 70
        _profile_submission("b", 71.0, 71.0),
        _profile_submission("c", 69.0, 69.0),
    ]
    ctx = build_context(spec, subs)
    mbe = {s.id: ctx.values[s.id]["supply_temperature_profile:MBE"] for s in subs}
    assert mbe == pytest.approx(expected_mbe)
    # return profile: no column in these submissions, so no value
    assert ctx.values["a"]["return_temperature_profile:MBE"] is None


# ---- physics checks ----------------------------------------------------------------------------
def test_heat_balance_error_by_hand() -> None:
    # 1 kg/s * 4180 J/(kg K) * (70 - 60) K = 41800 W; reported 42636 W: +2 %.
    t = [0.0, 1.0]
    one_kg_s = heat_balance_error([42636.0], [1.0], [70.0], [60.0], t, m_flow_unit="kg/s")
    assert one_kg_s == pytest.approx(2.0)
    # the same in kg/h (3600 kg/h = 1 kg/s; kg/h is the default unit)
    assert heat_balance_error([42636.0], [3600.0], [70.0], [60.0], t) == pytest.approx(2.0)
    # row 2 has no flow (0, not above min_flow = 0): left out, so 0 %
    power, flow, hot, cold = [41800.0, 999.0], [1.0, 0.0], [70.0, 70.0], [60.0, 60.0]
    no_flow_row = heat_balance_error(power, flow, hot, cold, t, m_flow_unit="kg/s")
    assert no_flow_row == pytest.approx(0.0)


def test_heat_balance_error_without_flow_or_unknown_unit() -> None:
    t = [0.0, 1.0]
    power, flow, hot, cold = [1000.0, 1000.0], [0.5, 2.0], [70.0, 70.0], [60.0, 60.0]
    assert heat_balance_error(power, flow, hot, cold, t, min_flow=2.0) is None  # none above
    assert heat_balance_error([1.0], [None], [70.0], [60.0], [0.0]) is None  # missing flow
    with pytest.raises(ValueError, match="m_flow_unit must be one of kg/s, kg/h"):
        heat_balance_error(power, flow, hot, cold, t, m_flow_unit="t/h")


def test_temperature_and_relative_difference_by_hand() -> None:
    t = [0.0, 1.0, 2.0]
    # rows 1 and 3 have flow: (70 - 40 + 68 - 40) / 2 = 29 K; row 2 (no flow) left out
    hot, cold, flow = [70.0, 50.0, 68.0], [40.0, 40.0, 40.0], [1.0, 0.0, 1.0]
    assert temperature_difference(hot, cold, t, flow) == pytest.approx(29.0)
    assert temperature_difference(hot, cold, t) == pytest.approx(68.0 / 3.0)  # (30 + 10 + 28) / 3
    # means 110 and 90: (110 - 90) / ((110 + 90) / 2) * 100 = 20 %; row 3 incomplete
    assert relative_difference([100.0, 120.0, None], [80.0, 100.0, 5.0], t) == pytest.approx(20.0)
    assert relative_difference([None, float("nan")], [1.0, 2.0], t) is None  # no valid row
    assert relative_difference([0.0], [0.0], [0.0]) is None  # both means 0


def test_time_steps_below_by_hand() -> None:
    t = [0.0, 1.0, 2.0, 3.0, 4.0]
    outlet: list[float | None] = [27.8, 27.95, 28.0, 25.0, None]
    # below 28 - 0.1 = 27.9: 27.8 and 25.0; the missing value is not counted
    assert time_steps_below(outlet, t, threshold=28.0) == 2.0
    # tolerance 0: below 28: 27.8, 27.95 and 25.0
    assert time_steps_below(outlet, t, threshold=28.0, tolerance=0.0) == 3.0
    # with m_flow: row 4 (25.0) has no flow, so only 27.8 counts
    flow = [1.0, 1.0, 1.0, 0.0, 1.0]
    assert time_steps_below(outlet, t, flow, threshold=28.0) == 1.0
    assert time_steps_below(outlet, t, flow, threshold=28.0, min_flow=5.0) is None  # no flow
    assert time_steps_below([None, None], t, threshold=28.0) is None


# ---- reading numbers from a ResultData file ---------------------------------------------------
@pytest.mark.parametrize(
    ("text", "decimal", "expected"),
    [
        ("1.5", ".", 1.5),
        ("1,5", ",", 1.5),  # decimal comma
        (" -2,25 ", ",", -2.25),
        ("1,5", ".", None),  # a comma where a point is expected: not a number
        ("NaN", ".", None),  # missing-value markers
        (" NA ", ".", None),
        ("", ".", None),
        ("abc", ".", None),  # not a number
        ("inf", ".", None),  # read by Python as infinite / NaN: treated as missing
        ("-Infinity", ".", None),
        ("nan", ".", None),  # "nan" is not one of the markers here
    ],
)
def test_number(text: str, decimal: str, expected: float | None) -> None:
    assert _number(text, decimal, {"", "NaN", "NA"}) == expected


def test_read_series_with_decimal_comma(tmp_path: Path) -> None:
    data: dict[str, Any] = yaml.safe_load(cme_spec_path("DHN", 1).read_text(encoding="utf-8"))
    data["result_data"]["file"].update(delimiter=";", decimal=",")
    spec_file = tmp_path / "CME_DHN_1.yaml"
    spec_file.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    spec = load_cme_spec_file(spec_file)
    csv_file = tmp_path / "data.csv"
    csv_file.write_text(
        "Elapsed time [s];Mass flow rate supply i [kg/h]\n"
        "0;22371,5\n3600; NA \n7200;abc\n10800;\n\n\n",  # blank lines at the end are ignored
        encoding="utf-8",
    )
    series = read_series(csv_file, spec)
    assert series["time"] == [0.0, 3600.0, 7200.0, 10800.0]
    assert series["m_flow_supply_i"] == [22371.5, None, None, None]
    assert "T_supply_i" not in series  # column not in the file


def test_load_cme_submissions_needs_a_folder(tmp_path: Path) -> None:
    with pytest.raises(NotADirectoryError, match="Not a folder"):
        load_cme_submissions(tmp_path / "missing")


# ---- time-series metrics: undefined cases ----------------------------------------------------
@pytest.mark.parametrize(
    ("name", "y", "x"),
    [
        ("DTW", [None, 1.0], [2.0, None]),  # no complete pair
        ("Frechet", [None, 1.0], [2.0, None]),
        ("COR", [1.0, None], [2.0, 3.0]),  # one pair: no correlation
        ("CORT", [1.0, None], [2.0, 3.0]),  # one pair: no first difference
        # y has data in hour 0 only, x in hour 1 only: no block in common
        ("HourlyCVRMSE", [1.0, None], [None, 2.0]),
        ("CVRMSE_24hAmp", [], []),
        ("RMSE_24hAmp", [None, None], [1.0, 2.0]),
    ],
)
def test_time_series_metrics_undefined(
    name: str, y: list[float | None], x: list[float | None]
) -> None:
    time = [0.0, 3600.0][: len(y)]
    assert TIME_SERIES_METRICS[name](y, x, time=time) is None


def test_block_values_and_series_metric_errors() -> None:
    with pytest.raises(ValueError, match="how must be 'mean' or 'amplitude'"):
        block_values([1.0], [0.0], 3600.0, how="median")
    assert series_metric("MBE") is POINT_METRICS["MBE"]  # point metrics too
    assert series_metric("DTW") is TIME_SERIES_METRICS["DTW"]
    with pytest.raises(KeyError, match="unknown time-series metric 'XYZ'"):
        series_metric("XYZ")


# ---- context: deviation mode, spec without analysis --------------------------------------------
def _item(target: float | None, mode: str | None) -> ResultItem:
    limits = DeviationLimits.model_validate({"acceptable": 1.0, "critical": 2.0, "mode": mode})
    return ResultItem("k", "K", "W", "data_aggregate", 1.0, ("c",), None, target, limits)


@pytest.mark.parametrize(
    ("target", "mode", "expected"),
    [
        (None, None, "relative"),  # compared with the median: relative by default
        (30.0, None, "absolute"),  # compared with a target: absolute by default
        (None, "absolute", "absolute"),  # explicit mode wins
        (30.0, "relative", "relative"),
    ],
)
def test_deviation_mode(target: float | None, mode: str | None, expected: str) -> None:
    assert _item(target, mode).deviation_mode == expected


def test_explicit_limits_mode_from_the_spec(tmp_path: Path) -> None:
    data: dict[str, Any] = yaml.safe_load(cme_spec_path("DHN", 1).read_text(encoding="utf-8"))
    first = data["analysis"]["general_comparison"][0]
    first["limits"] = {"acceptable": 1.0, "critical": 2.0, "mode": "absolute"}
    p = tmp_path / "CME_DHN_1.yaml"
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    items = {i.key: i for i in result_items(load_cme_spec_file(p))}
    assert items[first["key"]].deviation_mode == "absolute"  # median item, but explicit
    second = data["analysis"]["general_comparison"][1]["key"]
    assert items[second].deviation_mode == "relative"  # default for a median item


def test_spec_without_analysis_section(tmp_path: Path) -> None:
    data: dict[str, Any] = yaml.safe_load(cme_spec_path("DHN", 1).read_text(encoding="utf-8"))
    del data["analysis"]
    p = tmp_path / "CME_DHN_1.yaml"
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    spec = load_cme_spec_file(p)
    with pytest.raises(ValueError, match="no 'analysis' section"):
        result_items(spec)
    with pytest.raises(ValueError, match="no 'analysis' section"):
        build_context(spec, [])
