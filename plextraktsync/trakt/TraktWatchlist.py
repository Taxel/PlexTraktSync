from __future__ import annotations

from functools import cached_property
from typing import TYPE_CHECKING

from plextraktsync.decorators.flatten import flatten_dict

if TYPE_CHECKING:
    from plextraktsync.media.Media import Media
    from plextraktsync.trakt.types import TraktMedia


class TraktWatchList:
    def __init__(self, watchlist: list[TraktMedia]):
        self.watchlist = watchlist

    def __iter__(self):
        return iter(self.watchlist)

    def __len__(self):
        return len(self.watchlist)

    def __contains__(self, m: Media):
        return (m.media_type, m.trakt_id) in self.idmap

    def __delitem__(self, m: Media):
        for i in (i for i, tm in enumerate(self.watchlist) if (tm.media_type, tm.trakt) == (m.media_type, m.trakt_id)):
            del self.watchlist[i]

        del self.idmap[m.media_type, m.trakt_id]

    @cached_property
    @flatten_dict
    def idmap(self) -> dict[tuple[str, int], None]:
        """
        Return a map of (media_type, trakt_id) of Trakt Watchlist items.
        Trakt numbers movies and shows separately, so the id alone is not unique.
        We use dict() rather than set() to be able to remove items from it.
        """
        for tm in self.watchlist:
            yield (tm.media_type, tm.trakt), None
