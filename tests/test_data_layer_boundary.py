"""Only the data layer talks to the database (docs/DB_LAYER_EVALUATION.md, E5).

Owner, 2026-12-10: the app asks helpers for data and gets plain data back; only
the layer knows tables, sessions and SQL. Outside it, this counts six kinds of
database access per file and holds each to ``data_layer_budget.json``:

- ``sqlalchemy_import``: importing SQLAlchemy (type-checking imports excepted);
- ``schema_import``: importing the table models or ``Database`` itself;
- ``session``: opening a session or connection (``session_scope``,
  ``get_session``, ``engine.connect/begin``);
- ``query``: building a query (``x.query(Model…)``, ``select``/``text``/
  ``update``/``delete``/``insert`` from SQLAlchemy);
- ``repos_session``: reaching the raw session through ``repos.session``;
- ``run_query``: a ``_run_query`` call. That seam handed its job repositories
  and was retired once every caller used ``_run_data`` (which hands the job the
  data layer); the count stays at zero so it cannot come back.

The budget is today's count, pinned exactly like the code-health ratchet: a file
that drops below its pin fails until the pin is lowered, so the numbers only go
down, and a file not listed (every new file) is held at zero. Inside the layer:
``streamselect/data/``, ``core/repositories/``, ``core/migrations/`` and the
schema modules. ``streamselect/scripts/`` (developer tools, not the app) is out.

Regenerate after moving code into the layer:
``PYTHONPATH=. venv/bin/python tests/test_data_layer_boundary.py``.
"""

from __future__ import annotations

import ast
import json
import sys
from collections import Counter
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_PKG = _REPO / "streamselect"
_BUDGET = Path(__file__).with_name("data_layer_budget.json")

_INSIDE_DIRS = ("data", "core/repositories", "core/migrations", "scripts")
#: The schema and its plumbing: the table models, the index DDL
#: (channel_index_policy), the column types (tag_source), the user-state tables
#: (user_state), the guide's copies (guide_copies) and the one lock-retry policy (db_lock). They ARE the connector
#: the layer is built on, as database.py is, not code that should ask it.
_INSIDE_FILES = {"core/database.py", "core/db_base.py", "core/schema_migrations.py",
                 "core/games/models.py", "core/playback_models.py",
                 "core/channel_index_policy.py", "core/tag_source.py",
                 "core/user_state.py", "core/db_lock.py", "core/guide_copies.py",
                 "core/subtitle_models.py"}
_SCHEMA_MODULES = {"streamselect.core.database", "streamselect.core.db_base",
                   "streamselect.core.games.models", "streamselect.core.playback_models",
                   "streamselect.core.user_state", "streamselect.core.guide_copies",
                   "streamselect.core.subtitle_models"}
_SA_BUILDERS = {"select", "text", "update", "delete", "insert"}


def _inside(rel: str) -> bool:
    return rel in _INSIDE_FILES or any(rel.startswith(d + "/") for d in _INSIDE_DIRS)


def _type_checking_lines(tree: ast.AST) -> set[int]:
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and "TYPE_CHECKING" in ast.unparse(node.test):
            for child in node.body:
                lines.update(range(child.lineno, (child.end_lineno or child.lineno) + 1))
    return lines


def count_file(path: Path) -> Counter:
    """The six counts for one source file."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip = _type_checking_lines(tree)
    counts: Counter = Counter()
    sa_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)) and node.lineno not in skip:
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for mod in mods:
                if mod == "sqlalchemy" or mod.startswith("sqlalchemy."):
                    counts["sqlalchemy_import"] += 1
                    if isinstance(node, ast.ImportFrom):
                        sa_names |= {a.asname or a.name for a in node.names}
                elif mod in _SCHEMA_MODULES:
                    counts["schema_import"] += 1
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "session" \
                and isinstance(node.value, ast.Name) and node.value.id == "repos":
            counts["repos_session"] += 1
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if isinstance(f, ast.Attribute):
            if f.attr == "_run_query":
                counts["run_query"] += 1
            elif f.attr in ("session_scope", "get_session"):
                counts["session"] += 1
            elif f.attr in ("connect", "begin") and isinstance(f.value, ast.Attribute) \
                    and f.value.attr == "engine":
                counts["session"] += 1
            elif f.attr == "query" and node.args:
                counts["query"] += 1
        elif isinstance(f, ast.Name) and f.id in sa_names and f.id in _SA_BUILDERS:
            counts["query"] += 1
    return counts


def census() -> dict[str, dict[str, int]]:
    """Every outside file with any database access, and its counts."""
    out = {}
    for path in sorted(_PKG.rglob("*.py")):
        rel = path.relative_to(_PKG).as_posix()
        if _inside(rel) or "__pycache__" in path.parts:
            continue
        counts = count_file(path)
        if counts:
            out[f"streamselect/{rel}"] = dict(sorted(counts.items()))
    return out


def test_database_access_outside_the_layer_only_shrinks():
    budget = json.loads(_BUDGET.read_text())
    now = census()
    grew, shrank = [], []
    for f in sorted(set(budget) | set(now)):
        for kind in sorted(set(budget.get(f, {})) | set(now.get(f, {}))):
            b, n = budget.get(f, {}).get(kind, 0), now.get(f, {}).get(kind, 0)
            if n > b:
                grew.append(f"{f}: {kind} {b} -> {n}")
            elif n < b:
                shrank.append(f"{f}: {kind} {b} -> {n}")
    assert not grew, ("Database access added outside the data layer (put it behind a helper "
                      "in streamselect/data/ instead):\n  " + "\n  ".join(grew))
    assert not shrank, ("Less database access outside the layer: lower the pins in "
                        "tests/data_layer_budget.json (regenerate: see this file's docstring):\n  "
                        + "\n  ".join(shrank))


def test_the_counter_sees_each_kind(tmp_path):
    sample = tmp_path / "sample.py"
    sample.write_text(
        "from typing import TYPE_CHECKING\n"
        "from sqlalchemy import select, text\n"
        "from streamselect.core.database import ChannelDB\n"
        "if TYPE_CHECKING:\n    from streamselect.core.database import Database\n"
        "def f(self, repos):\n"
        "    with self.db.session_scope() as s:\n"
        "        s.query(ChannelDB).all(); s.execute(select(ChannelDB)); s.execute(text('x'))\n"
        "    repos.session.flush(); self.db.engine.connect()\n"
        "    self._run_query(lambda repos: 1, print); self._run_data(lambda data: 1, print)\n")
    assert count_file(sample) == Counter(sqlalchemy_import=1, schema_import=1, session=2,
                                         query=3, repos_session=1, run_query=1)


if __name__ == "__main__":
    _BUDGET.write_text(json.dumps(census(), indent=1, sort_keys=True) + "\n")
    print(f"wrote {_BUDGET} ({len(census())} files)", file=sys.stderr)
