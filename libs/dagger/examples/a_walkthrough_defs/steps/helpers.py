"""A helper that the python steps import."""

import pandas as pd


def with_share(frame: pd.DataFrame) -> pd.DataFrame:
    """Return ``frame`` with each row's share of the total count."""
    return frame.assign(share=(frame["count"] / frame["count"].sum()).round(3))
