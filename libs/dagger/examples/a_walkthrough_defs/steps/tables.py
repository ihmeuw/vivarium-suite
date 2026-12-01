"""The functions of the python steps."""

from pathlib import Path

import pandas as pd
from steps.helpers import with_share


def make_population(census: Path) -> pd.DataFrame:
    """Return the census table with each age group's share of the total."""
    return with_share(pd.read_csv(census))


def summarize(ethiopia: Path, nigeria: Path) -> pd.DataFrame:
    """Return the number of adults in each location."""
    counts = {
        "ethiopia": int(pd.read_csv(ethiopia)["count"].sum()),
        "nigeria": int(pd.read_csv(nigeria)["count"].sum()),
    }
    return pd.DataFrame({"location": list(counts), "adults": list(counts.values())})
