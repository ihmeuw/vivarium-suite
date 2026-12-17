**6.2.3 - 12/16/26**

- Require ``vivarium-build-utils`` 5, which builds environments in uv venvs
- Build the development environment in a uv venv with ``make build-env``

**6.2.2 - 12/16/26**

- Fix the two type errors that mypy 2.5.0 reports. ``rate_to_probability`` now always
  returns float64

**6.2.1 - 12/15/26**

- Aggregate results only over groups that have simulants

**6.2.0 - 12/02/26**

- Raise a ``PopulationError`` when a population initializer creates a column it did
  not register

**6.1.2 - 11/30/26**

- Name the components that registered modifiers in the warning for a pipeline
  with no source

**6.1.1 - 11/19/26**

- Fix bugs preventing a simulation from being able to be unpickled
- Remove ``Pipeline.__hash__`` and ``Column.__eq__`` and ``__hash__``, which were left
  from when ``Resource`` was a dataclass. Pipelines and columns now compare and hash
  by identity

**6.1.0 - 11/17/26**

- Require ``vivarium-dependencies>=2.0.0``, which raises the floors of this library's
  dependencies to ``click>=8.4.0``, ``loguru>=0.7.2``, ``networkx>=3.0``,
  ``numpy>=2.1.0``, ``pandas>=3.0.0``, ``pyarrow>=18.0.0``, ``scipy>=1.14.1``,
  ``tables>=3.10.1``
- Let pandas decide whether ``PopulationView.update`` values fit a column's dtype

**6.0.2 - 11/04/26**

- Raise ``FutureWarning`` instead of ``DeprecationWarning`` so they show in model repos by default

**6.0.1 - 10/28/26**

- Remove the ``BaseSimulationContext`` alias. Use ``BaseSimulation``

**6.0.0 - 10/28/26**

- **Breaking change.** Rename ``SimulationContext`` to ``Simulation``
- Rename ``BaseSimulationContext`` to ``BaseSimulation``. The old name remains as an alias
  for now, since ``vivarium-interactive`` 1.0.0 subclasses it
- **Breaking change.** Move ``InteractiveContext`` to the new ``vivarium-interactive``
  package as ``vivarium.interactive.Simulation``. Engine's ``interactive`` and ``test``
  extras install it
- **Breaking change.** Move ``log_progress`` and ``run_from_ipython`` from
  ``vivarium.engine.interface.utilities``, and ``ObservationError`` from
  ``vivarium.engine.exceptions``, to ``vivarium-interactive``
- **Breaking change.** Remove ``InteractiveError`` and ``raise_if_not_setup``
- **Breaking change.** Remove ``get_disease_model_simulation`` from the disease model
  example. Use ``vivarium.interactive.Simulation(get_model_specification_path())``
- Move the interactive and exploration tutorials to the ``vivarium-interactive`` docs

**5.19.1 - 10/26/26**

- Add ``InteractiveContext.help()``, which prints the context's methods grouped by task

**5.19.0 - 10/26/26**

- **Breaking change.** Remove ``InteractiveContext.list_events()`` and
  ``InteractiveContext.get_listeners()``. Use ``get_schedule()`` instead
- **Breaking change.** Remove ``builder.lifecycle.add_handlers()``, which only fed
  the handler listing that ``print_lifecycle_order()`` no longer shows
- Rename ``InteractiveContext.get_attribute_names()`` to ``list_attributes()``. The old
  name still works but raises a ``FutureWarning`` and will be removed
- Stop listing event handlers in ``InteractiveContext.print_lifecycle_order()``, which
  now prints only the lifecycle phases and their states

**5.18.1 - 10/23/26**

- Raise when a listener or emitter is registered for an event name that is not a lifecycle state
- Define the lifecycle phases once in ``lifecycle_states.PHASES`` and build the lifecycle from them

**5.18.0 - 10/23/26**

- Add ``InteractiveContext.get_schedule()`` to get what runs in each lifecycle
  state, in order, including the model's observations
  
**5.17.1 - 10/22/26**

- Make ``InteractiveContext.find_resources()``'s ``pattern`` optional, so calling it
  with no arguments lists every resource

**5.17.0 - 10/22/26**

- Add a ``modifiers`` argument to pipeline calls that applies only the given modifiers

**5.16.0 - 10/21/26**

- Add ``InteractiveContext.print_dependencies()`` to print what a resource uses,
  or what uses it, as a depth-limited tree
- Add ``InteractiveContext.get_dependencies()`` to return direct dependency objects
- Show the short repr rather than the full description when a pipeline, value
  source, modifier, combiner, or post-processor is displayed inside a container
  in a notebook
- Name the table in ``LookupTable``'s repr so a list of tables can be told apart

**5.15.0 - 10/21/26**

- **Breaking change.** Make ``InteractiveContext`` inherit from a new ``BaseSimulationContext``
  instead of ``SimulationContext``, so it no longer has ``run_simulation``, ``report``,
  ``write_backup``, ``load_from_backup``, ``get_performance_metrics``, or
  ``get_number_of_steps_remaining``
- **Breaking change.** Make ``add_components`` private on ``SimulationContext`` and
  ``InteractiveContext``. Pass extra components to the constructor's ``components``
  argument instead
- Add ``InteractiveContext.register_observation()`` to register named callables that are
  evaluated at registration and after every step, and to resume paused ones by name
- Add ``InteractiveContext.pause_observation()`` to stop evaluating observations while
  keeping their values
- Include these observations in ``InteractiveContext.get_results()``
- Add ``ObservationError``, raised when one of these observations fails

**5.14.1 - 10/12/26**

- **Breaking change.** Remove ``InteractiveContext.get_emitter``, which was only
  callable on an already-finalized simulation.

**5.14.0 - 10/12/26**

- Stop reporting initializers from ``InteractiveContext.find_resources()``
- Add ``InteractiveContext.get_lookup_table()``

**5.13.1 - 10/08/26**

- Order ``InteractiveContext.find_resources()`` results by how squarely the pattern
  hit each name rather than alphabetically, and break ties by resource type

**5.13.0 - 10/07/26**

- **Breaking change.** Rename the ``end_time`` argument of ``InteractiveContext.run_until`` to
  ``target``
- Allow ``InteractiveContext.run_until`` to take a callable condition and return whether its
  target was reached
- Log the ``run_until`` completion message at the INFO level instead of printing it

**5.12.0 - 10/07/26**

- Add ``InteractiveContext.find_resources()`` to search the simulation's resources
  by name or registering component and report the kind of each match

**5.11.0 - 09/24/26**

- Rename ``Pipeline.mutators`` to ``Pipeline.modifiers``
- Add a ``FutureWarning`` to the deprecated ``Pipeline.mutators`` property
- Assigning to ``Pipeline.mutators`` now raises ``AttributeError``; it was
  previously a plain writable attribute
- Rename the ``mutator`` argument of the value combiners to ``modifier``

**5.10.1 - 09/22/26**

- Fail fast when ``make build-env`` fails and tear down the partially-built
  environment, unless ``keep_env=yes`` is passed.

**5.10.0 - 09/18/26**

- Add ``InteractiveContext.get_attribute()`` to retrieve an attribute pipeline by name
- Describe a pipeline's source, modifiers, combiner, and post-processors via ``str()``
  and show that description when a pipeline is echoed in a notebook cell
- Accept an optional ``description`` on every value producer and modifier
  registration and assign it as ``Pipeline.description`` and ``ValueModifier.description``
- Add the descriptions to the pipeline and modifier ``str()`` output
- Change ``Pipeline`` ``repr()`` from ``_Pipeline(name)`` to ``Pipeline('name')``
- Wrap a pipeline's combiner and post-processors for display

**5.9.0 - 09/18/26**

- Add an ``index`` parameter to ``PopulationView.update()`` to scope an update to a
  subset of simulants

**5.8.3 - 09/04/26**

- Stage new simulants in a separate frame and append them to the population once

**5.8.2 - 09/04/26**

- Bugfix: hash datetime randomness keys independent of the column's resolution, so
  common random numbers align across environments regardless of the pandas version
- Raise rather than silently hash NaT in a datetime randomness key column

**5.8.1 - 08/26/26**

- Treat timedelta64 columns that differ only in unit as compatible population updates

**5.8.0 - 08/25/26**

- Skip observing results in ``InteractiveContext`` by default
- Add ``ResultsManager.set_to_observe`` to gate the per-step gathering listeners
- Return no results rather than zero-filled frames when observers are disabled, so
  ``report`` writes no files for those measures

**5.7.1 - 08/25/26**

- Bugfix: apply ``configuration.randomness.rate_conversion_type`` to the randomness streams it configures

**5.7.0 - 08/25/26**

- **Breaking change.** Drop support for Python 3.10 and add support for Python 3.13

**5.6.1 - 08/24/26**

- Declare ``InteractiveContext``'s full constructor signature and default ``logging_verbosity`` to 0
- Document the ``SimulationContext`` and ``InteractiveContext`` constructors

**5.6.0 - 08/06/26**

- Support pandas 3
- Ignore numpy underflow errors in simulations

**5.5.3 - 07/23/26**

- Streamline package __init__.py docstring
- Add project.urls to pyproject.toml

**5.5.2 - 07/21/26**

- Replace ``FuzzyChecker.fuzzy_assert_proportion()`` calls with ``FuzzyChecker.assert_proportion()``

**5.5.1 - 07/20/26**

- Import ``FuzzyChecker`` from ``vivarium-fuzzy-checker`` (extracted from ``vivarium-testing-utils``)
  and add it as a test dependency

**5.5.0 - 07/17/26**

- Vectorize order-0 interpolation into a single merge, and validate the lookup contract more strictly: raise on non-unique keys or bin edges that differ across categorical groups.
- API: continuous lookup parameters are now ``ContinuousParameter`` records, and ``has_named_row_index`` moved to ``vivarium.engine.types``.

**5.4.0 - 07/15/26**

- Add support for observations to specify priority for lifecycle events
- Add priority attribute to `Event`

**5.3.5 - 07/14/26**

- Update stale references for monorepo libraries

**5.3.4 - 07/14/26**

**Breaking changes.** Remove the pre-monorepo attribute-import shims that have lived
on the ``vivarium`` namespace since the monorepo migration. Callers must now reach
for the canonical module directly.

- Delete the module-level ``__getattr__`` in ``vivarium/__init__.py``.
- Delete the module-level ``__getattr__`` in ``vivarium/engine/__init__.py``.
- Drop the silent ``vivarium.__version__`` passthrough that had piggy-backed on
  the same ``__getattr__``.
- Delete the ``_DEPRECATED_REDIRECTS`` table and its accompanying tests in ``libs/engine/tests/test_package.py``.

**5.3.3 - 07/13/26**

- Push back the ``test_get_skip_post_processor_deprecation`` date to 2027-01-12

**5.3.2 - 07/02/26**

- Fix order-dependent ``SimulationContext`` name cache in tests under pytest-xdist

**5.3.1 - 06/30/26**

- Fix order-dependent randomness in results test fixtures

**5.3.0 - 06/30/26**

- Feature: ``LookupTable`` accepts ``DataFrame``/``Series`` with lookup attributes on the row index.
- API: ``LookupTable.value_columns`` is now a ``pandas.Index`` (was ``list[str]``).
- API: ``Interpolation.__init__`` infers parameter columns from data; takes ``value_columns``.
- Raise: ``value_columns`` alongside an indexed ``DataFrame``/``Series`` is now an error.
- Deprecation: passing a flat ``DataFrame`` to ``build_table``/``set_data`` is deprecated.
- Deprecation: passing a ``Mapping`` to ``build_table``/``set_data`` is deprecated.

**5.2.1 - 06/30/26**

- Add support for 'make build-env' without access to the IHME Artifactory.

**5.2.0 - 06/29/26**

- Support a callable population filter (or ``(query, callable)`` tuple) for all observations

**5.1.7 - 06/22/26**

- Pin vivarium-build-utils to v4.x and update Makefile to use ``vivarium.build_utils``

**5.1.6 - 06/17/26**

- Switch Jenkins ``vivarium_build_utils`` shared library loading from the ``epic/monorepo``
  branch to the version returned by ``get_vbu_version()``

**5.1.5 - 06/12/26**

- Remove now-unnecessary type: ignore for matplotlib's FuncAnimation call

**5.1.4 - 06/11/26**

- Update vivarium_testing_utils imports to vivarium.testing_utils

**5.1.3 - 06/09/26**

- Unpin mypy and fix associated failures, including those for new networkx type stubs

**5.1.2 - 06/08/26**

- Write stratified observation results' stratification columns as ordered
  categoricals in their registered category order.

**5.1.1 - 06/08/26**

- Treat string data sources matching the entity key format as artifact keys and
  all other strings as literal values instead of unconditionally assuming artifact
  keys.

**5.1.0 - 06/04/26**

- Standardize CLI logging verbosity on a ``-v`` count and a single canonical
  level map (0 = WARNING, 1 = INFO, 2+ = DEBUG)
- Add ``verbose_option`` Click decorator
- Make ``get_log_level`` and ``add_logging_sink`` public
- Add the function name and elapsed time to the shared log line format

Breaking changes:

- ``simulate run`` now defaults to the WARNING level (was INFO); pass ``-v`` for
  INFO and ``-vv`` for DEBUG. A single ``-v`` now selects INFO rather than DEBUG.
- Removed the ``simulate run --quiet`` / ``-q`` option (WARNING is now the default
  logging level).

**5.0.3 - 06/03/26**

- Refer to vivarium.cluster_tools instead of vivarium_cluster_tools in documentation

**5.0.2 - 06/03/26**

- Fix stray "f" in component parser ImportError message

**5.0.1 - 05/29/26**

- Fixed unstratified observations with no required attributes being silently skipped

**5.0.0 - 05/22/26**

Initial release from the vivarium-suite monorepo; the standalone ``vivarium``
repository has been archived.

Breaking changes:

- PyPI distribution renamed from ``vivarium`` to ``vivarium-engine``.
- Import path changed from ``vivarium`` to ``vivarium.engine``. The
  ``vivarium`` namespace itself is preserved as a pkgutil namespace
  package shared with sibling libs (vivarium-artifact, vivarium-config-tree).
- The configuration tree class was renamed from ``LayeredConfigTree`` to
  ``ConfigTree`` and now lives at ``vivarium.config_tree``.
- The data-artifact model has been removed from this package; it now ships
  in the separate ``vivarium-artifact`` distribution.

Deprecations:

- ``from vivarium import Component`` (and ``Artifact``, ``InteractiveContext``,
  ``Observer``, ``build_model_specification``) still work but emit a
  ``DeprecationWarning`` pointing callers at ``vivarium.engine``. The shim
  will be removed in a future release.

Removed:

- The standalone ``Artifact`` tutorial (``docs/source/tutorials/artifact.rst``)
  moved to vivarium-artifact's documentation.

**4.1.5 - 05/11/26**

- Feature: Convert stratified observer object columns to categorical

**4.1.4 - 05/07/26**

- Optimization: Subset to non-zero values before applying multiplication_combiner

**4.1.3 - 05/07/26**

- Refactor: Make Interpolation __call__ method more performant.

**4.1.2 - 05/06/26**

- Make 'vivarium' and extend_path namespace package for monorepo migration

**4.1.1 - 04/21/26**

- Raise error if registering duplicate Pipelines

**4.1.0 - 04/16/26**

- Feature: Enable changing the data of a LookupTable during post-setup or the simulation loop.
- Feature: Enable Pipelines and AttributePipelines to register multiple post-processors.
- Feature: Enable calling Pipelines (though not AttributePipelines) during the post-setup lifecycle phase.
- Feature: Create a `raw_union_post_processor` that doesn't conform the returned value to the population index.
- Feature: Add `multiplication_combiner` and `addition_combiner` to the values system.
- Refactor: use a context manager to track which component is being set up during component setup.
- Feature: Add `mode`` argument with values "default", "source", and "no-post-processors" to `PopulationView.get()`
and `PopulationManager.get_population()`.
- Deprecation: Deprecate the `skip_post_processor` argument to `PopulationView.get()`.

**4.0.3 - 04/16/26**

- Tighten vivarium_build_utils pin

**4.0.2 - 04/15/26**

- Update vivarium_build_utils pin

**4.0.1 - 04/02/26**

- Remove support for calling InteractiveContext.get_population() without an explicit attribute request

**4.0.0 - 04/02/26**
-----------------------

This release introduces a major refactor of the population management system as well 
as various other miscellaneous changes.

Breaking changes
----------------

Population management system refactor
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

- Interactive context: 'get_population()' will now error if requesting an attribute that doesn't exist.
- Population views: Remove subviews, update 'get()' method, and add 'get_frame()' method.

  - You must now explicitly request which attributes you want to retrieve.
  - Write access (via the 'initialize()' or 'update()' methods) is now restricted 
    to private columns created by the component the view is attached to.

- Population views: Remove support for population view default queries.
- Population interface: Replace the 'tracked' column and corresponding auto-filter
  logic with a new 'register_tracked_query()' method and 'include_untracked' argument
  when getting attributes or private columns from a population view.
- Population interface: Require explicit initializer method registration instead 
  of inferring from methods named 'on_initialize_simulants()'. Supports multiple
  initializer methods per component.

  - Remove columns_created, columns_required, and initialization_requirements properties throughout.
  - Changed the names of all initializer methods (no longer 'on_initialize_simulants').

- Population manager: 'get_population()' now requires an explicit attribute request ("all" is allowed).
- Stop returning AttributePipelines (previously Pipelines) when registering them.

Miscellaneous
~~~~~~~~~~~~~

- Split managers and their corresponding interfaces into separate modules.
- Replace 'requires_columns' and 'requires_values' arguments with 'requires_attributes' throughout.
- Replace 'dependencies' arguments with 'required_resources' throughout.
- Change default behavior of state machine 'allow_self_transition' to True.

Major changes
-------------

- Replace all Pipelines with AttributePipelines throughout.
- Support attribute names as source and/or modifiers to AttributePipelines.
- Add support for python 3.12

Other changes
-------------

Population management system refactor
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

- InteractiveContext: Allow specific column request to 'get_population()'.
- InteractiveContext: Implement new 'get_columns()' method to get all attribute names.
- Population views: Implement new 'get_filtered_index()' method.
- Stop using population views inappropriately when using individualized clocks.
- Implement 'skip_post_processor' argument to population view 'get()'
  and population manager 'get_population()' methods.
- Ensure Pipeline 'union_post_processor' always returns a Series or DataFrame.
- Change 'alive' string column to 'is_alive' boolean column in disease model example and various tests.
- Make Mortality a sub-component of BasePopulation component in disease model example.
- Update documentation.

Miscellaneous
~~~~~~~~~~~~~

- LookupTables: Improve type hinting.
- LookupTables: Register tables as resources.
- LookupTables: Warn if unused tables are registered.
- Properly set Pipeline source dependencies.
- Infer component when creating a Resource.
- Clean up Resource registration.
- Clean up ComponentManager.
- Only get random draws for non-0 and non-1 probabilities when calling 'filter_for_probability()'.
- Fix mypy error in setup.py.
- Fix mypy errors in disease model example.
- Create a Component.logger property for better type-checking.
- Removed unnecessary InitializerComponentSet class.

**3.6.10 - 03/25/26**

 - Remove upstream_repos from Jenkinsfile

**3.6.9 - 03/19/26**

 - Add AGENTS.md file

**3.6.8 - 03/16/26**

  - Validate version prior to deploying
  - Bugfix: Update intersphinx mapping for python and pandas
  
**3.6.7 - 02/23/26**

  - Bugfix: Remove duplicated pytest options

**3.6.6 - 01/06/26**

  - Fail deployment if changelog date is not current date

**3.6.5 - 12/16/25**

  - Type-hinting: Fix mypy errors in framework/utilities.py

**3.6.4 - 12/16/25**

  - Add documentation for Component LookupTable configuration
  
**3.6.3 - 11/20/25**

  - Raise ValueError if null values are present in probabilities in RandomnessStream.filter_for_probability()
  
**3.6.2 - 11/20/25**

  - Improve 'make build-env': better handle args and make the env name optional

**3.6.1 - 11/13/25**

  - Enable setting simulation duration as a string in InteractiveContext.run_for()
  
**3.6.0 - 10/27/25**

  - Move simulate profile command to vivarium_profiling package
  
**3.5.6 - 10/23/25**

  - Split Interfaces and their respective Managers into different modules

**3.5.5 - 10/14/25**

  - Update simulation step log message to info level

**3.5.4 - 10/8/25**

  - Sphinx nitpick typing.Union

**3.5.3 - 09/23/25**

  - Reuse filtered population during results processing when possible

**3.5.2 - 09/23/25**

  - Fix type hint in get_output_model_name_string() utility method

**3.5.1 - 09/22/25**

  - Hotfix: fix a bug that caused errors when an observation was inactive while having 
    different stratifications from other active observations.

**3.5.0 - 09/16/25**

  - Only compute pipelines for observation on an Event if they are actually needed
  - Only compute stratifications on an Event if they are actually needed
  - Simplify marking Observations as stratified

**3.4.16 - 09/02/25**

  - Add name attribute to Event class

**3.4.15 - 08/29/25**

  - Hotfix: expose LifeCycleError in lifecycle package

**3.4.14 - 08/29/25**

  - Refactor lifecycle system into a package
  - Introduce lifecycle_states module with string constants for lifecycle state names

**3.4.13 - 08/22/25**

  - Support writing out simulation results during a 'simulate profile' run
  - Minor UI improvements to 'simulate profile'

**3.4.12 - 08/05/25**

  - Bugfix: reset the index in register_stratified_observation() default results formatter

**3.4.11 - 08/01/25**

  - Use vivarium_dependencies numpy<2 pin 

**3.4.10 - 07/31/25**

  - Use vivarium_dependencies for common setup constraints

**3.4.9 - 07/31/25**

  - Modify futurewarning fix from v3.4.7 to not require pandas>=2.2.0

**3.4.8 - 07/25/25**

  - Feature: Support new environment creation via 'make build-env'

**3.4.7 - 07/18/25**

  - Hush FutureWarnings: add include_groups=False to apply call in StratifiedObservation

**3.4.6 - 07/15/25**

  - Support pinning of vivarium_build_utils; pin vivarium_build_utils>=1.1.0,<2.0.0
  - Pin mypy<1.17.0

**3.4.5 - 05/30/25**

  - Type-hinting: Fix mypy errors in framework/population/population_view.py

**3.4.4 - 05/27/25**

  - Feature: Update package pins for isort and pandas stubs

**3.4.3 - 05/23/25**

  - Feature: Override get_configuration method in Observer

**3.4.2 - 05/22/25**

  - Type-hinting: Fix mypy errors in frameworking/testing_utilties.py

**3.4.1 - 05/21/25**

  - Type-hinting: Fix mypy errors in tests/framework/results/test_context.py

**3.4.0 - 05/19/25**

  - Feature: Update utility functions for rate and probability conversions

**3.3.22 - 05/05/25**

  - Add py.typed marker

**3.3.21 - 05/02/25**

  - Type-hinting: Fix mypy errors in tests/framework/test_event.py

**3.3.20 - 04/30/25**

  - Type-hinting: Fix mypy errors in docs/source/conf.py
  - Type-hinting: Fix mypy errors in tests/interface/test_utilities.py

**3.3.19 - 04/29/25**

  - Type-hinting: Fix mypy errors in tests/framework/test_values.py 
  - Type-hinting: Fix mypy errors in tests/framework/test_engine.py

**3.3.18 - 04/24/25**

  - Bugfix: Allow a component to require all state table columns and create a column.

**3.3.17 - 04/22/25**

  - Type-hinting: Fix mypy errors in tests/framework/test_lifecycle.py

**3.3.16 - 04/21/25**

  - Type-hinting: Fix mypy errors in tests/helpers.py

**3.3.15 - 04/14/25**

  - Type-hinting: Fix mypy errors in src/vivarium/interface/cli.py
  - Type-hinting: Fix mypy errors in tests/interface/test_cli.py
  - Type-hinting: Fix mypy erros in tests/framework/test_configuration.py
  - Type-hinting: Fix mypy erros in tests/examples/test_disease_model.py

**3.3.14 - 03/31/25**

  - Feature: Add classmethod to InteractiveContext to create instance from a backup
  - Type-hinting: Fix mypy errors in tests/framework/results/test_manager.py
  - Type-hinting: Fix mypy errors in tests/framework/results/test_interface.py

**3.3.13 - 03/21/25**

  - Type-hinting: Fix mypy errors in tests/framework/results/test_observer.py
  - Type-hinting: Fix mypy errors in tests/framework/results/test_stratificaton.py
  - Type-hinting: Fix mypy errors in tests/framework/results/test_pbservation.py

**3.3.12 - 03/17/25**

  - Type-hinting: Fix mypy errors in tests/framework/test_plugins.py

**3.3.11 - 03/13/25**

  - Bugfix: Raise an error in InteractiveContext if a requested pipeline does not exist

**3.3.10 - 03/11/25**

  - Type-hinting: Fix mypy errors in tests/framework/test_state_machine.py
  - Type-hinting: Fix mypy errors in tests/framework/test_time.py

**3.3.9 - 03/10/25**

  - Type-hinting: Fix mypy errors in tests/framework/results/helpers.py
  - Type-hinting: Fix mypy errors in tests/framework/population/test_manager.py

**3.3.8 - 03/10/25**

  - Type-hinting: Fix mypy errors in tests/framework/test_utilities.py

**3.3.7 - 02/27/25**

  - Change Event class to a frozen dataclass
  - Type-hinting: Fix mypy errors in tests/framework/population/test_population_view.py

**3.3.6 - 02/25/25**

  - Type-hinting: Fix mypy errors in tests/framework/randomness/test_stream.py

**3.3.5 - 02/21/25**

  - Type-hinting: Fix mypy errors in tests/framework/randomness/test_reproducibility.py

**3.3.4 - 02/19/25**

  - Type-hinting: Fix mypy errors in tests/framework/lookup/test_lookup.py

**3.3.3 - 02/14/25**

  - Type-hinting: Fix mypy errors in tests/framework/components/test_manager.py

**3.3.2 - 02/12/25**

  - Type-hinting: Fix mypy errors in tests/framework/components/test_parser.py
  - Type-hinting: Fix mypy errors in tests/framework/components/test_component.py

**3.3.1 - 02/07/25**

  - Type-hinting: Fix mypy errors in tests/framework/lookup/test_interpolation.py

**3.3.0 - 02/05/25**

  - Feature: Add support for dict as backing data type for lookup tables

**3.2.20 - 02/05/25**

  - Remove tests/framework/components/mocks.py
  - Get python versions from python_versions.json
  
**3.2.19 - 02/03/25**

  - Type-hinting: Fix mypy errors in tests/framework/artifact/test_hdf.py

**3.2.18 - 01/28/25**

  - Type-hinting: Fix mypy errors in tests/framework/artifact/test_manager.py
  
**3.2.17 - 01/24/25**

  - Type-hinting: Fix mypy errors in tests/framework/randomness/test_index_map.py
  - Type-hinting: Fix mypy errors in tests/framework/artifact/test_artifact.py

**3.2.16 - 01/22/25**

  - Type-hinting: Fix mypy errors in tests/framework/randomness/test_manager.py

**3.2.15 - 01/10/25**

  - Type-hinting: Fix mypy errors in tests/framework/randomness/test_crn.py

**3.2.14 - 01/10/25**

  - Type-hinting: Fix mypy errors in vivarium/interface/interactive.py
  - Type-hinting: Fix mypy errors in tests/framework/randomness/conftest.py
  - Type-hinting: Fix mypy errors in tests/conftest.py

**3.2.13 - 12/27/24**

  - Type-hinting: Fix mypy errors in vivarium/examples/boids/

**3.2.12 - 12/26/24**

  - Type-hinting: Fix mypy errors in vivarium/framework/engine.py

**3.2.11 - 12/23/24**

  - Type-hinting: Fix mypy errors in vivarium/framework/components/parser.py

**3.2.10 - 12/17/24**

  - Type-hinting: Fix mypy errors in vivarium/framework/components/manager.py

**3.2.9 - 12/17/24**

  - Bugfix: Replace certain cases of int or float types with Numeric

**3.2.8 - 12/16/24**

  - Feature: Update how additional seed is defined in RandomnessManager

**3.2.7 - 12/12/24**

  - Type-hinting: Fix mypy errors in vivarium/framework/state_machine.py

**3.2.6 - 12/12/24**

  - Change Jenkins conda env name

**3.2.5 - 12/11/24**

  - Type-hinting: Fix mypy errors in vivarium/framework/results/interface.py
  - Type-hinting: Fix mypy errors in vivarium/component.py
  - Type-hinting: Fix mypy errors in vivarium/framework/results/observer.py

**3.2.4 - 12/03/24**

  - Fix type hints for pandas groupby objects

**3.2.3 - 11/21/24**

  - Feature: Allow users to define initialization weights as LookupTableData or an artifact key
  - Feature: Make State's add_transition function return the Transition
  - Feature: Add triggered argument to State's add_transition function
  - Type-hinting: Introduce DataInput type
  - Type-hinting: Fix mypy errors in vivarium/framework/results/manager.py
  - Type-hinting: Fix mypy errors in vivarium/framework/lookup/manager.py

**3.2.2 - 11/14/24**

  - Feature: Enable adding transition to a state by defining the output state and the transition probability

**3.2.1 - 11/13/24**

  - Fix mypy errors in vivarium/framework/results/context.py
  - Fix mypy errors in vivarium/framework/time.py
  - Modernize type hinting
  - Remove unnecessary "from future import annotation" imports

**3.2.0 - 11/12/24**

  - Feature: Supports passing callables directly when building lookup tables
  - Feature: Enables columns and pipelines to specify dependencies directly, instead of by name
  - Feature: Enables identification of which component produced a Pipeline or RandomnessStream
  - Bugfix: Enables Machine to be used directly to model a state machine
  - Bugfix: Ensures that a Pipeline will always have a name
  - Bugfix: Appropriately declares dependencies in example models
  - Testing: Adds coverage for example DiseaseModel
  - Refactor: Converts resource module into a package
  - Refactor: Converts values module into a package
  - Refactor: Simplifies code to allow Managers to create columns
  - Refactor: Converts ResourceManager __iter__ to a well-named instance method
  - Refactor: Creates ResourceTypes for each type of resource
  - Refactor: Makes Pipeline and RandomnessStream inherit from Resource
  - Refactor: Creates ValueSource and ValueModifier resources and attaches them to Pipelines

**3.1.0 - 11/07/24**

  - Drop support for python 3.9

**3.0.18 - 11/06/24**

  - Fix mypy errors in vivarium/framework/logging/manager.py
  - Fix mypy errors in vivarium/framework/results/observations.py

**3.0.17 - 11/04/24**

  - Fix mypy errors in vivarium/framework/configuration.py
  - Fix mypy errors in vivarium/framework/artifact/manager.py

**3.0.16 - 10/31/24**

  - Bugfix to prevent a LookupTable from changing order of the value columns
  - Fix mypy errors in vivarium/framework/lookup/table.py
  - Fix mypy errors in vivarium/framework/randomness/manager.py
  - Fix mypy errors in vivarium/interface/utilities.py
  - Typing changes in vivarium/framework/lookup/interpolation.py
  - Fix broken build from LayeredConfigTree typing
  - Fix type handling for clock and step size in vivarium/framework/event.py

**3.0.15 - 10/24/24**

  - Fix mypy errors in vivarium/framework/event.py
  - Update CI to run from reusable workflow

**3.0.14 - 10/18/24**

  - Fix mypy errors in vivarium/framework/artifact/artifact.py
  - Fix mypy errors in vivarium/framework/randomness/stream.py

**3.0.13 - 10/15/24**

  - Fix mypy errors: vivarium/framework/lookup/interpolation.py

**3.0.12 - 10/14/24**

  - Bugfix for mypy errors: vivarium/framework/values.py

**3.0.11 - 10/08/24**

  - Fix mypy errors: vivarium/framework/values.py

**3.0.10 - 10/07/24**

  - Add method to SimulationClock to get number of simulation steps remaining

**3.0.9 - 10/04/24**

  - Fix mypy errors: vivarium/framework/logging/utilities.py

**3.0.8 - 10/03/24**

  - Fix mypy errors: vivarium/framework/resource.py
  - Fix mypy errors: vivarium/framework/artifact/hdf.py

**3.0.7 - 09/25/24**

  - Enable population manager and population view methods to accept strings  
  - Fix mypy errors: vivarium/framework/lifecycle.py
  - Fix mypy errors: vivarium/framework/population/manager.py
  - Fix mypy errors: vivarium/framework/population/population_view.p
  - Fix mypy errors: vivarium/framework/plugins.py
  - Fix mypy errors: vivarium/framework/results/stratification.py

**3.0.6 - 09/20/24**

  - Fix mypy errors: vivarium/framework/randomness/index_map.py

**3.0.5 - 09/17/24**

  - Pin Sphinx below 8.0

**3.0.4 - 09/12/24**

  - Introduce static type checking with mypy
  - Add new types for clock time and step-size

**3.0.3 - 09/11/24**

  - Raise an error if a component attempts to access a non-existent population_view

**3.0.2 - 08/27/24**

  - Update results docstrings
  - Add a results concepts model doc
  - Docstring cleanup throughout
  - Fix up tutorial docs
  - Strengthen doctests
  
**3.0.1- 08/20/24**

 - Create script to find matching dependency branches
 - Add results category exclusion tests

**3.0.0 - 08/13/24**

Breaking changes:
  - Remove the unnecessary metrics pipeline
  - Refactor lookup table creation and allow configuration of lookup columns
  - Refactor results manager to process results directly

Major changes:
  - Move results controller and interface from managers to default plugins
  - Add a get_configuration method and configuration attribute to Component
  - Enable build_lookup_table to accept a list as input data
  - Implement an Observation dataclass
  - Remove --location/-l option from simulate run command
  - Change the metrics/ folder to results/; refer to "results" instead of "metrics" throughout
  - Implement multiple new interface functions for registering stratifications and observations
  - Implement multiple new Observer types
  - Implement simulation backups
  - Implement excluding results categories via the configuration

Other changes:
  - Use layered-config-tree package instead of local ConfigTree class
  - Add a report emitter to the SimulationContext
  - Check for and log unused stratifications and raise for missing required stratifications
  - Move all steps of running a simulation into a run_simulation instance method
  - Add simulate run e2e test
  - Stop writing seed and draw columns to the results
  - Install matching upstream branches in github builds
  - Automatically run Jenkins builds on push or pull request
  - Add type hints throughout results modules
  - Various other minor updates

**2.3.8 - 06/17/24**

 - Hotfix pin numpy below 2.0

**2.3.7 - 03/21/24**
  
  - Add deprecation warning to import ConfigTree from the config_tree package

**2.3.6 - 03/07/24**

  - Update population keys in testing utilities to be mmore descriptive

**2.3.5 - 03/01/24**

  - Improves boids example and tutorial

**2.3.4 - 02/23/24**

  - Fixes parsing in results manager to remove trailing underscore

**2.3.3 - 01/29/24**

 - Improve readability of api reference docs

**2.3.2 - 01/29/24**

 - Fix broken readthedocs build

**2.3.1 - 01/09/24**

 - Update PyPI to 2FA with trusted publisher

**2.3.0 - 12/19/23**

 - Incorporate Individualized Clocks v1
 - Document how to remove components from an interactive simulation
 - Update code in docs to match current implementation

**2.2.1 - 10/24/23**

 - Hotfix to expose ScalarValue at the lookup package level

**2.2.0 - 10/24/23**

 - Refactor Manager configuration defaults
 - Throw an error if simulation attempts to use a component that is not an instance of Component
 - Refactor and simplify LookupTable implementations
 - Enable LookupTable to have source data that is only categorical
 - Enable LookupTables with DataFrame source data to specify value columns

**2.1.1 - 10/13/23**

 - Enable RandomnessStream to sample from a distribution
 - Refactor `ComponentConfigurationParser` to create components as they are parsed

**2.1.0 - 10/12/23**

 - Remove explicit support for Python 3.8
 - Set default value for ConfigNode::get_value to None

**2.0.1 - 10/04/23**

 - Set pipeline's returned Series' name to the pipeline's name

**2.0.0 - 09/22/23**

 - Create `Component` and `Manager` classes
 - Ensure all managers and components inherit from them
 - Define properties in `Component` that components can override
 - Define lifecycle methods in `Component` that components override
 - Refactor all components in vivarium to use and leverage`Component`
 - Warn when using components not inheriting from `Component`
 - Change the behavior of `State.add_transition` to take a Transition object rather than another State
 - Add optional argument to State constructor to allow self transitions

**1.2.9 - 09/19/23**

 - Set default in register_observation

**1.2.8 - 09/18/23**

 - Unpin pandas

**1.2.7 - 09/14/23**

 - Allow pandas <2.1.0

**1.2.6 - 09/14/23**

 - Update state machine to prepare for pandas 2.0

**1.2.5 - 09/05/23**

 - Update ConfigTree to make it pickleable; raise NotImplementedError on equality calls

**1.2.4 - 09/01/23**

 - Create LookupTableData type alias for the source data to LookupTables

**1.2.3 - 08/28/23**

 - Enable allowing self transitions directly in a State's constructor

**1.2.2 - 08/04/23**

 - Bugfix to include all metrics outputs in results manager

**1.2.1 - 07/12/23**

 - Adds logging for registering stratifications and observations
 - Changes version metadata to use setuptools_scm

**1.2.0 - 06/01/23**

 - Stop supporting Python 3.7 and start supporting 3.11
 - Bugfix to allow for zero stratifications
 - Removes ignore filters for known FutureWarnings
 - Refactor location of default stratification definition
 - Bugfix to stop shuffling simulants when drawing common random number

**1.1.0 - 05/03/23**

 - Clean up randomness system
 - Fix a bug in stratification when a stratum is empty
 - Create a dedicated logging system
 - Fix bug in preventing passing an Iterable to `rate_to_probability`

**1.0.4 - 01/25/23**

 - Bugfixes for ResultsContext

**1.0.3 - 01/19/23**

 - Enhancement to use pop_data.user_data.get pattern in BasePopulation example
 - Mend get_value unhashable argument for Results Manger add_observation()
 - Split randomness into subpackage
 - Remove copy_with_additional_key method from RandomnessStream

**1.0.2 - 12/27/22**

 - Fix a typo that prevented deployment of v1.0.1

**1.0.1 - 12/27/22**

 - Remove metrics from the population management system
 - Add a new lifecycle builder interface method for simulation state access
 - Suppress future warnings (temporarily)
 - Update github actions to support python 3.7-3.10
 - Update codeowners

**1.0.0 - 12/20/22**

 - Added Results Manager feature.

**0.10.21 - 12/20/22**

 - Cleaned up warnings in artifact test code.
 - Updated codeowners and pull request template.

**0.10.20 - 12/20/22**

 - Update CI versions to build on python versions 3.7-3.10

**0.10.19 - 10/04/22**

 - Fix bug on `simulate run` CLI introduced in 0.10.18

**0.10.18 - 09/20/22**

 - Standardize results directories
 - Adds ability to run without artifact
 - Specify correct permissions when creating directories and files

**0.10.17 - 07/25/22**

 - Fix bug when initializing tracked column

**0.10.16 - 06/30/22**

 - Fix a bug in adding new simulants to a population
 - Add CODEOWNERS file

**0.10.15 - 06/29/22**

 - Added performance reporting
 - Added support for empty initial populations
 - Refactor population system

**0.10.14 - 05/16/22**

 - Fixed pandas FutureWarning in `randomness.get_draw`

**0.10.13 - 05/05/22**

 - Improved error message when component dependencies are not specified.
 - Fix faulty set logic in `PopulationView.subview`

**0.10.12 - 02/15/22**

 - Reformat code with black and isort.
 - Add formatting checks to CI.
 - Add `current_time` to interactive context.
 - Squash pandas FutureWarning for Series.append usage.
 - Add a UserWarning when making a new artifact.

**0.10.11 - 02/12/22**

 - Update CI to make a cleaner release workflow
 - Add PR template

**0.10.10 - 10/29/21**

 - Update license to BSD 3-clause
 - Replace authors metadata with zenodo.json
 - Updated examples
 - Doctest bugfixes

**0.10.9 - 08/16/21**

 - Add flag to SimulationContext.report to turn off results printing at sim end.

**0.10.8 - 08/10/21**

 - Set Python version in CI deployment to 3.8

**0.10.7 - 08/10/21**

 - Hotfix to re-trigger CI

**0.10.6 - 08/10/21**

 - Fix bug in deploy script

**0.10.5 - 08/10/21**

 - Update builder documentation
 - Update build process
 - Add check for compatible python version

**0.10.4 - 04/30/21**

 - Reapply location and artifact path changes

**0.10.3 - 04/30/21**

 - Revert location and artifact path changes

**0.10.2 - 04/27/21**

 - Remove dependency on location and artifact path in configuration files
 - Add location and artifact path arguments to `simulate run`
 - Fix bug that broke simulations running on Windows systems

**0.10.1 - 12/24/20**

 - Move from travis to github actions for CI.

**0.10.0 - 10/2/20**

 - Fix bug in copying a `RandomnessStream` with a new key
 - Add documentation of randomness in vivarium
 - Add validation to `LookupTable`, `InterpolatedTable`, `Interpolation`, and
   `Order0Interp`
 - Fix bug writing invalid artifact keys
 - Fix `EntityKey` `eq` and `ne` functions
 - Remove dependency on `graphviz`
 - Move `get_seed` from `RandomnessStream` to `RandomnessInterface`
 - Remove `random_seed` from output index and add `random_seed` and
   `input_draw` to output columns
 - Raise a `PopulationError` when trying to access non-existent columns in a
   `PopulationView`
 - Fix validation issues in Travis config
 - Fix typing issues in `ComponentManager` and `Event`

**0.9.3 - 12/7/19**

 - Bugfix in population type conversion.

**0.9.2 - 12/3/19**

 - Bugfix in artifact configuration management.
 - Bugfix in population query.

**0.9.1 - 11/18/19**

 - Be less restrictive about when get_value can be called.

**0.9.0 - 11/16/19**

 - Clean up event emission.
 - Make events immutable.
 - Stronger validation around model specification file.
 - Move the data artifact from vivarium public health to vivarium.
 - Update the ConfigTree str and repr to be more legible.
 - Be consistent about preferring pathlib over os.path.
 - Add some ConfigTree specific errors.
 - Refactor ConfigTree and ConfigNode to remove unused functionality and
   make the interface more consistent.
 - Extensively update documentation for configuration system.
 - Restructure component initialization so that **all** simulation components
   are created at simulation initialization time. Previous behavior had
   sub-components created at setup time.
 - Introduce lifecycle management system to enforce events proceed in the
   correct order and ensure framework tools are not misused.
 - Remove results writer.
 - Overhaul simulation creation to be significantly less complex.
 - Update privacy levels for simulation context managers.
 - Update context creation and usage tutorials.
 - Ditch the 'omit_missing_columns' argument for PopulationView.get.  Subviews
   should be used instead.
 - Consistent naming for rates in data, pipelines, and configuration.
 - Introduce resource management system for users to properly specify
   component dependencies for population initialization.
 - Switch age_group_start and age_group_end to age_start and age_end, making
   the naming scheme for binned data consistent.
 - Use loguru for logging.
 - Fix a bug in transition probability computation.
 - Raise error when component attempts to update columns they don't own instead
   of silently ignoring them.
 - Use consistent data bin naming to make using lookup tables less verbose.
 - Rename value system joint_value_postprocessor to union_postprocessor.
 - Docs and concept note for values system.
 - Be consistent about manager naming on builder interfaces.
 - Updated concept docs for entry points.
 - Lookup table docs and concept note.
 - Bugfix in randomness to handle datetime conversion on Windows.
 - Constrain components to only have a single population initializer.

**0.8.24 - 08/20/19**

 - Bugfix to prevent component list from not including setup components during setup phase.
 - Bugfix to dot diagram of state machine.

**0.8.23 - 08/09/19**

 - Move handle_exceptions() up to vivarium to eliminate duplication

**0.8.22 - 07/16/19**

 - Bugfix for lookup table input validation.
 - Event subsystem documentation.

**0.8.21 - 06/14/19**

 - Add names and better reprs to some of the managers.
 - ConfigTree documentation
 - Yaml load bugfix.
 - Documentation for ``simulate run`` and the interactive context.
 - Tutorials for running a simulation interactively and from the command line.
 - Headers for API documentation.
 - Component management documentation.
 - Enforce all components have a unique name.
 - Add ``get_components_by_type`` and ``get_component(name)`` to
   the component manager.
 - Bugfix in the lookup table.

**0.8.20 - 04/22/19**

 - Add simulation lifecycle info to the simulant creator.
 - Bugfix in simulate profile.

**0.8.19 - 03/27/19**

 - Update results writer to write new hdfs instead of overwriting.

**0.8.18 - 02/13/19**

 - Fix numerical issue in rate to probability calculation
 - Alter randomness manager to keep track of randomness streams.

**0.8.17 - 02/13/19**

 - Fix branch/version synchronization

**0.8.16 - 02/11/19**

 - Remove combined sexes from the "build_table".

**0.8.15 - 01/03/19**

 - Add doctests to travis
 - Update population initializer error message

**0.8.14 - 12/20/18**

 - Standardize the population getter from the the interactive interface.
 - Added "additional_key" argument to randomness.filter for probability and for rate.
 - Added a profile subcommand to simulate.
 - Separated component configuration from setup.
 - Vectorize python loops in the interpolation implementation.

**0.8.13 - 11/15/18**

 - Fix broken doc dependency

**0.8.12 - 11/15/18**

 - Remove mean age and year columns

**0.8.11 - 11/15/18**

 - Bugfix where transitions were casting pandas indices to series.
 - Add better error message when a none is found in the configuration.

**0.8.10 - 11/5/18**

 - Added ``add_components`` method to simulation context.
 - Added typing info to interactive interface.

**0.8.9 - 10/23/18**

 - Accept ``.yml`` model specifications
 - Redesign interpolation. Order zero only at this point.

**0.8.8 - 10/09/18**

 - Raise error if multiple components set same default configuration.
 - Loosen error checking in value manager

**0.8.7 - 09/25/18**

 - Distinguish between missing and cyclic population table dependencies.
 - Initial draft of tutorial documentation

**0.8.6 - 09/07/18**

 - Workaround for hdf metadata limitation when writing dataframes with a large
   number of columns

**0.8.5 - 08/22/18**

 - Add integration with Zenodo to produce DOIs
 - Added default get_components implementation for component manager

**0.8.4 - 08/02/18**

 - Standardized a bunch of packaging stuff.

**0.8.2 - 07/24/18**

 - Added ``test`` command to verify and installation
 - Updated ``README`` with installation instructions.


**0.8.1 - 07/24/18**

 - Move to source layout.
 - Set tests to install first and then test installed package.
 - Renamed ``test_util`` to resolve naming collision during test.

**0.8.0 - 07/24/18**

 - Initial release
