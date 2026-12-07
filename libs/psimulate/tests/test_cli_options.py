import click
import pytest
from click.testing import CliRunner

from vivarium.psimulate import cli_options


@pytest.mark.parametrize(
    "args, expected",
    [
        ([], False),
        (["-s"], True),
        # Repeating the flag is accepted and means the same thing.
        (["-ss"], True),
    ],
)
def test_sim_verbosity_is_a_flag(args: list[str], expected: bool) -> None:
    @click.command()
    @cli_options.with_sim_verbosity
    def dummy(sim_verbosity: bool) -> None:
        click.echo(str(sim_verbosity))

    result = CliRunner().invoke(dummy, args)
    assert result.exit_code == 0
    assert result.output.strip() == str(expected)
