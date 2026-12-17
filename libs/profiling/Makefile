# Check if we're running in Jenkins
ifdef JENKINS_URL
# 	Files are already in workspace from shared library
	MAKE_INCLUDES := .
else
# 	For local dev, use the installed vivarium.build_utils package if it exists
# 	First, check if we can import vivarium.build_utils and assign 'yes' or 'no'.
# 	We do this by importing the package in python and redirecting stderr to the null device.
# 	If the import is successful (&&), it will print 'yes', otherwise (||) it will print 'no'.
	VIVARIUM_BUILD_UTILS_AVAILABLE := $(shell python -c "import vivarium.build_utils" 2>/dev/null && echo "yes" || echo "no")
# 	If vivarium.build_utils is available, get the makefiles path or else set it to empty
	ifeq ($(VIVARIUM_BUILD_UTILS_AVAILABLE),yes)
		MAKE_INCLUDES := $(shell python -c "from vivarium.build_utils.resources import get_makefiles_path; print(get_makefiles_path())")
	else
		MAKE_INCLUDES :=
	endif
endif

# Set the package name as the last part of this file's parent directory path
PACKAGE_NAME = $(notdir $(CURDIR))

# Helper function for validating enum arguments
validate_arg = $(if $(filter-out $(2),$(1)),$(error Error: '$(3)' must be one of: $(2), got '$(1)'))

ifneq ($(MAKE_INCLUDES),) # not empty
# Include makefiles from vivarium.build_utils
include $(MAKE_INCLUDES)/base.mk
include $(MAKE_INCLUDES)/test.mk
else # empty
# Use this help message (since the vivarium.build_utils version is not available)
help:
	@echo
	@echo "For Make's standard help, run 'make --help'."
	@echo
	@echo "Most of our Makefile targets are provided by the vivarium.build_utils"
	@echo "package. To access them, you need to create a development environment first."
	@echo
	@echo "make build-env"
	@echo
	@echo "USAGE:"
	@echo "  make build-env [name=<environment name>] [py=<python version>] [include_timestamp=<yes|no>] [artifactory_access=<yes|no>] [keep_env=<yes|no>]"
	@echo
	@echo "ARGUMENTS:"
	@echo "  name [optional]"
	@echo "      Name of the venv to build at .venvs/<name> (defaults to building .venv"
	@echo "      instead). An existing venv there is replaced."
	@echo "  include_timestamp [optional]"
	@echo "      Whether to build the venv at .venvs/<name>_<timestamp>, or at"
	@echo "      .venvs/<PACKAGE_NAME>_<timestamp> without a name."
	@echo "      Either 'yes' or 'no' (default)"
	@echo "  py [optional]"
	@echo "      Python version (defaults to latest supported). uv installs it if needed."
	@echo "  artifactory_access [optional]"
	@echo "      Whether the build host can reach the IHME artifactory. Either 'yes'"
	@echo "      (default) or 'no'; use 'no' to build off-VPN without artifactory."
	@echo "  keep_env [optional]"
	@echo "      Whether to keep a failed build's partial environment for inspection."
	@echo "      Either 'yes' or 'no' (default, i.e. tear it down)."
	@echo
	@echo "After creating the environment:"
	@echo "  1. Activate it: 'source .venv/bin/activate', or 'source .venvs/<name>/bin/activate'"
	@echo "  2. Run 'make help' again to see all newly available targets"
	@echo
endif

build-env: # Create a new environment with installed packages
	@command -v uv > /dev/null || { \
		echo "Error: uv is not on PATH. Install it: https://docs.astral.sh/uv/getting-started/installation/" >&2; \
		exit 1; \
	}
#	Validate arguments - exit if unsupported arguments are passed
	@allowed="name py include_timestamp artifactory_access keep_env"; \
	for arg in $(filter-out build-env,$(MAKECMDGOALS)) $(MAKEFLAGS); do \
		case $$arg in \
			*=*) \
				arg_name=$${arg%%=*}; \
				if ! echo " $$allowed " | grep -q " $$arg_name "; then \
					allowed_list=$$(echo $$allowed | sed 's/ /, /g'); \
					echo "Error: Invalid argument '$$arg_name'. Allowed arguments are: $$allowed_list" >&2; \
					exit 1; \
				fi \
				;; \
		esac; \
	done
	
#   Handle arguments and set defaults
#	name - a named venv goes in .venvs/<name>, else the venv is .venv.
	@if [ "$(origin name)" != "undefined" ]; then \
		case "$(name)" in \
			""|.|..|*[!A-Za-z0-9._-]*) \
				echo "Error: 'name' may only contain letters, digits, '.', '_' and '-', got '$(name)'" >&2; \
				exit 1 ;; \
		esac; \
	fi
	@$(eval venv := $(if $(name),.venvs/$(name),.venv))
#	timestamp
	@$(eval include_timestamp ?= no)
	@$(call validate_arg,$(include_timestamp),yes no,include_timestamp)
	@$(if $(filter yes,$(include_timestamp)),$(eval override venv := .venvs/$(or $(name),$(PACKAGE_NAME))_$(shell date +%Y%m%d_%H%M%S)),)
#	A failed build removes the venv directory, so refuse a directory that is not a venv.
	@if [ -e "$(venv)" ] && [ ! -f "$(venv)/pyvenv.cfg" ]; then \
		echo "Error: '$(venv)' exists but is not a venv. Remove it or pass another name=." >&2; \
		exit 1; \
	fi
#	python version - validate if specified, else use the newest in the json file.
#	Read with grep, not python, so build-env needs no python on PATH.
	@$(eval supported_versions := $(shell grep -oE '"[0-9]+\.[0-9]+"' python_versions.json 2>/dev/null | tr -d '"'))
	@if [ -z "$(supported_versions)" ]; then \
		echo "Error: could not read the Python versions from $(CURDIR)/python_versions.json." >&2; \
		exit 1; \
	fi
	@if [ -n "$(py)" ] && ! echo " $(supported_versions) " | grep -q " $(py) "; then \
		echo "Error: Python version '$(py)' is not supported. Available: $$(echo $(supported_versions) | sed 's/ /, /g')" >&2; \
		exit 1; \
	fi
	@$(eval py ?= $(shell printf '%s\n' $(supported_versions) | sort -V | tail -n 1))
#	artifactory_access
	@$(eval artifactory_access ?= yes)
	@case "$(artifactory_access)" in \
		yes|no) ;; \
		*) echo "Error: 'artifactory_access' must be 'yes' or 'no', got '$(artifactory_access)'" >&2; exit 1 ;; \
	esac
#	keep_env
	@$(eval keep_env ?= no)
	@case "$(keep_env)" in \
		yes|no) ;; \
		*) echo "Error: 'keep_env' must be 'yes' or 'no', got '$(keep_env)'" >&2; exit 1 ;; \
	esac

#	Tear down on failure rather than leave an env that activates with nothing installed.
	@if ! $(MAKE) --no-print-directory _build-env \
			venv=$(venv) py=$(py) artifactory_access=$(artifactory_access); then \
		echo >&2; \
		if [ "$(keep_env)" = "yes" ]; then \
			echo "Error: failed to build environment '$(venv)'. Keeping it (keep_env=yes)." >&2; \
		else \
			echo "Error: failed to build environment '$(venv)'. Removing it; pass keep_env=yes to keep it for inspection." >&2; \
			rm -rf "$(venv)"; \
		fi; \
		exit 1; \
	fi

	@echo
	@echo "Finished building environment"
	@echo "  venv: $(venv)"
	@echo "  python version: $(py)"
	@echo
	@echo "Don't forget to activate it with:"
	@echo "source $(venv)/bin/activate"
	@echo

# Run a command in the venv without activating it.
IN_VENV = env VIRTUAL_ENV="$(abspath $(venv))" PATH="$(abspath $(venv))/bin:$$PATH"

# Private: the build steps live here so `build-env` can tear down the env if any fails.
.PHONY: _build-env
_build-env:
# 	--clear replaces an existing venv. --managed-python uses only a Python that uv installs.
	uv venv --clear --managed-python --python $(py) $(venv)
	$(IN_VENV) uv pip install vivarium-build-utils
# 	artifactory_access=no passes an empty IHME_PYPI, which clears base.mk's EXTRA_INDEX_FLAGS
	$(IN_VENV) make --no-print-directory install $(if $(filter no,$(artifactory_access)),IHME_PYPI=)
# 	A fresh env's only editable install is this checkout, so an empty list means it never installed.
	@$(IN_VENV) uv pip list --editable --format=freeze | grep -q . \
		|| { echo "Error: nothing was installed into '$(venv)' from $(CURDIR)." >&2; exit 1; }
