from __future__ import annotations

import re
from collections.abc import Callable

import numpy as np
import pandas as pd
from loguru import logger

from vivarium.validation.constants import DAYS_PER_YEAR, INPUT_DATA_INDEX_NAMES

AgeTuple = tuple[str, int | float, int | float]
AgeRange = tuple[int | float, int | float]
AgeKey = tuple[str | float, ...]

from vivarium.validation.data_transformation import utils
from vivarium.validation.data_transformation.data_schema import SingleNumericColumn

# Tolerance for floating-point age comparisons, sufficient to handle floating-point precision issues
# while still catching legitimate data problems
AGE_TOLERANCE = 1e-8


class AgeGroup:
    """
    Class to represent a single age interval with start and end ages.
    """

    def __init__(self, name: str, start: int | float, end: int | float):
        """

        Parameters
        ----------
        name
            The name of the age group.
        start
            The start age of the age group.
        end
            The end age of the age group.
        Raises
        ------
        ValueError
            If the start or end age is negative, or if the end age is less than or equal to the start age.
        """
        self.name = name
        if start < 0:
            raise ValueError(f"Negative start age.")
        self.start = float(start)
        if end < 0:
            raise ValueError(f"Negative end age.")
        self.end = float(end)
        if self.end - self.start <= 0:
            raise ValueError("End age must be greater than start age.")
        self.span = float(self.end - self.start)

    def __eq__(self, other: object) -> bool:
        """Define equality between two age groups.

        Uses AGE_TOLERANCE to handle floating-point precision issues.

        Parameters
        ----------
        other
            The other object to compare to.

        Returns
        -------
            True if the two age groups have the same start and end ages (within AGE_TOLERANCE), False otherwise.
        """
        if not isinstance(other, AgeGroup):
            return NotImplemented
        return self.start_matches(other.start) and self.end_matches(other.end)

    def end_matches(self, value: float) -> bool:
        """Check if the end age matches a value within AGE_TOLERANCE.

        Parameters
        ----------
        value
            The value to compare against.

        Returns
        -------
            True if the end age matches the value within AGE_TOLERANCE, False otherwise.
        """
        return abs(self.end - value) <= AGE_TOLERANCE

    def start_matches(self, value: float) -> bool:
        """Check if the start age matches a value within AGE_TOLERANCE.

        Parameters
        ----------
        value
            The value to compare against.

        Returns
        -------
            True if the start age matches the value within AGE_TOLERANCE, False otherwise.
        """
        return abs(self.start - value) <= AGE_TOLERANCE

    def fraction_contained_by(self, other: AgeGroup) -> float:
        """
        Return the amount of this group that is contained within another group.

        An overlap of AGE_TOLERANCE or less counts as no overlap, so that bounds stored at
        different precisions do not leak a sliver of this group into a neighboring group.

        Parameters
        ----------
        other
            The other age group to compare to.

        Returns
        -------
            The fraction of this age group that is contained within the other age group.
        """
        overlap = min(self.end, other.end) - max(self.start, other.start)
        if overlap <= AGE_TOLERANCE:
            return 0.0
        return overlap / self.span

    def matching(self, schema: AgeSchema | None) -> AgeGroup:
        """Return the group in a schema that equals this group, or this group if none does.

        Equality uses AGE_TOLERANCE, so the returned group carries the schema's name and
        bounds even when its bounds were stored at a different precision.

        Parameters
        ----------
        schema
            The schema to search. If None, this group is returned.

        Returns
        -------
            The matching group from the schema, or this group if there is no match.
        """
        if schema is not None:
            for group in schema.age_groups:
                if group == self:
                    return group
        return self

    @classmethod
    def from_string(cls, name: str) -> AgeGroup:
        """
        Parse age group names to extract start and end ages and their units.
        Supports formats like '0_to_6_months', '12_to_15_years', '0_to_8_days', '14_to_17'

        Parameters
        ----------
        name
            The name of the age group.

        Returns
        -------
            An AgeGroup object with the parsed name, start, and end ages.

        Raises
        ------
            ValueError
                If the name does not match the expected format.
        """
        # Special case for "early_neonatal", "late_neonatal", and "95_plus"
        special_age_groups = {
            "early_neonatal": (0.0, 7 / DAYS_PER_YEAR),
            "late_neonatal": (7 / DAYS_PER_YEAR, 28 / DAYS_PER_YEAR),
            # 1-5 months is not exactly 1 month so it is special cased
            "1-5_months": (28.0 / DAYS_PER_YEAR, 0.5),
            "95_plus": (95.0, 125.0),
        }
        if name in special_age_groups:
            start, end = special_age_groups[name]
            return cls(name, start, end)
        # Extract numbers and unit from the group name
        pattern = r"(\d+(?:\.\d+)?)(?:_to_|-)(\d+(?:\.\d+)?)(?:_(\w+))?"
        match = re.match(pattern, name.lower())

        if not match:
            raise ValueError(f"Invalid age group name format: {name}")

        start_str, end_str, unit = match.groups()
        start, end = float(start_str), float(end_str) + 1

        # Default to years if unit is not specified
        if unit is None:
            unit = "years"

        # Convert all to years for consistent comparison
        if unit == "days":
            start_years = start / 365  # Approximate
            end_years = end / 365
        elif unit == "months":
            start_years = start / 12
            end_years = end / 12
        elif unit == "years":
            start_years = start
            end_years = end
        else:
            raise ValueError(f"Invalid unit: {unit}. Must be 'days', 'months', or 'years'.")

        return cls(name, start_years, end_years)

    @classmethod
    def from_range(cls, start: float | int, end: float | int) -> AgeGroup:
        """
        Create an AgeGroup from a start and end age.
        Parameters
        ----------
        start
            The start age of the age group.
        end
            The end age of the age group.
        Returns
        -------
            An AgeGroup object with the specified start and end ages.
        """
        return cls(f"{start}_to_{end}", start, end)


class AgeSchema:
    """
    An AgeSchema is an ordered collection of disjoint age groups spanning a contiguous range of ages.
    """

    def __init__(self, age_groups: list[AgeGroup]) -> None:
        """
        Parameters
        ----------
        age_groups
            A list of AgeGroup objects representing the age groups in the schema.

        Raises
        ------
        ValueError
            If there are no age groups provided, or if the age groups are overlapping or not contiguous.
        """
        self.age_groups = age_groups
        self.age_groups.sort(key=lambda x: x.start)
        self._validate()
        self.range = (self.age_groups[0].start, self.age_groups[-1].end)
        self.span = self.range[1] - self.range[0]

    def __getitem__(self, index: int) -> AgeGroup:
        """Get an age group by index.

        Parameters
        ----------
        index
            The index of the age group to get.

        Returns
        -------
            The age group at the specified index.
        """
        return self.age_groups[index]

    def __len__(self) -> int:
        """Get the number of age groups."""
        return len(self.age_groups)

    def __eq__(self, other: object) -> bool:
        """Define equality between two age schemas.

        Parameters
        ----------
        other
            The other object to compare to.

        Returns
        -------
            True if the two age groups have an equivalent set of age groups, False otherwise.
        """
        if not isinstance(other, AgeSchema):
            return NotImplemented
        if len(self.age_groups) != len(other.age_groups):
            return False
        for i in range(len(self.age_groups)):
            if self.age_groups[i] != other.age_groups[i]:
                return False
        return True

    def __contains__(self, item: AgeGroup) -> bool:
        """
        Check if an age group is contained in the schema.

        Parameters
        ----------
        item
            The age group to check for.

        Returns
        -------
            True if the age group is contained in the schema, False otherwise.
        """
        return any(item == group for group in self.age_groups)

    def is_subset(self, other: AgeSchema) -> bool:
        """
        Check if this schema is a subset of another schema.
        """
        return all(group in other for group in self.age_groups)

    @classmethod
    def from_tuples(cls, age_tuples: list[AgeTuple]) -> AgeSchema:
        """Create an AgeSchema from a list of age tuples.

        Parameters
        ----------
        age_tuples
            A list of tuples containing the name, start, and end ages of the age groups.

        Returns
        -------
            An AgeSchema with the specified age groups.
        """
        age_groups = []
        for group_tuple in age_tuples:
            age_groups.append(AgeGroup(*group_tuple))
        return cls(age_groups)

    @classmethod
    def from_ranges(
        cls, age_ranges: list[AgeRange], target_schema: AgeSchema | None = None
    ) -> AgeSchema:
        """
        Create an AgeSchema from a list of age ranges.

        Parameters
        ----------
        age_ranges
            A list of tuples containing the start and end ages of the age groups.
        target_schema
            A schema whose matching age groups replace the groups built from the ranges.

        Returns
        -------
            An AgeSchema with the specified age groups.
        """
        return cls(
            [
                AgeGroup.from_range(start, end).matching(target_schema)
                for start, end in age_ranges
            ]
        )

    @classmethod
    def from_strings(cls, age_strings: list[str]) -> AgeSchema:
        """
        Create an AgeSchema from a list of age group names.

        Parameters
        ----------
        age_strings
            A list of strings representing the names of the age groups.

        Returns
        -------
            An AgeSchema with the specified age groups.
        """
        age_groups = []
        for name in age_strings:
            age_groups.append(AgeGroup.from_string(name))
        return cls(age_groups)

    @classmethod
    def from_dataframe(
        cls, df: pd.DataFrame, target_schema: AgeSchema | None = None
    ) -> AgeSchema:
        """
        Create an AgeSchema from a DataFrame with age group names.

        The DataFrame must have either 'age_group' or 'age_start' and 'age_end' index levels.

        Parameters
        ----------
        df
            A DataFrame with age group names and/or their start and end ages.
        target_schema
            The target age schema to map age ranges to if only start/end are provided.

        Returns
        -------
            An AgeSchema with the specified age groups.
        """
        has_age_group = INPUT_DATA_INDEX_NAMES.AGE_GROUP in df.index.names
        has_age_range = (
            INPUT_DATA_INDEX_NAMES.AGE_START in df.index.names
            and INPUT_DATA_INDEX_NAMES.AGE_END in df.index.names
        )

        # Usually this occurs for the artifact population.age_bins
        if has_age_group and has_age_range:
            levels = [
                INPUT_DATA_INDEX_NAMES.AGE_GROUP,
                INPUT_DATA_INDEX_NAMES.AGE_START,
                INPUT_DATA_INDEX_NAMES.AGE_END,
            ]
            age_groups = list(
                df.index.droplevel(list(set(df.index.names) - set(levels)))
                .reorder_levels(levels)
                .unique()
            )

            return cls.from_tuples(age_groups)
        # Most artifact dataframes have age start/end but not age group
        elif has_age_range:
            levels = [INPUT_DATA_INDEX_NAMES.AGE_START, INPUT_DATA_INDEX_NAMES.AGE_END]
            age_groups = (
                df.index.droplevel(list(set(df.index.names) - set(levels)))
                .reorder_levels(levels)
                .unique()
            )
            if target_schema is None:
                raise ValueError(
                    "Target schema must be provided when DataFrame has only 'age_start' and 'age_end' index levels."
                )
            return cls.from_ranges(age_groups, target_schema)
        # Most simulation dataframes have age group but not start/end
        elif has_age_group:
            levels = [INPUT_DATA_INDEX_NAMES.AGE_GROUP]
            age_groups = list(
                df.index.droplevel(list(set(df.index.names) - set(levels))).unique()
            )
            return cls.from_strings(age_groups)
        else:
            raise ValueError(
                "DataFrame must have either 'age_group' or 'age_start' and 'age_end' index levels."
            )

    def to_dataframe(self) -> pd.DataFrame:
        """
        Convert the AgeSchema to a DataFrame with age group names and their start and end ages.
        """
        data = {
            INPUT_DATA_INDEX_NAMES.AGE_GROUP: [group.name for group in self.age_groups],
            INPUT_DATA_INDEX_NAMES.AGE_START: [group.start for group in self.age_groups],
            INPUT_DATA_INDEX_NAMES.AGE_END: [group.end for group in self.age_groups],
        }
        return pd.DataFrame(data).set_index(
            [
                INPUT_DATA_INDEX_NAMES.AGE_GROUP,
                INPUT_DATA_INDEX_NAMES.AGE_START,
                INPUT_DATA_INDEX_NAMES.AGE_END,
            ]
        )

    def _validate(self) -> None:
        """
        Validate the age groups to ensure they are non-overlapping and complete.
        """
        if len(self.age_groups) == 0:
            raise ValueError("No age groups provided.")

        for i in range(len(self.age_groups) - 1):
            current_group = self.age_groups[i]
            next_group = self.age_groups[i + 1]

            # Check if end of current matches start of next (within tolerance)
            if not current_group.end_matches(next_group.start):
                # If they don't match, check if there's overlap or a gap
                if current_group.end > next_group.start:
                    raise ValueError(
                        f"Overlapping age groups: {current_group} and {next_group}"
                    )
                else:
                    raise ValueError(
                        f"Gap between consecutive age groups: {current_group} and {next_group}"
                    )

    def _span_less_than(self, value: float) -> bool:
        """Check if the span is less than a value (accounting for tolerance).

        Parameters
        ----------
        value
            The value to compare against.

        Returns
        -------
            True if the span is less than the value minus AGE_TOLERANCE, False otherwise.
        """
        return self.span < value - AGE_TOLERANCE

    def can_coerce_to(self, target: AgeSchema) -> bool:
        """
        Check whether this schema can be coerced to another schema.

        That is, this schema spans a sub-interval of the other schema.

        Parameters
        ----------
        target
            The target age schema to check against.
        Returns
        -------
            True if this schema can be coerced to the other schema, False otherwise.

        """
        overlap_start = max(self.range[0], target.range[0])
        overlap_end = min(self.range[1], target.range[1])
        shared_age_span = max(0, overlap_end - overlap_start)

        does_not_cover_full_target = shared_age_span < target.span - AGE_TOLERANCE
        if does_not_cover_full_target:
            # Target's full range is not covered so check if all age group boundaries
            # align with target boundaries
            return self.can_coerce_partial_span(target)

        if self._span_less_than(target.span):
            logger.warning(
                "Warning: Age Groups span different total ranges. "
                "This could lead to unexpected results at extreme age ranges."
            )
        return True

    def can_coerce_partial_span(self, target: AgeSchema) -> bool:
        """
        Check whether this schema can be coerced to another schema even if it spans a sub-interval.
        That is, all age groups in this schema are fully contained within age groups in the target schema
        where the age group boundaries match for all age groups in this schema but the target scehma may
        have additional age groups outside the range of this schema.

        Parameters
        ----------
        target
            The target age schema to check against.
        Returns
        -------
            True if this schema can be coerced to the other schema, False otherwise.

        """
        # Collect all unique boundary points from target schema
        target_boundaries = set()
        for group in target.age_groups:
            target_boundaries.add(group.start)
            target_boundaries.add(group.end)

        # Check if all boundaries of self's age groups exist in target
        for group in self.age_groups:
            # Check start boundary
            if not any(group.start_matches(boundary) for boundary in target_boundaries):
                return False

            # Check end boundary
            if not any(group.end_matches(boundary) for boundary in target_boundaries):
                return False

        return True


def _format_dataframe(target_schema: AgeSchema, df: pd.DataFrame) -> pd.DataFrame:
    """
    Format a DataFrame to match the current schema.

    Parameters
    ----------
    target_schema
        The target age schema to convert to.
    df
        The DataFrame to format.
    Returns
    -------
        A DataFrame with the target age schema in the index and transformed values, if rebinning is necessary.

    Raises
    ------
        ValueError
            If the source age schema cannot be coerced to the target schema.
    """
    # Rows are relabeled through a lookup keyed on their own index values instead of being
    # merged on float bounds, because sources store the same bound at different precisions.
    levels, lookup = _age_group_lookup(df, target_schema)
    df = _relabel_age_index(df, levels, lookup)
    # AgeGroup defines __eq__ without __hash__, so deduplicate by name.
    source_age_schema = AgeSchema(
        list({group.name: group for group in lookup.values()}.values())
    )

    if not source_age_schema.can_coerce_to(target_schema):
        raise ValueError(
            f"Cannot coerce {source_age_schema} to {target_schema}. "
            "The source age interval must be a contained by the target interval of age groups."
        )

    if target_schema.is_subset(source_age_schema):
        target_names = [group.name for group in target_schema.age_groups]
        return df[
            df.index.get_level_values(INPUT_DATA_INDEX_NAMES.AGE_GROUP).isin(target_names)
        ]
    else:
        logger.info(
            f"Rebinning DataFrame age groups from {source_age_schema} to {target_schema}."
        )
        # if we don't fit pandera schema SimOutputData, assume the data is rate data and raise an error.
        return rebin_count_dataframe(target_schema, df, source_age_schema)


def _age_group_lookup(
    df: pd.DataFrame, target_schema: AgeSchema
) -> tuple[list[str], dict[AgeKey, AgeGroup]]:
    """Map each distinct age key in a DataFrame's index to its age group, snapped to the target."""
    names = df.index.names
    has_age_group = INPUT_DATA_INDEX_NAMES.AGE_GROUP in names
    has_age_range = (
        INPUT_DATA_INDEX_NAMES.AGE_START in names and INPUT_DATA_INDEX_NAMES.AGE_END in names
    )
    levels: list[str]
    make_group: Callable[[AgeKey], AgeGroup]
    if has_age_group and has_age_range:
        levels = [
            INPUT_DATA_INDEX_NAMES.AGE_GROUP,
            INPUT_DATA_INDEX_NAMES.AGE_START,
            INPUT_DATA_INDEX_NAMES.AGE_END,
        ]
        make_group = lambda key: AgeGroup(str(key[0]), float(key[1]), float(key[2]))
    elif has_age_range:
        levels = [INPUT_DATA_INDEX_NAMES.AGE_START, INPUT_DATA_INDEX_NAMES.AGE_END]
        make_group = lambda key: AgeGroup.from_range(float(key[0]), float(key[1]))
    elif has_age_group:
        levels = [INPUT_DATA_INDEX_NAMES.AGE_GROUP]
        make_group = lambda key: AgeGroup.from_string(str(key[0]))
    else:
        raise ValueError(
            "DataFrame must have either 'age_group' or 'age_start' and 'age_end' index levels."
        )
    lookup = {
        key: make_group(key).matching(target_schema) for key in set(_age_keys(df, levels))
    }
    return levels, lookup


def _age_keys(df: pd.DataFrame, levels: list[str]) -> list[AgeKey]:
    """Return one tuple of age index values per row of a DataFrame."""
    return list(zip(*(df.index.get_level_values(level) for level in levels)))


def _relabel_age_index(
    df: pd.DataFrame, levels: list[str], lookup: dict[AgeKey, AgeGroup]
) -> pd.DataFrame:
    """Replace a DataFrame's age index levels with one level of age group names.

    The age_group level keeps its position if the DataFrame already has one and is appended
    otherwise.
    """
    group_names = pd.Index(
        [lookup[key].name for key in _age_keys(df, levels)],
        name=INPUT_DATA_INDEX_NAMES.AGE_GROUP,
    )
    output_names = [
        name
        for name in df.index.names
        if name not in (INPUT_DATA_INDEX_NAMES.AGE_START, INPUT_DATA_INDEX_NAMES.AGE_END)
    ]
    if INPUT_DATA_INDEX_NAMES.AGE_GROUP not in output_names:
        output_names.append(INPUT_DATA_INDEX_NAMES.AGE_GROUP)
    arrays = [
        group_names
        if name == INPUT_DATA_INDEX_NAMES.AGE_GROUP
        else df.index.get_level_values(name)
        for name in output_names
    ]
    df = df.copy()
    df.index = pd.Index(arrays[0]) if len(arrays) == 1 else pd.MultiIndex.from_arrays(arrays)
    return df


@utils.check_io(df=SingleNumericColumn, out=SingleNumericColumn)
def rebin_count_dataframe(
    target_schema: AgeSchema,
    df: pd.DataFrame,
    source_age_schema: AgeSchema,
) -> pd.DataFrame:
    """
    Rebin a DataFrame to match the target age schema.

    The basic operation is to unstack the DataFrame, multiply by the transform matrix, and stack it back.
    This is done for each value column in the DataFrame.

    Parameters
    ----------
    target_schema
        The target age schema to convert to.
    df
        The DataFrame to rebin.
    source_age_schema
        The source age schema of the DataFrame.
    Returns
    -------
        A DataFrame with the target age schema in the index and transformed values.
    """
    transform_matrix = _get_transform_matrix(source_age_schema, target_schema)

    original_index_names = list(df.index.names)

    all_results_series = []

    for val_col in df.columns.tolist():

        # Unstack the DataFrame to get the age groups as columns
        unstacked_series = (
            df[val_col]
            .unstack(level=INPUT_DATA_INDEX_NAMES.AGE_GROUP, fill_value=0)
            .reindex(columns=transform_matrix.columns, fill_value=0)
        )

        # Perform the dot product
        result_matrix_for_col = unstacked_series.dot(transform_matrix.T)

        # Identify target age groups that are completely outside the source schema's range
        # These "extra" age groups should be set to NaN to indicate no source data
        extra_age_groups = []
        for target_group in target_schema.age_groups:
            # Check if target group has any overlap with any source group
            has_overlap = any(
                source_group.fraction_contained_by(target_group) > 0
                for source_group in source_age_schema.age_groups
            )
            if not has_overlap:
                extra_age_groups.append(target_group.name)

        # Set only the truly extra age groups to NaN
        if extra_age_groups:
            result_matrix_for_col[extra_age_groups] = np.nan

        # Name the column GBD_INDEX_NAMES.AGE_GROUP for re-stacking
        result_matrix_for_col.columns.name = INPUT_DATA_INDEX_NAMES.AGE_GROUP

        # Stack the new age group columns into the index, preserving rows with
        # NaN values for age groups with no source data
        stacked_series_for_col = result_matrix_for_col.stack(
            level=INPUT_DATA_INDEX_NAMES.AGE_GROUP
        )
        stacked_series_for_col.name = val_col

        all_results_series.append(stacked_series_for_col)

    output_df = pd.concat(all_results_series, axis=1).reorder_levels(original_index_names)

    return output_df


def _get_transform_matrix(source_schema: AgeSchema, target_schema: AgeSchema) -> pd.DataFrame:
    """
    Get a linear converter mapping between this source schema and target schema.

    Parameters
    ----------
    source_schema
        The source age schema to convert from.
    target_schema
        The target age schema to convert to.
    Returns
    -------
        A dataframe with the target age groups as rows and the source age groups as columns,
        with the values representing the fraction of the source age group that should go into the target age group. Currently,
        this only supports an unweighted allocation--it is therefore NOT appropriate for transforming data in rate space.
    """
    source_age_groups = [group.name for group in source_schema.age_groups]
    target_age_groups = [group.name for group in target_schema.age_groups]

    transform_matrix = pd.DataFrame(0.0, index=target_age_groups, columns=source_age_groups)
    for target_group in target_schema.age_groups:
        for source_group in source_schema.age_groups:
            # Calculate what fraction of the source group should go into the target group
            fraction = source_group.fraction_contained_by(target_group)
            if fraction > 0:
                transform_matrix.loc[target_group.name, source_group.name] = fraction
    return transform_matrix


def format_dataframe_from_age_bin_df(
    data: pd.DataFrame, age_bin_df: pd.DataFrame
) -> pd.DataFrame:
    """Try to merge the age groups with the data. If it fails, just return the data."""
    # age_bin_df is expected to have 'age_group', 'age_start', 'age_end' columns (population.age_bins format)
    context_age_schema = AgeSchema.from_dataframe(age_bin_df)
    try:
        return _format_dataframe(context_age_schema, data)
    except ValueError:
        logger.info(
            "Could not resolve age groups. The DataFrame likely has no age data. Returning dataframe as-is."
        )
        return data
