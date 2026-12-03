===============================
{{ cookiecutter.package_name }}
===============================

{{ cookiecutter.package_description }}

.. contents::
   :depth: 1

Overview
--------

This file provides instructions for how to download and run this model.
There are two main routes for doing so:

1. Cloning this repository through GitHub. This will give you access
to all currently supported model versions and enable you to 
make contributions to the repository.

2. Downloading a local copy of a particular archived version 
of the model via zenodo.org. This will most easily enable you to 
reproduce the results of a specific analysis. 

   A list of pre-existing archived model versions (if any) can be accessed here:
   
   **Note:** This repository has not yet been archived. This means that
   it is not yet possible to run this simulation outside of the IHME
   network as the input data artifact .hdf files are only accessible
   within IHME. We usually archive a simulation when development is complete.

.. TODO: delete the above note in preparation to archive the model. Once the archive has been issued a DOI, follow-up and add it to the list of pre-existing model archives. 

Installation
------------
..
.. TODO: remove '..'s prior to archival to unhide this section, and replace
.. <X.Y.Z> below with the Python version recorded in the conda lock file
..
.. Installation via Zenodo for archival access
.. +++++++++++++++++++++++++++++++++++++++++++
.. 
.. You will need ``conda`` installed in order to install the requirements from this repository. 
.. You should follow these instructions for
.. your operating system:
.. 
.. - `conda <https://docs.conda.io/en/latest/miniconda.html>`_   
.. 
.. Once you have this installed, you should open up your normal shell
.. (if you're on linux or OSX) or the ``git bash`` shell if you're on windows.
.. Within this shell, navigate to the simulation directory. The simulation directory
.. is where this README file is located and will be titled something
.. like `ihmeuw-{{ cookiecutter.package_name }}-{hash}`. 
.. You will then make an environment and install
.. necessary requirements as follows::
..
..    cd <path/to/model/repo/>
..    conda create --name {{ cookiecutter.package_name }} -c conda-forge python=<X.Y.Z> git-lfs
..    conda activate {{ cookiecutter.package_name }}
..    pip install -r {{ cookiecutter.package_name }}_lock_pip.txt
..    pip install -e .
..
.. Note the ``-e`` flag that follows pip install. This will install the python
.. package in-place, which is important for making the model specifications later.
..
.. On 64-bit Linux you may replace the ``conda create`` command above with
.. ``conda create --name {{ cookiecutter.package_name }} --file {{ cookiecutter.package_name }}_lock_conda.txt``
.. to match the environment the model was archived with exactly. The conda lock
.. file is specific to that platform and will not work on others.

Installation using GitHub for development
+++++++++++++++++++++++++++++++++++++++++

Open up your normal shell
(if you're on linux or OSX) or the ``git bash`` shell if you're on Windows.
First, clone this repository::

  :~$ git clone https://github.com/ihmeuw/{{ cookiecutter.package_name }}.git
  ...git will copy the repository from github and place it in your home directory...
  :~$ cd {{ cookiecutter.package_name }}

The project environment is a ``.venv`` directory in your checkout, built by
`uv <https://docs.astral.sh/uv/>`_ from the committed ``uv.lock``.
Every checkout and worktree gets its own ``.venv``, with exactly the versions in
the lock. Install uv once::

  :~$ curl -LsSf https://astral.sh/uv/0.13.6/install.sh | sh

Then build the environment and activate it::

  :~$ make build-env
  :~$ source .venv/bin/activate

``make build-env`` builds or updates ``.venv`` from ``uv.lock``
(``uv sync --locked``). Run it again whenever you switch branches or pull.
Pass ``force=yes`` to reinstall every package. Pass ``extras=<extra,...>`` to
install only those extras from ``pyproject.toml``, for example
``extras=test,lint``. A plain ``make build-env`` goes back to the full
environment. To deactivate the environment, run ``deactivate``.

``make build-env`` installs packages from the IHME artifactory, so it needs the
IHME network (the VPN or the cluster).

This repo does not use conda. ``make build-env`` stops if a named conda
environment is active, and warns if conda's ``base`` environment is active.
Run ``conda deactivate`` before you activate ``.venv``.

We do not support ``uv run`` for this repository. A plain ``uv run`` updates
``uv.lock`` when it does not match ``pyproject.toml``, where ``make build-env``
stops.

``make`` targets (``make lint``, ``make test-all``, ...) run in ``.venv``
whether or not it is active.

To change dependencies, edit ``pyproject.toml``, run ``make lock-versions``,
and commit ``uv.lock``. ``make upgrade-versions`` moves every locked version
to the newest that fits ``pyproject.toml``. ``make upgrade-versions package=<name>``
moves just one.

**Testing an unreleased framework change.** On a branch, point the package at a
git commit in a ``[tool.uv.sources]`` table in ``pyproject.toml``, then run
``make lock-versions`` and ``make build-env``::

  [tool.uv.sources]
  vivarium-public-health = { git = "https://github.com/ihmeuw/vivarium-suite.git", rev = "<commit>", subdirectory = "libs/public-health" }

Such a source must never reach main, and a check fails any pull request into main
that has a git or path source. Before merging, release the framework change,
require that release in ``[project] dependencies``, delete the source, and run
``make lock-versions`` again.

Supported Python versions: 3.11, 3.12, 3.13

uv installs the Python version in ``.python-version``, so you do not need
Python installed yourself.

Making Artifacts
----------------

As noted above, it is not possible to make artifacts unless you are on the IHME network.
If you are not on the IHME network, you will be limited to running simulations from pre-made
artifacts; see the next section for how to do this.

In order to make an artifact for a location (e.g. Pakistan), you will first have to add the
location to the ``LOCATIONS`` constant in the ``src/{{ cookiecutter.package_name }}/constants/metadata.py`` file.
Then, you can make the artifact by activating the environment
(``source .venv/bin/activate``) and running the following::

  ({{ cookiecutter.package_name }}) :~$ make_artifacts -vvv -l "Pakistan" -o src/{{ cookiecutter.package_name }}/artifacts

Running Simulations
-------------------
.. 
.. TODO: remove the '..'s prior to archival
.. 
.. Archival process
.. ++++++++++++++++
.. 
.. You can run the simulation from the command line with the following code. 
.. 
..   cd /FILE/PATH/TO/SIMULATION/DIRECTORY
..   conda activate {{ cookiecutter.package_name }}
..   simulate run -v src/{{ cookiecutter.package_name }}/model_specifications/model_spec.yaml -o /FILE/PATH/TO/SAVE/RESULTS -i src/{{ cookiecutter.package_name }}/artifacts/<COUNTRY_TO_RUN_IN>.hdf
.. 
.. The simulation will run in one input draw, random seed, and location at a time. 
.. Enter the country you wish to run the simulation for in your call. 
.. The country name should be in lower case, for example 'ethiopia' or 'nigeria' 
.. and must be present in the artifacts subdirectory 
.. (`src/{{ cookiecutter.package_name }}/artifacts`). 
.. The simulation will run for the input draw and random seed specified in the 
.. `src/{{ cookiecutter.package_name }}/model_specifications/model_spec.yaml` file. 
.. Edit this file directly if you wish to change these values. A list of input draws 
.. and random seed values used for a given archival release of the model can be found 
.. at XXX. TODO: replace XXX with where this record is located.
.. 
.. The ``-v`` flag will log verbosely, so you will get log messages every time
.. step. For more ways to run simulations, see the tutorials at
.. https://vivarium-engine.readthedocs.io/en/latest/tutorials/running_a_simulation/index.html
.. and https://vivarium-interactive.readthedocs.io/en/latest/tutorials/exploration.html

Development process
+++++++++++++++++++

If you've made your own artifact, you will need to update the ``input_data`` section of the ``model_spec.yaml`` file to point to the artifact you want to use as input.
The model specification file is located at ``src/{{ cookiecutter.package_name }}/model_specifications/model_spec.yaml``.
It is a description of the Vivarium model in a `YAML <https://en.wikipedia.org/wiki/YAML>`__ format.
You can edit this file to modify the simulation that runs.
For more about this, see the documentation at
https://vivarium-engine.readthedocs.io/en/latest/concepts/model_specification/index.html

With the environment active, you can run a single simulation (1 draw, 1 seed, and 1 scenario) by, e.g.::

   ({{ cookiecutter.package_name }}) :~/{{ cookiecutter.package_name }}$ simulate run -v src/{{ cookiecutter.package_name }}/model_specifications/model_spec.yaml

The ``-v`` flag will log verbosely, so you will get log messages every time
step. For more ways to run simulations, see the tutorials at
https://vivarium-engine.readthedocs.io/en/latest/tutorials/running_a_simulation/index.html
and https://vivarium-interactive.readthedocs.io/en/latest/tutorials/exploration.html

**If you are on the IHME cluster**, you can also run simulations of multiple draws, seeds, and scenarios in parallel across nodes::

  ({{ cookiecutter.package_name }}) :~/{{ cookiecutter.package_name }}$ psimulate run src/{{ cookiecutter.package_name }}/model_specifications/model_spec.yaml src/{{ cookiecutter.package_name }}/model_specifications/branches/scenarios.yaml

Running Tests
-------------

You can run tests with::

  ({{ cookiecutter.package_name }}) :~/{{ cookiecutter.package_name }}$ pytest --runslow
  ...pytest will run all tests in the tests directory...

Repository Layout
-----------------

The main ``src/{{ cookiecutter.package_name }}`` directory contains all the source code,
while the ``tests`` directory contains all code used for automated testing.
