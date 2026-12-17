**0.6.4 - 12/17/26**

- Require ``vivarium-build-utils`` 5, which builds environments in uv venvs
- Build the development environment in a uv venv with ``make build-env``

**0.6.3 - 12/15/26**

- Match age groups whose bounds are stored at different precisions when formatting a
  DataFrame to a target age schema, instead of dropping their rows
- Ignore overlaps within the age tolerance when rebinning age groups

**0.6.2 - 12/09/26**

- Import ``vivarium-inputs`` from its new path, ``vivarium.inputs``, and require
  ``vivarium-inputs>=10.0.0`` in the ``gbd`` extra

**0.6.1 - 12/02/26**

- Pin ``vivarium-inputs`` below 10.0.0. Version 10 moves the package to the
  ``vivarium.inputs`` import path.

**0.6.0 - 11/17/26**

- Require ``vivarium-dependencies>=2.0.0``, which raises the floors of this library's
  dependencies to ``loguru>=0.7.2``, ``matplotlib>=3.9.2``, ``numpy>=2.1.0``,
  ``pandas>=3.0.0``, ``pandera>=0.31.0``, ``pyarrow>=18.0.0``
- Get the pandas and pandera floors from ``vivarium-dependencies`` instead of
  declaring ``pandas>=2.2.0`` and ``pandera>=0.31.0``
- Call ``stack`` without ``future_stack=True``, which is the default in pandas 3

**0.5.0 - 11/04/26**

- Require ``vivarium-inputs>=9.2.0`` in the ``gbd`` extra and remove its pandas and numpy
  pins, which only central comp's shared functions required
- Support pandas 3, numpy 2 and Python 3.12 and 3.13
- Require pandas 2.2 or later, and always call ``stack`` with ``future_stack=True``
- Replace the ``pandera<0.23.0`` pin with ``pandera>=0.31.0`` and import
  ``pandera.pandas``
- Pass the engine's rate conversion a writable copy, since pandas 3 returns read-only arrays
- Capture loguru output in ``caplog`` in the tests

**0.4.3 - 10/26/26**

- Pin numpy<2 in the ``gbd`` extra for compatibility with the pandas<2.2 pin

**0.4.2 - 10/23/26**

- Pin pandas<2.2 in the ``gbd`` extra for compatibility with db_queries' SQLAlchemy<2 pin

**0.4.1 - 09/22/26**

- Fail fast when ``make build-env`` fails and tear down the partially-built
  environment, unless ``keep_env=yes`` is passed.

**0.4.0 - 08/28/26**

- Fix a bug in converting rates to probabilities for fuzzy checking
- Require ``vivarium-fuzzy-checker>=0.5.0`` and add a ``vivarium-engine`` dependency,
  which supplies the rate conversion
- Require ``vivarium-config-tree>=5.2.0`` for ``get()`` returning its default when any
  key in the path is missing
- ``verify()`` takes the rate conversion type, raises without a step size or on a rate
  too high to express as a probability, and no longer reports a comparison as verified
  when any of its tests did not evaluate

**0.3.2 - 08/27/26**

- Remove upper pin on vivarium-inputs in gbd extras

**0.3.1 - 08/27/26**

- Declare every import-time dependency as a base dependency rather than an extra
- Defer ``vivarium-inputs`` imports so the package imports without the ``gbd`` extra
- **Breaking change.** Rename the ``validation`` extra to ``gbd``

**0.3.0 - 08/25/26**

- **Breaking change.** Drop support for Python 3.10

**0.2.1 - 08/06/26**

- Support pandas 3

**0.2.0 - 08/06/26**

- **Breaking change.** ``set_target_interval`` now builds a ``StratifiedTargetIntervalConfig``,
  a subclass ``vivarium.fuzzy_checker.TargetIntervalConfig`` that owns the ``stratifications``
  filtering
- Define ``StratValue`` here instead of re-exporting it from ``vivarium-fuzzy-checker``

**0.1.2 - 07/23/26**

- Streamline package __init__.py docstring
- Add project.urls to pyproject.toml

**0.1.1 - 07/22/26**

- Bugfix: reorganize tests into subdirs to fix a test suite collection error

**0.1.0 - 07/21/26**

- Initial release: automated verification and validation (V&V) tooling split out
  of ``vivarium-testing-utils`` into its own package.
