"""An example pipeline definition with a command step between two Python steps."""

import sys
from pathlib import Path

import pandas as pd

from vivarium.dagger.frontend import Pipeline

HERE = Path(__file__).resolve().parent


def make_population() -> pd.DataFrame:
    """Return a small population table by age group."""
    return pd.DataFrame({"age_group": ["0-14", "15-64", "65+"], "count": [30, 55, 15]})


def total_adults(adults: Path) -> pd.DataFrame:
    """Sum the adult population."""
    frame = pd.read_csv(adults)
    return pd.DataFrame({"adults": [frame["count"].sum()]})


def pipeline() -> Pipeline:
    """Add the three steps, with their outputs and state under ``output`` next to this file."""
    p = Pipeline(HERE / "output", run_name="example", repository_root=HERE)
    p.add_python_step(make_population, inputs={}, outputs="population.csv", name="population")
    p.add_command_step(
        "python {__script__} {population} {adults}",
        script="select_adults.py",
        inputs={"population": "population.csv"},
        outputs={"adults": "adults.csv"},
        env=sys.prefix,
        name="adults",
    )
    p.add_python_step(
        total_adults, inputs={"adults": "adults.csv"}, outputs="summary.csv", name="summary"
    )
    return p
