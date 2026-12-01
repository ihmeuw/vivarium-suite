"""Write the rows of a population CSV whose age is at least ``--min-age``.

Usage: ``python select_adults.py <population.csv> <adults.csv> --min-age N``. It uses only
the standard library, so it runs in any environment that has Python.
"""

import argparse
import csv

from shared import is_adult


def main() -> None:
    """Read the arguments and write the selected rows."""
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("target")
    parser.add_argument("--min-age", type=int, required=True)
    args = parser.parse_args()
    with open(args.source, newline="") as infile, open(
        args.target, "w", newline=""
    ) as outfile:
        reader = csv.DictReader(infile)
        writer = csv.DictWriter(outfile, fieldnames=reader.fieldnames or [])
        writer.writeheader()
        writer.writerows(row for row in reader if is_adult(int(row["age"]), args.min_age))


if __name__ == "__main__":
    main()
