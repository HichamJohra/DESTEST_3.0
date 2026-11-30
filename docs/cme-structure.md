# DESTEST structure

The common modelling exercises (CMEs) are organised by test procedure and by series:

- **BESTEST** (building scale, ANSI/ASHRAE Standard 140): the established procedure that
  inspired DESTEST;
- **DESTEST** (district scale): CME series on district heating and cooling networks,
  buildings, clusters of buildings, low-voltage grids, and their combination;
- **City-scale TEST** and **Building stock-scale TEST**: the extension of DESTEST in the
  DC-TEST project (under development).

Within a series, each exercise builds on the previous one, from simple to complex.
Click a box to open its series and exercises; the panel on the right gives the aim, the
changes from the previous exercise and the compared results.
[Open the explorer in its own page](cme-explorer.html){ target="_blank" }.

<iframe src="../cme-explorer.html" title="DESTEST structure explorer"
        style="width: 100%; height: 680px; border: 1px solid #d0d7de; border-radius: 8px;"></iframe>

## Editing the structure

The content comes from one YAML file, `src/destest/specs/cme_structure.yaml`
(test procedures -> series -> exercises, with their status, colour and links). It is
checked when it is loaded: an unknown key, a duplicated id or a link to an unknown
exercise stops with a clear message. After editing it:

```bash
uv run pytest                                  # checks the file
uv run python scripts/make_structure_doc.py    # updates this page
```

The web app shows the same explorer on its home page ("Exploring the DESTEST structure"),
with links to the dashboards of the CMEs it holds and their current number of submissions.
