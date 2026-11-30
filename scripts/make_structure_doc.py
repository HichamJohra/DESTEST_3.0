"""Write docs/cme-explorer.html (the DESTEST structure explorer) from the code.

Run after editing src/destest/specs/cme_structure.yaml or the explorer template: in
PyCharm, right-click this file > Run 'make_structure_doc'. From a terminal:

    uv run python scripts/make_structure_doc.py
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PAGE = REPO_ROOT / "docs" / "cme-explorer.html"

try:
    from destest.explorer import explorer_html
except ImportError:  # package not installed yet (`uv sync`): use the source folder
    sys.path.insert(0, str(REPO_ROOT / "src"))
    from destest.explorer import explorer_html


def main() -> int:
    """Write the page (without the web-app links); report where."""
    PAGE.write_text(explorer_html(), encoding="utf-8", newline="\n")
    print(f"Written: {PAGE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
