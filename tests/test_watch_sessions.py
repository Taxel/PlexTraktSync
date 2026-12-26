#!/usr/bin/env python3 -m pytest
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from plextraktsync.watch.events import Error, PlaySessionStateNotification
from plextraktsync.watch.WatchStateUpdater import WatchStateUpdater


def _updater(media):
    config = {
        "watch": {
            "add_collection": False,
            "remove_collection": False,
            "ignore_clients": [],
            "media_progressbar": False,
            "username_filter": False,
        }
    }
    updater = WatchStateUpdater(plex=MagicMock(), trakt=MagicMock(), mf=MagicMock(), config=config)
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
