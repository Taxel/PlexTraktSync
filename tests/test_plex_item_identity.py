from __future__ import annotations

from types import SimpleNamespace

import pytest

from plextraktsync.plex.PlexLibraryItem import PlexLibraryItem


def movie(server, key, *guids):
    item = SimpleNamespace(
        _server=SimpleNamespace(machineIdentifier=server),
        type="movie",
        ratingKey=key,
        guid="plex://movie/1",
        guids=[SimpleNamespace(id=g) for g in guids],
    )
    return PlexLibraryItem(item)


def test_refetched_entry_reuses_dictionary_key_without_guids():
    original = movie("a", 1, "tmdb://1")
    refreshed = movie("a", 1)

    assert refreshed == refreshed
    assert original == refreshed
    assert {original: "playing"}[refreshed] == "playing"
    assert not original.matches(refreshed)


@pytest.mark.parametrize(("server", "key"), [("b", 1), ("a", 2)])
def test_matching_movies_have_distinct_keys(server, key):
    original = movie("a", 1, "tmdb://1")
    other = movie(server, key, "tmdb://1")

    assert original.matches(other)
    assert original != other
    assert len({original, other}) == 2


def test_entry_identity_survives_metadata_refresh():
    item = movie("a", 1, "tmdb://1")
    entries = {item}
    item.item.guids = []
    assert item in entries
