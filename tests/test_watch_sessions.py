#!/usr/bin/env python3 -m pytest
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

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


def _play(key, state="playing"):
    return PlaySessionStateNotification(key=key, state=state, sessionKey="1", viewOffset=1000, clientIdentifier="player")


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


def test_stopping_one_session_keeps_other_session_progress():
    from rich.progress import Progress

    updater = _updater(progress=True)
    updater.set_window_title = MagicMock()
    updater.progressbar.progress = Progress()
    plex_item = MagicMock(title="Movie")
    plex_item.watch_progress.side_effect = lambda offset: offset / 1000
    media = SimpleNamespace(title="Movie", plex=plex_item, trakt=MagicMock())
    updater.find_by_key = lambda key: media

    def send(session, state, percent):
        updater.on_play(
            PlaySessionStateNotification(
                key="/library/metadata/1",
                sessionKey=session,
                clientIdentifier=session,
                state=state,
                viewOffset=percent * 1000,
            )
        )

    with patch("plextraktsync.trakt.ScrobblerProxy.ScrobblerProxy.queue"):
        send("1", "playing", 90)
        send("2", "playing", 20)
        assert [task.completed for task in updater.progressbar.progress.tasks] == [90.0, 20.0]

        send("1", "stopped", 99)
        assert "2" in updater.session_media
        assert [task.completed for task in updater.progressbar.progress.tasks] == [20.0]

        send("2", "stopped", 99)
        assert not updater.session_media
        assert not updater.progressbar.progress.tasks
