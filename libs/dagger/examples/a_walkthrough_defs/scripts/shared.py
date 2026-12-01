"""A module that select_adults.py imports by bare name from its own directory."""


def is_adult(age: int, min_age: int) -> bool:
    """Return whether ``age`` is at least ``min_age``."""
    return age >= min_age
