"""Algorithm discovery (docs/PLAN.md §3.11, T13).

Built-in algorithms come from the modules in `fxbt.examples`. User
algorithms come from `<algos_dir>/*.py`. Each user file is imported by
*path*, under a private, randomly-generated module name -- never by a
dotted name derived from the (untrusted) file name, so an oddly-named
file can never be mistaken for, or collide with, a real import. A file
starting with `_` is skipped entirely (not even opened).

A class counts as an algorithm when it is defined in that module
(`cls.__module__` matches the module it was found in, so a class the
module merely imports is excluded), its name does not start with `_`,
and it has a callable `signals` attribute, or a callable `on_candle`
attribute that is not the inherited `fxbt.algorithm.Algorithm.on_candle`
stub (the same runtime rule `compute_signals` uses via
`_has_own_on_candle`, docs/PLAN.md §3.11/§3.4). A bare helper
`class Base(Algorithm)` with no override of either is therefore not
listed: it would raise `TypeError` from `compute_signals` if it were
ever run. The registry name is `cls.name` if set, otherwise the
snake_case class name (same helper `fxbt.algorithm` uses for run-time
default naming, so the two stay consistent).

Running a user's `*.py` file is intentional (docs/PLAN.md R12: user
algorithms are untrusted code executed in the user's own process by
design). What discovery must never do is let an untrusted *name* or
*path string* drive anything beyond "open this exact file and import
it": `load_by_source` only ever opens the exact `source` path handed to
it (after checking it is a real file) and only ever looks up the
already-validated `name` inside the registry built from that one file.
"""

from __future__ import annotations

import dataclasses
import importlib
import importlib.util
import inspect
import pkgutil
import re
import sys
import uuid
from pathlib import Path
from typing import Any

from fxbt.algorithm import Algorithm, _to_snake_case

#: D2 (docs/PLAN.md §3.11): a registry name must be a plain identifier.
#: This both matches what a snake-cased class name can ever produce and
#: rejects anything an algorithm author might set `cls.name` to that
#: would be awkward or unsafe to use on a command line or in a file path
#: later (spaces, slashes, empty strings, ...).
_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

#: docs/PLAN.md §3.11: the literal source string recorded for a built-in.
BUILTIN_SOURCE = "builtin"


class DiscoveryError(Exception):
    """Raised for an algorithm-discovery configuration error.

    Covers a duplicate algorithm name (across builtins and/or user
    files), an invalid algorithm name, or a `load_by_source` lookup
    that cannot find the requested algorithm. A *single* user file's
    import/syntax error is deliberately NOT one of these: it is
    recorded in `AlgoRegistry.errors` instead, so the other algorithms
    still list (docs/PLAN.md §8 T13 acceptance).
    """


@dataclasses.dataclass(frozen=True)
class AlgoInfo:
    """One discovered algorithm (docs/PLAN.md §8 T13)."""

    name: str
    cls: type
    source: str  # BUILTIN_SOURCE or an absolute/relative file path string
    params: dict[str, Any]  # constructor parameter name -> default value
    doc: str  # first line of the class docstring, "" if none


@dataclasses.dataclass(frozen=True)
class DiscoveryFileError:
    """A single user file that failed to import during `discover()`."""

    path: str
    message: str


class AlgoRegistry(dict):
    """`dict[name, AlgoInfo]` plus any per-file import errors.

    Stays a plain `dict` (so `discover(...)[name]`, `len(...)`, `in`,
    iteration etc. all work exactly as the docs/PLAN.md §8 T13 "Build"
    line `discover(algos_dir) -> dict[name, AlgoInfo(...)]` describes)
    while still carrying the non-fatal `errors` list that lets
    `fxbt list-algos` report a broken user file without losing the
    algorithms that *did* import successfully.
    """

    def __init__(self) -> None:
        super().__init__()
        self.errors: list[DiscoveryFileError] = []


def validate_algo_name(name: object) -> str:
    """Raise `DiscoveryError` unless `name` is a valid algorithm name.

    A valid name is a non-empty `str` matching `^[A-Za-z_][A-Za-z0-9_]*$`
    (docs/PLAN.md §8 T13 carry-over note (e): validate algorithm names
    strictly). Returns `name` unchanged so this doubles as a
    validate-and-pass-through call.
    """
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise DiscoveryError(
            f"invalid algorithm name {name!r}: must be a non-empty string "
            "matching ^[A-Za-z_][A-Za-z0-9_]*$"
        )
    return name


def _first_doc_line(cls: type) -> str:
    doc = inspect.getdoc(cls)
    if not doc:
        return ""
    stripped = doc.strip()
    return stripped.splitlines()[0] if stripped else ""


def _param_defaults(cls: type) -> dict[str, Any]:
    """Return {param name: default value} from `cls`'s constructor.

    Uses `inspect.signature(cls)` (which resolves `__init__` and drops
    `self`), matching how docs/PLAN.md §3.4 says unknown-parameter
    validation elsewhere derives the valid names. `*args`/`**kwargs`
    are skipped (they are not named parameters with a single default).
    A class whose signature cannot be introspected (rare; e.g. a
    C-extension type) contributes no params rather than raising.
    """
    try:
        sig = inspect.signature(cls)
    except (TypeError, ValueError):
        return {}
    params: dict[str, Any] = {}
    for pname, param in sig.parameters.items():
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        params[pname] = None if param.default is inspect.Parameter.empty else param.default
    return params


def _algo_name_for_class(cls: type) -> str:
    raw_name = getattr(cls, "name", None)
    if raw_name:
        return validate_algo_name(raw_name)
    return validate_algo_name(_to_snake_case(cls.__name__))


def _is_algo_class(obj: object, module_name: str) -> bool:
    """True if `obj` is an algorithm class *defined in* `module_name`.

    `cls.__module__ == module_name` is what excludes a class the module
    merely imports (docs/PLAN.md §8 T13 acceptance: "Classes that are
    imported (not defined) in a user file are not listed.").

    A class counts as an algorithm only under the same rule the runtime
    uses (`fxbt.algorithm._has_own_on_candle`, via `compute_signals`): a
    callable `signals`, or a callable `on_candle` that is NOT the
    inherited `Algorithm.on_candle` stub. A bare `class Base(Algorithm)`
    helper with no override of either is therefore not an algorithm --
    it would raise `TypeError` from `compute_signals` if it were run.
    """
    if not (
        isinstance(obj, type) and obj.__module__ == module_name and not obj.__name__.startswith("_")
    ):
        return False
    if callable(getattr(obj, "signals", None)):
        return True
    on_candle = getattr(obj, "on_candle", None)
    return callable(on_candle) and on_candle is not Algorithm.on_candle


def _classes_in_module(module: object) -> list[type]:
    # vars(module) preserves definition order (module __dict__ is a
    # regular, insertion-ordered dict), so results are deterministic.
    return [obj for obj in vars(module).values() if _is_algo_class(obj, module.__name__)]


def _import_user_file(path: Path) -> object:
    """Import `path` under a private, randomly-generated module name.

    Never derives the module name from `path` itself (carry-over note
    (d): discovery must never execute anything from names that are not
    valid identifiers/paths) -- the synthetic name here is always a
    valid identifier regardless of what the file is called. Any
    exception the file raises while being imported (`SyntaxError`,
    `ImportError`, or anything the module's top-level code itself
    raises) propagates to the caller, which is responsible for
    attaching the file's path to the message.
    """
    module_name = f"_fxbt_user_algo_{uuid.uuid4().hex}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import {path} as a Python module")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        # Do not leave a half-initialized module behind under a name
        # nothing else will ever look up again anyway.
        sys.modules.pop(module_name, None)
        raise
    return module


def _register_classes(registry: AlgoRegistry, module: object, *, source: str) -> None:
    """Add every algorithm class found in `module` to `registry`.

    Raises `DiscoveryError` naming both sources on a duplicate name
    (docs/PLAN.md §8 T13 acceptance: "A duplicate name, including a
    user algorithm reusing a built-in's name, is an error that names
    both sources."). This is a hard failure, unlike a file-level
    import error: a name collision is a configuration mistake the user
    must fix, not something to silently paper over.
    """
    for cls in _classes_in_module(module):
        name = _algo_name_for_class(cls)
        if name in registry:
            existing = registry[name]
            raise DiscoveryError(
                f"duplicate algorithm name {name!r}: already registered from "
                f"{existing.source!r} and also found in {source!r}"
            )
        registry[name] = AlgoInfo(
            name=name,
            cls=cls,
            source=source,
            params=_param_defaults(cls),
            doc=_first_doc_line(cls),
        )


def _register_builtins(registry: AlgoRegistry) -> None:
    import fxbt.examples as examples_pkg

    for module_info in sorted(
        pkgutil.iter_modules(examples_pkg.__path__, examples_pkg.__name__ + "."),
        key=lambda m: m.name,
    ):
        leaf = module_info.name.rsplit(".", 1)[-1]
        if leaf.startswith("_"):
            continue
        module = importlib.import_module(module_info.name)
        _register_classes(registry, module, source=BUILTIN_SOURCE)


def discover(algos_dir: str | Path | None = None) -> AlgoRegistry:
    """Discover built-in and user algorithms (docs/PLAN.md §8 T13).

    Always includes the `fxbt.examples` built-ins. When `algos_dir` is
    given and is an existing directory, every `*.py` file in it (not
    starting with `_`), in sorted order, is imported and scanned too. A
    missing `algos_dir` (or `None`) is fine: the result is built-ins
    only. A file that fails to import does not stop discovery; it is
    recorded in the returned registry's `.errors` and the other files
    (and all built-ins) still get discovered. This includes a file that
    calls `sys.exit(...)` at import time (docs/PLAN.md §3.11 limits
    `fxbt list-algos` to exit codes 0/1/2, so a user's own `SystemExit`
    is caught here rather than propagating as a raw process exit);
    `KeyboardInterrupt` is not caught and always propagates.

    Raises `DiscoveryError` for a duplicate algorithm name (including a
    user algorithm reusing a built-in's name) or an invalid name set
    via `cls.name`.
    """
    registry = AlgoRegistry()
    _register_builtins(registry)

    if algos_dir is not None:
        algos_path = Path(algos_dir)
        if algos_path.is_dir():
            for file_path in sorted(algos_path.glob("*.py")):
                if file_path.name.startswith("_"):
                    continue
                try:
                    module = _import_user_file(file_path)
                except SystemExit as exc:
                    # A user file that calls sys.exit() at import time must
                    # not escape as a raw process exit -- docs/PLAN.md
                    # §3.11 limits `fxbt list-algos` to exit codes 0/1/2,
                    # so it is reported as a file error like any other
                    # import failure (R4). KeyboardInterrupt is a
                    # BaseException, not a SystemExit/Exception, so it
                    # still propagates and is never swallowed here.
                    registry.errors.append(
                        DiscoveryFileError(
                            str(file_path), f"called sys.exit({exc.code!r}) at import time"
                        )
                    )
                    continue
                except Exception as exc:  # noqa: BLE001 - user code, report, keep going
                    message = str(exc) or type(exc).__name__
                    registry.errors.append(DiscoveryFileError(str(file_path), message))
                    continue
                _register_classes(registry, module, source=str(file_path))

    return registry


def load_by_source(name: str, source: str) -> type:
    """Re-load algorithm `name` from `source` (docs/PLAN.md §3.11, §3.12).

    `source` is exactly the `algo_source` a `RunSpec` carries: either
    `BUILTIN_SOURCE` ("builtin") or a file path string. This is what a
    `spawn` worker process calls to get back the class it needs,
    without having to pickle the class itself. `name` is validated
    first; `source` must be `BUILTIN_SOURCE` or an existing file -- no
    other string is ever treated as "safe to import".

    Raises `DiscoveryError` if the name is invalid, the source file
    does not exist, or `name` is not found among the algorithms in
    `source`.
    """
    name = validate_algo_name(name)
    registry = AlgoRegistry()

    if source == BUILTIN_SOURCE:
        _register_builtins(registry)
    else:
        source_path = Path(source)
        if not source_path.is_file():
            raise DiscoveryError(f"algorithm source file not found: {source_path!r}")
        module = _import_user_file(source_path)
        _register_classes(registry, module, source=str(source_path))

    info = registry.get(name)
    if info is None:
        raise DiscoveryError(f"algorithm {name!r} not found in source {source!r}")
    return info.cls
