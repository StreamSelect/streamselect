"""A test that switches the theme must not hand it to the next one (conftest ``_theme_as_it_was``)."""

from streamselect.gui import theme


def test_a_switches_the_theme(qapp):
    theme.apply_theme("Daylight")
    assert theme.current_theme() == "Daylight"


def test_b_starts_on_the_default():
    assert theme.current_theme() == "Midnight"
