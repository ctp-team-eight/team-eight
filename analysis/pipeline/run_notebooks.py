"""Runs the analysis notebooks from top to bottom and saves them with their outputs.

    analysis/.venv/bin/python analysis/pipeline/run_notebooks.py               # all notebooks
    analysis/.venv/bin/python analysis/pipeline/run_notebooks.py 01_explore    # just one

Cells tagged "person-level" plot a single person's recording. They run, so you can look at
them while working in Jupyter, but their output is removed before the notebook is saved:
the dataset's terms don't let us publish individual records (see analysis/README.md).
"""

from __future__ import annotations

import sys
from pathlib import Path

import nbformat
from nbconvert.preprocessors import ExecutePreprocessor

NOTEBOOKS = Path(__file__).resolve().parents[1] / "notebooks"
PERSON_LEVEL = "person-level"
# The simulation study notebook reads files that aren't in git, so it isn't run here.
SKIP = {"recovery_study"}


def strip_person_level(nb) -> int:
    """Remove the outputs of person-level cells. Returns how many cells were cleared."""
    cleared = 0
    for cell in nb.cells:
        if cell.cell_type == "code" and PERSON_LEVEL in cell.metadata.get("tags", []):
            cell.outputs, cell.execution_count = [], None
            cleared += 1
    return cleared


def run(path: Path) -> None:
    nb = nbformat.read(path, as_version=4)
    ExecutePreprocessor(timeout=900, kernel_name="python3").preprocess(nb, {"metadata": {"path": str(NOTEBOOKS)}})
    cleared = strip_person_level(nb)
    nbformat.write(nb, path)
    print(f"{path.name}: ran, {cleared} person-level outputs removed")


def main(names: list[str]) -> None:
    paths = [NOTEBOOKS / f"{n.removesuffix('.ipynb')}.ipynb" for n in names] if names else \
        sorted(p for p in NOTEBOOKS.glob("*.ipynb") if p.stem not in SKIP)
    for path in paths:
        run(path)


if __name__ == "__main__":
    main(sys.argv[1:])
