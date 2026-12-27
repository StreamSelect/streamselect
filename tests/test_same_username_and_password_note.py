"""A username pasted into the password box as well gets a note, and can still be saved."""

from __future__ import annotations

from PyQt6.QtWidgets import QVBoxLayout, QWidget

from streamselect.gui import provider_editor_addresses as mod


def test_the_note_shows_only_while_both_are_the_same(qtbot):
    mixin = next(c for c in vars(mod).values() if isinstance(c, type) and "_build_credentials_group" in vars(c))
    host = type("Host", (mixin, QWidget), {"__init__": QWidget.__init__})()
    qtbot.addWidget(host)
    host._build_credentials_group(QVBoxLayout(host))
    host.resize(500, 200)
    host.show()
    qtbot.waitExposed(host)
    note = host._same_login_note
    assert not note.isVisible()
    host._username_input.setText("same-word")
    assert not note.isVisible()
    host._password_input.setText(" same-word ")
    qtbot.waitUntil(lambda: note.isVisible() and note.height() > 0)
    assert note.geometry().top() >= host._password_input.geometry().bottom()
    host._password_input.setText("another")
    assert not note.isVisible()
    host._username_input.clear()
    host._password_input.clear()
    assert not note.isVisible()
