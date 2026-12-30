from __future__ import annotations

import datetime
from functools import cached_property
from typing import TYPE_CHECKING

from trakt.utils import timestamp

from plextraktsync.decorators.retry import retry
from plextraktsync.factory import factory
from plextraktsync.plex.guid.PlexGuid import PlexGuid
from plextraktsync.rich.RichMarkup import RichMarkup
from plextraktsync.util.Rating import Rating

if TYPE_CHECKING:
    from plexapi.media import Marker, MediaPart

    from plextraktsync.plex.PlexApi import PlexApi
    from plextraktsync.plex.types import PlexMedia


class PlexLibraryItem(RichMarkup):
    def __init__(self, item: PlexMedia, plex: PlexApi = None):
        self.item = item
        self.plex = plex
        self._show = None

    @property
    def key(self):
        return self.item.ratingKey

    @property
    def is_legacy_agent(self):
        return not self.item.guid.startswith("plex://")

    @cached_property
    def section_id(self):
        # Use __dict__ access to prevent reloads:
        # https://github.com/pkkid/python-plexapi/pull/1093
        section_id = self.item.__dict__["librarySectionID"]
        # For some odd reason (or bug) section id is NaN.
        # Treat it as None instead
        # This is same as math.isnan(section_id)
        if section_id != section_id:
            return None
        return section_id

    @cached_property
    def is_discover(self):
        return self.section_id is None

    @property
    def web_url(self):
        return self.plex.media_url(self)

    @property
    def discover_url(self):
        if not self.is_discover and not self.is_legacy_agent:
            return self.plex.media_url(self, discover=True)

        return None

    @retry()
    def get_guids(self):
        return self.item.guids

    def matches(self, other: PlexLibraryItem) -> bool:
        """Match media across libraries by a shared GUID within the same media type."""
        return self.type == other.type and any(guid in other.guids for guid in self.guids)

    def __eq__(self, other: PlexLibraryItem):
        """
        Compare with other PlexLibraryItem.
        Items are equal if one of their guids matches
        """
        if other is None:
            return False
        for guid in self.guids:
            for other_guid in other.guids:
                if guid == other_guid:
                    return True
        return False

    def __hash__(self):
        return hash((guid.provider, guid.id) for guid in self.guids)

    @cached_property
    def guids(self):
        # return early if legacy agent
        # accessing .guids for legacy agent
        # will make another round-trip to plex server
        # and the result is always empty.
        if self.is_legacy_agent:
            return [PlexGuid(self.item.guid, self.type, self)]

        guids = [PlexGuid(guid.id, self.type, self) for guid in self.get_guids()]

        # take guid in this order:
        # - tmdb, tvdb, then imdb
        # https://github.com/Taxel/PlexTraktSync/issues/313#issuecomment-838447631
        sort_order = {
            "tmdb": 1,
            "tvdb": 2,
            "imdb": 3,
            "local": 100,
            "mbid": 1000,
        }
        ordered = sorted(guids, key=lambda guid: sort_order.get(guid.provider, 10))
        return ordered

    @cached_property
    def duration(self):
        if self.item.duration is None:
            return None

        hours, remainder = divmod(self.item.duration / 1000, 3600)
        minutes, seconds = divmod(remainder, 60)

        return f"{int(hours):02}:{int(minutes):02}:{int(seconds):02}"

    @cached_property
    def has_media(self):
        return self.type in ["movie", "episode"]

    @cached_property
    def media_type(self):
        return f"{self.type}s"

    @cached_property
    def type(self):
        return self.item.type

    @cached_property
    def library(self):
        if not self.plex:
            raise RuntimeError("Need plex property to retrieve library")

        if self.is_discover:
            return None

        if self.section_id not in self.plex.library_sections:
            return None

        return self.plex.library_sections[self.section_id]

    @cached_property
    def edition_title(self):
        if self.type == "movie":
            # Use __dict__ access to prevent reloads
            return self.item.__dict__.get("editionTitle")
        return None

    @cached_property
    def year(self):
        if self.type == "artist":
            return None

        return self.item.__dict__.get("year")

    @cached_property
    def title(self):
        value = self.item.title
        if self.type == "movie" and self.edition_title:
            value = f"{value} ({self.edition_title})"

        if self.type == "episode":
            value = f"{self.item.grandparentTitle}/{self.item.seasonEpisode}/{value}"

        if self.year:
            value = f"{value} ({self.year})"

        return value

    def rating(self):
        if not self.is_discover and self.plex is not None:
            return self.plex.ratings.get(self)

        return Rating.create(self.item.userRating, self.item.lastRatedAt)

    @property
    def seen_date(self):
        return self.date_value(self.item.lastViewedAt)

    @property
    def is_watched(self):
        return self.item.isPlayed

    @property
    def collected_at(self):
        return self.date_value(self.item.addedAt)

    @property
    def markers(self) -> list[Marker]:
        try:
            return self.item.markers
        except AttributeError:
            # If not enough access to server, the markers attribute is missing
            return []

    @property
    def parts(self) -> list[MediaPart]:
        for media in self.item.media:
            yield from media.parts

    @property
    def audio_streams(self):
        return self.item.audioStreams()

    @property
    def video_streams(self):
        return self.item.videoStreams()

    @property
    def subtitle_streams(self):
        return self.item.subtitleStreams()

    @property
    def audio_channels(self):
        """
        Set to 1.0, 2.0, 2.1, 3.0, 3.1, 4.1, 5.1, 6.1, 7.1, 9.1, or 10.1
        """
        if self.is_discover:
            return None

        try:
            media = self.item.media[0]
            channels = media.audioChannels
            assert channels is not None
        except (AttributeError, IndexError, TypeError, AssertionError):
            return None

        if channels < 3:
            return f"{channels:.01f}"

        return f"{channels - 0.9:.01f}"

    @property
    def audio_codec(self):
        if self.is_discover:
            return None

        try:
            media = self.item.media[0]
            codec = media.audioCodec
            assert codec is not None
        except (AttributeError, IndexError, TypeError, AssertionError):
            return None

        return factory.plex_audio_codec.match(codec)

    @property
    def resolution(self):
        """
        Set to uhd_4k, hd_1080p, hd_1080i, hd_720p, sd_480p, sd_480i, sd_576p, or sd_576i.
        """
        if self.is_discover:
            return None
        try:
            stream = self.video_streams[0]
            title = stream.displayTitle.split(" ")[0]
        except (IndexError, AttributeError):
            title = None

        variants = {
            "1080p": "hd_1080p",
            "720p": "hd_720p",
        }

        if title in variants:
            return variants[title]

        try:
            media = self.item.media[0]
            width = media.width
            assert width is not None
        except (AttributeError, IndexError, TypeError, AssertionError):
            return None
        # 4k
        if width >= 3840:
            return "uhd_4k"

        # 1080
        if width >= 1920:
            return "hd_1080p"

        # 720
        if width >= 1280:
            return "hd_720p"

        # 576
        if width >= 768:
            return "sd_576p"

        # 480
        return "sd_480p"

    @property
    def hdr(self):
        """
        Set to dolby_vision, hdr10, hdr10_plus, or hlg
        """
        if self.is_discover:
            return None

        try:
            stream = self.video_streams[0]
            colorTrc = stream.colorTrc
        except (AttributeError, IndexError, TypeError):
            return None

        if colorTrc == "smpte2084":
            return "hdr10"
        elif colorTrc == "arib-std-b67":
            return "hlg"

        try:
            dovi = stream.DOVIPresent
        except AttributeError:
            return None

        if dovi:
            return "dolby_vision"

        return None

    def watch_progress(self, view_offset):
        percent = view_offset / self.item.duration * 100
        return percent

    def progress_millis(self, percentage: float):
        """
        Get Movie progress from percentage to milliseconds
        """
        return int((percentage / 100) * self.item.duration)

    def episodes(self):
        for ep in self._get_episodes():
            yield PlexLibraryItem(ep, plex=self.plex)

    @retry()
    def _get_episodes(self):
        filters = {"show.id": self.show_id}
        if self.type == "season":
            filters["season.index"] = self.season_number

        return self.library.search(libtype="episode", filters=filters)

    @cached_property
    def season_number(self):
        return self.item.seasonNumber

    @cached_property
    def episode_number(self):
        return self.item.index

    @property
    def show_id(self):
        if self.type == "show":
            return self.item.ratingKey
        if self.type == "season":
            return self.item.parentRatingKey
        if self.type == "episode":
            return self.item.grandparentRatingKey
        raise RuntimeError(f"show_id: Unsupported media type: {self.type} for '{self.title}'")

    @property
    def show(self):
        if self._show is None:
            self._show = self.plex.fetch_item(self.show_id)

        return self._show

    @show.setter
    def show(self, show):
        if self.type != "episode":
            raise RuntimeError(f"Set show: Media type is not episode: {self.type} for '{self.title}'")

        self._show = show

    @staticmethod
    def date_value(date) -> datetime.datetime | None:
        if not date:
            return None
        try:
            return date.astimezone(datetime.UTC)
        except OSError:
            # python on Windows cannot find tz for pre-epoch dates
            # https://github.com/python/cpython/issues/80940
            return date

    @property
    def title_link(self):
        if self.plex:
            link = self.plex.media_url(self)

            return self.markup_link(link, self.title)

        return self.markup_title(self.title)

    def __repr__(self):
        try:
            guid = self.guids[0]
        except IndexError:
            return f"<{self.item}>"

        plex = str(self.item).strip("<>")

        # assemble ourselves to handle online sources nan issue
        # https://github.com/pkkid/python-plexapi/issues/1072
        if not isinstance(self.item.ratingKey, int):
            parts = plex.split(":")
            parts[1] = self.item.guid.rsplit("/", 1)[-1]
            plex = ":".join(parts)

        return f"<{guid.provider}:{guid.id}:{plex}>"

    def to_json(self):
        collected_at = None if not self.collected_at else timestamp(self.collected_at)
        metadata = {
            "collected_at": collected_at,
            "media_type": "digital",
            "resolution": self.resolution,
            "hdr": self.hdr,
            "audio": self.audio_codec,
            "audio_channels": self.audio_channels,
        }

        return {k: v for k, v in metadata.items() if v is not None}
