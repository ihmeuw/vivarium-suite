from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from vivarium.validation.constants import DAYS_PER_YEAR, INPUT_DATA_INDEX_NAMES
from vivarium.validation.data_transformation.age_groups import (
    AgeGroup,
    AgeRange,
    AgeSchema,
    AgeTuple,
    _age_group_lookup,
    _format_dataframe,
    _get_transform_matrix,
    _relabel_age_index,
    format_dataframe_from_age_bin_df,
    rebin_count_dataframe,
)


def test_age_group() -> None:
    """Test the AgeGroup class instantiation."""
    group = AgeGroup("foo", 5, 13)
    assert group.name == "foo"
    assert group.start == 5
    assert group.end == 13
    assert group.span == 8


@pytest.mark.parametrize(
    "name, start, end, match",
    [
        ("0_to_5_years", -1, 1, "Negative start age"),
        ("0_to_5_years", 1, -1, "Negative end age"),
        ("0_to_5_years", 5, 4, "End age must be greater than start age."),
    ],
)
def test_age_group_invalid(name: str, start: int, end: int, match: str) -> None:
    """Test the AgeGroup class instantiation with invalid parameters."""
    with pytest.raises(ValueError, match=match):
        AgeGroup(name, start, end)


def test_age_group_eq() -> None:
    """Test the equality operator for AgeGroup."""
    group1 = AgeGroup("0_to_5_years", 0, 5)
    group2 = AgeGroup("0_to_5", 0, 5)
    group3 = AgeGroup("5_to_10_years", 5, 10)
    assert group1 == group2
    assert group1 != group3


@pytest.mark.parametrize(
    "string, ages",
    [
        ("0_to_4_years", (0, 5)),
        ("0_to_5_months", (0, 0.5)),
        ("0_to_6_days", (0, 7 / DAYS_PER_YEAR)),
        ("14_to_16", (14, 17)),
    ],
)
def test_age_group_from_string(string: str, ages: AgeRange) -> None:
    """Test AgeGroup instantiation from string."""
    group = AgeGroup.from_string(string)
    assert group.name == string
    assert group.start == ages[0]
    assert np.isclose(group.end, ages[1])
    assert np.isclose(group.span, ages[1] - ages[0])


@pytest.mark.parametrize(
    "string, match",
    [
        ("invalid_format", "Invalid age group name format:"),
        (
            "0_to_5_invalid_unit",
            "Invalid unit: invalid_unit. Must be 'days', 'months', or 'years'.",
        ),
    ],
)
def test_age_group_invalid_string(string: str, match: str) -> None:
    """Test AgeGroup instantiation from invalid string."""
    with pytest.raises(ValueError, match=match):
        AgeGroup.from_string(string)


def test_age_group_from_range() -> None:
    """Test AgeGroup instantiation from range."""
    group = AgeGroup.from_range(0, 5)
    assert group.name == "0_to_5"
    assert group.start == 0
    assert group.end == 5
    assert group.span == 5


@pytest.mark.parametrize(
    "group_name, group_ages, fraction",
    [
        ("0_to_5_years", (0, 5), 1.0),
        ("0_to_10_years", (0, 10), 1.0),
        ("3_to_8_years", (3, 8), 2 / 5),
        ("6_to_10_years", (6, 10), 0.0),
        ("sliver_overlap", (5 - 5e-9, 10), 0.0),
    ],
)
def test_age_group_fraction_contained_by(
    group_name: str, group_ages: AgeRange, fraction: float
) -> None:
    """Test that we get the correct amount of overlap between two age groups."""
    group = AgeGroup("0_to_5_years", 0, 5)

    other_group = AgeGroup(group_name, *group_ages)
    assert group.fraction_contained_by(other_group) == fraction


def test_age_schema_find() -> None:
    """Test that a schema returns its equal group, or None when it has no equal group."""
    schema = AgeSchema.from_tuples(
        [
            ("Early Neonatal", 0.0, round(7 / DAYS_PER_YEAR, 8)),
            ("Late Neonatal", round(7 / DAYS_PER_YEAR, 8), round(28 / DAYS_PER_YEAR, 8)),
        ]
    )

    assert schema.find(AgeGroup.from_string("early_neonatal")) is schema[0]
    assert schema.find(AgeGroup.from_string("late_neonatal")) is schema[1]
    assert schema.find(AgeGroup("1_to_2", 1, 2)) is None


def check_example_age_schema(age_schema: AgeSchema) -> None:
    """Check that the example age schema was instantiated correctly, regardless of method."""
    assert len(age_schema) == 3
    assert age_schema[0] == AgeGroup("0_to_5", 0, 5)
    assert age_schema[1] == AgeGroup("5_to_10", 5, 10)
    assert age_schema[2] == AgeGroup("10_to_15", 10, 15)
    assert age_schema.range == (0, 15)
    assert age_schema.span == 15


def test_age_schema_instantiation(
    sample_age_tuples: list[AgeTuple],
    sample_df_with_ages: pd.DataFrame,
) -> None:
    """Test the AgeSchema class instantiation."""
    for age_schema in [
        AgeSchema.from_tuples(sample_age_tuples),
        AgeSchema.from_ranges([(tuple[1], tuple[2]) for tuple in sample_age_tuples]),
        AgeSchema.from_strings([tuple[0] for tuple in sample_age_tuples]),
        AgeSchema.from_dataframe(sample_df_with_ages),
    ]:
        check_example_age_schema(age_schema)


@pytest.mark.parametrize(
    "age_groups, err_match",
    [
        ([("0_to_5", 0, 5), ("4_to_10", 4, 10)], "Overlapping age groups"),
        ([("0_to_5", 0, 5), ("6_to_10", 6, 10)], "Gap between consecutive age groups"),
        ([], "No age groups provided"),
    ],
)
def test_age_schema_validation(age_groups: list[AgeTuple], err_match: str) -> None:
    """Test we get errors for invalid combinations of age groups."""
    with pytest.raises(ValueError, match=err_match):
        AgeSchema.from_tuples(age_groups)


def test_age_schema_to_dataframe(
    sample_age_schema: AgeSchema, sample_age_group_df: pd.DataFrame
) -> None:
    """Test we can convert an AgeSchema to a DataFrame."""
    pd.testing.assert_frame_equal(sample_age_schema.to_dataframe(), sample_age_group_df)


def test_age_schema_eq() -> None:
    """Test the equality operator for AgeSchema."""
    schema1 = AgeSchema.from_tuples([("0_to_5", 0, 5), ("5_to_10", 5, 10)])
    schema2 = AgeSchema.from_tuples([("foo", 0, 5), ("bar", 5, 10)])
    schema3 = AgeSchema.from_tuples([("0_to_5", 0, 5), ("5_to_15", 5, 15)])

    assert schema1 == schema2
    assert schema1 != schema3


def test_age_schema_contains() -> None:
    """Test the contains method for AgeSchema."""
    schema = AgeSchema.from_tuples([("0_to_5", 0, 5), ("5_to_10", 5, 10)])

    assert AgeGroup("different_name", 0, 5) in schema
    assert AgeGroup("0_to_5", 0, 5) in schema
    assert not AgeGroup("10_to_15", 10, 15) in schema


def test_age_schema_is_subset(sample_age_schema: AgeSchema) -> None:
    """Test we can see whether one schema is a subset of another."""
    subset_schema = AgeSchema.from_tuples([("0_to_5", 0, 5), ("5_to_10", 5, 10)])
    not_subset_schema = AgeSchema.from_tuples([("0_to_5", 0, 5), ("5_to_15", 5, 15)])

    assert subset_schema.is_subset(sample_age_schema)
    assert not not_subset_schema.is_subset(sample_age_schema)


def test_age_schema_can_coerce_to() -> None:
    """Test whether one schema can be transformed to another."""
    schema1 = AgeSchema.from_tuples([("0_to_5", 0, 5), ("5_to_10", 5, 10)])
    schema2 = AgeSchema.from_tuples([("0_to_4", 0, 4), ("4_to_10", 4, 10)])
    schema3 = AgeSchema.from_tuples([("0_to_5", 0, 5), ("5_to_15", 5, 15)])

    assert schema1.can_coerce_to(schema2)
    assert schema2.can_coerce_to(schema1)
    assert not schema1.can_coerce_to(schema3)
    assert schema3.can_coerce_to(schema1)
    assert schema3.can_coerce_to(schema2)
    assert not schema2.can_coerce_to(schema3)


def test_age_schema_get_transform_matrix(sample_age_schema: AgeSchema) -> None:
    """Test we can get a transform matrix between two schemas."""
    new_schema = AgeSchema.from_tuples([("0_to_7.4", 0, 7.5), ("7.5_to_14", 7.5, 15)])
    transform_matrix = _get_transform_matrix(sample_age_schema, new_schema)
    expected_matrix = pd.DataFrame(
        {
            "0_to_4": [1.0, 0.0],
            "5_to_9": [0.5, 0.5],
            "10_to_14": [0.0, 1.0],
        },
        index=["0_to_7.4", "7.5_to_14"],
    )

    pd.testing.assert_frame_equal(transform_matrix, expected_matrix)


def test_age_schema_format_cols(
    sample_age_schema: AgeSchema, sample_df_with_ages: pd.DataFrame
) -> None:
    """Test we can format a DataFrame with only age groups."""
    for dataframe in [
        sample_df_with_ages,
        sample_df_with_ages.droplevel(
            [INPUT_DATA_INDEX_NAMES.AGE_START, INPUT_DATA_INDEX_NAMES.AGE_END]
        ),
    ]:
        pd.testing.assert_frame_equal(
            _format_dataframe(sample_age_schema, dataframe),
            sample_df_with_ages.droplevel(
                [INPUT_DATA_INDEX_NAMES.AGE_START, INPUT_DATA_INDEX_NAMES.AGE_END]
            ),
        )


def test_age_schema_format_dataframe_invalid(sample_age_schema: AgeSchema) -> None:
    """Test we get an error if we try to format a DataFrame with invalid age groups."""
    df = pd.DataFrame(
        {
            "foo": [1.0, 2.0],
            "bar": [5.0, 6.0],
        },
        index=pd.MultiIndex.from_tuples(
            [
                ("cause", "disease", "25_to_29"),
                ("cause", "disease", "30_to_39"),
            ],
            names=["cause", "disease", INPUT_DATA_INDEX_NAMES.AGE_GROUP],
        ),
    )
    with pytest.raises(ValueError, match="Cannot coerce"):
        _format_dataframe(sample_age_schema, df)


def test_age_schema_format_dataframe_rebin(sample_df_with_ages: pd.DataFrame) -> None:
    """Test we that format_dataframe rebins the dataframe when necessary."""
    target_age_schema = AgeSchema.from_tuples(
        [
            ("0_to_3", 0, 3),
            ("3_to_4", 3, 4),
            ("4_to_7", 4, 7),
            ("7_to_15", 7, 15),
        ]
    )
    formatted_df = _format_dataframe(target_age_schema, sample_df_with_ages)
    source_schema = AgeSchema.from_dataframe(sample_df_with_ages)
    pd.testing.assert_frame_equal(
        formatted_df,
        rebin_count_dataframe(
            target_age_schema,
            sample_df_with_ages.droplevel(
                [INPUT_DATA_INDEX_NAMES.AGE_START, INPUT_DATA_INDEX_NAMES.AGE_END]
            ),
            source_schema,
        ),
    )


def test_rebin_dataframe(sample_df_with_ages: pd.DataFrame) -> None:
    """Test we can transform a DataFrame to a new age schema with uneven groups."""
    df = sample_df_with_ages.droplevel(
        [INPUT_DATA_INDEX_NAMES.AGE_START, INPUT_DATA_INDEX_NAMES.AGE_END]
    )

    target_age_schema = AgeSchema.from_tuples(
        [
            ("0_to_3", 0, 3),
            ("3_to_4", 3, 4),
            ("4_to_7", 4, 7),
            ("7_to_15", 7, 15),
        ]
    )
    expected_foo = {
        "0_to_3": 1.0 * 3 / 5,
        "3_to_4": 1.0 * 1 / 5,
        "4_to_7": 1.0 * 1 / 5 + 2.0 * 2 / 5,
        "7_to_15": 2.0 * 3 / 5 + 3.0,
    }
    source_schema = AgeSchema.from_dataframe(sample_df_with_ages)

    rebinned_df = rebin_count_dataframe(target_age_schema, df, source_schema)
    expected_df = pd.DataFrame(
        {
            "value": expected_foo.values(),
        },
        index=pd.MultiIndex.from_tuples(
            [
                ("cause", "disease", "0_to_3"),
                ("cause", "disease", "3_to_4"),
                ("cause", "disease", "4_to_7"),
                ("cause", "disease", "7_to_15"),
            ],
            names=["cause", "disease", INPUT_DATA_INDEX_NAMES.AGE_GROUP],
        ),
    )
    pd.testing.assert_frame_equal(rebinned_df, expected_df)


def test_format_dataframe_from_age_bin_df(
    sample_df_with_ages: pd.DataFrame,
    sample_age_group_df: pd.DataFrame,
    person_time_data: pd.DataFrame,
) -> None:
    """Test we can reconcile age groups with the data."""
    # Ensure that if the age groups are in the data, we can format the data
    formatted_df = format_dataframe_from_age_bin_df(sample_df_with_ages, sample_age_group_df)
    context_age_schema = AgeSchema.from_dataframe(sample_age_group_df)
    pd.testing.assert_frame_equal(
        formatted_df,
        _format_dataframe(context_age_schema, sample_df_with_ages),
    )

    formatted_df = format_dataframe_from_age_bin_df(person_time_data, sample_age_group_df)
    pd.testing.assert_frame_equal(
        formatted_df,
        person_time_data,
    )


def test_resolve_special_age_groups() -> None:
    """Test we can resolve special age groups."""

    # Format of VPH observer outputs
    data = pd.DataFrame(
        {
            "value": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0],
        },
        index=pd.MultiIndex.from_tuples(
            [
                ("cause", "disease", "early_neonatal"),
                ("cause", "disease", "late_neonatal"),
                ("cause", "disease", "1-5_months"),
                ("cause", "disease", "6-11_months"),
                ("cause", "disease", "12-23_months"),
                ("cause", "disease", "2_to_4"),
                ("cause", "disease", "5_to_9"),
            ],
            names=["measure", "entity", INPUT_DATA_INDEX_NAMES.AGE_GROUP],
        ),
    )

    # Make sample age group to match GBD format
    age_bins = pd.DataFrame(
        {
            INPUT_DATA_INDEX_NAMES.AGE_GROUP: [
                "Early Neonatal",
                "Late Neonatal",
                "1-5 months",
                "6-11 months",
                "12-23 months",
                "2 to 4",
                "5 to 9",
            ],
            INPUT_DATA_INDEX_NAMES.AGE_START: [
                0.0,
                7 / DAYS_PER_YEAR,
                28 / DAYS_PER_YEAR,
                0.5,
                1.0,
                2.0,
                5.0,
            ],
            INPUT_DATA_INDEX_NAMES.AGE_END: [
                7 / DAYS_PER_YEAR,
                28 / DAYS_PER_YEAR,
                0.5,
                1.0,
                2.0,
                5.0,
                10.0,
            ],
        }
    )
    age_bins = age_bins.set_index(
        [
            INPUT_DATA_INDEX_NAMES.AGE_GROUP,
            INPUT_DATA_INDEX_NAMES.AGE_START,
            INPUT_DATA_INDEX_NAMES.AGE_END,
        ]
    )

    formatted_df = format_dataframe_from_age_bin_df(data, age_bins)
    assert set(formatted_df.index.get_level_values(INPUT_DATA_INDEX_NAMES.AGE_GROUP)) == set(
        age_bins.index.get_level_values(INPUT_DATA_INDEX_NAMES.AGE_GROUP)
    )
    context_age_schema = AgeSchema.from_dataframe(age_bins)
    pd.testing.assert_frame_equal(formatted_df, _format_dataframe(context_age_schema, data))

    # Test older age groups for 95 plus special case
    old_but_gold = pd.DataFrame(
        {
            "value": [1.0, 2.0, 3.0, 4.0],
        },
        index=pd.MultiIndex.from_tuples(
            [
                ("cause", "disease", "80_to_84"),
                ("cause", "disease", "85_to_89"),
                ("cause", "disease", "90_to_94"),
                ("cause", "disease", "95_plus"),
            ],
            names=["measure", "entity", INPUT_DATA_INDEX_NAMES.AGE_GROUP],
        ),
    )
    oldies = pd.DataFrame(
        {
            INPUT_DATA_INDEX_NAMES.AGE_GROUP: [
                "80 to 84",
                "85 to 89",
                "90 to 94",
                "95 plus",
            ],
            INPUT_DATA_INDEX_NAMES.AGE_START: [80.0, 85.0, 90.0, 95.0],
            INPUT_DATA_INDEX_NAMES.AGE_END: [85.0, 90.0, 95.0, 125.0],
        }
    )
    oldies = oldies.set_index(
        [
            INPUT_DATA_INDEX_NAMES.AGE_GROUP,
            INPUT_DATA_INDEX_NAMES.AGE_START,
            INPUT_DATA_INDEX_NAMES.AGE_END,
        ]
    )
    formatted_oldies = format_dataframe_from_age_bin_df(old_but_gold, oldies)
    assert set(
        formatted_oldies.index.get_level_values(INPUT_DATA_INDEX_NAMES.AGE_GROUP)
    ) == set(oldies.index.get_level_values(INPUT_DATA_INDEX_NAMES.AGE_GROUP))
    context_oldies_schema = AgeSchema.from_dataframe(oldies)
    pd.testing.assert_frame_equal(
        formatted_oldies, _format_dataframe(context_oldies_schema, old_but_gold)
    )


def test_coerce_with_subset_schema() -> None:
    """The use case here is there is an observer that only has a subset of the age groups found
    in the age groups of the ValidationContext. For example, an observer may only have the two neonatal
    age groups, while the ValidationContext has all the standard GBD age groups. This should be a use
    case where we can coerce the data to the context age schema."""

    schema1 = AgeSchema.from_tuples([("0_to_5", 0, 5), ("5_to_10", 5, 10)])
    schema2 = AgeSchema.from_tuples(
        [("0_to_5", 0, 5), ("5_to_10", 5, 10), ("10_to_15", 10, 15)]
    )

    assert schema1.is_subset(schema2)
    assert schema1.can_coerce_to(schema2)


def test_coerce_with_partial_span() -> None:
    """The use case here is there is an observer that has age groups that do not cover the full span
    of the age groups found in the age groups of the ValidationContext. For example, an observer may
    only have age groups from 0-10 years, while the ValidationContext has age groups from 0-15 years.
    """

    schema1 = AgeSchema.from_tuples([("0_to_5", 0, 5), ("5_to_10", 5, 10)])
    schema2 = AgeSchema.from_tuples(
        [("0_to_5", 0, 5), ("5_to_10", 5, 10), ("10_to_15", 10, 15)]
    )
    schema3 = AgeSchema.from_tuples([("0_to_4", 0, 4), ("4_to_10", 4, 10)])
    schema4 = AgeSchema.from_tuples([("5_to_10", 5, 10), ("10_to_15", 10, 15)])
    assert schema1.can_coerce_partial_span(schema2)
    assert not schema3.can_coerce_partial_span(schema2)
    assert schema4.can_coerce_partial_span(schema2)


def test_rebin_dataframe_partial_span(sample_df_with_ages: pd.DataFrame) -> None:

    target_age_schema = AgeSchema.from_tuples(
        [
            ("0_to_5", 0, 5),
            ("5_to_10", 5, 10),
            ("10_to_15", 10, 15),
            ("15_to_20", 15, 20),
        ]
    )
    formatted_df = _format_dataframe(target_age_schema, sample_df_with_ages)
    source_schema = AgeSchema.from_dataframe(sample_df_with_ages)
    pd.testing.assert_frame_equal(
        formatted_df,
        rebin_count_dataframe(
            target_age_schema,
            sample_df_with_ages.droplevel(
                [INPUT_DATA_INDEX_NAMES.AGE_START, INPUT_DATA_INDEX_NAMES.AGE_END]
            ),
            source_schema,
        ),
    )
    # Target schema has an extra age group (15_to_20) that is not in the data.
    assert "15_to_20" in formatted_df.index.get_level_values(INPUT_DATA_INDEX_NAMES.AGE_GROUP)
    # 15_to_20 group is NaNs
    assert (
        formatted_df.loc[
            formatted_df.index.get_level_values(INPUT_DATA_INDEX_NAMES.AGE_GROUP)
            == "15_to_20"
        ]
        .isna()
        .all()
        .all()
    )


def test_transform_matrix_with_partial_span() -> None:
    """Test we can get a transform matrix between two schemas with partial span."""
    source_schema = AgeSchema.from_tuples([("0_to_5", 0, 5), ("5_to_10", 5, 10)])
    target_schema = AgeSchema.from_tuples(
        [("0_to_5", 0, 5), ("5_to_10", 5, 10), ("10_to_15", 10, 15)]
    )
    transform_matrix = _get_transform_matrix(source_schema, target_schema)
    expected_matrix = pd.DataFrame(
        {
            "0_to_5": [1.0, 0.0, 0.0],
            "5_to_10": [0.0, 1.0, 0.0],
        },
        index=["0_to_5", "5_to_10", "10_to_15"],
    )

    pd.testing.assert_frame_equal(transform_matrix, expected_matrix)


def test_age_schema_from_df_with_target_schema() -> None:
    """Test that we can create an AgeSchema from a DataFrame with only age_start and age_end,
    given a target schema to get the age group names from."""
    target = pd.DataFrame(
        {
            INPUT_DATA_INDEX_NAMES.AGE_GROUP: [
                "Early Neonatal",
                "Late Neonatal",
                "1-5 months",
            ],
            INPUT_DATA_INDEX_NAMES.AGE_START: [
                0.0,
                7.0 / DAYS_PER_YEAR,
                28.0 / DAYS_PER_YEAR,
            ],
            INPUT_DATA_INDEX_NAMES.AGE_END: [7.0 / DAYS_PER_YEAR, 28.0 / DAYS_PER_YEAR, 0.5],
        }
    ).set_index(
        [
            INPUT_DATA_INDEX_NAMES.AGE_GROUP,
            INPUT_DATA_INDEX_NAMES.AGE_START,
            INPUT_DATA_INDEX_NAMES.AGE_END,
        ]
    )
    target_schema = AgeSchema.from_dataframe(target)

    # Artifact/GBD style DataFrame with only age_start and age_end
    df = pd.DataFrame(
        {
            "value": [1.0, 2.0, 3.0],
        },
        index=pd.MultiIndex.from_tuples(
            [
                ("cause", "disease", 0.0, 7.0 / DAYS_PER_YEAR),
                ("cause", "disease", 7.0 / DAYS_PER_YEAR, 28.0 / DAYS_PER_YEAR),
                ("cause", "disease", 28.0 / DAYS_PER_YEAR, 0.5),
            ],
            names=[
                "measure",
                "entity",
                INPUT_DATA_INDEX_NAMES.AGE_START,
                INPUT_DATA_INDEX_NAMES.AGE_END,
            ],
        ),
    )
    source_schema = AgeSchema.from_dataframe(df, target_schema)
    assert set([group.name for group in source_schema.age_groups]) == set(
        [group.name for group in target_schema.age_groups]
    )
    assert source_schema == target_schema


def test_age_schema_from_df_with_target_missing_age_group() -> None:
    """Test that we get an error when trying to create an AgeSchema from a DataFrame with only
    age_start and age_end, when the target schema is missing an age group."""
    target = pd.DataFrame(
        {
            INPUT_DATA_INDEX_NAMES.AGE_GROUP: [
                "Early Neonatal",
                "Late Neonatal",
            ],
            INPUT_DATA_INDEX_NAMES.AGE_START: [0.0, 7.0 / DAYS_PER_YEAR],
            INPUT_DATA_INDEX_NAMES.AGE_END: [7.0 / DAYS_PER_YEAR, 28.0 / DAYS_PER_YEAR],
        }
    ).set_index(
        [
            INPUT_DATA_INDEX_NAMES.AGE_GROUP,
            INPUT_DATA_INDEX_NAMES.AGE_START,
            INPUT_DATA_INDEX_NAMES.AGE_END,
        ]
    )
    target_schema = AgeSchema.from_dataframe(target)

    # Artifact/GBD style DataFrame with only age_start and age_end
    df = pd.DataFrame(
        {
            "value": [1.0, 2.0, 3.0],
        },
        index=pd.MultiIndex.from_tuples(
            [
                ("cause", "disease", 0.0, 7.0 / DAYS_PER_YEAR),
                ("cause", "disease", 7.0 / DAYS_PER_YEAR, 28.0 / DAYS_PER_YEAR),
                ("cause", "disease", 28.0 / DAYS_PER_YEAR, 0.5),
            ],
            names=[
                "measure",
                "entity",
                INPUT_DATA_INDEX_NAMES.AGE_START,
                INPUT_DATA_INDEX_NAMES.AGE_END,
            ],
        ),
    )
    source_schema = AgeSchema.from_dataframe(df, target_schema)
    assert len(source_schema.age_groups) == 3
    start = 28.0 / DAYS_PER_YEAR
    expected_names = {"Early Neonatal", "Late Neonatal", f"{start}_to_0.5"}
    assert set([group.name for group in source_schema.age_groups]) == expected_names


def _neonatal_age_bins_at_gbd_precision() -> AgeSchema:
    """Return a neonatal target schema with bounds rounded to 8 decimal places."""
    seven_days, twenty_eight_days = round(7 / DAYS_PER_YEAR, 8), round(28 / DAYS_PER_YEAR, 8)
    return AgeSchema.from_tuples(
        [
            ("Early Neonatal", 0.0, seven_days),
            ("Late Neonatal", seven_days, twenty_eight_days),
        ]
    )


@pytest.mark.parametrize(
    "age_levels, age_keys",
    [
        (
            [INPUT_DATA_INDEX_NAMES.AGE_START, INPUT_DATA_INDEX_NAMES.AGE_END],
            [
                (0.0, 7 / DAYS_PER_YEAR),
                (7 / DAYS_PER_YEAR, 28 / DAYS_PER_YEAR),
            ],
        ),
        (
            [INPUT_DATA_INDEX_NAMES.AGE_GROUP],
            [("early_neonatal",), ("late_neonatal",)],
        ),
        (
            [
                INPUT_DATA_INDEX_NAMES.AGE_GROUP,
                INPUT_DATA_INDEX_NAMES.AGE_START,
                INPUT_DATA_INDEX_NAMES.AGE_END,
            ],
            [
                ("early_neonatal", 0.0, 7 / DAYS_PER_YEAR),
                ("late_neonatal", 7 / DAYS_PER_YEAR, 28 / DAYS_PER_YEAR),
            ],
        ),
    ],
    ids=["age_range", "age_group", "age_group_and_range"],
)
def test_format_dataframe_with_different_precision(
    age_levels: list[str], age_keys: list[tuple[str | float, ...]]
) -> None:
    """Test that no rows are lost when the data's age bounds are more precise than the target's."""
    target_schema = _neonatal_age_bins_at_gbd_precision()
    df = pd.DataFrame(
        {"value": [1.0, 2.0]},
        index=pd.MultiIndex.from_tuples(
            [("cause", "disease", *key) for key in age_keys],
            names=["measure", "entity", *age_levels],
        ),
    )
    expected = pd.DataFrame(
        {"value": [1.0, 2.0]},
        index=pd.MultiIndex.from_tuples(
            [
                ("cause", "disease", "Early Neonatal"),
                ("cause", "disease", "Late Neonatal"),
            ],
            names=["measure", "entity", INPUT_DATA_INDEX_NAMES.AGE_GROUP],
        ),
    )

    pd.testing.assert_frame_equal(_format_dataframe(target_schema, df), expected)


def test_format_dataframe_rebin_ignores_sliver_overlap() -> None:
    """Test that a source bound just past a target bound sends no data to the next target group."""
    target_schema = AgeSchema.from_tuples([("a", 0, 1), ("b", 1, 2), ("c", 2, 3)])
    # The source ends within AGE_TOLERANCE past the start of group c, so it has no data for c.
    df = pd.DataFrame(
        {"value": [4.0]},
        index=pd.MultiIndex.from_tuples(
            [("cause", "disease", 0.0, 2 + 5e-9)],
            names=[
                "measure",
                "entity",
                INPUT_DATA_INDEX_NAMES.AGE_START,
                INPUT_DATA_INDEX_NAMES.AGE_END,
            ],
        ),
    )

    formatted = _format_dataframe(target_schema, df)["value"].droplevel(["measure", "entity"])

    assert formatted["a"] == pytest.approx(2.0)
    assert formatted["b"] == pytest.approx(2.0)
    assert np.isnan(formatted["c"])


def test_format_dataframe_nan_age_bounds_raise_value_error() -> None:
    """Test that NaN age bounds raise the ValueError that format_dataframe_from_age_bin_df catches."""
    target_schema = AgeSchema.from_tuples([("a", 0, 1), ("b", 1, 2)])
    df = pd.DataFrame(
        {"value": [1.0, 2.0]},
        index=pd.MultiIndex.from_tuples(
            [("cause", 0.0, 1.0), ("cause", np.nan, np.nan)],
            names=[
                "measure",
                INPUT_DATA_INDEX_NAMES.AGE_START,
                INPUT_DATA_INDEX_NAMES.AGE_END,
            ],
        ),
    )

    with pytest.raises(ValueError):
        _format_dataframe(target_schema, df)


def test_age_group_lookup_uses_target_group_when_equal() -> None:
    """Test that each key maps to the equal target group, or to its own group when none is."""
    target_schema = _neonatal_age_bins_at_gbd_precision()
    seven_days, twenty_eight_days = 7 / DAYS_PER_YEAR, 28 / DAYS_PER_YEAR
    df = pd.DataFrame(
        {"value": [1.0, 2.0, 3.0]},
        index=pd.MultiIndex.from_tuples(
            [
                ("male", 0.0, seven_days),
                ("female", 0.0, seven_days),
                ("male", twenty_eight_days, 0.5),
            ],
            names=["sex", INPUT_DATA_INDEX_NAMES.AGE_START, INPUT_DATA_INDEX_NAMES.AGE_END],
        ),
    )

    keys, lookup = _age_group_lookup(df, target_schema)

    assert keys == [(0.0, seven_days), (0.0, seven_days), (twenty_eight_days, 0.5)]
    assert len(lookup) == 2
    assert lookup[(0.0, seven_days)] is target_schema[0]
    unmatched = lookup[(twenty_eight_days, 0.5)]
    assert (unmatched.start, unmatched.end) == (twenty_eight_days, 0.5)


def test_age_group_lookup_parses_age_group_names() -> None:
    """Test that age_group names are parsed into groups and replaced by equal target groups."""
    target_schema = _neonatal_age_bins_at_gbd_precision()
    df = pd.DataFrame(
        {"value": [1.0, 2.0]},
        index=pd.Index(
            ["early_neonatal", "late_neonatal"], name=INPUT_DATA_INDEX_NAMES.AGE_GROUP
        ),
    )

    keys, lookup = _age_group_lookup(df, target_schema)

    assert keys == [("early_neonatal",), ("late_neonatal",)]
    assert lookup[("early_neonatal",)] is target_schema[0]
    assert lookup[("late_neonatal",)] is target_schema[1]


def test_age_group_lookup_finds_keys_with_nan() -> None:
    """Test that every returned key, including one holding NaN, indexes the lookup."""
    target_schema = AgeSchema.from_tuples([("a", 0, 1), ("b", 1, 2)])
    df = pd.DataFrame(
        {"value": [1.0, 2.0]},
        index=pd.MultiIndex.from_tuples(
            [(0.0, 1.0), (np.nan, np.nan)],
            names=[INPUT_DATA_INDEX_NAMES.AGE_START, INPUT_DATA_INDEX_NAMES.AGE_END],
        ),
    )

    keys, lookup = _age_group_lookup(df, target_schema)

    assert [key in lookup for key in keys] == [True, True]


@pytest.mark.parametrize(
    "index_names, expected_names",
    [
        (
            ["measure", "age_start", "age_end", "sex"],
            ["measure", "sex", "age_group"],
        ),
        (
            ["measure", "age_group", "age_start", "age_end", "sex"],
            ["measure", "age_group", "sex"],
        ),
        (["age_start", "age_end"], ["age_group"]),
    ],
    ids=["appended", "position_kept", "single_level"],
)
def test_relabel_age_index(index_names: list[str], expected_names: list[str]) -> None:
    """Test that the age levels become one age_group level and the input is unchanged."""
    group = AgeGroup("a", 0, 1)
    values = {"measure": "m", "age_group": "x", "age_start": 0.0, "age_end": 1.0, "sex": "s"}
    df = pd.DataFrame(
        {"value": [1.0]},
        index=pd.MultiIndex.from_tuples(
            [tuple(values[name] for name in index_names)], names=index_names
        ),
    )
    original = df.copy()

    relabeled = _relabel_age_index(df, [("key",)], {("key",): group})

    assert list(relabeled.index.names) == expected_names
    assert list(relabeled.index.get_level_values("age_group")) == ["a"]
    assert list(relabeled["value"]) == [1.0]
    assert isinstance(relabeled.index, pd.MultiIndex) == (len(expected_names) > 1)
    pd.testing.assert_frame_equal(df, original)
