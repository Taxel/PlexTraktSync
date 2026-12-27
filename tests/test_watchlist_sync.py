#!/usr/bin/env python3 -m pytest
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from plextraktsync.plex.PlexWatchList import PlexWatchList
from plextraktsync.sync.WatchListPlugin import WatchListPlugin
from plextraktsync.trakt.TraktWatchlist import TraktWatchList


class MediaStub:
    def __init__(self, media_type: str, trakt_id: int):
        self.media_type = media_type
        self.trakt_id = trakt_id
        self.trakt = SimpleNamespace(media_type=media_type, trakt=trakt_id)
        self.title_link = f"{media_type}:{trakt_id}"
        self.plex = SimpleNamespace(item=SimpleNamespace(guid=f"plex://{self.title_link}"))
        self.changes = []

    def add_to_plex_watchlist(self):
        self.changes.append("add to plex")

    def add_to_trakt_watchlist(self):
        self.changes.append("add to trakt")

    def remove_from_plex_watchlist(self):
        self.changes.append("remove from plex")

    def remove_from_trakt_watchlist(self):
        self.changes.append("remove from trakt")


class WalkerStub:
    def __init__(self, media: list[MediaStub]):
        self.media = media

    async def media_from_plexlist(self, items):
        guids = [item.guid for item in items]
        for m in self.media:
            if m.plex.item.guid in guids:
                yield m

    async def media_from_traktlist(self, items):
        for tm in list(items):
            yield next(m for m in self.media if m.trakt is tm)


def sync(on_plex: list[MediaStub], on_trakt: list[MediaStub], update_plex=True, update_trakt=True):
    config = SimpleNamespace(update_plex_wl=update_plex, update_trakt_wl=update_trakt)
    plugin = WatchListPlugin(config, plex=None, trakt=None)
    plugin.plex_wl = PlexWatchList([m.plex.item for m in on_plex])
    plugin.trakt_wl = TraktWatchList([m.trakt for m in on_trakt])
    walker = WalkerStub(list(dict.fromkeys(on_plex + on_trakt)))

    asyncio.run(plugin.sync_watchlist(walker, dry_run=False))


def test_movie_and_show_with_same_trakt_id_stay_on_plex():
    movie, show = MediaStub("movies", 1), MediaStub("shows", 1)

    sync(on_plex=[movie, show], on_trakt=[movie, show], update_trakt=False)

    assert movie.changes == []
    assert show.changes == []


def test_movie_and_show_with_same_trakt_id_are_added():
    movie, show = MediaStub("movies", 1), MediaStub("shows", 1)

    sync(on_plex=[movie], on_trakt=[show])

    assert movie.changes == ["add to trakt"]
    assert show.changes == ["add to plex"]
