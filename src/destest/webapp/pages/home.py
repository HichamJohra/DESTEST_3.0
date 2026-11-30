"""Home page: introduction to DESTEST, map and timeline of the contributions, and the common
modelling exercises.

The map, the timeline and the pie chart each have a "Colour by" switch: exercise,
modelling tool or institution (and country for the timeline and the pie chart).
"""

from typing import Any

import dash
from dash import Input, Output, callback, clientside_callback, dcc, html

from ...analysis.maps import COLOR_BY, contributions_pie, exercises_map
from ...analysis.timeline import submission_timeline
from ...results import Submission
from ..components import GRAPH_CONFIG, card, message, switch, timeline_view
from ..data import EXPLORER_URL, cme_names, get_cme

#: Colour options of the home-page map (the timeline offers all of COLOR_BY).
MAP_OPTIONS = {k: COLOR_BY[k] for k in ("cme", "tool", "institution")}


def _all_submissions() -> dict[str, list[Submission]]:
    return {n: get_cme(n).submissions for n in cme_names()}


def _cme_card(name: str) -> html.Div:
    data = get_cme(name)
    info = data.spec.cme
    links = [
        dcc.Link("Overview", href=f"/overview?cme={name}", className="btn"),
        dcc.Link("Detail", href=f"/detail?cme={name}", className="btn btn-light"),
        dcc.Link("Comparison", href=f"/comparison?cme={name}", className="btn btn-light"),
    ]
    facts: list[Any] = [
        html.Span(f"{len(data.submissions)} submission(s)", className="badge"),
        html.Span(f"status: {info.status}", className="badge badge-muted"),
    ]
    if data.skipped:
        invalid = f"{len(data.skipped)} invalid file(s)"
        facts.append(html.Span(invalid, className="badge badge-warn"))
    return card(
        [
            html.Div(facts, className="badges"),
            html.P(info.description_reference, className="muted")
            if info.description_reference
            else None,
            html.Div(links, className="btn-row"),
        ],
        title=f"{name} - {info.full_title}",
    )


#: Introduction to DESTEST (from the DESTEST papers and the DC-TEST call to participants).
USES = [
    ("Benchmark", "compare simulation tools and libraries on the same well-defined cases."),
    ("Test", "verify new models, tools and library releases against the pool of results."),
    ("Train and teach", "give students, engineers and researchers ready-made exercises."),
    (
        "Analyse",
        "see how modelling choices (pipe model, heat losses, fluid properties, "
        "time step, ...) change the results.",
    ),
    ("Find common pitfalls", "spot the mistakes that many modellers make."),
    ("Recommend", "turn the lessons learnt into guidelines for good modelling practice."),
]
STEPS = [
    (
        "Define",
        "A series of coherent common modelling exercises (CMEs), from simple to "
        "complex: network topology, properties, weather and boundary conditions are fixed and "
        "described in detail.",
    ),
    (
        "Run",
        "Each participant models the exercise with the tool of their choice (commercial, "
        "open-source, Modelica libraries, ...) and submits the results in a common format, "
        "with metadata on the model and the simulation.",
    ),
    (
        "Analyse and discuss",
        "The results are compared together against a reference built "
        "from all submissions (no measured truth), then discussed by the participants to "
        "explain the differences and draw recommendations.",
    ),
]


def intro() -> list[Any]:
    """Top of the home page: title, illustration and introduction to DESTEST."""
    hero = html.Div(
        [
            html.Div(
                [
                    html.H1("DESTEST 3.0"),
                    html.P("District Energy Simulation Test", className="hero-subtitle"),
                    html.P(
                        "A community benchmark for district energy simulation: modellers "
                        "around the world simulate the same well-defined cases with their "
                        "own tools, then compare and discuss their results together."
                    ),
                    html.Div(
                        [
                            dcc.Link("How to contribute", href="/contribute", className="btn"),
                            dcc.Link("About", href="/about", className="btn btn-light"),
                        ],
                        className="btn-row",
                    ),
                ],
                className="hero-text",
            ),
            html.Img(
                src=dash.get_asset_url("destest_illustration.jpg"),
                alt="Buildings connected by a district heating network",
                className="hero-image",
            ),
        ],
        className="hero card",
    )
    motivation = card(
        [
            html.P(
                "Decarbonising cities relies on district heating and cooling networks and "
                "on smart energy grids that couple buildings, networks and renewable "
                "sources. Designing and operating them needs accurate dynamic models of "
                "many buildings and of the networks that connect them."
            ),
            html.P(
                "Many tools can do this, but they rarely give the same answers, and "
                "measurements to check them against are seldom available at district "
                "scale. Unlike single buildings, which have the BESTEST procedure (ANSI/"
                "ASHRAE Standard 140), district energy systems had no common test cases, "
                "and the metrics used to compare models vary from one study to the next. "
                "Inspired by BESTEST, DESTEST fills this gap with open, shared exercises."
            ),
        ],
        title="Why DESTEST?",
    )
    uses = card(
        html.Ul(
            [html.Li([html.Strong(f"{name}: "), text]) for name, text in USES],
            className="intro-list",
        ),
        title="What is it used for?",
    )
    steps = card(
        html.Ol(
            [html.Li([html.Strong(f"{name}. "), text]) for name, text in STEPS],
            className="intro-steps",
        ),
        title="How does it work?",
    )
    webapp = card(
        [
            html.P(
                "This web app gathers the submissions of every exercise and does the "
                "analysis: it checks each result file and its metadata, computes the "
                "compared values, physics checks and point-by-point comparison metrics "
                "against the reference, and grades the closeness of each submission to "
                "the target."
            ),
            html.P(
                "Its dashboards show all submissions of an exercise (Overview), one "
                "submission in detail (Detail) or a selection side by side (Comparison), as "
                "a basis for the discussions. DESTEST started in IBPSA Project 1; the "
                "DC-TEST project extends it to the city and building-stock scale. All "
                "results, data and code are open access."
            ),
        ],
        title="This web app",
    )
    cards = [hero, motivation, html.Div([uses, steps], className="grid-2"), webapp]
    return [html.Div(cards, className="intro")]  # text justified (style.css)


def explorer_card() -> html.Div:
    """The DESTEST structure explorer in a card, with buttons for full screen and a new tab."""
    tools = html.Div(
        [
            html.Button("Full screen", id="explorer-full", className="btn", n_clicks=0),
            html.A("New tab", href=EXPLORER_URL, target="_blank", className="btn btn-light"),
        ],
        className="btn-row",
    )
    return card(
        html.Iframe(
            id="cme-explorer",
            src=EXPLORER_URL,
            title="DESTEST structure explorer",
            className="explorer-frame",
        ),
        title="Test procedures, CME series and exercises",
        tools=tools,
    )


# Full screen in the browser (no server round trip).
clientside_callback(
    "function(n) { const f = document.getElementById('cme-explorer');"
    " if (n && f && f.requestFullscreen) { f.requestFullscreen(); }"
    " return window.dash_clientside.no_update; }",
    Output("explorer-full", "title"),
    Input("explorer-full", "n_clicks"),
    prevent_initial_call=True,
)


def layout(**_: Any) -> html.Div:
    names = cme_names()
    body: list[Any] = [_cme_card(n) for n in names] or [
        message("No common modelling exercise with an analysis section was found.", "warn")
    ]
    if names:
        body[0:0] = [
            card(
                dcc.Graph(id="home-map", config=GRAPH_CONFIG),
                title="Mapping contributions",
                tools=switch("home-map-color", MAP_OPTIONS),
            ),
            card(
                html.Div(id="home-timeline"),
                title="Contributions over time",
                tools=switch("home-timeline-color", COLOR_BY),
            ),
            card(
                dcc.Graph(id="home-pie", config=GRAPH_CONFIG),
                title="Distribution of contributions",
                tools=switch("home-pie-color", COLOR_BY),
            ),
        ]
    return html.Div(
        [
            *intro(),
            html.H2("Exploring the DESTEST structure", className="section-title"),
            explorer_card(),
            html.H2("Exercises and contributions", className="section-title"),
            *body,
        ]
    )


@callback(Output("home-map", "figure"), Input("home-map-color", "value"))
def _map(color_by: str | None) -> Any:
    return exercises_map(_all_submissions(), color_by=color_by or "cme")


@callback(Output("home-timeline", "children"), Input("home-timeline-color", "value"))
def _timeline(color_by: str | None) -> list[Any]:
    return timeline_view(submission_timeline(_all_submissions(), color_by=color_by or "cme"))


@callback(Output("home-pie", "figure"), Input("home-pie-color", "value"))
def _pie(color_by: str | None) -> Any:
    return contributions_pie(_all_submissions(), color_by=color_by or "cme")


dash.register_page(
    __name__,
    path="/",
    name="Home",
    order=0,
    title="DESTEST 3.0",
    layout=layout,
)
