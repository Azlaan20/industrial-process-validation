"""Generated tables are up to date, links in the documentation work."""

import re
from pathlib import Path

import pytest

from procval.report import write

ROOT = Path(__file__).parents[1]
PAGES = [*ROOT.glob("*.md"), *ROOT.glob("docs/*.md")]


def test_generated_files_are_up_to_date():
    assert write(check=True) == [], "run: procval report"


def anchor(title: str) -> str:
    return re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_links_between_pages(page):
    text = page.read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)\s]+)\)", text):
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        name, _, part = target.partition("#")
        path = (page.parent / name).resolve() if name else page
        assert path.exists(), f"{page.name}: {target}"
        if part:
            titles = re.findall(r"^#+ (.+)$", path.read_text(encoding="utf-8"), re.M)
            assert part in {anchor(t) for t in titles}, f"{page.name}: {target}"


def test_every_figure_is_used_and_described():
    text = "\n".join(p.read_text(encoding="utf-8") for p in PAGES)
    for f in (ROOT / "docs" / "figures").glob("*"):
        assert re.search(rf"!\[[^\]]{{15,}}\]\([^)]*{re.escape(f.name)}\)", text), f.name
