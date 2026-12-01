"""A small pipeline for the caching walkthrough: two locations, a script step in each."""

from pathlib import Path

from steps.tables import make_population, summarize

from vivarium.dagger.frontend import Pipeline

HERE = Path(__file__).resolve().parent
LOCATIONS = ["ethiopia", "nigeria"]
MIN_AGE = {"ethiopia": 15, "nigeria": 15}


def pipeline() -> Pipeline:
    """Add three steps for each location and one summary, with outputs under ``output``."""
    p = Pipeline(
        HERE / "output",
        run_name="walk",
        root_inputs={
            f"{location}/census.csv": HERE / "inputs" / location / "census.csv"
            for location in LOCATIONS
        },
        repository_root=HERE,
    )
    for location in LOCATIONS:
        p.add_python_step(
            make_population,
            inputs={"census": f"{location}/census.csv"},
            outputs=f"{location}/population.csv",
            name=f"population_{location}",
        )
        p.add_command_step(
            "python {__script__} {population} {adults} --min-age {min_age}",
            script="scripts/select_adults.py",
            inputs={"population": f"{location}/population.csv"},
            outputs={"adults": f"{location}/adults.csv"},
            parameters={"min_age": MIN_AGE[location]},
            name=f"adults_{location}",
        )
    p.add_python_step(
        summarize,
        inputs={location: f"{location}/adults.csv" for location in LOCATIONS},
        outputs="summary.csv",
        name="summary",
    )
    return p
