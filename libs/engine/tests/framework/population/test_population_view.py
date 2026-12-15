from __future__ import annotations

import datetime
import inspect
from collections.abc import Iterable
from typing import Any

import numpy as np
import pandas as pd
import pytest
from pytest_mock import MockerFixture
from vivarium.config_tree import ConfigTree
from vivarium.interactive import Simulation

from tests.framework.population.conftest import (
    CUBE_COL_NAMES,
    CUBE_DF,
    PIE_COL_NAMES,
    PIE_DF,
    PIE_RECORDS,
    CubeComponent,
    PieComponent,
)
from tests.framework.population.helpers import (
    assert_squeezing_multi_level_single_outer_single_inner,
    assert_squeezing_single_level_single_col,
)
from tests.helpers import AttributePipelineCreator, ColumnCreator
from vivarium.engine.framework.engine import Builder
from vivarium.engine.framework.event import Event
from vivarium.engine.framework.lifecycle import lifecycle_states
from vivarium.engine.framework.population import (
    PopulationError,
    PopulationManager,
    PopulationView,
    SimulantData,
)
from vivarium.engine.testing_utilities import TestPopulation

##########################
# Mock data and fixtures #
##########################


@pytest.fixture(
    params=[
        PIE_DF.index,
        PIE_DF.index[::2],
        PIE_DF.index[:0],
    ]
)
def update_index(request: pytest.FixtureRequest) -> pd.Index[int]:
    index = request.param
    assert isinstance(index, pd.Index)
    return index


@pytest.fixture(
    params=[
        PIE_DF.copy(),
        PIE_DF[PIE_COL_NAMES[1:2]].copy(),
        PIE_DF[[PIE_COL_NAMES[0]]].copy(),
        PIE_DF[PIE_COL_NAMES[0]].copy(),
    ]
)
def population_update(
    request: pytest.FixtureRequest, update_index: pd.Index[int]
) -> pd.Series[Any] | pd.DataFrame:
    update = request.param.loc[update_index]
    assert isinstance(update, (pd.Series, pd.DataFrame))
    return update


@pytest.fixture(
    params=[
        CUBE_DF.copy(),
        CUBE_DF[[CUBE_COL_NAMES[0]]].copy(),
        CUBE_DF[CUBE_COL_NAMES[0]].copy(),
    ]
)
def population_update_new_cols(
    request: pytest.FixtureRequest, update_index: pd.Index[int]
) -> pd.Series[Any] | pd.DataFrame:
    update = request.param.loc[update_index]
    assert isinstance(update, (pd.Series, pd.DataFrame))
    return update


@pytest.fixture(
    params=[
        None,
        "pie != 'pecan' and pi > 1000 and cube > 100000",
    ]
)
def query(request: pytest.FixtureRequest) -> str | None:
    assert isinstance(request.param, (str, type(None)))
    return request.param


@pytest.fixture(params=["pie != 'apple'"])
def tracked_query(request: pytest.FixtureRequest) -> str:
    assert isinstance(request.param, str)
    return request.param


##################
# Initialization #
##################


def test_initialization(pies_and_cubes_pop_mgr: PopulationManager) -> None:
    component = PieComponent()
    expected_private_columns = set(["pie", "pi"])
    pv = pies_and_cubes_pop_mgr.get_view(component)
    assert pv._id == 0
    assert pv.name == f"population_view_{pv._id}"
    assert set(pv.private_columns) == expected_private_columns

    pv = pies_and_cubes_pop_mgr.get_view(component)
    assert pv._id == 1
    assert pv.name == f"population_view_{pv._id}"
    assert set(pv.private_columns) == expected_private_columns


#################################
# PopulationView.get #
#################################


def test_get(pies_and_cubes_pop_mgr: PopulationManager) -> None:
    ########################
    # Full population view #
    ########################
    component = PieComponent()
    pv = pies_and_cubes_pop_mgr.get_view(component)
    full_idx = pd.RangeIndex(0, len(PIE_RECORDS))

    # Get full data set
    pop_full = pv.get(full_idx, PIE_COL_NAMES)
    assert set(pop_full.columns) == set(PIE_COL_NAMES)
    assert pop_full.index.equals(full_idx)

    # Get data subset
    pop = pv.get(full_idx, PIE_COL_NAMES, query=f"pie == 'apple'")
    assert set(pop.columns) == set(PIE_COL_NAMES)
    assert pop.index.equals(pop_full[pop_full["pie"] == "apple"].index)


def test_get_empty_idx(pies_and_cubes_pop_mgr: PopulationManager) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())

    pop = pv.get(pd.Index([]), PIE_COL_NAMES)
    assert isinstance(pop, pd.DataFrame)
    assert set(pop.columns) == set(PIE_COL_NAMES)
    assert pop.empty


def test_get_skip_post_processor_deprecation(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    """Ensure skip_post_processor is removed by 2027-01-12."""
    assert datetime.date.today() <= datetime.date(2027, 1, 12), (
        "The deprecated 'skip_post_processor' parameter should have been removed by now. "
        "Remove the parameter from PopulationView.get and delete this test."
    )
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    full_idx = pd.RangeIndex(0, len(PIE_RECORDS))
    with pytest.warns(FutureWarning, match="skip_post_processor"):
        pv.get(full_idx, "pie", skip_post_processor=True)


def test_get_raises(pies_and_cubes_pop_mgr: PopulationManager) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    index = pd.Index([])

    with pytest.raises(
        PopulationError,
        match="Requested attribute\(s\) \{'foo'\} not in population state table.",
    ):
        pv.get(index, "foo")


@pytest.mark.parametrize("attribute", ["pie", ["pie"]])
def test_get_skip_post_processor(
    attribute: str | list[str], pies_and_cubes_pop_mgr: PopulationManager
) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    full_idx = pd.RangeIndex(0, len(PIE_RECORDS))

    key = attribute if isinstance(attribute, str) else attribute[0]
    mocked_pie_pipeline = pies_and_cubes_pop_mgr._attribute_pipelines[key]
    pv.get(full_idx, attribute, skip_post_processor=True)
    mocked_pie_pipeline.assert_called_once_with(full_idx, mode="no-post-processors")  # type: ignore[attr-defined]


@pytest.mark.parametrize("attribute", ["pie", ["pie"]])
def test_get_mode_skip_post_processor(
    attribute: str | list[str], pies_and_cubes_pop_mgr: PopulationManager
) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    full_idx = pd.RangeIndex(0, len(PIE_RECORDS))

    key = attribute if isinstance(attribute, str) else attribute[0]
    mocked_pie_pipeline = pies_and_cubes_pop_mgr._attribute_pipelines[key]
    pv.get(full_idx, attribute, mode="no-post-processors")
    mocked_pie_pipeline.assert_called_once_with(full_idx, mode="no-post-processors")  # type: ignore[attr-defined]


def test_get_skip_post_processor_raises(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    full_idx = pd.RangeIndex(0, len(PIE_RECORDS))

    with pytest.raises(
        ValueError,
        match="a single attribute must be requested",
    ):
        pv.get(full_idx, ["pie", "pi"], skip_post_processor=True)


def test_get_mode_skip_post_processor_raises(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    full_idx = pd.RangeIndex(0, len(PIE_RECORDS))

    with pytest.raises(
        ValueError,
        match="a single attribute must be requested",
    ):
        pv.get(full_idx, ["pie", "pi"], mode="no-post-processors")


def test_get_skip_post_processor_with_mode_source_raises(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    full_idx = pd.RangeIndex(0, len(PIE_RECORDS))

    with pytest.raises(
        ValueError,
        match="Cannot use skip_post_processor=True with mode='source'",
    ):
        pv.get(full_idx, "pie", skip_post_processor=True, mode="source")


@pytest.mark.parametrize(
    "attribute, query", [("pie", "pie == 'apple'"), ("pie", "cube > 1000")]
)
def test_get_skip_post_processor_with_query(
    attribute: str,
    query: str,
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    """Test that the index is reduced when a query is passed with skip_post_processor=True."""
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    full_idx = pd.RangeIndex(0, len(PIE_RECORDS))

    # Set up the mocked pipelines to return actual data from the private columns
    # so that the query can be executed
    def mock_pie_pipeline(idx: pd.Index[int], mode: str) -> pd.Series[Any]:
        private_col_df = pies_and_cubes_pop_mgr._private_columns
        assert isinstance(private_col_df, pd.DataFrame)
        return private_col_df.loc[idx, "pie"]

    def mock_cube_pipeline(idx: pd.Index[int], mode: str) -> pd.Series[Any]:
        private_col_df = pies_and_cubes_pop_mgr._private_columns
        assert isinstance(private_col_df, pd.DataFrame)
        return private_col_df.loc[idx, "cube"]

    pies_and_cubes_pop_mgr._attribute_pipelines["pie"].side_effect = mock_pie_pipeline  # type: ignore[attr-defined]
    pies_and_cubes_pop_mgr._attribute_pipelines["cube"].side_effect = mock_cube_pipeline  # type: ignore[attr-defined]

    # Execute get with a query and skip_post_processor=True
    # Query should filter the data
    result = pv.get(full_idx, attribute, query=query, skip_post_processor=True)

    # The expected index should be the filtered index based on the query
    expected_index = pd.concat([PIE_DF, CUBE_DF], axis=1).query(query).index
    assert len(expected_index) < len(full_idx)

    # Assert that the returned data has the reduced index
    assert result.index.equals(expected_index)

    # Verify that the pipeline was called with the reduced index, not the full index
    pies_and_cubes_pop_mgr._attribute_pipelines[attribute].assert_called_once()  # type: ignore[attr-defined]
    call_args = pies_and_cubes_pop_mgr._attribute_pipelines[attribute].call_args  # type: ignore[attr-defined]
    assert call_args[0][0].equals(expected_index)
    assert call_args[1] == {"mode": "no-post-processors"}


def test_get_skip_post_processor_returns_queried_attribute(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    """Test that skip_post_processor returns the attribute even when it's also used in the query."""
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    full_idx = pd.RangeIndex(0, len(PIE_RECORDS))

    def mock_pie_pipeline(idx: pd.Index[int], mode: str) -> pd.Series[Any]:
        private_col_df = pies_and_cubes_pop_mgr._private_columns
        assert isinstance(private_col_df, pd.DataFrame)
        return private_col_df.loc[idx, "pie"]

    pies_and_cubes_pop_mgr._attribute_pipelines["pie"].side_effect = mock_pie_pipeline  # type: ignore[attr-defined]

    # No query - full attribute
    result = pv.get(full_idx, "pie", skip_post_processor=True)
    pd.testing.assert_series_equal(result, PIE_DF["pie"])

    # Request "pie" while querying "cube"
    result = pv.get(full_idx, "pie", query="pi > 1000", skip_post_processor=True)
    pd.testing.assert_series_equal(result, PIE_DF.loc[PIE_DF["pi"] > 1000, "pie"])

    # Request "pie" while also querying on "pie" -- the attribute should still be returned
    result = pv.get(full_idx, "pie", query="pie == 'apple'", skip_post_processor=True)
    pd.testing.assert_series_equal(result, PIE_DF.loc[PIE_DF["pie"] == "apple", "pie"])


def test_get_mode_default() -> None:
    """Test that mode='default' behaves the same as the current default."""
    sim = Simulation(
        components=[PieComponent()],
        configuration={"population": {"population_size": len(PIE_RECORDS)}},
        setup=True,
    )
    pv = sim._population.get_view()
    idx = sim._population.get_population_index()

    pop = pv.get(idx, PIE_COL_NAMES, mode="default")
    pop_expected = pv.get(idx, PIE_COL_NAMES)
    pd.testing.assert_frame_equal(pop, pop_expected)


def test_get_mode_default_with_query() -> None:
    """Test that mode='default' works correctly with a query."""
    sim = Simulation(
        components=[PieComponent()],
        configuration={"population": {"population_size": len(PIE_RECORDS)}},
        setup=True,
    )
    pv = sim._population.get_view()
    idx = sim._population.get_population_index()

    pop = pv.get(idx, PIE_COL_NAMES, query="pie == 'apple'", mode="default")
    pop_expected = pv.get(idx, PIE_COL_NAMES, query="pie == 'apple'")
    pd.testing.assert_frame_equal(pop, pop_expected)


@pytest.mark.parametrize("attribute", ["pie", ["pie"]])
def test_get_mode_source(
    attribute: str | list[str], pies_and_cubes_pop_mgr: PopulationManager
) -> None:
    """Test that mode='source' calls only the source of the attribute pipeline."""
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    full_idx = pd.RangeIndex(0, len(PIE_RECORDS))

    key = attribute if isinstance(attribute, str) else attribute[0]
    mocked_pie_pipeline = pies_and_cubes_pop_mgr._attribute_pipelines[key]
    pv.get(full_idx, attribute, mode="source")
    mocked_pie_pipeline.assert_called_once_with(full_idx, mode="source")  # type: ignore[attr-defined]


def test_get_mode_source_raises_multiple_attributes(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    """Test that mode='source' raises when multiple attributes are requested."""
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    full_idx = pd.RangeIndex(0, len(PIE_RECORDS))

    with pytest.raises(
        ValueError,
        match="a single attribute must be requested",
    ):
        pv.get(full_idx, ["pie", "pi"], mode="source")


def test_get_mode_invalid_raises(pies_and_cubes_pop_mgr: PopulationManager) -> None:
    """Test that an invalid mode raises a ValueError."""
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    full_idx = pd.RangeIndex(0, len(PIE_RECORDS))

    with pytest.raises(ValueError, match="Invalid mode"):
        pv.get(full_idx, "pie", mode="invalid_mode")  # type: ignore[call-overload]


@pytest.mark.parametrize("register_tracked_query", [True, False])
@pytest.mark.parametrize("include_untracked", [True, False])
def test_get_combined_query(
    register_tracked_query: bool,
    include_untracked: bool,
    update_index: pd.Index[int],
    query: str | None,
    tracked_query: str,
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    """Test that queries provided to the pop view and via get are combined correctly."""

    if register_tracked_query:
        pies_and_cubes_pop_mgr.register_tracked_query(tracked_query)
    kwargs = _resolve_kwargs(include_untracked, query)
    combined_query = _combine_queries(
        include_untracked,
        pies_and_cubes_pop_mgr.tracked_queries,
        query,
    )

    col_request = PIE_COL_NAMES.copy()
    if combined_query and "cube" in combined_query:
        col_request += ["cube"]

    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    pop = pv.get(update_index, col_request, **kwargs)
    assert isinstance(pop, pd.DataFrame)

    expected_pop = _get_expected(update_index, combined_query)
    if expected_pop.empty and not update_index.empty:
        raise RuntimeError("Bad test setup: expected population is empty.")
    if not update_index.empty and combined_query and expected_pop.index.equals(update_index):
        raise RuntimeError("Bad test setup: no filtering occurred.")
    assert pop.equals(expected_pop)


def test_get_empty_list(pies_and_cubes_pop_mgr: PopulationManager) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    full_index = pd.RangeIndex(0, len(PIE_RECORDS))
    no_attributes = pv.get(full_index, [])
    assert no_attributes.empty
    assert no_attributes.index.equals(full_index)


def test_get_query_removes_all(pies_and_cubes_pop_mgr: PopulationManager) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    full_index = pd.RangeIndex(0, len(PIE_RECORDS))
    empty_pop = pv.get(full_index, PIE_COL_NAMES, "pi == 'oops'")
    assert isinstance(empty_pop, pd.DataFrame)
    assert empty_pop.equals(PIE_DF.iloc[0:0][PIE_COL_NAMES])


class TestGetAttributesReturnTypes:
    class SomeComponent(ColumnCreator, AttributePipelineCreator):
        """Class that creates multi-level column attributes and private columns."""

        def setup(self, builder: Builder) -> None:
            ColumnCreator.setup(self, builder)
            AttributePipelineCreator.setup(self, builder)

    @pytest.fixture(scope="class")
    def simulation(self) -> Simulation:
        return Simulation(
            components=[TestGetAttributesReturnTypes.SomeComponent()], setup=True
        )

    @pytest.fixture(scope="class")
    def population_view(self, simulation: Simulation) -> PopulationView:
        return simulation._population.get_view()

    @pytest.fixture(scope="class")
    def index(self, simulation: Simulation) -> pd.Index[int]:
        return simulation._population.get_population_index()

    def test_single_level_single_column(
        self, population_view: PopulationView, index: pd.Index[int]
    ) -> None:
        # Single-level, single-column -> series
        unsqueezed = population_view.get(index, ["test_column_1"])
        squeezed = population_view.get(index, "test_column_1")
        assert_squeezing_single_level_single_col(unsqueezed, squeezed)

    def test_single_level_multiple_columns(
        self, population_view: PopulationView, index: pd.Index[int]
    ) -> None:
        # Single-level, multiple-column -> dataframe
        # There's no way to request a squeezed dataframe here.
        df = population_view.get(index, ["test_column_1", "test_column_2"])
        assert isinstance(df, pd.DataFrame)
        assert not isinstance(df.columns, pd.MultiIndex)

    def test_multi_level_single_outer_single_inner(
        self, population_view: PopulationView, index: pd.Index[int]
    ) -> None:
        # Multi-level, single outer, single inner -> series
        unsqueezed = population_view.get(index, ["attribute_generating_column_8"])
        squeezed = population_view.get(index, "attribute_generating_column_8")
        assert_squeezing_multi_level_single_outer_single_inner(unsqueezed, squeezed)

    def test_single_dataframe_attribute_raises(
        self, population_view: PopulationView, index: pd.Index[int]
    ) -> None:
        with pytest.raises(ValueError, match="Expected a pandas Series to be returned"):
            population_view.get(index, "attribute_generating_columns_4_5")

    def test_multi_level_multiple_outer(
        self, population_view: PopulationView, index: pd.Index[int]
    ) -> None:
        # Multi-level, multiple outer -> full unsqueezed multi-level dataframe
        # There's no way to request a squeezed dataframe here.
        df = population_view.get(index, ["test_column_1", "attribute_generating_columns_6_7"])
        assert isinstance(df, pd.DataFrame)
        assert isinstance(df.columns, pd.MultiIndex)

    @pytest.mark.parametrize(
        "attribute", ["test_column_1", "attribute_generating_columns_6_7"]
    )
    def test_get_frame(
        self, population_view: PopulationView, index: pd.Index[int], attribute: str
    ) -> None:
        df = population_view.get_frame(index, attribute)
        assert isinstance(df, pd.DataFrame)
        assert not isinstance(df.columns, pd.MultiIndex)

        expected = population_view.get(index, [attribute])
        assert (df.values == expected.values).all().all()


#####################################
# PopulationView.get_filtered_index #
#####################################


@pytest.mark.parametrize("register_tracked_query", [True, False])
@pytest.mark.parametrize("include_untracked", [True, False])
def test_get_filtered_index(
    register_tracked_query: bool,
    include_untracked: bool,
    update_index: pd.Index[int],
    query: str | None,
    tracked_query: str,
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    if register_tracked_query:
        pies_and_cubes_pop_mgr.register_tracked_query(tracked_query)
    kwargs = _resolve_kwargs(include_untracked, query)
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    pop_idx = pv.get_filtered_index(update_index, **kwargs)

    combined_query = _combine_queries(
        include_untracked,
        pies_and_cubes_pop_mgr.tracked_queries,
        query,
    )
    expected_pop = _get_expected(update_index, combined_query)
    if expected_pop.empty and not update_index.empty:
        raise RuntimeError("Bad test setup: expected population is empty.")
    if not update_index.empty and combined_query and expected_pop.index.equals(update_index):
        raise RuntimeError("Bad test setup: no filtering occurred.")
    assert pop_idx.equals(expected_pop.index)


#################################
# PopulationView.update helpers #
#######################################
# PopulationView._coerce_init_data #
#######################################


def test_full_population_view__coerce_init_data(
    population_update: pd.Series[Any] | pd.DataFrame,
    update_index: pd.Index[int],
) -> None:
    if isinstance(population_update, pd.Series):
        cols = [population_update.name]
    else:
        cols = list(population_update.columns)
    coerced_df = PopulationView._coerce_init_data(population_update, PIE_COL_NAMES)
    assert PIE_DF.loc[update_index, cols].equals(coerced_df)


def test_full_population_view__coerce_init_data_fail(
    population_update_new_cols: pd.Series[Any] | pd.DataFrame,
) -> None:
    with pytest.raises(TypeError, match="must be a pandas Series or DataFrame"):
        PopulationView._coerce_init_data(PIE_DF.iloc[:, 0].tolist(), PIE_COL_NAMES)  # type: ignore[arg-type]

    with pytest.raises(PopulationError, match="unnamed pandas series"):
        PopulationView._coerce_init_data(
            PIE_DF.iloc[:, 0].rename(None),
            PIE_COL_NAMES,
        )

    with pytest.raises(PopulationError, match="extra columns"):
        PopulationView._coerce_init_data(population_update_new_cols, PIE_COL_NAMES)

    with pytest.raises(PopulationError, match="no columns"):
        PopulationView._coerce_init_data(pd.DataFrame(index=PIE_DF.index), PIE_COL_NAMES)


def test_single_column_population_view__coerce_init_data(
    update_index: pd.Index[int],
) -> None:
    column = PIE_COL_NAMES[0]
    update = PIE_DF.loc[update_index].copy()
    output = PIE_DF.loc[update_index, [column]]

    passing_cases = [
        update[[column]],  # Single col df
        update[column],  # named series
        update[column].rename(None),  # Unnamed series
    ]
    for case in passing_cases:
        assert isinstance(case, (pd.Series, pd.DataFrame))
        coerced_df = PopulationView._coerce_init_data(case, [column])
        assert output.equals(coerced_df)


def test_single_column_population_view__coerce_init_data_fail(
    population_update_new_cols: pd.Series[Any] | pd.DataFrame,
) -> None:
    with pytest.raises(TypeError, match="must be a pandas Series or DataFrame"):
        PopulationView._coerce_init_data(
            PIE_DF.iloc[:, 0].tolist(), [PIE_COL_NAMES[0]]  # type: ignore[arg-type]
        )

    with pytest.raises(PopulationError, match="extra columns"):
        PopulationView._coerce_init_data(population_update_new_cols, [PIE_COL_NAMES[0]])

    with pytest.raises(PopulationError, match="no columns"):
        PopulationView._coerce_init_data(pd.DataFrame(index=PIE_DF.index), [PIE_COL_NAMES[0]])


#################################
# PopulationView.update helpers #
##############################################
# PopulationView._coerce_update_result     #
##############################################


def test__coerce_update_result_dataframe() -> None:
    """DataFrame passthrough with column and index validation."""
    columns = PIE_COL_NAMES
    index = PIE_DF.index

    # Full DataFrame passes through unchanged
    result = PopulationView._coerce_update_result(PIE_DF.copy(), columns, index)
    assert result.equals(PIE_DF)

    # Subset of rows is OK
    subset_idx = index[::2]
    result = PopulationView._coerce_update_result(PIE_DF.loc[subset_idx], columns, index)
    assert result.index.equals(subset_idx)


def test__coerce_update_result_series() -> None:
    """Named Series → single-column DataFrame; unnamed when single column."""
    index = PIE_DF.index

    # Named series with matching single-column list
    named = PIE_DF["pie"].copy()
    result = PopulationView._coerce_update_result(named, ["pie"], index)
    assert isinstance(result, pd.DataFrame)
    assert list(result.columns) == ["pie"]

    # Unnamed series with single column list
    unnamed = PIE_DF["pie"].rename(None)
    result = PopulationView._coerce_update_result(unnamed, ["pie"], index)
    assert isinstance(result, pd.DataFrame)
    assert list(result.columns) == ["pie"]


def test__coerce_update_result_scalar() -> None:
    """Scalar value broadcasts to all rows for all requested columns."""
    columns = ["pi"]
    index = PIE_DF.index

    result = PopulationView._coerce_update_result(42.0, columns, index)
    assert isinstance(result, pd.DataFrame)
    assert list(result.columns) == ["pi"]
    assert (result["pi"] == 42.0).all()
    assert result.index.equals(index)


def test__coerce_update_result_none_raises() -> None:
    with pytest.raises(TypeError, match="returned None"):
        PopulationView._coerce_update_result(None, PIE_COL_NAMES, PIE_DF.index)


def test__coerce_update_result_bad_type_raises() -> None:
    with pytest.raises(TypeError, match="must return a pandas Series, DataFrame, or scalar"):
        PopulationView._coerce_update_result([1, 2, 3], PIE_COL_NAMES, PIE_DF.index)


def test__coerce_update_result_extra_columns_raises() -> None:
    with pytest.raises(PopulationError, match="unexpected columns"):
        PopulationView._coerce_update_result(CUBE_DF.copy(), PIE_COL_NAMES, PIE_DF.index)


def test__coerce_update_result_missing_columns_raises() -> None:
    # Return only one column when two were requested
    partial = PIE_DF[["pie"]].copy()
    with pytest.raises(PopulationError, match="Missing"):
        PopulationView._coerce_update_result(partial, PIE_COL_NAMES, PIE_DF.index)


def test__coerce_update_result_unknown_index_raises() -> None:
    shifted = PIE_DF.copy()
    shifted.index = shifted.index + 1000
    with pytest.raises(PopulationError, match="not in the update index"):
        PopulationView._coerce_update_result(shifted, PIE_COL_NAMES, PIE_DF.index)


def test__coerce_update_result_unnamed_series_multi_col_raises() -> None:
    unnamed = PIE_DF["pie"].rename(None)
    with pytest.raises(PopulationError, match="unnamed Series"):
        PopulationView._coerce_update_result(unnamed, PIE_COL_NAMES, PIE_DF.index)


#################################
# PopulationView.update helpers #
##################################################
# PopulationView._build_query #
##################################################


@pytest.mark.parametrize("include_untracked", [None, False, True])
@pytest.mark.parametrize(
    "lifecycle_state",
    [lifecycle_states.POPULATION_CREATION, lifecycle_states.TIME_STEP],
)
def test__build_query_different_lifecycle_phases(
    include_untracked: bool | None,
    lifecycle_state: str,
    pies_and_cubes_pop_mgr: PopulationManager,
    mocker: MockerFixture,
) -> None:
    query = "one == 1"
    tracking_query = "tracked == True"
    pies_and_cubes_pop_mgr.register_tracked_query(tracking_query)
    mocker.patch.object(pies_and_cubes_pop_mgr, "get_current_state", lambda: lifecycle_state)
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())

    combined_query = pv._build_query(query=query, include_untracked=include_untracked)

    if include_untracked is None:
        if lifecycle_state == lifecycle_states.POPULATION_CREATION:
            assert combined_query == f"({query})"
        else:
            assert combined_query == f"({query}) and ({tracking_query})"
    elif include_untracked == True:
        assert combined_query == f"({query})"
    elif include_untracked == False:
        assert combined_query == f"({query}) and ({tracking_query})"
    else:
        raise NotImplementedError


def test__build_query_handles_tracked_queries(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    """Check that we are correctly handling tracked queries.

    Tracked queries are suppressed during pipeline evaluation when include_untracked
    is None, but NOT when it is explicitly False. Explicit queries are always preserved.
    """
    query = "foo == 'bar'"
    tracking_query = "tracked == True"

    pies_and_cubes_pop_mgr.register_tracked_query(tracking_query)
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())

    # Depth starts at 0: tracking query is included for both None and False
    assert pies_and_cubes_pop_mgr.pipeline_evaluation_depth == 0
    assert (
        pv._build_query(query, include_untracked=None) == f"({query}) and ({tracking_query})"
    )
    assert (
        pv._build_query(query, include_untracked=False) == f"({query}) and ({tracking_query})"
    )
    assert pv._build_query(query, include_untracked=True) == f"({query})"

    for depth in range(1, 3):
        pies_and_cubes_pop_mgr.pipeline_evaluation_depth = depth

        # None (default) and True: tracked query suppressed at depth > 0
        assert pv._build_query(query, include_untracked=None) == f"({query})"
        assert pv._build_query(query, include_untracked=True) == f"({query})"

        # Explicit False: tracked query is NOT suppressed, even at depth > 0
        assert (
            pv._build_query(query, include_untracked=False)
            == f"({query}) and ({tracking_query})"
        )

    # Depth resets back with same behavior as before
    pies_and_cubes_pop_mgr.pipeline_evaluation_depth = 0
    assert (
        pv._build_query(query, include_untracked=None) == f"({query}) and ({tracking_query})"
    )
    assert (
        pv._build_query(query, include_untracked=False) == f"({query}) and ({tracking_query})"
    )
    assert pv._build_query(query, include_untracked=True) == f"({query})"


##############################
# PopulationView.initialize #
##############################


def _stage(
    manager: PopulationManager, index: pd.Index[int], columns: Iterable[str] = ()
) -> None:
    """Put the manager mid-creation-pass with ``index`` staged."""

    def initializer(pop_data: SimulantData) -> None:
        pass

    manager._staged_simulants = pd.DataFrame(index=index)
    manager._registered_initializers[initializer] = list(columns)
    manager._running_initializer = initializer


def test_population_view_initialize_format_fail(
    pies_and_cubes_pop_mgr: PopulationManager,
    population_update: pd.Series[Any] | pd.DataFrame,
    update_index: pd.Index[int],
) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    _stage(pies_and_cubes_pop_mgr, PIE_DF.index)
    # Bad type
    with pytest.raises(TypeError):
        pv.initialize(PIE_DF.iloc[:, 0].tolist())  # type: ignore[arg-type]

    # Unknown population index
    if not update_index.empty:
        update = population_update.copy()
        update.index += 2 * update.index.max()
        with pytest.raises(
            PopulationError,
            match=f"values for {len(update)} simulants that are not being added",
        ):
            pv.initialize(update)

    # Missing an update
    _stage(pies_and_cubes_pop_mgr, update_index)
    if not update_index.empty:
        with pytest.raises(
            PopulationError, match="Component 'pie_component' is missing updates for"
        ):
            pv.initialize(population_update.loc[update_index[::2]])


def test_population_view_initialize_format_fail_new_cols(
    pies_and_cubes_pop_mgr: PopulationManager,
    population_update_new_cols: pd.Series[Any] | pd.DataFrame,
    update_index: pd.Index[int],
) -> None:
    pv_pies = pies_and_cubes_pop_mgr.get_view(PieComponent())
    _stage(pies_and_cubes_pop_mgr, PIE_DF.index)

    with pytest.raises(PopulationError, match="unnamed pandas series"):
        pv_pies.initialize(PIE_DF.iloc[:, 0].rename(None))

    with pytest.raises(PopulationError, match="extra columns"):
        pv_pies.initialize(population_update_new_cols)

    with pytest.raises(PopulationError, match="no columns"):
        pv_pies.initialize(pd.DataFrame(index=PIE_DF.index))

    pv_cubes = pies_and_cubes_pop_mgr.get_view(CubeComponent())
    if not update_index.equals(CUBE_DF.index):
        with pytest.raises(PopulationError, match="missing updates"):
            pv_cubes.initialize(population_update_new_cols)


def test_population_view_initialize_not_adding_simulants(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    assert not pies_and_cubes_pop_mgr.adding_simulants
    with pytest.raises(PopulationError, match="initialize\\(\\) can only be called"):
        pv.initialize(PIE_DF)


def test_population_view_initialize_read_only(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    pv._component = None
    _stage(pies_and_cubes_pop_mgr, PIE_DF.index)
    with pytest.raises(PopulationError, match="read-only"):
        pv.initialize(PIE_DF)


def test_population_view_initialize_init(
    pies_and_cubes_pop_mgr: PopulationManager,
    population_update_new_cols: pd.Series[Any] | pd.DataFrame,
    update_index: pd.Index[int],
) -> None:
    if isinstance(population_update_new_cols, pd.Series):
        pytest.skip()

    pv = pies_and_cubes_pop_mgr.get_view(CubeComponent())
    _stage(pies_and_cubes_pop_mgr, update_index, population_update_new_cols.columns)

    pv.initialize(population_update_new_cols)

    staged = pies_and_cubes_pop_mgr._staged_simulants
    assert staged is not None
    for col in population_update_new_cols:
        assert staged[col].equals(population_update_new_cols[col])


def test_population_view_initialize_add(
    pies_and_cubes_pop_mgr: PopulationManager,
    population_update: pd.Series[Any] | pd.DataFrame,
    update_index: pd.Index[int],
) -> None:
    if isinstance(population_update, pd.Series):
        pytest.skip()

    pv_pies = pies_and_cubes_pop_mgr.get_view(PieComponent())
    _stage(pies_and_cubes_pop_mgr, update_index, population_update.columns)
    pv_pies.initialize(population_update)

    staged = pies_and_cubes_pop_mgr._staged_simulants
    assert staged is not None
    for col in population_update:
        if update_index.empty:
            assert staged[col].empty
        else:
            assert staged[col].equals(population_update[col])


#########################
# PopulationView.update #
#########################


def test_population_view_update_single_column(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    original_pi = PIE_DF["pi"].copy()

    pv.update("pi", lambda pi: pi * 2)

    pop = pies_and_cubes_pop_mgr._private_columns
    assert pop is not None
    assert pop["pi"].equals(original_pi * 2)
    # Other column unchanged
    assert pop["pie"].equals(PIE_DF["pie"])


def test_population_view_update_multi_column(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())

    def swap_and_double(df: pd.DataFrame) -> pd.DataFrame:
        return df.assign(pi=df["pi"] * 2)

    pv.update(PIE_COL_NAMES, swap_and_double)

    pop = pies_and_cubes_pop_mgr._private_columns
    assert pop is not None
    assert pop["pi"].equals(PIE_DF["pi"] * 2)
    assert pop["pie"].equals(PIE_DF["pie"])


def test_population_view_update_partial_index(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    """Modifier returning a subset of rows only updates those rows."""
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())

    subset_idx = PIE_DF.index[::2]

    pv.update("pi", lambda pi: pi.loc[subset_idx] * 5)

    pop = pies_and_cubes_pop_mgr._private_columns
    assert pop is not None
    assert pop.loc[subset_idx, "pi"].equals(PIE_DF.loc[subset_idx, "pi"] * 5)
    rest_idx = PIE_DF.index.difference(subset_idx)
    assert pop.loc[rest_idx, "pi"].equals(PIE_DF.loc[rest_idx, "pi"])


def test_population_view_update_scalar(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    """Modifier returning a scalar broadcasts to all rows."""
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())

    pv.update("pi", lambda s: pd.Series(99.0, index=s.index))

    pop = pies_and_cubes_pop_mgr._private_columns
    assert pop is not None
    assert (pop["pi"] == 99.0).all()


def test_population_view_update_read_only(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    pv._component = None
    with pytest.raises(PopulationError, match="read-only"):
        pv.update("pi", lambda pi: pi * 2)


def test_population_view_update_empty_index(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    """Modifier returning an empty-index Series is a no-op."""
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())

    original = pies_and_cubes_pop_mgr._private_columns
    assert original is not None
    expected_pi = original["pi"].copy()

    pv.update("pi", lambda pi: pi.iloc[:0])

    pop = pies_and_cubes_pop_mgr._private_columns
    assert pop is not None
    pd.testing.assert_series_equal(pop["pi"], expected_pi)


def test_population_view_update_empty_result_keeps_column_dtype(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    """An empty result is a no-op even when its own dtype differs from the column's.

    A modifier that filters every row out returns a default-dtype empty Series, which
    must not read as the component retyping the column.
    """
    pv = pies_and_cubes_pop_mgr.get_view(CubeComponent())
    original = pies_and_cubes_pop_mgr.private_columns["cube"].copy()
    assert pd.api.types.is_integer_dtype(original)

    pv.update("cube", lambda cube: pd.Series([], dtype="float64", name="cube"))

    updated = pies_and_cubes_pop_mgr.private_columns["cube"]
    assert updated.dtype == original.dtype
    pd.testing.assert_series_equal(updated, original)


#########################################
# PopulationView.update with new dtypes #
#########################################

_N_PIES = len(PIE_DF)
_DTYPE_CASES: dict[str, tuple[pd.Series[Any], pd.Series[Any]]] = {
    # case id: (existing column, update values)
    "object_strings_into_str": (
        pd.Series(["apple"] * _N_PIES, dtype="str"),
        pd.Series(["cherry"] * _N_PIES, dtype=object),
    ),
    "datetime_other_unit": (
        pd.Series(pd.date_range("2026-01-01", periods=_N_PIES, unit="us")),
        pd.Series(pd.date_range("2030-01-01", periods=_N_PIES, unit="ns")),
    ),
    "timedelta_other_unit": (
        pd.Series(pd.to_timedelta(np.arange(_N_PIES), unit="D").astype("timedelta64[us]")),
        pd.Series(pd.to_timedelta(np.arange(_N_PIES) + 1, unit="D").astype("timedelta64[s]")),
    ),
    "ints_into_float": (
        pd.Series(np.arange(_N_PIES) + 0.5),
        pd.Series(np.arange(_N_PIES)),
    ),
}
_CORRUPTING_CASES: dict[str, tuple[pd.Series[Any], pd.Series[Any]]] = {
    "fractions_into_int": (
        pd.Series(np.arange(_N_PIES)),
        pd.Series(np.arange(_N_PIES) + 0.5),
    ),
    "strings_into_int": (
        pd.Series(np.arange(_N_PIES)),
        pd.Series(["cherry"] * _N_PIES, dtype="str"),
    ),
    # On a partial write, pandas would accept this and turn the column into float64.
    "nan_into_int": (
        pd.Series(np.arange(_N_PIES)),
        pd.Series([np.nan] * _N_PIES),
    ),
}


def _add_pie_column(pop_mgr: PopulationManager, existing: pd.Series[Any]) -> pd.Series[Any]:
    """Give the pie component an extra column and return a copy of it."""
    private_columns = pop_mgr.private_columns
    private_columns["extra"] = existing.set_axis(private_columns.index)
    pop_mgr._private_column_metadata["pie_component"] = PIE_COL_NAMES + ["extra"]
    return private_columns["extra"].copy()


@pytest.mark.parametrize("scope", ["full", "partial"])
@pytest.mark.parametrize("case", list(_DTYPE_CASES))
def test_population_view_update_keeps_the_existing_dtype(
    pies_and_cubes_pop_mgr: PopulationManager, case: str, scope: str
) -> None:
    """Values the column can hold are written, and the column keeps its dtype."""
    existing, new_values = _DTYPE_CASES[case]
    original = _add_pie_column(pies_and_cubes_pop_mgr, existing)
    index = original.index if scope == "full" else original.index[::2]
    update = new_values.set_axis(original.index).loc[index].rename("extra")

    pies_and_cubes_pop_mgr.get_view(PieComponent()).update("extra", lambda _: update)

    updated = pies_and_cubes_pop_mgr.private_columns["extra"]
    assert updated.dtype == original.dtype
    pd.testing.assert_series_equal(updated.loc[index], update.astype(original.dtype))
    rest = original.index.difference(index)
    pd.testing.assert_series_equal(updated.loc[rest], original.loc[rest])


@pytest.mark.parametrize("scope", ["full", "partial"])
def test_population_view_update_same_and_other_dtype_columns_together(
    pies_and_cubes_pop_mgr: PopulationManager, scope: str
) -> None:
    """A same-dtype column and a different-dtype column update together correctly."""
    existing, new_values = _DTYPE_CASES["datetime_other_unit"]
    original = _add_pie_column(pies_and_cubes_pop_mgr, existing)
    original_pi = pies_and_cubes_pop_mgr.private_columns["pi"].copy()
    index = original.index if scope == "full" else original.index[::2]
    update = pd.DataFrame(
        {
            "pi": original_pi.loc[index] * 2,
            "extra": new_values.set_axis(original.index).loc[index],
        }
    )

    pies_and_cubes_pop_mgr.get_view(PieComponent()).update(["pi", "extra"], lambda _: update)

    updated = pies_and_cubes_pop_mgr.private_columns
    assert updated["pi"].dtype == original_pi.dtype
    assert updated["extra"].dtype == original.dtype
    pd.testing.assert_series_equal(updated.loc[index, "pi"], update["pi"])
    pd.testing.assert_series_equal(
        updated.loc[index, "extra"], update["extra"].astype(original.dtype)
    )
    rest = original.index.difference(index)
    pd.testing.assert_series_equal(updated.loc[rest, "pi"], original_pi.loc[rest])
    pd.testing.assert_series_equal(updated.loc[rest, "extra"], original.loc[rest])


@pytest.mark.parametrize("scope", ["full", "partial"])
@pytest.mark.parametrize("case", list(_CORRUPTING_CASES))
def test_population_view_update_values_the_dtype_cannot_hold_raise(
    pies_and_cubes_pop_mgr: PopulationManager, case: str, scope: str
) -> None:
    """Values the column's dtype cannot hold raise a PopulationError."""
    existing, new_values = _CORRUPTING_CASES[case]
    original = _add_pie_column(pies_and_cubes_pop_mgr, existing)
    index = original.index if scope == "full" else original.index[::2]
    update = new_values.set_axis(original.index).loc[index].rename("extra")

    with pytest.raises(
        PopulationError,
        match="A component is corrupting the population table by modifying the dtype "
        rf"of a column it updates \(extra from {original.dtype} to ",
    ):
        pies_and_cubes_pop_mgr.get_view(PieComponent()).update("extra", lambda _: update)


def test_population_view_update_during_a_creation_pass_raises(
    pies_and_cubes_pop_mgr: PopulationManager,
) -> None:
    """update() is for simulants already in the population; initialize() is not.

    The two write different frames, so an update mid-pass would read the committed
    population and write the staged one.
    """
    pv = pies_and_cubes_pop_mgr.get_view(PieComponent())
    _stage(pies_and_cubes_pop_mgr, pd.RangeIndex(len(PIE_DF), len(PIE_DF) + 2))

    with pytest.raises(PopulationError, match="while simulants are being added"):
        pv.update("pi", lambda pi: pi * 2)


####################################
# PopulationView.update with index #
####################################


class TestScopedUpdate:
    """``PopulationView.update()`` with an explicit ``index``."""

    @pytest.fixture
    def pie_view(self, pies_and_cubes_pop_mgr: PopulationManager) -> PopulationView:
        return pies_and_cubes_pop_mgr.get_view(PieComponent())

    @pytest.fixture
    def cube_view(self, pies_and_cubes_pop_mgr: PopulationManager) -> PopulationView:
        return pies_and_cubes_pop_mgr.get_view(CubeComponent())

    @pytest.fixture
    def scoped(self) -> pd.Index[int]:
        """Every other simulant: the scope most of these tests update."""
        return PIE_DF.index[::2]

    @pytest.fixture
    def rest(self, scoped: pd.Index[int]) -> pd.Index[int]:
        """The simulants a scoped update must leave untouched."""
        return PIE_DF.index.difference(scoped)

    def test_updates_only_indexed_rows(
        self,
        scoped: pd.Index[int],
        rest: pd.Index[int],
        pie_view: PopulationView,
        pies_and_cubes_pop_mgr: PopulationManager,
    ) -> None:
        """Rows outside the passed index keep their original values."""

        pie_view.update("pi", lambda pi: pi * 2, index=scoped)

        pop = pies_and_cubes_pop_mgr._private_columns
        assert pop is not None
        pd.testing.assert_series_equal(pop.loc[scoped, "pi"], PIE_DF.loc[scoped, "pi"] * 2)
        pd.testing.assert_series_equal(pop.loc[rest, "pi"], PIE_DF.loc[rest, "pi"])
        pd.testing.assert_series_equal(pop["pie"], PIE_DF["pie"])
        pd.testing.assert_frame_equal(pop[CUBE_COL_NAMES], CUBE_DF)

    def test_modifier_receives_only_indexed_rows(
        self,
        pie_view: PopulationView,
        pies_and_cubes_pop_mgr: PopulationManager,
    ) -> None:
        """The modifier is called with exactly the rows in the passed index."""
        index = PIE_DF.index[2:7]
        seen: list[pd.Series[Any]] = []

        def record(pi: pd.Series[Any]) -> pd.Series[Any]:
            seen.append(pi)
            return pi

        pie_view.update("pi", record, index=index)

        assert len(seen) == 1
        pd.testing.assert_series_equal(seen[0], PIE_DF.loc[index, "pi"])

    def test_modifier_mutating_its_input_cannot_reach_the_population(
        self,
        scoped: pd.Index[int],
        rest: pd.Index[int],
        pie_view: PopulationView,
        pies_and_cubes_pop_mgr: PopulationManager,
    ) -> None:
        """A modifier is handed real data, not a copy, so this pins that it is not a view."""

        def vandal(pi: pd.Series[Any]) -> pd.Series[Any]:
            pi.iloc[:] = -999.0
            return pd.Series(1.0, index=pi.index, name="pi")

        pie_view.update("pi", vandal, index=scoped)

        pop = pies_and_cubes_pop_mgr.private_columns
        assert not (pop["pi"] == -999.0).any()
        pd.testing.assert_series_equal(
            pop.loc[scoped, "pi"], pd.Series(1.0, index=scoped, name="pi")
        )
        pd.testing.assert_series_equal(pop.loc[rest, "pi"], PIE_DF.loc[rest, "pi"])

    def test_multi_column(
        self,
        pie_view: PopulationView,
        pies_and_cubes_pop_mgr: PopulationManager,
    ) -> None:
        """An indexed update of several columns writes every column for those rows only."""
        index = PIE_DF.index[1::3]
        rest = PIE_DF.index.difference(index)

        pie_view.update(
            PIE_COL_NAMES,
            lambda df: df.assign(pie=df["pie"] + "_updated", pi=df["pi"] * 2),
            index=index,
        )

        expected = PIE_DF.loc[index].assign(
            pie=PIE_DF.loc[index, "pie"] + "_updated", pi=PIE_DF.loc[index, "pi"] * 2
        )
        pop = pies_and_cubes_pop_mgr._private_columns
        assert pop is not None
        pd.testing.assert_frame_equal(pop.loc[index, PIE_COL_NAMES], expected)
        pd.testing.assert_frame_equal(pop.loc[rest, PIE_COL_NAMES], PIE_DF.loc[rest])

    def test_preserves_dtypes(
        self,
        cube_view: PopulationView,
        pies_and_cubes_pop_mgr: PopulationManager,
    ) -> None:
        """An indexed update leaves the column dtypes unchanged."""
        original = pies_and_cubes_pop_mgr._private_columns
        assert original is not None
        expected_dtypes = original.dtypes.copy()
        assert pd.api.types.is_integer_dtype(original["cube"])
        index = CUBE_DF.index[::4]
        rest = CUBE_DF.index.difference(index)

        cube_view.update("cube", lambda cube: cube * 2, index=index)

        pop = pies_and_cubes_pop_mgr._private_columns
        assert pop is not None
        # Writing a scoped update by reindexing it over the whole population would
        # introduce nulls and silently upcast this int column to float.
        pd.testing.assert_series_equal(pop.dtypes, expected_dtypes)
        pd.testing.assert_series_equal(pop.loc[index, "cube"], CUBE_DF.loc[index, "cube"] * 2)
        pd.testing.assert_series_equal(pop.loc[rest, "cube"], CUBE_DF.loc[rest, "cube"])

    def test_modifier_returns_subset_of_index(
        self,
        scoped: pd.Index[int],
        pie_view: PopulationView,
        pies_and_cubes_pop_mgr: PopulationManager,
    ) -> None:
        """A modifier may return a further subset of the passed index."""
        subset = scoped[:3]
        in_index = scoped.difference(subset)
        outside_index = PIE_DF.index.difference(scoped)

        # Subsetting the modifier's own input makes the result depend on which rows
        # it was handed, so a full-population read writes the wrong simulants.
        pie_view.update("pi", lambda pi: pi.iloc[:3] * 5, index=scoped)

        pop = pies_and_cubes_pop_mgr._private_columns
        assert pop is not None
        pd.testing.assert_series_equal(pop.loc[subset, "pi"], PIE_DF.loc[subset, "pi"] * 5)
        pd.testing.assert_series_equal(pop.loc[in_index, "pi"], PIE_DF.loc[in_index, "pi"])
        pd.testing.assert_series_equal(
            pop.loc[outside_index, "pi"], PIE_DF.loc[outside_index, "pi"]
        )

    def test_broadcast_covers_only_index(
        self,
        scoped: pd.Index[int],
        rest: pd.Index[int],
        pie_view: PopulationView,
        pies_and_cubes_pop_mgr: PopulationManager,
    ) -> None:
        """A modifier broadcasting one value over its input covers the passed index only."""

        pie_view.update("pi", lambda pi: pd.Series(99.0, index=pi.index), index=scoped)

        pop = pies_and_cubes_pop_mgr._private_columns
        assert pop is not None
        pd.testing.assert_series_equal(
            pop.loc[scoped, "pi"], pd.Series(99.0, index=scoped, name="pi")
        )
        pd.testing.assert_series_equal(pop.loc[rest, "pi"], PIE_DF.loc[rest, "pi"])

    def test_unknown_simulants_raises(
        self,
        pie_view: PopulationView,
        pies_and_cubes_pop_mgr: PopulationManager,
    ) -> None:
        """An index containing simulants not in the population raises PopulationError."""
        absent = [len(PIE_DF), len(PIE_DF) + 1]
        index = pd.Index(list(PIE_DF.index[:3]) + absent)

        with pytest.raises(PopulationError, match="not in the population"):
            pie_view.update("pi", lambda pi: pi * 2, index=index)

    def test_modifier_returns_rows_outside_index_raises(
        self,
        pie_view: PopulationView,
        pies_and_cubes_pop_mgr: PopulationManager,
    ) -> None:
        """A modifier returning rows outside the passed index raises PopulationError."""
        index = PIE_DF.index[:5]
        outside = PIE_DF.index[5:8]

        def extend_past_index(pi: pd.Series[Any]) -> pd.Series[Any]:
            extended: pd.Series[Any] = pd.concat([pi, PIE_DF.loc[outside, "pi"]]) * 2
            return extended

        with pytest.raises(PopulationError, match="not in the update index"):
            pie_view.update("pi", extend_past_index, index=index)

    def test_reads_columns_once(
        self,
        scoped: pd.Index[int],
        pie_view: PopulationView,
        pies_and_cubes_pop_mgr: PopulationManager,
        mocker: MockerFixture,
    ) -> None:
        """A scoped update does not re-read the private columns unrestricted."""
        spy = mocker.spy(PopulationManager, "get_private_columns")
        signature = inspect.signature(PopulationManager.get_private_columns)

        pie_view.update("pi", lambda pi: pi * 2, index=scoped)

        read_indexes: list[pd.Index[int] | None] = [
            signature.bind(*call.args, **call.kwargs).arguments.get("index")
            for call in spy.call_args_list
        ]
        assert len(read_indexes) == 1
        for read_index in read_indexes:
            # A None index fetches every simulant - the full-population read whose cost
            # scoping the update is meant to avoid.
            assert read_index is not None
            assert read_index.difference(scoped).empty

        pop = pies_and_cubes_pop_mgr._private_columns
        assert pop is not None
        pd.testing.assert_series_equal(pop.loc[scoped, "pi"], PIE_DF.loc[scoped, "pi"] * 2)

    def test_incompatible_dtype_raises(
        self,
        scoped: pd.Index[int],
        pie_view: PopulationView,
        pies_and_cubes_pop_mgr: PopulationManager,
    ) -> None:
        """A scoped update whose result cannot hold the column's dtype raises PopulationError."""

        def to_integers(pie: pd.Series[Any]) -> pd.Series[Any]:
            return pd.Series(np.arange(len(pie)), index=pie.index, name="pie")

        with pytest.raises(
            PopulationError,
            match="A component is corrupting the population table by modifying the dtype",
        ):
            pie_view.update("pie", to_integers, index=scoped)

    def test_datetime_column(
        self,
        pie_view: PopulationView,
        pies_and_cubes_pop_mgr: PopulationManager,
    ) -> None:
        """A scoped update of a datetime column preserves its unit and leaves other rows alone."""
        private_columns = pies_and_cubes_pop_mgr.private_columns
        private_columns["baked_at"] = pd.Series(
            pd.date_range("2026-01-01", periods=len(private_columns), freq="D"),
            index=private_columns.index,
        ).astype("datetime64[us]")
        pie_columns = PIE_COL_NAMES + ["baked_at"]
        pies_and_cubes_pop_mgr._private_column_metadata["pie_component"] = pie_columns
        original = private_columns["baked_at"].copy()
        index = private_columns.index[::2]
        rest = private_columns.index.difference(index)

        def rebake(baked_at: pd.Series[Any]) -> pd.Series[Any]:
            # Nanoseconds where the column is microseconds: a unit difference is not a
            # component corrupting the table, and the column's own unit must survive it.
            rebaked = pd.Series(
                pd.date_range("2030-01-01", periods=len(baked_at), freq="D"),
                index=baked_at.index,
                name="baked_at",
            )
            return rebaked.astype("datetime64[ns]")

        pie_view.update("baked_at", rebake, index=index)

        updated = pies_and_cubes_pop_mgr.private_columns["baked_at"]
        expected = pd.Series(
            pd.date_range("2030-01-01", periods=len(index), freq="D"),
            index=index,
            name="baked_at",
        ).astype(original.dtype)
        assert updated.dtype == original.dtype
        pd.testing.assert_series_equal(updated.loc[index], expected)
        pd.testing.assert_series_equal(updated.loc[rest], original.loc[rest])


##########################################
# testing_utilities.TestPopulation aging #
##########################################


def test_test_population_ages_only_living_simulants(base_config: ConfigTree) -> None:
    """Aging advances the living simulants' age and leaves the dead untouched."""

    class KillEvenSimulants(TestPopulation):
        def on_time_step(self, event: Event) -> None:
            dead = event.index[event.index.to_numpy() % 2 == 0]
            self.population_view.update(
                "is_alive", lambda _: pd.Series(False, index=dead, name="is_alive")
            )
            super().on_time_step(event)

    base_config.update({"population": {"population_size": 100}})
    simulation = Simulation(components=[KillEvenSimulants()], configuration=base_config)
    before = simulation.get_population("age")
    assert isinstance(before, pd.Series)
    dead = before.index[before.index.to_numpy() % 2 == 0]
    living = before.index.difference(dead)
    assert not dead.empty and not living.empty

    simulation.step()

    delta = pd.Timedelta(days=base_config.time.step_size) / pd.Timedelta(days=365)
    expected = before + delta
    expected.loc[dead] = before.loc[dead]
    after = simulation.get_population("age")
    assert isinstance(after, pd.Series)
    pd.testing.assert_series_equal(after, expected)


####################
# Helper functions #
####################


def _resolve_kwargs(
    include_untracked: bool,
    query: str | None,
) -> dict[str, Any]:
    kwargs: dict[str, bool | str | list[str]] = {}
    kwargs["include_untracked"] = include_untracked
    if query is not None:
        kwargs["query"] = query

    return kwargs


def _get_expected(update_index: pd.Index[int], combined_query: str | None) -> pd.DataFrame:
    expected_pop = PIE_DF.loc[update_index]
    if combined_query:
        if "cube" in combined_query:
            expected_pop = pd.concat(
                [expected_pop, CUBE_DF.loc[update_index, "cube"]], axis=1
            )
        expected_pop = expected_pop.query(combined_query)
    return expected_pop


def _combine_queries(
    include_untracked: bool,
    tracked_queries: list[str],
    query: str | None,
) -> str:
    combined_query_parts = []
    if not include_untracked and tracked_queries:
        combined_query_parts += tracked_queries
    if query is not None:
        combined_query_parts.append(f"{query}")
    combined_query = " and ".join(combined_query_parts)
    return combined_query
