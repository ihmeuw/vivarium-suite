**0.6.1 - 12/17/26**

- Require ``vivarium-build-utils`` 5, which builds environments in uv venvs
- Build the development environment in a uv venv with ``make build-env``

**0.6.0 - 11/17/26**

- Require ``vivarium-dependencies>=2.0.0``, which raises the floors of this library's
  dependencies to ``loguru>=0.7.2``, ``numpy>=2.1.0``, ``pandas>=3.0.0``,
  ``scipy>=1.14.1``

**0.5.1 - 09/22/26**

- Fail fast when ``make build-env`` fails and tear down the partially-built
  environment, unless ``keep_env=yes`` is passed.

**0.5.0 - 08/28/26**

- added a new ``evaluated`` property to distinguish tests that did not generate
  a numerical result, namely NaN Bayes factors.
- ``assert_proportion`` raises ``ValueError`` on such a test; ``test_proportion``
  returns it, so one group no longer abandons a whole batch

**0.4.0 - 08/25/26**

- **Breaking change.** Drop support for Python 3.10 and add support for Python 3.12 and 3.13

**0.3.0 - 08/06/26**

**Breaking changes**
- ``TargetIntervalConfig`` no longer takes ``stratifications``; it now applies to every
  tested group and exposes an ``applies_to`` hook for subclasses to restrict that
- ``TargetIntervalConfig`` is now keyword-only, so that subclasses can add fields
  without the inherited ``relative_error`` claiming a caller's first positional argument
- Remove ``StratValue`` (which only supported the removed ``stratifications`` field)

**0.2.1 - 07/23/26**

- Streamline package __init__.py docstring
- Add project.urls to pyproject.toml

**0.2.0 - 07/21/26**

- Define classes in ``fuzzy_checker`` and ``data_structures`` modules instead of ``__init__``
- **Breaking change.** Rename ``FuzzyChecker.fuzzy_assert_proportion`` to ``FuzzyChecker.assert_proportion``.

**0.1.0 - 07/20/26**

- Initial release: ``FuzzyChecker`` split out of ``vivarium-testing-utils`` into its own package
- ``TargetIntervalConfig`` and ``StratValue`` now live here alongside ``FuzzyChecker``
