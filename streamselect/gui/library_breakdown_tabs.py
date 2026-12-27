"""Library breakdown's Genres, Languages and regions, Kinds and formats, Copies and
Exclusions tabs (design "Library Breakdown", LB-Q1-Q10, owner 2026-12-26).

Each tab is built from the same cards, tiles and links as Sports. A name selects (the
"where it is" card follows it, LB-Q3); a count opens those titles in Search, all of
them, whatever is excluded ("it's analytics", owner 2026-12-26). A tab reads its data
when it is opened, off the UI thread (LB-Q10). The reads are ``data/library_facets.py``,
``data/library_copies.py`` and ``data/library_exclusions.py``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from streamselect.core import app_tuning
from streamselect.data import library_copies as lc
from streamselect.data import library_facets as lf
from streamselect.data import library_labels as ll
from streamselect.gui.analytics_parts import AnalyticsCard, LinkLabel, decided_row, line_bar, text_label
from streamselect.gui.tool_view import clear_layout, show_loading, show_panel_error


class BreakdownTab:
    """One tab: what it reads, and the cards it draws from the answer."""

    title = tip = ""

    def __init__(self, view, body: QVBoxLayout) -> None:
        self.view = view
        self.body = body
        self.token = [0]
        self.side_token = [0]            # the card that follows a click

    # ── what a tab says ──────────────────────────────────────────────────

    def read(self, data):
        """Runs off the UI thread; returns what :meth:`draw` needs."""
        raise NotImplementedError

    def draw(self, result) -> None:
        raise NotImplementedError

    # ── loading ──────────────────────────────────────────────────────────

    def load(self) -> None:
        show_loading(self.body)

        def show(result) -> None:
            clear_layout(self.body)
            self.draw(result)
        self.view.main_window._run_data(self.read, show, token_ref=self.token,
                                        on_error=lambda e: show_panel_error(self.body, e))

    def cancel(self) -> None:
        self.token[0] += 1
        self.side_token[0] += 1

    def follow(self, holder: QVBoxLayout, read: Callable, card: Callable) -> None:
        """Fill *holder* with ``card(read(data))`` when it arrives."""
        def show(result) -> None:
            clear_layout(holder)
            holder.addWidget(card(result))
        self.view.main_window._run_data(read, show, token_ref=self.side_token,
                                        on_error=lambda e: show_panel_error(holder, e))

    # ── drawing ──────────────────────────────────────────────────────────

    def tiles(self, items: Iterable[tuple]) -> None:
        """(figure, caption, warn, read name, where) per tile."""
        row = QHBoxLayout()
        row.setSpacing(10)
        for figure, caption, warn, read, where in items:
            self.view._tile(row, figure, caption, caption.capitalize(), warn=warn and figure > 0, read=read, **where)
        self.body.addLayout(row)

    def columns(self, left: list, right: list) -> None:
        """Two columns of cards (or of layouts that hold one)."""
        cols = QHBoxLayout()
        cols.setSpacing(10)
        for side in (left, right):
            column = QVBoxLayout()
            column.setSpacing(10)
            for item in side:
                column.addLayout(item) if isinstance(item, QVBoxLayout) else column.addWidget(item)
            column.addStretch(1)
            cols.addLayout(column, 1)
        self.body.addLayout(cols)
        self.body.addStretch(1)

    def table(self, title: str, subtitle: str, heads: tuple[str, ...], rows: Iterable[tuple], shown: int, *,
              note: str = "") -> AnalyticsCard:
        """A card of rows: a name (text or a widget), then ready widgets."""
        card = AnalyticsCard(title)
        card.subtitle.setText(subtitle)
        if note:
            card.text(note, "META_HINT")
        rows = list(rows)
        if not rows:
            card.text("None.", "META_HINT")
            return card
        grid = card.grid()
        grid.setColumnStretch(0, 1)
        for col, head in enumerate(heads):
            grid.addWidget(text_label(head, "META_HINT"), 0, col)
        hidden = []
        for i, (name, *cells) in enumerate(rows, start=1):
            widgets = (text_label(name, "FIELD_LABEL") if isinstance(name, str) else name, *cells)
            for col, widget in enumerate(widgets):
                grid.addWidget(widget, i, col)
            if i > shown:
                hidden.extend(widgets)
        card.show_all(hidden, len(rows))
        return card


class FacetTab(BreakdownTab):
    """A tab made of tag types: a card per type, and where the selected value sits."""

    #: (tag type, card title, what its values are called, media, rows before Show all)
    left: tuple = ()
    right: tuple = ()
    #: The tag type whose untagged titles get a "where they are" card (LB-Q4), and its title.
    missing: tuple = ()
    noun = "Channels"
    where_shown = 9

    def read(self, data):
        area = data.library
        facets = {kind: area.facet(kind, media) for kind, _, _, media, _ in (*self.left, *self.right)}
        gaps = area.facet_collections(self.missing[0], None, self._media(self.missing[0])) if self.missing else ()
        return facets, gaps, area.media_counts()

    def _media(self, kind: str):
        return next(spec[3] for spec in (*self.left, *self.right) if spec[0] == kind)

    def draw(self, result) -> None:
        self.facets, self.gaps, self.media = result
        self.selected = next(((s[0], self.facets[s[0]].rows[0].value) for s in (*self.left, *self.right)
                              if self.facets[s[0]].rows), None)
        self.tiles(self.figures())
        self.cards: dict[str, QVBoxLayout] = {}
        self.where = QVBoxLayout()
        for kind, *_ in (*self.left, *self.right):
            self.cards[kind] = QVBoxLayout()
            self.cards[kind].addWidget(self._facet_card(kind))
        side = [self.cards[s[0]] for s in self.right] + [self.where]
        if self.missing:
            side.append(self._where_card(self.missing[1], self.missing[0], None, self.gaps))
        side += self.more_cards()
        self.columns([self.cards[s[0]] for s in self.left], side)
        self._show_where()

    def figures(self) -> list[tuple]:
        raise NotImplementedError

    def more_cards(self) -> list:
        """Cards of a tab's own, under its right column."""
        return []

    def decided(self, kind: str, caption: str, *keys: str, warn: bool = False) -> tuple:
        """A tile: the channels whose *kind* any of *keys* decided."""
        figure = sum(self.facets[kind].decided.get(k, 0) for k in keys)
        return figure, caption, warn, "facet_ids", {"kind": kind, "decided": keys, "media": self._media(kind)}

    def untagged(self, kind: str, caption: str) -> tuple:
        return (self.facets[kind].missing, caption, True, "facet_ids",
                {"kind": kind, "value": None, "media": self._media(kind)})

    def _facet_card(self, kind: str) -> AnalyticsCard:
        _, title, unit, media, shown = next(s for s in (*self.left, *self.right) if s[0] == kind)
        rows = self.facets[kind].rows
        card = AnalyticsCard(title)
        card.subtitle.setText(f"{len(rows)} {unit}")
        if not rows:
            card.text("None found.", "META_HINT")
            return card
        grid = card.grid()
        grid.setColumnStretch(3, 1)
        for col, head in ((1, self.noun), (3, "Decided by")):
            grid.addWidget(text_label(head, "META_HINT"), 0, col)
        hidden = []
        for i, r in enumerate(rows, start=1):
            if (kind, r.value) == self.selected:
                name = text_label(r.label, "FIELD_LABEL")
            else:
                name = LinkLabel(r.label, f"Show the collections {r.label} sits in")
                name.clicked.connect(lambda k=kind, v=r.value: self.select(k, v))
            cells = decided_row(
                grid, i, name, self.view._count(r.channels, r.label, read="facet_ids", kind=kind, value=r.value,
                                                media=media),
                r.channels / rows[0].channels,
                [f"{lf.EVIDENCE_WORDS[k]} {n / r.channels:.0%}" for k, n in r.decided_by if n / r.channels >= 0.005])
            if i > shown:
                hidden.extend(cells)
        card.show_all(hidden, len(rows))
        return card

    def select(self, kind: str, value: str) -> None:
        """Another name was clicked: redraw the cards it changes, and follow it."""
        before = self.selected[0]
        self.selected = (kind, value)
        for k in {before, kind}:
            clear_layout(self.cards[k])
            self.cards[k].addWidget(self._facet_card(k))
        self._show_where()

    def _show_where(self) -> None:
        if self.selected is None:
            return
        kind, value = self.selected
        media = self._media(kind)
        self.follow(self.where, lambda data: data.library.facet_collections(kind, value, media),
                    lambda rows: self._where_card(f"{lf.display(kind, value)} · where it is", kind, value, rows))

    def _where_card(self, title: str, kind: str, value, rows) -> AnalyticsCard:
        media = self._media(kind)
        return self.table(title, f"{len(rows)} collections", ("Collection", self.noun), (
            (name or "no collection",
             self.view._count(n, f"{title.partition(' ·')[0]} in {name or 'no collection'}", read="facet_ids",
                              kind=kind, value=value, media=media, collection=name))
            for name, n in rows), self.where_shown)


class GenresTab(FacetTab):
    title, tip = "Genres", "Every genre, what decided it, and the titles that have none"
    left = (("genre", "Genres", "genres", lf.TITLES, 18),)
    missing = ("genre", "No genre · where they are")
    noun = "Titles"

    def figures(self) -> list[tuple]:
        return [(self.facets["genre"].total, "movies and series", False, "facet_ids", {"media": lf.TITLES}),
                self.decided("genre", "genre from the title's own information", lf.INFO, lf.YOU, lf.MEASURED),
                self.decided("genre", "genre from the collection it sits in", lf.COLLECTION, lf.HEADING),
                self.decided("genre", "genre from a word in its name", lf.NAME, lf.GUESS, lf.OTHER),
                self.untagged("genre", "no genre at all")]


class LanguagesTab(FacetTab):
    title, tip = "Languages and regions", "Every language and region, and which are only a guess"
    left = (("language", "Languages", "languages", None, 18),)
    right = (("region", "Regions", "regions", None, 9),)
    missing = ("language", "No language · where they are")
    where_shown = 6

    def figures(self) -> list[tuple]:
        return [(self.facets["language"].total, "channels and titles", False, "facet_ids", {}),
                self.decided("language", "say their language", lf.NAME, lf.COLLECTION, lf.HEADING, lf.INFO, lf.YOU,
                             lf.OTHER),
                self.decided("language", "language measured from the stream", lf.MEASURED),
                self.decided("language", "language guessed from the region", lf.GUESS, warn=True),
                self.untagged("language", "no language"), self.untagged("region", "no region")]


class KindsTab(FacetTab):
    title, tip = "Kinds and formats", "Kinds of channel, pay-per-view, services, picture quality and sound"
    left = (("category", "Kinds of live channel", "kinds", lf.LIVE, 8),
            ("content_type", "Pay-per-view and AI", "kinds", None, 8),
            ("platform", "Service", "services", None, 8))
    right = (("quality", "Picture quality", "levels", None, 8), ("format", "Sound and subtitles", "formats", None, 8))

    def read(self, data):
        return super().read(data), data.library.quality_labels()

    def draw(self, result) -> None:
        facets, self.labels = result
        super().draw(facets)

    def more_cards(self) -> list:
        """Whether the picture quality in the names is what plays, source by source."""
        def counts(s: ll.SourceLabels) -> list:
            return [self.view._count(n, f"{s.name} · {words}", read="quality_label_ids", provider_id=s.provider_id,
                                     verdict=verdict)
                    for n, words, verdict in ((s.measured, "measured", None),
                                              (s.counts.get(ll.BELOW, 0), "plays below its label", ll.BELOW),
                                              (s.counts.get(ll.ABOVE, 0), "plays above its label", ll.ABOVE),
                                              (s.counts.get(ll.RIGHT, 0), "label is right", ll.RIGHT),
                                              (s.counts.get(ll.UNSAID, 0), "no label", ll.UNSAID))]
        return [self.table("Quality labels against what plays", f"{sum(s.measured for s in self.labels):,} measured",
                           ("Source", "Measured", "Plays below", "Plays above", "Right", "No label"),
                           ((s.name, *counts(s)) for s in self.labels), 8,
                           note="The quality in the name against the picture you got. Counts what you have played.")]

    def figures(self) -> list[tuple]:
        return [*((self.media.get(m, 0), words, False, "facet_ids", {"media": (m,)})
                  for m, words in (("movie", "movies"), ("series", "series"), ("live", "live channels"))),
                self.untagged("category", "live channels with no kind")]


class CopiesTab(BreakdownTab):
    title, tip = "Copies", "How many of your listings are the same title again"

    def read(self, data):
        return data.library.copies(app_tuning.value("breakdown_titles"))

    def draw(self, result: lc.Copies) -> None:
        d = result
        self.tiles([(d.listings, "channels and titles", False, "copy_ids", {}),
                    (d.titles, "different ones", False, "", {}),
                    (d.listings - d.titles, "are further copies", False, "", {}),
                    (d.by_number, "matched by TMDb number", False, "copy_ids", {"by_number": True}),
                    (d.listings - d.by_number, "matched by name and year", False, "copy_ids", {"by_number": False})])
        self.columns([self._bands_card(d), self._episodes_card(d)],
                     [self._most_card(d, "movie", "Movies with the most copies", "Title"),
                      self._most_card(d, "series", "Series with the most copies", "Title"),
                      self._most_card(d, "live", "Live channels with the most copies", "Channel")])

    def _bands_card(self, d: lc.Copies) -> AnalyticsCard:
        card = AnalyticsCard("How many copies")
        grid = card.grid()
        grid.setColumnStretch(5, 1)
        for col, head in enumerate(("Copies", "Movies", "Series", "Live channels", "Share of everything listed")):
            grid.addWidget(text_label(head, "META_HINT"), 0, col)
        for row, band in enumerate(d.bands, start=1):
            name = text_label(band.words, "FIELD_LABEL")
            grid.addWidget(name, row, 0)
            for col, (media, words) in enumerate((("movie", "Movies"), ("series", "Series"),
                                                  ("live", "Live channels")), start=1):
                grid.addWidget(self.view._count(
                    band.titles.get(media, 0), f"{words}: {band.words}", read="copy_ids", noun="titles",
                    media=media, fewest=band.fewest, most=band.most), row, col)
            share = band.listings / max(1, d.listings)
            cell = QWidget()
            box = QHBoxLayout(cell)
            box.setContentsMargins(0, 0, 0, 0)
            box.addWidget(line_bar(share, name))
            box.addWidget(text_label(f"{share:.0%}", "META_HINT"))
            box.addStretch(1)
            grid.addWidget(cell, row, 4)
        return card

    def _episodes_card(self, d: lc.Copies) -> AnalyticsCard:
        return self.table("Episodes listed as movies", f"{len(d.episodes):,} shows · {d.episode_count:,} episodes",
                          ("Show", "Episodes"),
                          ((show, self.view._count(n, f"{show} · episodes", read="copy_ids", key=key, episodes=True))
                           for key, show, n in d.episodes), 8,
                          note="Kept out of the counts above: each is its own episode, not a copy.")

    def _most_card(self, d: lc.Copies, media: str, title: str, head: str) -> AnalyticsCard:
        rows, copied = d.most_copied[media], d.with_copies[media]
        return self.table(title, f"{len(rows):,} of {copied:,}" if copied > len(rows) else f"{copied:,} with copies",
                          (head, "Copies", "Matched by"),
                          ((t.name, self.view._count(t.copies, t.name, read="copy_ids", key=t.key, media=media),
                            text_label("TMDb number" if t.by_number else "name and year", "META_HINT"))
                           for t in rows), 7)


class ExclusionsTab(BreakdownTab):
    title, tip = "Exclusions", "What each of your exclusions hides, and what only it hides"

    def read(self, data):
        return data.library.exclusions(self.view.main_window.config)

    def draw(self, result) -> None:
        self.result = result
        self.selected = result.rules[0].key if result.rules else ""
        self.tiles([(result.total, "on your enabled sources", False, "facet_ids", {}),
                    (result.total - result.hidden, "shown", False, *self._ids(which="shown")),
                    (result.hidden, "hidden by your exclusions", False, *self._ids(which="hidden")),
                    (result.by_several, "hidden by more than one rule", False, *self._ids(which="several"))])
        self.rules, self.parts = QVBoxLayout(), QVBoxLayout()
        self.rules.addWidget(self._rules_card())
        self.columns([self.rules], [self.parts])
        self._show_parts()

    def _ids(self, **where) -> tuple[str, dict]:
        return "exclusion_ids", {"config": self.view.main_window.config, **where}

    def _count(self, n: int, label: str, **where) -> LinkLabel:
        read, where = self._ids(**where)
        return self.view._count(n, label, read=read, **where)

    def _rules_card(self) -> AnalyticsCard:
        rules = self.result.rules
        card = AnalyticsCard("What hides them")
        card.subtitle.setText("exclusions are paused" if self.result.paused else f"{len(rules)} rules on")
        grid = card.grid()
        grid.setColumnStretch(4, 1)
        for col, head in ((0, "Rule"), (1, "Hides"), (3, "Only this rule")):
            grid.addWidget(text_label(head, "META_HINT"), 0, col)
        most = max((r.hides for r in rules), default=0) or 1
        for row, r in enumerate(rules, start=1):
            if r.key == self.selected:
                name = text_label(r.label, "FIELD_LABEL")
            else:
                name = LinkLabel(r.label, f"Show what “{r.label}” is made of")
                name.clicked.connect(lambda key=r.key: self.select(key))
            name.setMinimumWidth(name.sizeHint().width())
            for col, widget in enumerate((name, self._count(r.hides, r.label, which=r.key),
                                          line_bar(r.hides / most, name),
                                          self._count(r.only, f"Only {r.label}", which=r.key, only=True))):
                grid.addWidget(widget, row, col)
        card.text("“Only this rule” is what would come back if you turned that one off.", "META_HINT")
        return card

    def select(self, key: str) -> None:
        self.selected = key
        clear_layout(self.rules)
        self.rules.addWidget(self._rules_card())
        self._show_parts()

    def _show_parts(self) -> None:
        if self.selected:
            config, key = self.view.main_window.config, self.selected
            self.follow(self.parts, lambda data: data.library.exclusion_parts(config, key), self._parts_card)

    def _parts_card(self, result) -> AnalyticsCard:
        label = next(r.label for r in self.result.rules if r.key == result.key)
        if not result.chosen:
            card = AnalyticsCard(label)
            card.text("One rule, with no parts of its own.", "META_HINT")
            return card
        return self.table(label, f"{len(result.parts)} of {result.chosen} match something", ("Excluded", "Hides"),
                          ((name, self._count(n, name, which=result.key, part=value))
                           for name, value, n in result.parts), 16)


TABS = (GenresTab, LanguagesTab, KindsTab, CopiesTab, ExclusionsTab)
