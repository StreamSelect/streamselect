"""How a sidebar section takes and gives back splitter height as it opens and closes.

Pure arithmetic on the splitter's size list, so it can be tested without Qt.

Opening and closing a section must be a round trip. It was not: closing gave the
freed height to every neighbour in proportion to its SIZE, and opening took height
only from neighbours ABOVE their preferred height. Watch Alerts prefers the most
rows, so it is rarely above its preference. It received height on every close and
gave none back on the next open, and grew on every click of a neighbour's header
(owner, 2026-12-13).

So each section keeps a ledger, ``loans``: splitter index -> pixels that neighbour
currently holds of this section's height (negative when this section holds the
neighbour's). Closing repays what was taken; opening takes back what was given.
Only what the ledger does not cover is shared out by proportion.
"""

from __future__ import annotations

COLLAPSED_H = 26


def grow(sizes: list[int], idx: int, target: int, floors: list[int],
         hard_floors: list[int], loans: dict[int, int]) -> tuple[list[int], dict[int, int]]:
    """Grow section *idx* toward *target*. Returns the new sizes and what each
    neighbour gave, ``{index: px}``.

    Height the ledger says a neighbour holds of ours comes back first, down to
    that neighbour's hard floor: it is returning what it was given. The rest is
    taken in proportion to how far each neighbour sits above its preferred
    height (*floors*), never below it.
    """
    new = list(sizes)
    need = target - new[idx]
    taken: dict[int, int] = {}
    if need <= 0:
        return new, taken

    def take(i: int, px: int) -> None:
        nonlocal need
        new[i] -= px
        new[idx] += px
        taken[i] = taken.get(i, 0) + px
        need -= px

    for i, owed in loans.items():
        if need <= 0:
            break
        if i != idx and 0 <= i < len(new) and new[i] > 0 and owed > 0:
            px = min(owed, need, max(0, new[i] - hard_floors[i]))
            if px > 0:
                take(i, px)

    avail = [(i, max(0, new[i] - floors[i])) for i in range(len(new))
             if i != idx and new[i] > 0]
    total = sum(a for _, a in avail)
    if need > 0 and total > 0:
        want = min(need, total)
        left = want
        for i, a in sorted(avail, key=lambda x: -x[1]):
            px = max(0, min(round(want * a / total), new[i] - floors[i], left))
            if px > 0:
                take(i, px)
                left -= px
        for i, _a in avail:
            if left <= 0:
                break
            px = min(left, new[i] - floors[i])
            if px > 0:
                take(i, px)
                left -= px
    return new, taken


def release(sizes: list[int], idx: int, caps: list[int],
            loans: dict[int, int]) -> tuple[list[int], dict[int, int]]:
    """Collapse section *idx* to its header. Returns the new sizes and what each
    neighbour received, ``{index: px}``.

    Height this section took from a neighbour goes back to it first. The rest
    goes out in proportion to each neighbour's size, no neighbour past its
    maximum (*caps*): Qt would clamp it and spill the surplus elsewhere, out of
    the ledger's sight.
    """
    new = list(sizes)
    freed = max(0, new[idx] - COLLAPSED_H)
    new[idx] -= freed
    given: dict[int, int] = {}

    def room(i: int) -> int:
        return max(0, caps[i] - new[i])

    def give(i: int, px: int) -> None:
        nonlocal freed
        new[i] += px
        given[i] = given.get(i, 0) + px
        freed -= px

    for i, owed in loans.items():
        if freed <= 0:
            break
        if i != idx and 0 <= i < len(new) and new[i] > 0 and owed < 0:
            px = min(-owed, freed, room(i))
            if px > 0:
                give(i, px)

    recipients = [(i, new[i]) for i in range(len(new)) if i != idx and new[i] > 0]
    total = sum(s for _, s in recipients)
    if freed > 0 and total > 0:
        share = freed
        for i, s in sorted(recipients, key=lambda x: -x[1]):
            px = min(round(share * s / total), freed, room(i))
            if px > 0:
                give(i, px)
        for i, _s in recipients:
            if freed <= 0:
                break
            px = min(freed, room(i))
            if px > 0:
                give(i, px)
    if freed > 0 and recipients:       # nobody has room: Qt places the rest
        give(recipients[0][0], freed)
    return new, given
