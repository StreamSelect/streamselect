"""Every filter, sort or reset on the user's own state goes through one module.

``streamselect/data/conditions/user_state.py`` is the one place a query asks
"favourite?", "hidden?", "played?", "in progress?", "in this category?" (ledger
D80). 131 queries used to write their own, in three spellings of "not hidden"
that treated NULL and the indexes differently (``IS NOT 1`` cannot use
``ix_channels_hidden_name``) and with three different "engaged" definitions.
This fails on a new comparison of a user-state column anywhere else; reading the
value (selecting it, ``row.is_favorite``) is fine.
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1] / "streamselect"
_FIELDS = {"is_favorite", "is_hidden", "is_rec_suppressed", "last_played", "play_count",
           "watch_progress", "watch_completed", "watch_percent", "furthest_position",
           "last_played_via", "user_category", "rec_shown_count", "is_watched", "category_mood"}
_MODELS = {"ChannelDB", "EpisodeDB", "_ChannelDB", "channel_cls", "model"}
_CALLS = {"is_", "isnot", "is_not", "in_", "notin_", "not_in", "desc", "asc", "like", "ilike"}


def _is_field(node) -> bool:
    return (isinstance(node, ast.Attribute) and node.attr in _FIELDS
            and isinstance(node.value, ast.Name) and node.value.id in _MODELS)


def test_user_state_is_compared_only_in_its_conditions_module():
    offenders = []
    for path in sorted(_ROOT.rglob("*.py")):
        rel = path.relative_to(_ROOT).as_posix()
        if rel.startswith(("data/conditions/", "core/migrations/")) or rel == "core/database.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Compare) and _is_field(node.left):
                offenders.append(f"{rel}:{node.lineno} {ast.unparse(node)}")
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                  and node.func.attr in _CALLS and _is_field(node.func.value)):
                offenders.append(f"{rel}:{node.lineno} {ast.unparse(node)}")
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                  and node.func.attr == "filter_by" and {k.arg for k in node.keywords} & _FIELDS):
                # A carried field in filter_by is a subquery per catalog row: favorites
                # took 0.7 s that way, under 3 ms through favorite().
                offenders.append(f"{rel}:{node.lineno} {ast.unparse(node)}")
    assert offenders == [], ("Use a helper from streamselect/data/conditions/user_state.py "
                             "(add one there if none fits):\n  " + "\n  ".join(offenders))
