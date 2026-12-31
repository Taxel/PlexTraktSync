#!/usr/bin/env python3 -m pytest
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from rich.progress import Progress

from plextraktsync.plex.PlexLibraryItem import PlexLibraryItem
from plextraktsync.watch.events import Error, PlaySessionStateNotification
from plextraktsync.watch.WatchStateUpdater import WatchStateUpdater


def _updater(media=None, *, progress=False):
    config = {
        "watch": {
            "add_collection": False,
            "remove_collection": False,
            "ignore_clients": [],
            "media_progressbar": progress,
            "username_filter": False,
        }
    }
    updater = WatchStateUpdater(plex=MagicMock(), trakt=MagicMock(), mf=MagicMock(), config=config)
    if media is not None:
        updater.find_by_key = media.get
        updater.scrobble = MagicMock()
    return updater


def _media(title):
    plex = SimpleNamespace(item=MagicMock(), watch_progress=lambda view_offset: 50.0)
    return SimpleNamespace(title=title, plex=plex)


def _play(key, state="playing", *, session="1", offset=1000):
    return PlaySessionStateNotification(key=key, state=state, sessionKey=session, viewOffset=offset, clientIdentifier="player")


def _scrobbled(updater):
    return [call.args[0].title for call in updater.scrobble.call_args_list]


def test_reused_session_key_after_server_restart():
    updater = _updater({"/a": _media("A"), "/b": _media("B")})

    updater.on_play(_play("/a"))
    # The server restarts while A is playing, so no "stopped" event arrives,
    # and it numbers the sessions from 1 again
    updater.on_error(Error(msg="Server closed connection"))
    updater.on_play(_play("/b"))
    updater.on_play(_play("/b", state="stopped"))

    assert _scrobbled(updater) == ["A", "B", "B"]


def test_playback_continues_after_reconnect():
    updater = _updater({"/a": _media("A")})

    updater.on_play(_play("/a"))
    updater.on_error(Error(msg="Server closed connection"))
    updater.on_play(_play("/a"))
    updater.on_play(_play("/a", state="stopped"))

    assert _scrobbled(updater) == ["A", "A", "A"]


def test_stop_finishes_scrobble_with_progress_enabled():
    updater = _updater(progress=True)
    updater.progressbar.progress = MagicMock()
    updater.set_window_title = MagicMock()
    episode = SimpleNamespace(
        _server=updater.plex.server,
        type="episode",
        ratingKey=1,
        guid="tmdb://1",
        title="A",
        grandparentTitle="Show",
        seasonEpisode="s01e01",
        year=2026,
    )
    media = SimpleNamespace(plex=PlexLibraryItem(episode, updater.plex), trakt="a", title="A")
    scrobbler = MagicMock()
    updater.scrobblers = {"a": scrobbler}

    # Retain temporary hash arguments so address reuse cannot hide an unstable key.
    with patch("plextraktsync.plex.PlexLibraryItem.hash", wraps=hash, create=True):
        updater.scrobble(media, 10, _play("/a"))
        updater.scrobble(media, 99, _play("/a", "stopped"))

    assert not updater.progressbar
    scrobbler.stop.assert_called_once_with(99)


def test_episode_and_show_with_same_id_resolve_separately():
    updater = _updater()
    updater.mf.resolve_any.side_effect = lambda item: item.type
    episode = PlexLibraryItem(SimpleNamespace(_server=updater.plex.server, type="episode", ratingKey=1, guid="tmdb://1"), updater.plex)
    show = PlexLibraryItem(SimpleNamespace(_server=updater.plex.server, type="show", ratingKey=2, guid="tmdb://1"), updater.plex)

    assert updater.mf_resolve(episode) == "episode"
    assert updater.mf_resolve(show) == "show"


def test_reload_resolves_updated_media():
    updater = _updater()
    updater.plex.server.machineIdentifier = "server"
    updater.plex.library_sections = {1: "Movies"}
    updater.mf.resolve_any.side_effect = lambda pm: SimpleNamespace(title=pm.item.title, is_episode=False)
    updater.plex.fetch_item.side_effect = [
        PlexLibraryItem(
            SimpleNamespace(_server=updater.plex.server, type="movie", ratingKey=1, librarySectionID=1, guid="tmdb://1", title=title), updater.plex
        )
        for title in ("Original", "Updated")
    ]

    assert updater.find_by_key("/a").title == "Original"
    assert updater.find_by_key("/a", reload=True).title == "Updated"


@pytest.fixture
def watching():
    updater = _updater(progress=True)
    updater.progressbar.progress = Progress()
    updater.set_window_title = MagicMock()
    updater.scrobblers = MagicMock()
    items = {}
    for key in ("A", "B"):
        plex = MagicMock(title=key)
        plex.watch_progress.side_effect = lambda offset: offset / 1000
        items[key] = SimpleNamespace(title=key, plex=plex, trakt=key)
    updater.find_by_key = items.get
    return updater


@pytest.mark.parametrize("stopped", ["1", "2"])
def test_shared_media_keeps_other_session_progress(watching, stopped):
    bar = watching.progressbar
    watching.on_play(_play("A", session="1", offset=90000))
    watching.on_play(_play("A", session="2", offset=20000))
    watching.on_play(_play("A", "paused", session="2", offset=25000))

    def rows():
        return [(task.completed, task.fields["play_state"]) for task in bar.progress.tasks]

    playing = (90, bar.ICONS["playing"])
    paused = (25, bar.ICONS["paused"])
    assert rows() == [playing, paused]
    watching.on_play(_play("A", "stopped", session=stopped))
    assert rows() == [paused if stopped == "1" else playing]


def test_reconnect_reuses_session_with_new_title(watching):
    watching.on_play(_play("A"))
    watching.on_error(Error(msg="Server closed connection"))
    assert not watching.progressbar.progress.tasks
    assert not watching.progressbar
    watching.on_play(_play("B"))
    assert [task.description for task in watching.progressbar.progress.tasks] == ["B"]


def test_error_before_playback_does_not_start_display():
    updater = _updater(progress=True)
    updater.on_error(Error(msg="Server closed connection"))
    assert "progress" not in vars(updater.progressbar)
