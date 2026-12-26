"""Library breakdown ▸ Exclusions: what each rule that is on hides, and what only it hides.

The rules come from ``visibility_resolver.resolve_scope`` and each is counted by
applying the one visibility predicate with that rule alone, so a count here cannot
disagree with what the lists hide. Reading only: rules are changed in Global Exclusions.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace

from sqlalchemy import func

from streamselect.core.database import ChannelDB
from streamselect.core.repositories.provider import ProviderRepository
from streamselect.core.visibility_resolver import resolve_scope
from streamselect.data.conditions.channel_visibility import VisibilityScope, apply
from streamselect.data.conditions.identity import id_among
from streamselect.data.library_facets import display
from streamselect.data.tag_exclusions import (
    CATEGORY_PREFIX, COLLECTION_PREFIX, ENDED_EVENTS, GENRE_ANY_PREFIX, GENRE_ONLY_PREFIX, UPCOMING_PREFIX,
)

CODES = "codes"


@dataclass(frozen=True)
class Rule:
    key: str
    label: str
    hides: int
    only: int                # hidden by this rule and no other: what turning it off brings back


@dataclass(frozen=True)
class Exclusions:
    total: int
    hidden: int
    by_several: int
    rules: tuple[Rule, ...]  # the one that hides most first
    paused: bool


@dataclass(frozen=True)
class RuleParts:
    """What one rule is made of: (name, stored value, channels it hides), most first."""

    key: str
    parts: tuple[tuple[str, str, int], ...]
    chosen: int              # parts in force (a code brings its other spellings), matching or not


def _slugs(slugs, *prefixes) -> set[str]:
    return {s for s in slugs if s.startswith(prefixes)}


def _rules(session, config) -> tuple[VisibilityScope, dict[str, tuple[str, VisibilityScope]]]:
    """(the scope that hides nothing, {key: (label, that rule alone)}) for the rules that are on."""
    full = resolve_scope(session, config, excluded_provider_ids=ProviderRepository(session).get_hidden_provider_ids())
    nothing = VisibilityScope(excluded_provider_ids=full.excluded_provider_ids, include_hidden=True)
    types = full.excluded_content_types
    tagged = {
        "genres": ("Genres you excluded", _slugs(types, GENRE_ANY_PREFIX, GENRE_ONLY_PREFIX)),
        "categories": ("Kinds of channel you excluded", _slugs(types, CATEGORY_PREFIX)),
        "collections": ("Collections you excluded", _slugs(types, COLLECTION_PREFIX)),
        "ended": ("Finished events", _slugs(types, ENDED_EVENTS)),
        "upcoming": ("Events still to come", _slugs(types, UPCOMING_PREFIX)),
    }
    tagged["types"] = ("Content types you excluded", set(types).difference(*(s for _, s in tagged.values())))
    rules = {
        CODES: ("Languages and regions you excluded", full.excluded_prefixes and replace(
            nothing, excluded_prefixes=full.excluded_prefixes, exclusion_exempt_ids=full.exclusion_exempt_ids)),
        "untagged": ("No language or region in the name",
                     not full.include_uncategorized and replace(nothing, include_uncategorized=False)),
        "keywords": ("Words in the title", full.excluded_keywords and replace(
            nothing, excluded_keywords=full.excluded_keywords)),
        "own": ("Your own categories", full.excluded_categories and replace(
            nothing, excluded_categories=full.excluded_categories)),
        "adult": ("Only adult content is shown" if full.adult_mode == "only" else "Adult content",
                  full.adult_mode != "all" and replace(
                      nothing, adult_mode=full.adult_mode, force_adult_provider_ids=full.force_adult_provider_ids)),
        "dead": ("Events that gave no picture", full.dead_signal_streak_floor and replace(
            nothing, dead_signal_streak_floor=full.dead_signal_streak_floor)),
        "you": ("Hidden by you, one at a time", replace(nothing, include_hidden=False)),
        **{key: (label, slugs and replace(nothing, excluded_content_types=slugs))
           for key, (label, slugs) in tagged.items()},
    }
    return nothing, {key: (label, scope) for key, (label, scope) in rules.items() if scope}


def _shown(session, scope: VisibilityScope) -> set[int]:
    return {key for (key,) in apply(session.query(ChannelDB.channel_key), scope)}


def exclusions(session, config) -> Exclusions:
    """Every rule that is on, with what it hides on the enabled sources."""
    nothing, scopes = _rules(session, config)
    everything = _shown(session, nothing)
    hidden = {key: everything - _shown(session, scope) for key, (_, scope) in scopes.items()}
    times = Counter(k for keys in hidden.values() for k in keys)
    rules = [Rule(key, scopes[key][0], len(keys), sum(1 for k in keys if times[k] == 1))
             for key, keys in hidden.items()]
    return Exclusions(len(everything), len(times), sum(1 for n in times.values() if n > 1),
                      tuple(sorted(rules, key=lambda r: -r.hides)), bool(getattr(config, "global_filter_paused", False)))


def _code_counts(session, nothing: VisibilityScope, codes: set[str], exempt: set[str]) -> Counter:
    """Channels each excluded code hides, read the way ``channel_exclusion_criterion`` judges a row."""
    columns = (ChannelDB.detected_prefix, ChannelDB.detected_exclusion_code, ChannelDB.detected_region)
    out: Counter = Counter()
    for prefix, code, region, n in (
            apply(session.query(*columns, func.count()), nothing).filter(~id_among(ChannelDB.id, exempt))
            .group_by(*columns)):
        for hit in {prefix, code} & codes if prefix else {region} & codes:
            out[hit] += n
    return out


def rule_parts(session, config, key: str) -> RuleParts:
    """The parts of the rule *key*, counted when the rule is chosen."""
    nothing, scopes = _rules(session, config)
    if key not in scopes:
        return RuleParts(key, (), 0)
    scope = scopes[key][1]
    if key == CODES:
        counts = _code_counts(session, nothing, scope.excluded_prefixes, scope.exclusion_exempt_ids)
        parts = [(f"{name}  ·  {code}" if (name := display("region", code)) != code else code, code, n)
                 for code, n in counts.items()]
        return RuleParts(key, _sorted(parts), len(scope.excluded_prefixes))
    axis = _axis(scope)
    if axis is None or key in ("ended", "upcoming"):
        return RuleParts(key, (), 0)
    total = len(_shown(session, nothing))
    values = getattr(scope, axis)
    parts = [(_part_name(v), v, total - len(_shown(session, replace(nothing, **{axis: {v}})))) for v in values]
    return RuleParts(key, _sorted(parts), len(values))


def _sorted(parts) -> tuple:
    return tuple(sorted((p for p in parts if p[2]), key=lambda p: (-p[2], p[0])))


def _axis(scope: VisibilityScope) -> str | None:
    """The list of the user's choices a one-rule scope holds."""
    return next((a for a in ("excluded_prefixes", "excluded_keywords", "excluded_categories",
                             "excluded_content_types") if getattr(scope, a)), None)


def exclusion_ids(session, config, *, which: str, only: bool = False, part: str | None = None) -> list[str]:
    """The channels behind one clicked count: what is ``shown``, ``hidden`` or hidden by
    ``several`` rules; what the rule *which* hides, or *only* it; or what one *part* of it does."""
    nothing, scopes = _rules(session, config)
    if which in scopes and not only:
        scope = scopes[which][1]
        if part is not None:
            scope = replace(scope, **{_axis(scope): {part}})
        shown = _shown(session, scope)
        keep = lambda key: key not in shown                      # noqa: E731
    else:
        everything = _shown(session, nothing)
        hidden = {key: everything - _shown(session, scope) for key, (_, scope) in scopes.items()}
        times = Counter(k for keys in hidden.values() for k in keys)
        keep = {"shown": lambda key: not times[key], "hidden": lambda key: times[key] > 0,
                "several": lambda key: times[key] > 1}.get(
                    which, lambda key: key in hidden[which] and times[key] == 1)
    rows = apply(session.query(ChannelDB.id, ChannelDB.channel_key), nothing)
    return [cid for cid, key in rows if keep(key)]


def _part_name(value: str) -> str:
    if value.startswith(COLLECTION_PREFIX):
        return value.partition("\t")[2]
    for prefix, kind in ((CATEGORY_PREFIX, "category"), (GENRE_ANY_PREFIX, "genre"), (GENRE_ONLY_PREFIX, "genre")):
        if value.startswith(prefix):
            return display(kind, value[len(prefix):])
    return display("content_type", value) if value.islower() and " " not in value else value
