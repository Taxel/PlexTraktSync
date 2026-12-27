#!/usr/bin/env python3 -m pytest
from __future__ import annotations

from unittest.mock import patch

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


def test_matching_items_remain_interchangeable_as_dict_keys():
    item = PlexLibraryItem(make(guid="plex://show/1", guids=[make(id="tmdb://1"), make(id="tvdb://2")], type="show"))
    match = PlexLibraryItem(make(guid="tvdb://2", type="show"))

    # Keep hash arguments alive so Python cannot recycle a temporary object's address.
    with patch("plextraktsync.plex.PlexLibraryItem.hash", wraps=hash, create=True):
        tasks = {item: 1}
        assert tasks[item] == 1
        assert tasks.pop(match) == 1
