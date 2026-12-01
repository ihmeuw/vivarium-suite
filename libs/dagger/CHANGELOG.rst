**0.2.0 - 10/28/26**

- Add the backend, the python_step frontend, and the test harness.
- Pin the ``cluster`` extra to ``jobmon_installer_ihme`` 10.12.2
- Record each step of a build through Jobmon a few seconds after the step finishes, so a
  build that is killed keeps the steps it had recorded
- Add a hash of the code of a Python file or a notebook that comments and formatting do not
  change
- Give each python step a code identity from the first-party files it imports, so a build
  can skip a step whose code is unchanged; a pipeline declares its ``repository_root``
- Run a python step on every build when its code cannot be followed, such as a process
  start or a repository file that cannot be parsed, and show the cause in the preview
- Re-run a step whose input file is replaced with its size and modification time kept
- Save file states under names without the checkout path
- Write no ``pytask.sqlite3`` to the state folder, and ignore one that is there
- Fail a step before it runs when an input file is missing or cannot be read, and after it
  runs when an output is; a preview shows "is missing" or "cannot be read"
- Re-run a step when its arguments exchange files, an input is added or removed, or a
  product is renamed; every step runs once after this upgrade
- Let a command step name its script with ``script=`` and ``{__script__}``, and its
  values with ``parameters=``, so a build can skip the step when the script's code, the
  command as written and the values are unchanged; only the named script and the
  first-party modules it imports are followed, not other code that the command runs
- Fix a build or preview that failed with "Directory not empty" at its end when the
  temporary directory (``TMPDIR``) is on NFS

**0.1.0 - 11/04/26**

- Initial release: Dagger moved from vivarium-cluster-tools
- Fix ``dagger restart -P/-q`` not reaching steps that took the workflow's project or queue
- Refuse a workflow whose ``simulation`` steps would write their runs to the same directory
- Finish Dagger runs that have a ``simulation`` step and were started under
  ``vivarium-cluster-tools`` 4.x before upgrading. psimulate's worker module path changed, so
  restarting such a run after the upgrade is not supported
