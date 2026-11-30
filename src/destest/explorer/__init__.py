"""The DESTEST structure explorer: an interactive graph of the test procedures (BESTEST,
DESTEST, City-scale and Building stock-scale TEST), their CME series and exercises.

The content comes from `specs/cme_structure.yaml`; the page is `template.html` (plain
HTML, CSS and JavaScript, no library) with the content written into it as JSON.
`explorer_html()` gives the page: the web app serves it at `/cme-explorer` (shown in a
card of the home page), and `scripts/make_structure_doc.py` writes it to the
documentation (`docs/cme-explorer.html`).
"""

import json
from importlib.resources import files
from typing import Any

from ..specs import CmeStructure, load_cme_structure

__all__ = ["explorer_html", "structure_tree"]

#: Placeholder of the content in `template.html`.
DATA_MARK = "/*__DATA__*/{}"

#: Web-app pages linked from the exercises that have a CME spec file.
APP_PAGES = {"Overview": "/overview", "Detail": "/detail", "Comparison": "/comparison"}


def structure_tree(
    structure: CmeStructure,
    *,
    app_cmes: set[str] | None = None,
    submissions: dict[str, int] | None = None,
) -> dict[str, Any]:
    """The structure as one tree of nodes (id, kind, hue, children, ...), for the page.

    `app_cmes`: CMEs that have dashboards in the web app; their exercises get links to the
    Overview, Detail and Comparison pages. `submissions`: number of valid submissions per
    CME, replacing the `submissions` of the YAML file (e.g. the live count in the app).

    >>> from destest.specs import load_cme_structure
    >>> tree = structure_tree(load_cme_structure())
    >>> [f["id"] for f in tree["children"]]
    ['BESTEST', 'DESTEST', 'CITY', 'STOCK']
    >>> dhn = tree["children"][1]["children"][0]
    >>> dhn["kind"], dhn["hue"], dhn["children"][0]["hue"]
    ('series', 4, 4)
    """
    app_cmes = app_cmes or set()
    submissions = submissions or {}

    def clean(model: Any, skip: str = "") -> dict[str, Any]:
        return {k: v for k, v in model.model_dump(exclude_none=True).items() if k != skip}

    frameworks = []
    for f in structure.frameworks:
        series = []
        for s in f.series:
            hue = f.hue if s.hue is None else s.hue
            exercises = []
            for e in s.exercises:
                node = clean(e) | {"kind": "exercise", "hue": hue, "children": []}
                if e.id in submissions:
                    node["submissions"] = submissions[e.id]
                if e.id in app_cmes:
                    pages = [{"label": k, "url": f"{v}?cme={e.id}"} for k, v in APP_PAGES.items()]
                    node["links"] = pages + node["links"]
                exercises.append(node)
            node = clean(s, "exercises") | {"kind": "series", "hue": hue}
            series.append(node | {"children": exercises})
        frameworks.append(clean(f, "series") | {"kind": "framework", "children": series})
    root = clean(structure, "frameworks")
    return root | {"id": "ROOT", "kind": "root", "hue": 220, "children": frameworks}


def explorer_html(
    structure: CmeStructure | None = None,
    *,
    app_cmes: set[str] | None = None,
    submissions: dict[str, int] | None = None,
) -> str:
    """The stand-alone explorer page (no internet needed), for the packaged structure
    unless `structure` is given. Options as in `structure_tree`.

    >>> page = explorer_html()
    >>> page.startswith("<!doctype html>"), DATA_MARK in page
    (True, False)
    """
    tree = structure_tree(
        structure or load_cme_structure(), app_cmes=app_cmes, submissions=submissions
    )
    template = files("destest.explorer").joinpath("template.html").read_text(encoding="utf-8")
    payload = json.dumps(tree, ensure_ascii=False, indent=1).replace("</", "<\\/")
    return template.replace(DATA_MARK, payload)
