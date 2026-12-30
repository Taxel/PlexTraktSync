#!/usr/bin/env python3 -m pytest
from __future__ import annotations

from plextraktsync.plex.PlexLibraryItem import PlexLibraryItem
from tests.conftest import factory, make

trakt = factory.trakt_api


def test_tv_lookup():
    m = PlexLibraryItem(
        make(
            cls="plexapi.video.Show",
            guid="plex://show/5d9c085ae98e47001eb0d74f",
            guids=[
                make(id="imdb://tt2661044"),
                make(id="tmdb://48866"),
                make(id="tvdb://268592"),
            ],
            type="show",
        )
    )

    guid = m.guids[0]

    assert guid.provider == "tmdb"
    assert guid.id == "48866"
    assert m.type == "show"


def test_tv_lookup_none():
    m = PlexLibraryItem(
        make(
            cls="plexapi.video.Show",
            guid="tv.plex.agents.none://68178",
            guids=[],
            type="show",
        )
    )

    guid = m.guids[0]

    assert guid.provider == "none"
    assert guid.id == "68178"
    assert m.type == "show"


def test_matching_items_have_distinct_identities():
    server = make(machineIdentifier="server")
    item = PlexLibraryItem(make(_server=server, ratingKey=1, guid="plex://show/1", guids=[make(id="tmdb://1"), make(id="tvdb://2")], type="show"))
    match = PlexLibraryItem(make(_server=server, ratingKey=2, guid="tvdb://2", type="show"))

    assert item.matches(match)
    assert match.matches(item)
    assert len({item, match}) == 2
    assert not item.matches(PlexLibraryItem(make(guid="tvdb://2", type="episode")))
