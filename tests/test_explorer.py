"""Tests for the DESTEST structure explorer (destest.explorer, specs/cme_structure.yaml)."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from destest.explorer import DATA_MARK, explorer_html, structure_tree
from destest.specs import (
    SpecError,
    cme_structure_path,
    list_cme_specs,
    load_cme_structure,
    load_cme_structure_file,
)

DOC = Path(__file__).resolve().parents[1] / "docs" / "cme-explorer.html"


def _tree_of(page: str) -> dict[str, Any]:
    """The content embedded in an explorer page."""
    match = re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)
    assert match is not None
    data: dict[str, Any] = json.loads(match.group(1).replace("<\\/", "</"))
    return data


def _exercises(tree: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {e["id"]: e for f in tree["children"] for s in f["children"] for e in s["children"]}


def test_structure_loads_with_the_four_test_procedures() -> None:
    structure = load_cme_structure()
    assert [f.id for f in structure.frameworks] == ["BESTEST", "DESTEST", "CITY", "STOCK"]
    destest = structure.frameworks[1]
    dhn = destest.series[0]
    assert (dhn.id, dhn.hue) == ("DHN", 4)  # district heating network: red
    assert [e.id for e in dhn.exercises][:2] == ["CME_DHN_1", "CME_DHN_2"]
    assert dhn.exercises[3].alternative == ["CME_DHN_2"]  # CME_DHN_3 (ground) is optional


def test_every_cme_spec_is_in_the_structure() -> None:
    exercises = _exercises(structure_tree(load_cme_structure()))
    assert set(list_cme_specs()) <= set(exercises)


def _write(tmp_path: Path, change: Any) -> Path:
    data = yaml.safe_load(cme_structure_path().read_text(encoding="utf-8"))
    change(data)
    path = tmp_path / "cme_structure.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def _dhn(data: dict[str, Any]) -> dict[str, Any]:
    series: dict[str, Any] = data["frameworks"][1]["series"][0]
    return series


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda d: _dhn(d)["exercises"][1].update(follows=["CME_XYZ_1"]), "'CME_XYZ_1' is not"),
        (lambda d: _dhn(d)["exercises"][1].update(id="CME_DHN_1"), "used twice"),
        (lambda d: _dhn(d).update(feeds_into=["DHN"]), "'DHN' is not an exercise"),
        (lambda d: d["frameworks"][0].update(next={"id": "DHN"}), "not a test procedure"),
        (lambda d: _dhn(d).update(colour=3), "colour"),
        (lambda d: _dhn(d)["exercises"][0].update(status="done"), "status"),
    ],
)
def test_structure_errors(tmp_path: Path, change: Any, expected: str) -> None:
    with pytest.raises(SpecError, match=expected):
        load_cme_structure_file(_write(tmp_path, change))


def test_series_and_exercises_take_the_colour_of_their_series() -> None:
    tree = structure_tree(load_cme_structure())
    destest = tree["children"][1]
    assert destest["hue"] == 212
    for series in destest["children"]:
        assert all(e["hue"] == series["hue"] for e in series["children"])
    assert tree["children"][0]["children"] == []  # BESTEST: shown for context only


def test_app_links_and_live_submission_counts() -> None:
    structure = load_cme_structure()
    tree = structure_tree(structure, app_cmes={"CME_DHN_1"}, submissions={"CME_DHN_1": 9})
    ex = _exercises(tree)
    labels = [link["label"] for link in ex["CME_DHN_1"]["links"]]
    assert labels == ["Overview", "Detail", "Comparison"]
    assert ex["CME_DHN_1"]["links"][0]["url"] == "/overview?cme=CME_DHN_1"
    assert ex["CME_DHN_1"]["submissions"] == 9
    assert ex["CME_DHN_2"]["links"] == []  # not in this app


def test_explorer_page_is_self_contained() -> None:
    page = explorer_html()
    assert DATA_MARK not in page
    assert "<script src" not in page  # works offline: no external script or stylesheet
    assert "<link " not in page
    assert _tree_of(page)["title"] == load_cme_structure().title


def test_documentation_page_is_current() -> None:
    # docs/cme-explorer.html is written by scripts/make_structure_doc.py
    assert DOC.read_text(encoding="utf-8") == explorer_html(), (
        "run: uv run python scripts/make_structure_doc.py"
    )
