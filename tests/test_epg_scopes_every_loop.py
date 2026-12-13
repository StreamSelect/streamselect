"""Every EPG loop over providers applies the hidden gate, not just the first.

an earlier change fixed the fetch scan: ``is_active`` alone still admits an EXPIRED
subscription, because expired sources stay active until the user removes them.
It applied the gate at **one** call site. Two others in the same file kept
querying ``filter_by(is_active=True)`` on their own:

    _relink_worker                    re-links EPG rows
    _check_watchlist_notifications    raises watch alerts

The second is the one a user would SEE — a notification about a programme on a
source whose content is hidden everywhere else, which is the "disabled/expired
is an absolute gate" rule failing in the most visible way it can.

And the regression test for an earlier change could not see them. It located the fix with
``str.index()`` on a string that occurs three times and only ever inspected the
first, so two identical mistakes sat one page below a passing guard.

This test is therefore DERIVED: it walks the module's AST and requires every
provider query to be gated, so a fourth loop written later fails without anyone
remembering this file exists.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

#: The manager and the guide store it reads sources through
#: (``data.epg_store.active_sources``, the one gated answer its loops share).
MODULES = (pathlib.Path("streamselect/core/epg_manager.py"),
           pathlib.Path("streamselect/data/areas/epg_store.py"))


def _provider_query_functions() -> "list[tuple[str, str, int]]":
    """Functions that loop over ALL providers via ``is_active``.

    The distinction matters and the first version of this helper missed it. It
    flagged every ``query(ProviderDB)``, which swept in single-provider lookups
    by id — ``get_status_text``, ``force_refresh_provider``,
    ``purge_provider_epg``, ``_remember_good_epg_host``. Those must NOT be
    gated: reporting the status of a hidden source, or purging its stale guide,
    or honouring an explicit "refresh this one" is exactly right.

    What must be gated is the shape that walks EVERY provider and treats
    ``is_active`` as the whole answer, because an expired subscription stays
    active until the user removes it.
    """
    found = []
    for module in MODULES:
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for fn in [n for n in ast.walk(tree)
                   if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            for call in [n for n in ast.walk(fn) if isinstance(n, ast.Call)]:
                if getattr(call.func, "attr", None) != "filter_by":
                    continue
                kw = {k.arg for k in call.keywords}
                # is_active present and NOT narrowed to one provider.
                if "is_active" in kw and "id" not in kw:
                    found.append((str(module), fn.name, fn.lineno))
                    break
    return found


def test_the_scan_finds_the_provider_loops():
    """Guards the guard: a broken walk would pass every test below."""
    fns = _provider_query_functions()
    assert fns, "expected the all-provider loop (data.epg_store.active_sources), found none"


def test_the_manager_loops_over_the_one_gated_answer():
    """The fetch scan, the relink, the watch-alert check and the run-out timer
    all walk every source; each asks ``active_sources`` rather than querying
    on its own, so the gate is applied in one place for all four."""
    tree = ast.parse(MODULES[0].read_text(encoding="utf-8"))
    callers = {fn.name for fn in ast.walk(tree) if isinstance(fn, ast.FunctionDef)
               and any(getattr(n.func, "attr", None) == "active_sources"
                       for n in ast.walk(fn) if isinstance(n, ast.Call))}
    assert {"refresh_all_if_needed", "_relink_worker", "_watchlist_notification_worker",
            "runout_due_at"} <= callers, f"only these ask the gated answer: {callers}"


@pytest.mark.parametrize(
    "module,fn_name,lineno",
    _provider_query_functions(),
    ids=[n for _m, n, _ in _provider_query_functions()],
)
def test_a_provider_loop_applies_the_hidden_gate(module, fn_name, lineno):
    """THE assertion. is_active alone admits expired subscriptions.

    Checked per function, so a failure names WHICH loop is unguarded rather
    than reporting that "the module" is wrong.
    """
    tree = ast.parse(pathlib.Path(module).read_text(encoding="utf-8"))
    fn = next(
        n for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and n.name == fn_name and n.lineno == lineno
    )
    body = ast.unparse(fn)

    assert "get_hidden_provider_ids" in body, (
        f"{fn_name}() queries ProviderDB but never asks for the hidden set. "
        "is_active alone still admits an EXPIRED source — that is an earlier change, and "
        "this is one of the sites it missed."
    )


def test_the_gate_uses_the_canonical_helper_not_a_local_rule():
    """One definition of 'hidden', per the project's scoping rule."""
    body = "".join(m.read_text(encoding="utf-8") for m in MODULES)
    assert "account_status" not in body, (
        "epg_manager appears to re-derive expiry itself instead of asking "
        "get_hidden_provider_ids — that is a second definition of hidden"
    )


def test_every_gate_actually_filters_with_what_it_fetched():
    """Fetching the hidden set and not using it would pass the check above."""
    trees = [ast.parse(m.read_text(encoding="utf-8")) for m in MODULES]
    for fn in [n for tree in trees for n in ast.walk(tree)
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        body = ast.unparse(fn)
        if "get_hidden_provider_ids" not in body:
            continue
        assert "hidden" in body and ("not in hidden" in body or "in hidden" in body), (
            f"{fn.name}() fetches the hidden set but never tests membership"
        )
