"""Tests of the constructs that make a python step's code part not established."""

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.backend.test_code_identity import (
    _EDITABLE,
    _assert_not_established,
    _bytes_digest,
    _editable_install,
    _part,
    _write,
)
from vivarium.dagger.backend import code_identity as code_identity_module
from vivarium.dagger.backend.code_identity import (
    CONSTRUCTS,
    CodeIdentityNode,
    CodePart,
    code_part,
)

_BUILDERS = {
    "Simulation": "vivarium",
    "InteractiveContext": "vivarium.interactive",
    "SimulationContext": "vivarium.engine",
    "run_simulation": "vivarium_public_health.testing",
}
"""Each simulation builder's name, with a module whose top-level name starts with
``vivarium`` to import it from."""

_SYS_PATH_CHANGES = {
    "extend": 'sys.path.extend(["lib"])',
    "remove": 'sys.path.remove("lib")',
    "pop": "sys.path.pop()",
    "clear": "sys.path.clear()",
    "sort": "sys.path.sort()",
    "reverse": "sys.path.reverse()",
    "item_deletion": "del sys.path[0]",
    "item_assignment": 'sys.path[0] = "lib"',
    "augmented_assignment": 'sys.path += ["lib"]',
    "assignment": 'sys.path = ["lib"]',
    "insert": 'sys.path.insert(0, "lib")',
}
"""Statements that change ``sys.path``."""

_EXAMPLES: dict[str, tuple[str, str, int]] = {
    "subprocess_run": ("process", 'import subprocess\n\nsubprocess.run("true")\n', 3),
    "os_system": ("process", 'import os\n\nos.system("true")\n', 3),
    "os_popen": ("process", 'import os\n\nos.popen("true")\n', 3),
    "os_execv": (
        "process",
        'import os\n\n\ndef replace():\n    os.execv("/bin/true", ["true"])\n',
        5,
    ),
    "os_spawnv": (
        "process",
        'import os\n\nos.spawnv(os.P_WAIT, "/bin/true", ["true"])\n',
        3,
    ),
    "os_posix_spawn": (
        "process",
        'import os\n\nos.posix_spawn("/bin/true", ["true"], {})\n',
        3,
    ),
    "run_imported_from_subprocess": (
        "process",
        'from subprocess import run\n\nrun(["true"])\n',
        3,
    ),
    "subprocess_under_an_alias": (
        "process",
        'import subprocess as sp\n\nsp.run(["true"])\n',
        3,
    ),
    "os_system_imported_under_an_alias": (
        "process",
        'from os import system as sh\n\nsh("true")\n',
        3,
    ),
    "subprocess_run_in_a_class_body": (
        "process",
        'import subprocess\n\n\nclass Runner:\n    RESULT = subprocess.run("true")\n',
        5,
    ),
    "exec": ("dynamic", 'SOURCE = "VALUE = 1"\nexec(SOURCE)\n', 2),
    "eval": ("dynamic", 'VALUE = eval("1 + 1")\n', 1),
    "builtins_exec": ("dynamic", 'import builtins\n\nbuiltins.exec("VALUE = 1")\n', 3),
    "builtins_eval": ("dynamic", 'import builtins\n\nVALUE = builtins.eval("1")\n', 3),
    "eval_in_the_path_of_a_write": ("dynamic", 'HANDLE = open(eval("p"), "w")\n', 1),
    "import_module_of_a_computed_name": (
        "dynamic",
        "import importlib\n\n\ndef load(name):\n    return importlib.import_module(name)\n",
        5,
    ),
    "imported_import_module_of_a_computed_name": (
        "dynamic",
        "from importlib import import_module\n\n\n"
        "def load(name):\n    return import_module(name)\n",
        5,
    ),
    "aliased_import_module_of_a_computed_name": (
        "dynamic",
        "from importlib import import_module as load\n\n\n"
        "def get(name):\n    return load(name)\n",
        5,
    ),
    "import_module_of_a_relative_name": (
        "dynamic",
        'from importlib import import_module\n\nMODULE = import_module(".mod", "pkg")\n',
        3,
    ),
    "dunder_import_of_a_computed_name": (
        "dynamic",
        "def load(name):\n    return __import__(name)\n",
        2,
    ),
    **{
        f"sys_path_{name}": ("sys_path", f"import sys\n\n{statement}\n", 3)
        for name, statement in _SYS_PATH_CHANGES.items()
    },
    "sys_path_append": (
        "sys_path",
        'import sys\n\n\ndef extend():\n    sys.path.append("lib")\n',
        5,
    ),
    "path_imported_from_sys": (
        "sys_path",
        'from sys import path\n\npath.append("lib")\n',
        3,
    ),
    "sys_under_an_alias": ("sys_path", 'import sys as s\n\ns.path.insert(0, "lib")\n', 3),
    "open_of_an_unknown_path": (
        "read",
        'import os\n\nTABLE = open(os.environ["TABLE"])\n',
        3,
    ),
    "open_of_a_literal_path": ("read", 'TABLE = open("table.csv")\n', 1),
    "read_text_of_a_literal_path": (
        "read",
        'from pathlib import Path\n\nTEXT = Path("data/x.yaml").read_text()\n',
        3,
    ),
    "read_bytes_of_an_unknown_path": (
        "read",
        'import os\nfrom pathlib import Path\n\nDATA = Path(os.environ["X"]).read_bytes()\n',
        4,
    ),
    "open_method_on_an_unknown_path": (
        "read",
        'import os\nfrom pathlib import Path\n\nDATA = Path(os.environ["X"]).open("r")\n',
        4,
    ),
    "open_method_on_a_resources_path": (
        "read",
        "import importlib.resources\n\n"
        'DATA = importlib.resources.files("pkg").joinpath("d.txt").open("rb")\n',
        3,
    ),
    "gzip_open_of_an_unknown_path": (
        "read",
        'import gzip\nimport os\n\nDATA = gzip.open(os.environ["F"])\n',
        4,
    ),
    "io_open_of_an_unknown_path": (
        "read",
        'import io\nimport os\n\nDATA = io.open(os.environ["X"])\n',
        4,
    ),
    "codecs_open_of_an_unknown_path": (
        "read",
        'import codecs\nimport os\n\nDATA = codecs.open(os.environ["X"], "r")\n',
        4,
    ),
    "open_of_unpacked_arguments": ("read", 'ARGS = ("t.csv",)\nDATA = open(*ARGS)\n', 2),
    "open_of_unpacked_keywords": (
        "read",
        'KWARGS = {"file": "t.csv"}\nDATA = open(**KWARGS)\n',
        2,
    ),
    "open_of_an_unknown_path_in_a_class_body": (
        "read",
        'import os\n\n\nclass Tables:\n    DATA = open(os.environ["X"])\n',
        5,
    ),
    "syntax_error": ("parse", "VALUE = 1\n\ndef broken(:\n    pass\n", 3),
    **{
        f"import_of_{name}": ("simulation", f"import os\n\nfrom {module} import {name}\n", 3)
        for name, module in _BUILDERS.items()
    },
    "import_of_vivarium_interactive": ("simulation", "import vivarium.interactive\n", 1),
    "import_of_interactive_from_vivarium": (
        "simulation",
        "from vivarium import interactive\n",
        1,
    ),
}
"""For each example of a construct, its kind in CONSTRUCTS, a file that holds it, and the
line of the construct in that file."""

_CALL_IN_A_FUNCTION = """\
import subprocess


def never_called() -> None:
    subprocess.run("true")
"""
"""A file whose one construct, on line 5, is inside a function that nothing calls."""

_UNDER_TYPE_CHECKING = """\
import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    subprocess.run("true")
"""
"""A file whose one construct is under ``if TYPE_CHECKING:``."""

_NOT_TYPE_CHECKING = """\
import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass
else:
    subprocess.run("true")
"""
"""A file whose one construct, on line 7, is in the ``else`` of ``if TYPE_CHECKING:``."""

_IN_MAIN_BLOCK = """\
import subprocess

if __name__ == "__main__":
    subprocess.run("true")
"""
"""A file whose one construct, on line 4, is in its ``__main__`` block."""

_GUARDED: dict[str, tuple[dict[str, str], int | None]] = {
    "type_checking_in_the_starting_file": ({"main.py": _UNDER_TYPE_CHECKING}, None),
    "type_checking_in_an_imported_file": (
        {"main.py": "import helper\n", "helper.py": _UNDER_TYPE_CHECKING},
        None,
    ),
    "main_block_of_an_imported_file": (
        {"main.py": "import helper\n", "helper.py": _IN_MAIN_BLOCK},
        None,
    ),
    "read_in_the_main_block_of_an_imported_file": (
        {
            "main.py": "import helper\n",
            "helper.py": (
                'import os\n\nif __name__ == "__main__":\n'
                '    DATA = open(os.environ["X"])\n'
            ),
        },
        None,
    ),
    "main_block_of_the_starting_file": ({"main.py": _IN_MAIN_BLOCK}, 4),
    "else_of_type_checking": ({"main.py": _NOT_TYPE_CHECKING}, 7),
}
"""For each place of a guarded construct, the repository's files and the line in
``main.py`` of the construct that counts, or None when the code part is established."""

_NOT_CONSTRUCTS = {
    "sys_path_subscript": "FIRST = sys.path[0]\n",
    "len_of_sys_path": "COUNT = len(sys.path)\n",
    "loop_over_sys_path": "for entry in sys.path:\n    pass\n",
    "os_path_join": 'JOINED = os.path.join("a", "b")\n',
    "os_path_dirname": "HERE = os.path.dirname(__file__)\n",
    "sys_path_index_in_a_try": (
        'try:\n    INDEX = sys.path.index("lib")\nexcept ValueError:\n    INDEX = -1\n'
    ),
    "sys_path_copy": "COPY = sys.path.copy()\n",
    "write_to_an_unknown_path": 'HANDLE = open(os.environ["X"], "w")\n',
    "write_text_to_an_unknown_path": (
        'from pathlib import Path\n\nPath(os.environ["X"]).write_text("x")\n'
    ),
    "open_method_write_to_an_unknown_path": (
        'from pathlib import Path\n\nHANDLE = Path(os.environ["X"]).open("w")\n'
    ),
    "open_method_write_by_keyword_to_an_unknown_path": (
        'from pathlib import Path\n\nHANDLE = Path(os.environ["X"]).open(mode="w")\n'
    ),
    "write_to_a_path_from_the_file": (
        "from pathlib import Path\n\n"
        'HANDLE = open(str(Path(__file__).parent / "o.txt"), "w")\n'
    ),
    "read_inside_a_function": (
        "def load():\n"
        '    with open(os.environ["X"]) as stream:\n'
        "        return stream.read()\n"
    ),
    "import_of_vivarium": "import vivarium\n",
    "import_of_another_name_from_vivarium": "from vivarium import something_else\n",
    "import_of_a_builder_name_from_another_module": (
        "from other import InteractiveContext\n"
    ),
    "relative_import_of_a_builder_name": "from . import Simulation\n",
}
"""Statements that hold no construct: reads of ``sys.path``, uses of ``os.path``, writes,
a read inside a function, and imports that are not of a simulation builder."""

_FOLLOWED_READS = {
    "read_text": 'TEXT = (Path(__file__).parent / "data.txt").read_text()\n',
    "open_by_keywords": 'DATA = open(mode="rb", file=HERE / "data.txt")\n',
    "open_with_an_encoding": 'TEXT = open(HERE / "data.txt", encoding="utf8")\n',
    "gzip_open": 'DATA = gzip.open(HERE / "data.txt")\n',
    "open_method": 'DATA = (HERE / "data.txt").open("rb")\n',
}
"""Module-scope reads of ``data.txt`` next to the module, whose path is computed from
``__file__``, also through ``HERE = Path(__file__).parent``."""

_LITERAL_IMPORTS = {
    "import_module": 'import importlib\n\nMODULE = importlib.import_module("pkg.mod")\n',
    "import_module_by_keyword": (
        'from importlib import import_module\n\nMODULE = import_module(name="pkg.mod")\n'
    ),
    "dunder_import": 'MODULE = __import__("pkg.mod")\n',
}
"""Files that import ``pkg.mod`` by a call whose name is a string literal."""

_SHADOWED = {
    "process": """\
        subprocess = None


        def call() -> None:
            subprocess.run("true")
        """,
    "dynamic": """\
        def exec(source: str) -> None:
            return None


        exec("VALUE = 1")
        """,
}
"""For a kind, a file that binds a local name over the construct's name and uses it."""

_EDITABLE_TOOLS = {
    "process": 'import subprocess\n\n\ndef call() -> None:\n    subprocess.run("{}")\n',
    "dynamic": 'VALUE = eval("{}")\n',
    "sys_path": 'import sys\n\nsys.path.append("{}")\n',
    "read": 'import os\n\nNAME = "{}"\nHANDLE = open(os.devnull)\n',
    "simulation": 'from vivarium import InteractiveContext\n\nNAME = "{}"\n',
    "parse": 'import edpkg.util\n\nVALUE = "{}"\n\ndef broken(:\n    pass\n',
}
"""For a kind, a module of the editable package that holds the construct, where ``{}``
stands for text that an edit changes."""

_UNPARSED: dict[str, tuple[str, int]] = {
    "syntax_error": ("VALUE = 1\n\ndef broken(:\n    pass\n", 3),
    "null_byte": ("VALUE = 1\x00\n", 1),
}
"""For each file that the interpreter cannot parse, its text and the line the reason names."""

_REASON_IN_A_NEW_PROCESS = """\
import os
import sys

from vivarium.dagger.backend.code_identity import code_part

repo = sys.argv[1]
print(code_part(os.path.join(repo, "main.py"), repo, [repo]).reason, end="")
"""
"""A script that prints the reason of the code part of ``main.py`` in a repository."""


def _assert_construct(part: CodePart, file: str, line: int, kind: str) -> None:
    """Assert that the construct of ``kind`` at ``file:line`` stopped the analysis."""
    _assert_not_established(part, file)
    assert part.reason is not None
    phrases: dict[str, str] = {str(key): phrase for key, phrase in CONSTRUCTS.items()}
    assert f"{file}:{line}: {phrases[kind]}" in part.reason, part.reason


@pytest.mark.parametrize("example", list(_EXAMPLES))
def test_each_construct_in_a_repository_file_makes_the_code_part_not_established(
    tmp_path: Path, example: str
) -> None:
    """For one example of each kind in CONSTRUCTS (subprocess.run, os.system, exec, eval, importlib.import_module of a computed name, __import__ of a computed name, sys.path.insert, sys.path.append, an assignment to sys.path, open() of a path the analysis cannot compute, a file with a syntax error, an import of InteractiveContext from vivarium), code_part of a starting file under the repository root that holds it returns a part that is not established."""
    _, source, _ = _EXAMPLES[example]
    repo = _write(tmp_path / "repo", {"main.py": source})

    part = _part(repo)

    assert not part.established
    assert part.reason
    assert dict(part.files) == {}


@pytest.mark.parametrize("kind", list(CONSTRUCTS))
def test_the_reason_names_the_file_the_line_and_the_phrase(tmp_path: Path, kind: str) -> None:
    """For each kind in CONSTRUCTS, the reason of a code part stopped by that construct contains the file's path relative to the repository root, a colon, the construct's line number, and the kind's phrase from CONSTRUCTS."""
    examples = {name: e for name, e in _EXAMPLES.items() if e[0] == kind}
    assert examples, f"no example of the kind {kind}"

    for name, (_, source, line) in examples.items():
        repo = _write(tmp_path / name, {"steps/main.py": source})

        part = _part(repo, "steps/main.py")

        _assert_construct(part, "steps/main.py", line, kind)


def test_a_construct_in_a_helper_two_imports_away_is_reported_with_the_helpers_file(
    tmp_path: Path,
) -> None:
    """When the starting file imports a module that imports a helper holding subprocess.run, the code part is not established and the reason names the helper's file and line, not the starting file."""
    repo = _write(
        tmp_path / "repo",
        {
            "main.py": "import middle\n",
            "middle.py": "import helper\n",
            "helper.py": _CALL_IN_A_FUNCTION,
        },
    )

    part = _part(repo)

    _assert_construct(part, "helper.py", 5, "process")
    assert part.reason is not None
    assert "main.py" not in part.reason, part.reason
    assert "middle.py" not in part.reason, part.reason


@pytest.mark.parametrize("kind", list(_EDITABLE_TOOLS))
def test_a_construct_in_an_editable_install_outside_the_repository_root_does_not_count(
    tmp_path: Path, kind: str
) -> None:
    """When the starting file imports a first-party module of an editable install outside the repository root and that module calls subprocess.run, calls eval, changes sys.path or cannot be parsed, the code part is established and lists that module's file; a code edit to that file changes the part. The file that cannot be parsed is listed by the digest of its bytes, and no file that it imports is listed."""
    install = _editable_install(tmp_path, "pth_path_entry")
    tools = install.package_dir / "tools.py"
    tools.write_text(_EDITABLE_TOOLS[kind].format("true"))
    repo = _write(tmp_path / "repo", {"main.py": f"import {install.package}.tools\n"})
    name = _EDITABLE + tools.relative_to(install.source).as_posix()
    util = name.replace("tools.py", "util.py")

    part = _part(repo, extra=install.search_path)
    digest = _bytes_digest(tools)
    tools.write_text(_EDITABLE_TOOLS[kind].format("false"))
    edited = _part(repo, extra=install.search_path)

    assert part.established, part.reason
    assert name in part.files, part.files
    assert edited.established, edited.reason
    assert edited.files[name] != part.files[name]
    if kind == "parse":
        assert part.files[name] == digest
        assert util not in part.files, part.files


@pytest.mark.parametrize("form", list(_LITERAL_IMPORTS))
def test_an_import_by_call_with_a_literal_name_is_followed_as_an_import(
    tmp_path: Path, form: str
) -> None:
    """importlib.import_module('pkg.mod') and __import__('pkg.mod') with a string literal are not constructs: the part is established, lists pkg/mod.py, and changes when that file's code changes."""
    repo = _write(
        tmp_path / "repo",
        {
            "main.py": _LITERAL_IMPORTS[form],
            "pkg/__init__.py": "",
            "pkg/mod.py": "VALUE = 1\n",
        },
    )

    part = _part(repo)
    (repo / "pkg" / "mod.py").write_text("VALUE = 1\nOTHER = 2\n")
    edited = _part(repo)

    assert part.established, part.reason
    assert "pkg/mod.py" in part.files, part.files
    assert edited.established, edited.reason
    assert edited.files["pkg/mod.py"] != part.files["pkg/mod.py"]


def test_a_read_at_import_through_importlib_resources_is_a_construct(tmp_path: Path) -> None:
    """A module-scope importlib.resources.files('pkg').joinpath('data.txt').read_text() makes the code part not established with the 'read' phrase, while a module-scope read of Path(__file__).parent / 'data.txt' leaves it established with the data file listed, also by open(mode=..., file=...), open(..., encoding=...), gzip.open(...) and the path's .open("rb")."""
    through_resources = _write(
        tmp_path / "resources",
        {
            "main.py": """\
                import importlib.resources

                TEXT = importlib.resources.files("pkg").joinpath("data.txt").read_text()
                """,
            "pkg/__init__.py": "",
            "pkg/data.txt": "one\n",
        },
    )
    prelude = "import gzip\nfrom pathlib import Path\n\nHERE = Path(__file__).parent\n"
    through_file = {
        form: _write(
            tmp_path / form, {"main.py": f"{prelude}{statement}", "data.txt": "one\n"}
        )
        for form, statement in _FOLLOWED_READS.items()
    }

    not_followed = _part(through_resources)
    followed = {form: _part(repo) for form, repo in through_file.items()}

    _assert_construct(not_followed, "main.py", 3, "read")
    for form, part in followed.items():
        assert part.established, (form, part.reason)
        assert set(part.files) == {"main.py", "data.txt"}, form
        assert part.files["data.txt"] == _bytes_digest(through_file[form] / "data.txt")


@pytest.mark.parametrize("place", list(_GUARDED))
def test_a_construct_under_type_checking_or_in_another_files_main_block_does_not_count(
    tmp_path: Path, place: str
) -> None:
    """A construct under `if TYPE_CHECKING:` in any file, and one in the `if __name__ == '__main__':` block of a file that is not the starting file, leave the code part established; the same construct in the starting file's __main__ block, or in the `else:` of `if TYPE_CHECKING:`, does not."""
    files, line = _GUARDED[place]
    repo = _write(tmp_path / "repo", files)

    part = _part(repo)

    if line is None:
        assert part.established, part.reason
        assert set(part.files) == set(files)
    else:
        _assert_construct(part, "main.py", line, "process")


def test_a_construct_inside_a_function_counts(tmp_path: Path) -> None:
    """subprocess.run inside a function body that nothing calls makes the code part not established."""
    repo = _write(tmp_path / "repo", {"main.py": _CALL_IN_A_FUNCTION})

    part = _part(repo)

    _assert_construct(part, "main.py", 5, "process")


@pytest.mark.parametrize("statement", list(_NOT_CONSTRUCTS))
def test_reading_sys_path_and_using_os_path_are_not_constructs(
    tmp_path: Path, statement: str
) -> None:
    """sys.path[0], len(sys.path), `for entry in sys.path`, sys.path.index, sys.path.copy, os.path.join and os.path.dirname leave the code part established with only the module listed, and so do a write to a path that is not computed or that is computed from __file__, a read inside a function, `import vivarium`, an import of another name from vivarium, an import of a builder's name from a module that is not vivarium's, and a relative import of a builder's name."""
    source = f"import os\nimport sys\n\n{_NOT_CONSTRUCTS[statement]}"
    repo = _write(tmp_path / "repo", {"main.py": source})

    part = _part(repo)

    assert part.established, part.reason
    assert set(part.files) == {"main.py"}


@pytest.mark.parametrize("kind", list(_SHADOWED))
def test_a_local_name_that_shadows_a_construct_still_counts(
    tmp_path: Path, kind: str
) -> None:
    """A file that binds `subprocess = None` or defines its own function named exec and calls it is treated as holding the construct: the part is not established."""
    repo = _write(tmp_path / "repo", {"main.py": _SHADOWED[kind]})

    part = _part(repo)

    _assert_construct(part, "main.py", 5, kind)


def test_two_constructs_give_the_same_reason_on_every_call(tmp_path: Path) -> None:
    """With constructs in three files of one part, of which the first by name is reached only through another file that holds a construct, and two in that first file with the 'process' on the earlier line and the 'read' on the later, code_part returns the same reason on repeated calls and in a new process: the one first by file name relative to the root and then by line. A part that holds a construct and also imports a file outside the roots that is not installed is not established, with the same reason on two calls."""
    foreign = _write(tmp_path / "foreign", {"elsewhere.py": "VALUE = 1\n"})
    mixed = _write(
        tmp_path / "mixed",
        {"main.py": 'import subprocess\n\nimport elsewhere\n\nsubprocess.run("true")\n'},
    )
    repo = _write(
        tmp_path / "repo",
        {
            "main.py": "import zeta\nimport beta\n",
            "zeta.py": 'import os\n\nimport alpha\n\nos.system("true")\n',
            "beta.py": 'VALUE = eval("1 + 1")\n',
            "alpha.py": """\
                import os
                import subprocess

                subprocess.run("true")
                TABLE = open(os.environ["TABLE"])
                """,
        },
    )

    first = _part(repo)
    second = _part(repo)
    result = subprocess.run(
        [sys.executable, "-c", _REASON_IN_A_NEW_PROCESS, str(repo)],
        capture_output=True,
        text=True,
        check=True,
    )

    mixed_first = _part(mixed, extra=[foreign])
    mixed_second = _part(mixed, extra=[foreign])

    _assert_construct(first, "alpha.py", 4, "process")
    assert second.reason == first.reason
    assert result.stdout == first.reason
    assert not mixed_first.established
    assert mixed_first.reason
    assert mixed_second.reason == mixed_first.reason


def test_without_a_repository_root_no_construct_is_reported(tmp_path: Path) -> None:
    """With repository_root None, a starting file in a plain directory that calls subprocess.run gives the reason the analysis gave before this change (the file is not first-party), and the reason contains no CONSTRUCTS phrase."""
    plain = _write(tmp_path / "plain", {"script.py": _EXAMPLES["subprocess_run"][1]})
    start = plain / "script.py"

    part = code_part(start, None, [str(plain)])

    assert not part.established
    assert part.reason is not None
    assert str(start) in part.reason, part.reason
    assert "outside the repository root" in part.reason, part.reason
    for phrase in CONSTRUCTS.values():
        assert phrase not in part.reason, part.reason


@pytest.mark.parametrize("content", list(_UNPARSED))
def test_a_file_that_does_not_parse_names_the_interpreter(
    tmp_path: Path, content: str
) -> None:
    """The reason for a repository file with a syntax error, or one that holds a null byte, names the file and the line (line 1 for the null byte), and contains the 'parse' phrase and the running interpreter as "Python <major>.<minor>"."""
    text, line = _UNPARSED[content]
    repo = _write(tmp_path / "repo", {"main.py": "import broken\n", "broken.py": text})
    interpreter = f"Python {sys.version_info.major}.{sys.version_info.minor}"

    part = _part(repo)

    _assert_construct(part, "broken.py", line, "parse")
    assert part.reason is not None
    assert interpreter in part.reason, part.reason


def test_removing_the_construct_establishes_the_part(tmp_path: Path) -> None:
    """After the subprocess.run call is removed from the file, code_part of the same starting file in the same process returns an established part."""
    repo = _write(tmp_path / "repo", {"main.py": _CALL_IN_A_FUNCTION})

    before = _part(repo)
    (repo / "main.py").write_text("def never_called() -> None:\n    return None\n")
    after = _part(repo)

    _assert_construct(before, "main.py", 5, "process")
    assert after.established, after.reason
    assert set(after.files) == {"main.py"}


def test_the_node_explains_a_construct_and_an_established_part(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CodeIdentityNode.explain() returns a one-item tuple equal to the code part's reason when a construct stops the analysis, returns an empty tuple for an established part, and for a part not established for an earlier reason (a non-literal __all__, a file outside the root) returns that reason."""
    repo = _write(
        tmp_path / "repo",
        {
            "cic_construct.py": _CALL_IN_A_FUNCTION,
            "cic_established.py": "VALUE = 1\n",
            "cic_star.py": "from cic_star_pkg import *\n",
            "cic_star_pkg/__init__.py": "__all__ = [name for name in ('alpha',)]\n",
            "cic_star_pkg/alpha.py": "VALUE = 1\n",
        },
    ).resolve()
    outside = _write(tmp_path / "outside", {"cic_script.py": "VALUE = 1\n"}).resolve()
    monkeypatch.syspath_prepend(str(repo))
    starts = {
        "construct": repo / "cic_construct.py",
        "established": repo / "cic_established.py",
        "star": repo / "cic_star.py",
        "outside": outside / "cic_script.py",
    }

    explained = {
        name: CodeIdentityNode(name="step::code", start=start, repository_root=repo).explain()
        for name, start in starts.items()
    }

    assert explained["established"] == ()
    for name, fragment in (
        ("construct", f"cic_construct.py:5: {CONSTRUCTS['process']}"),
        ("star", "__all__"),
        ("outside", "cic_script.py"),
    ):
        assert len(explained[name]) == 1, explained[name]
        assert fragment in explained[name][0], explained[name]
    # This part does not depend on the search path, so its reason is the node's.
    construct = _part(repo, "cic_construct.py").reason
    assert explained["construct"] == (construct,)


def test_the_nodes_state_is_new_on_every_call_with_a_construct(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CodeIdentityNode.state() returns two different non-empty strings on two calls when the code part holds a construct, and explain() never raises when the starting file is missing."""
    repo = _write(
        tmp_path / "repo",
        {"cic_state.py": _CALL_IN_A_FUNCTION, "cic_deleted.py": "VALUE = 1\n"},
    ).resolve()
    node = CodeIdentityNode(
        name="step::code", start=repo / "cic_state.py", repository_root=repo
    )
    deleted = CodeIdentityNode(
        name="deleted::code", start=repo / "cic_deleted.py", repository_root=repo
    )
    os.remove(repo / "cic_deleted.py")

    def failing_code_part(*args: Any, **kwargs: Any) -> CodePart:
        """Raise as an unexpected failure of the analysis would."""
        raise RuntimeError("the analysis failed")

    first = node.state()
    second = node.state()
    missing = deleted.explain()
    monkeypatch.setattr(code_identity_module, "code_part", failing_code_part)
    failed = node.explain()

    assert isinstance(first, str) and first
    assert isinstance(second, str) and second
    assert first != second
    for reasons in (missing, failed):
        assert isinstance(reasons, tuple)
        assert len(reasons) == 1, reasons
        assert isinstance(reasons[0], str) and reasons[0]
