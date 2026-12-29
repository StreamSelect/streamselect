"""An "&" in a name must be drawn (owner, 2026-12-29: "Science  Technology").

Qt reads a lone "&" on a button or menu row as a shortcut mark and drops it.
``escape_mnemonic`` fixes that, but only where somebody remembered it, so this
walks every button and menu row in the interface whose words are not fixed text.
Each must go through ``escape_mnemonic`` or be listed in ``OWN_WORDS``: the
app's own words, never a name from a source, a genre or something a user typed.
"""

from __future__ import annotations

import ast
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QCheckBox

from streamselect.gui.new_facet_values_dialog import NewFacetValuesDialog
from tests.conftest import destroy_widget

GUI = Path(__file__).resolve().parents[1] / "streamselect" / "gui"
_MAKERS = {"QPushButton", "QCheckBox", "QRadioButton", "QAction", "addAction", "addMenu"}

#: file -> the expressions there that only ever hold the app's own words.
OWN_WORDS: dict[str, set[str]] = {
    'analytics_parts.py': {
        'more',
    },
    'category_picker_dialog.py': {
        'label',
    },
    'chips.py': {
        'DROPDOWN_CLEAR_LABEL',
        'DROPDOWN_SELECT_ALL_LABEL',
    },
    'details_similar.py': {
        'label',
    },
    'details_versions.py': {
        'self._menu_entry_text(v)',
        'word.title()',
    },
    'discover_groups.py': {
        'text',
    },
    'empty_state.py': {
        'label',
    },
    'exclusion_sections.py': {
        'text',
    },
    'filter_group_row.py': {
        "f'{_icons.show_all_icon} Show all ({total})'",
    },
    'game_card.py': {
        'f"{n} hidden channel{(\'\' if n == 1 else \'s\')} · {(\'hide\' if show_hidden else \'show\')}"',
        "f'Reported before: nothing showing, last on {day}'",
    },
    'improved_defaults_dialog.py': {
        'spec.text(item.new)',
        'spec.text(item.yours)',
    },
    'log_viewer_window.py': {
        'label',
    },
    'main_window_menu_actions.py': {
        'label',
        'text',
        'tour.label',
    },
    'main_window_series.py': {
        "f'Play All Selected ({n})'",
    },
    'main_window_style_menu.py': {
        'label',
        'name',
    },
    'main_window_updates.py': {
        'auto',
        'check',
    },
    'order_button.py': {
        'WORDS[key]',
    },
    'playback_menu.py': {
        'LIVE_SUBTITLES_LABEL',
        'NORMALIZE_LABEL',
        "f'Watch Queue: {live.watch_queue_place} of {live.watch_queue_total}'",
        "f'{title}: none in this stream'",
        'live_subs',
        'normalize',
    },
    'provider_icon_picker.py': {
        'icon',
    },
    'qa_checklist_window.py': {
        "' '.join(badge_parts)",
        'att_name',
        'name',
        'self._flagged_type_label(item_type)',
    },
    'recipe_bar_widgets.py': {
        'PERSON_ROLE_LABELS[facet_type]',
    },
    'recordings_menu.py': {
        'text',
    },
    'settings_player_rows.py': {
        'LIVE_SUBTITLES_LABEL',
        'NORMALIZE_LABEL',
    },
    'shortcuts.py': {
        'spec.menu_text or spec.label',
    },
    'side_list.py': {
        'text',
    },
    'sidebar/base.py': {
        'entry.label',
    },
    'sidebar/header_menu.py': {
        "f'Hide {section.title}'",
    },
    'sidebar/history.py': {
        'label',
    },
    'sports_view_replays.py': {
        "'Replay on now' if on else f'Replay {day} {fmt_time(replay.start_utc)}'",
    },
    'subtitle_actions.py': {
        "f'Reset timing (now {abs(live.sub_delay_ms) / 1000:g} s {way})'",
        'text',
    },
    'tour_theme_picker.py': {
        'name',
    },
    'tray.py': {
        "f'Nothing alerted in the {tray_state.ahead_text()}'",
        'label',
        'pause',
    },
    'watch_card.py': {
        'f\'{n} fewer\' if is_open else f"{n} more show{(\'\' if n == 1 else \'s\')}"',
    },
    'watch_rule_editor.py': {
        'commit',
    },
}


def _fixed(node) -> bool:
    """Text written in the code, whichever branch is taken."""
    if isinstance(node, ast.IfExp):
        return _fixed(node.body) and _fixed(node.orelse)
    return isinstance(node, ast.Constant)


def _unescaped() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for path in sorted(GUI.rglob("*.py")):
        tree = ast.parse(path.read_text())
        menus_actions = {"act", "action", "header_act"}
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
            name = getattr(call.func, "attr", None) or getattr(call.func, "id", None)
            if name not in _MAKERS or not call.args:
                continue
            words = call.args[0]
            if len(call.args) > 1 and "icon" in ast.unparse(words).lower():
                words = call.args[1]                       # (icon, words, ...)
            text = ast.unparse(words)
            if _fixed(words) or text.startswith("escape_mnemonic(") or text in ("self", "parent"):
                continue
            if name in ("addAction", "addMenu") and isinstance(words, (ast.Name, ast.Attribute)) and (
                    len(call.args) == 1 and any(k in text.lower() for k in (*menus_actions, "menu"))):
                continue                                   # an action or menu already built
            found.setdefault(str(path.relative_to(GUI)), set()).add(text)
    return found


def test_every_label_that_is_not_fixed_text_keeps_its_ampersand():
    loose = {f: sorted(t - OWN_WORDS.get(f, set())) for f, t in _unescaped().items()}
    loose = {f: t for f, t in loose.items() if t}
    assert not loose, f"wrap these in escape_mnemonic (gui/qt_text_utils.py): {loose}"


def test_the_list_of_own_words_names_only_labels_that_exist():
    found = _unescaped()
    assert not {f: t - found.get(f, set()) for f, t in OWN_WORDS.items() if t - found.get(f, set())}


def test_the_new_values_pop_up_draws_the_ampersand(qapp):
    """What the owner saw: a new genre listed as "Science  Technology"."""
    name = "Science & Technology"
    dialog = NewFacetValuesDialog({"genre": {name}}, {"genre": "Genre"})
    plain = QCheckBox("Science  Technology")
    try:
        box = dialog._checks["genre"][name]              # still filed under the real name
        shown = box.fontMetrics().size(Qt.TextFlag.TextShowMnemonic, box.text()).width()
        dropped = box.fontMetrics().size(Qt.TextFlag.TextShowMnemonic, plain.text()).width()
        whole = box.fontMetrics().horizontalAdvance(name)
        assert abs(shown - whole) <= 1 and shown > dropped + 1    # a pixel for rounding
    finally:
        destroy_widget(plain)
        destroy_widget(dialog)
