"""The Sports view's game cards, live tag, feed rows and guide badge.

Same arrangement as ``tour_roles.py``: a pure function of the tokens, merged
into ``theme`` at import and on every palette switch. Text that already has a
role reuses it (``TEXT_SM_MUTED`` for a card's meta line, ``PANEL_HEADLINE`` /
``PANEL_BODY`` for the empty state); these are only the shapes that had none.
Live is the accent, as the channel list paints a live row's mark, and always
travels with the word LIVE so colour is never the only signal.
"""

from __future__ import annotations

from typing import Mapping


def build(t: Mapping[str, object]) -> dict[str, str]:
    """Compose the game roles from the bound token values."""
    def _(name: str) -> str:
        return str(t[name])

    return {
        # A game. The selected one is outlined in the accent AND drawn heavier.
        "GAME_CARD": (
            f"QFrame#gameCard {{ background: {_('COLOR_BG_CARD')};"
            f" border: 1px solid {_('COLOR_BORDER')}; border-radius: {_('RADIUS_MD')}; }}"
            f"QFrame#gameCard:hover {{ border-color: {_('COLOR_ACCENT')}; }}"
            f"QFrame#gameCard[selected=\"true\"] {{ border: 2px solid {_('COLOR_ACCENT')}; }}"
            # Only one collection lists it (Level 2): dashed, the app's "guessed" mark.
            f"QFrame#gameCard[certain=\"false\"] {{ border-style: dashed; }}"
            # On now with an alert set: green, one line thin (owner, 2026-12-25). Watching
            # it is thicker still and says WATCHING.
            f"QFrame#gameCard[alertOn=\"true\"] {{ border: 1px solid {_('COLOR_OK')}; }}"
            f"QFrame#gameCard[alertOn=\"true\"][selected=\"true\"] {{ border: 2px solid {_('COLOR_OK')}; }}"
            # The card you're watching: green and thicker, colour AND shape, so the
            # word on its play line can be short (Sports Desk SV-Q81, owner 2026-11-14).
            f"QFrame#gameCard[playing=\"true\"] {{ border: 2px solid {_('COLOR_OK')}; }}"
            f"QFrame#gameCard[playing=\"true\"][selected=\"true\"] {{ border: 3px solid {_('COLOR_OK')}; }}"
        ),
        # A broadcast that names the league but not the teams (design "Other Broadcasts
        # On Now", OB-Q5): the deepest background, so it sits apart from the game cards
        # above; its section heading and its GUIDE / NAME label say why in words.
        "BROADCAST_CARD": (
            f"QFrame#broadcastCard {{ background: {_('COLOR_BG_DEEP')};"
            f" border: 1px solid {_('COLOR_BORDER')}; border-radius: {_('RADIUS_MD')}; }}"
            f"QFrame#broadcastCard[alertOn=\"true\"] {{ border: 1px solid {_('COLOR_OK')}; }}"
            f"QFrame#broadcastCard:hover {{ border-color: {_('COLOR_ACCENT')}; }}"
        ),
        # The card's "▶ [US] STATION" line: one click plays, so it lights on hover.
        "GAME_PLAY_LINE": (
            f"QFrame#gamePlayLine {{ border-radius: {_('RADIUS_SM')}; }}"
            f"QFrame#gamePlayLine:hover {{ background: {_('OVERLAY_ACCENT_35')}; }}"
        ),
        # One channel in an open card: clicking its name plays it.
        "GAME_CHANNEL_ROW": (
            f"QWidget#gameChannelRow {{ border-radius: {_('RADIUS_SM')}; }}"
            f"QWidget#gameChannelRow:hover {{ background: {_('OVERLAY_10')}; }}"
        ),
        # PLAYING, in the details pane's playing colour (DETAIL_PLAY_BTN_PLAYING).
        "GAME_PLAYING": (
            f"color: {_('COLOR_OK')}; font-size: {_('FONT_SM')}; font-weight: bold; letter-spacing: 1px;"
        ),
        # A game recording now: red, the record colour, with "REC" (owner, 2026-11-29).
        "GAME_REC_TAG": (
            f"color: {_('COLOR_ERR')}; font-size: {_('FONT_SM')}; font-weight: bold; letter-spacing: 1px;"
        ),
        # A recorded game: the SAVED tag is a button that plays the file. Green
        # ("done") because the accent falls below 4.5:1 in Graphite and Daylight.
        "GAME_SAVED_BTN": (
            f"QPushButton {{ color: {_('COLOR_OK')}; font-size: {_('FONT_SM')}; font-weight: bold;"
            f" letter-spacing: 1px; border: none; background: transparent; padding: 0 4px; }}"
            f"QPushButton:hover {{ color: {_('COLOR_TEXT_HI')}; }}"
        ),
        "GAME_LIVE_TAG": (
            f"color: {_('COLOR_ACCENT')}; font-size: {_('FONT_SM')}; font-weight: bold;"
            " letter-spacing: 1px;"
        ),
        # One channel that carries the game: a flat, full-width, left-aligned row.
        "GAME_FEED_ROW": (
            f"QPushButton {{ text-align: left; border: none; background: transparent;"
            f" color: {_('COLOR_TEXT')}; padding: 5px 8px; border-radius: {_('RADIUS_SM')};"
            f" font-size: {_('FONT_MD')}; }}"
            f"QPushButton:hover {{ background: {_('OVERLAY_ACCENT_35')}; color: {_('COLOR_TEXT_HI')}; }}"
            # The game whose channel list is open: bold, so you can see which one it
            # is (owner, 2026-11-23). An alerted game keeps its blue below.
            f"QPushButton[open=\"true\"] {{ font-weight: bold; }}"
            # A game you have an alert on: the guide's watch-list look,
            # on rows and cards (SV-Q51).
            f"QPushButton[alerted=\"true\"] {{ color: {_('COLOR_ACCENT_HOVER')}; font-weight: bold; }}"
            f"QPushButton[alerted=\"true\"]:hover {{ color: {_('COLOR_TEXT_HI')}; }}"
        ),
        # A card's title: PANEL_HEADLINE's look, and the watch-list colour, bold,
        # when you have an alert on the game (SV-Q51) — the same alerted state as
        # GAME_FEED_ROW's, so a row and a card say it alike.
        "GAME_CARD_TITLE": (
            f"QLabel {{ color: {_('COLOR_TEXT_HI')}; font-size: {_('FONT_LG')}; font-weight: 600; }}"
            f"QLabel[alerted=\"true\"] {{ color: {_('COLOR_ACCENT_HOVER')}; font-weight: bold; }}"
        ),
        # The games list's time column (SV-Q45/46): the group's time, and the muted
        # echo a hovered row shows of its own time in its otherwise empty cell.
        "GAME_TIME": f"color: {_('COLOR_TEXT')}; font-size: {_('FONT_MD')}; padding: 5px 0;",
        "GAME_TIME_ECHO": f"color: {_('COLOR_MUTED_2')}; font-size: {_('FONT_MD')}; padding: 5px 0;",
        # Every other start-time group: a very faint tint, below the header band's
        # OVERLAY_10 and well apart from a hovered row's accent (SV-Q47).
        "GAME_TIME_GROUP": (
            f"QWidget#gameTimeGroup {{ background: {_('OVERLAY_04')}; border-radius: {_('RADIUS_SM')}; }}"
        ),
        # A finished game from an earlier day: the same line as GAME_FEED_ROW, but plain
        # text — its channels have moved on, so nothing to open (owner, 2026-11-13).
        # Left padding 5px, not GAME_FEED_ROW's 8px: a QLabel sets its text 3px further
        # in than a QPushButton with the same padding, and the two sit in one column
        # (owner report 2026-11-14; test_finished_titles_start_where_todays_do).
        "GAME_ROW_PAST": (
            f"color: {_('COLOR_TEXT')}; padding: 5px 8px 5px 5px; font-size: {_('FONT_MD')};"
            f" background: transparent;"
        ),
        # A league's name in its banner when a sport has several leagues (Sports Desk
        # rev 13, C4): larger than a section heading, centred between two rules.
        "LEAGUE_TITLE": (
            f"color: {_('COLOR_TEXT_HI')}; font-size: {_('FONT_XL')}; font-weight: bold;"
            " letter-spacing: 2px;"
        ),
        # The league's frame: its banner is the top edge, so no top border.
        "LEAGUE_PANEL": (
            f"QFrame#leaguePanel {{ border: 1px solid {_('COLOR_LINE')}; border-top: none;"
            f" border-bottom-left-radius: {_('RADIUS_MD')}; border-bottom-right-radius: {_('RADIUS_MD')};"
            " background: transparent; }"
        ),
        # The Sports side list's row; the one for what is on screen gets a tint AND an
        # accent edge, so it is not told by colour alone.
        "SIDE_LIST_ROW": (
            "QFrame#sideListRow { border: 1px solid transparent; border-left: 2px solid transparent;"
            f" border-radius: {_('RADIUS_SM')}; background: transparent; }}"
            f"QFrame#sideListRow[current=\"true\"] {{ background: {_('OVERLAY_BLUE_15')};"
            f" border-left: 2px solid {_('COLOR_ACCENT')}; }}"
            # A game under it with an alert set is on now: outlined all round.
            f"QFrame#sideListRow[alertOn=\"true\"] {{ border: 1px solid {_('COLOR_OK')}; }}"
            f"QFrame#sideListRow[alertOn=\"true\"][current=\"true\"] {{ border-left: 2px solid {_('COLOR_ACCENT')}; }}"
        ),
        # The collapsed side list's sport buttons: SEGMENTED_*'s look, plus a thicker
        # green outline while a game with an alert set is on now.
        "SIDE_LIST_STRIP_ITEM": (
            f"QPushButton {{ border: 1px solid {_('COLOR_BORDER')}; border-radius: {_('RADIUS_SM')};"
            " background: transparent; }"
            f"QPushButton[current=\"true\"] {{ border-color: {_('COLOR_ACCENT')}; background: {_('OVERLAY_BLUE_15')}; }}"
            f"QPushButton[alertOn=\"true\"] {{ border: 2px solid {_('COLOR_OK')}; }}"
        ),
        # A collapsed heading with such a game under it.
        "SPORTS_ALERT_BAND": (
            f"QWidget#sportsAlertBand {{ border: 1px solid {_('COLOR_OK')}; border-radius: {_('RADIUS_SM')}; }}"
            f"QWidget#sportsAlertBand[tinted=\"true\"] {{ background: {_('OVERLAY_10')}; }}"
        ),
        # "EPG": this listing came from the programme guide, which is less reliable.
        "GAME_GUIDE_CHIP": (
            f"color: {_('COLOR_MUTED_2')}; border: 1px solid {_('COLOR_BORDER')};"
            f" border-radius: {_('RADIUS_SM')}; padding: 0 4px; font-size: {_('FONT_SM')};"
        ),
    }
