from __future__ import annotations

from functools import cached_property, lru_cache
from typing import TYPE_CHECKING

from plextraktsync.factory import logging
from plextraktsync.mixin.SetWindowTitle import SetWindowTitle
from plextraktsync.watch.events import (
    ActivityNotification,
    Error,
    PlaySessionStateNotification,
    ServerStarted,
    TimelineEntry,
)

if TYPE_CHECKING:
    from plextraktsync.config.Config import Config
    from plextraktsync.media.Media import Media
    from plextraktsync.media.MediaFactory import MediaFactory
    from plextraktsync.plex.PlexApi import PlexApi
    from plextraktsync.plex.PlexLibraryItem import PlexLibraryItem
    from plextraktsync.trakt.TraktApi import TraktApi


class WatchStateUpdater(SetWindowTitle):
    logger = logging.getLogger(__name__)

    def __init__(
        self,
        plex: PlexApi,
        trakt: TraktApi,
        mf: MediaFactory,
        config: Config,
    ):
        self.plex = plex
        self.trakt = trakt
        self.mf = mf
        self.config = config
        self.remove_collection = config["watch"]["remove_collection"]
        self.add_collection = config["watch"]["add_collection"]
        self.session_media = {}
        self.username_filter_value: str | None = None
        self.username_filter_resolved = False
        self.sessions_probe_warned = False

    def clamp_percent(self, percent: float) -> float:
        if percent < 0:
            return 0.0
        if percent > 100:
            return 100.0
        return percent

    @cached_property
    def username_filter_enabled(self) -> bool:
        return bool(self.config["watch"]["username_filter"])

    @cached_property
    def is_owner_session(self) -> bool:
        """Non-owner (shared-server) users authenticate via PLEX_ACCOUNT_TOKEN."""
        return not self.config["PLEX_ACCOUNT_TOKEN"]

    @cached_property
    def configured_username(self) -> str | None:
        """
        The username to filter on, taken from config instead of plex.tv.

        `plex-login` stores account.username here, or the managed user picked
        during login, which is exactly the value sessions report. Reading it
        avoids PlexApi.account, which builds a MyPlexAccount (and calls
        switchHomeUser when PLEX_OWNER_TOKEN is set) just to learn a name we
        already have locally.

        Returns None when the value cannot be trusted to match a session
        username, so the caller falls back to asking plex.tv:

        - unset, e.g. credentials supplied purely via tokens
        - an e-mail address: `plex-login` prompts for "username or e-mail" and
          PLEX_USERNAME may be passed through the environment without ever
          being normalised by a login. Sessions never report an e-mail, so
          filtering on one would silently match nothing.
        """
        username = self.config["PLEX_USERNAME"]
        if not username or "@" in username:
            return None

        return username

    @property
    def username_filter(self) -> str | None:
        if not self.username_filter_enabled:
            return None

        if self.username_filter_resolved:
            return self.username_filter_value

        if self.plex.has_sessions():
            # This must be a username, not email
            self.username_filter_value = self.configured_username or self.plex.account.username
            self.username_filter_resolved = True
            if self.sessions_probe_warned:
                self.logger.info("Sessions access recovered, username filter active")
        elif self.is_owner_session:
            # Owner token: transient failure during PMS startup — do not cache,
            # retry on the next event and skip scrobbling meanwhile (fail closed).
            # See https://github.com/Taxel/PlexTraktSync/issues/2499
            if not self.sessions_probe_warned:
                self.logger.error("No permission to access sessions, will retry (skipping events until accessible)")
                self.sessions_probe_warned = True
        else:
            # Non-owner tokens can't access sessions by design; run unfiltered
            # (safe because their event stream only carries their own sessions)
            self.logger.warning("No permission to access sessions, disabling username filter")
            self.username_filter_resolved = True

        return self.username_filter_value

    @cached_property
    def ignore_clients(self):
        return self.config["watch"]["ignore_clients"] or []

    @cached_property
    def progressbar(self):
        if not self.config["watch"]["media_progressbar"]:
            return None

        from plextraktsync.watch.ProgressBar import ProgressBar

        return ProgressBar()

    @cached_property
    def sessions(self):
        if not self.username_filter_enabled:
            return None

        from plextraktsync.plex.SessionCollection import SessionCollection

        return SessionCollection(self.plex)

    @cached_property
    def scrobblers(self):
        from plextraktsync.trakt.ScrobblerCollection import ScrobblerCollection

        return ScrobblerCollection(self.trakt)

    @lru_cache(maxsize=2)
    def fetch_item(self, key: str):
        return self.plex.fetch_item(key)

    @lru_cache(maxsize=2)
    def mf_resolve(self, pm: PlexLibraryItem):
        return self.mf.resolve_any(pm)

    def find_by_key(self, key: str, reload=False):
        if reload:
            self.fetch_item.cache_clear()
            self.mf_resolve.cache_clear()

        pm: PlexLibraryItem = self.fetch_item(key)
        if not pm:
            return None

        # Skip unwanted kind
        if pm.type not in ["episode", "movie"]:
            return None

        # Skip excluded libraries
        if pm.library is None:
            return None

        m = self.mf_resolve(pm)
        if not m:
            return None

        # setup show property for trakt watched status
        if m.is_episode:
            ps = self.fetch_item(m.plex.item.grandparentRatingKey)
            ms = self.mf_resolve(ps)
            m.show = ms

        return m

    @property
    def server(self):
        return self.plex.server

    def on_start(self, event: ServerStarted):
        self.logger.info(f"Server connected: {event.server.friendlyName} ({event.server.version})")
        self.reset_title()

    def reset_title(self):
        self.set_window_title(f"watch: {self.server.friendlyName} ({self.server.version})")

    def on_error(self, error: Error):
        self.logger.error(error.msg)
        self.scrobblers.clear()
        # Plex reuses session keys after a restart
        self.session_media.clear()
        if self.sessions is not None:
            self.sessions.clear()
        if self.progressbar is not None:
            self.progressbar.clear()

    def on_activity(self, activity: ActivityNotification):
        # Skip Show ands Seasons view
        if activity.key.endswith("/children"):
            return
        m = self.find_by_key(activity.key, reload=True)
        if not m:
            return
        self.logger.info(f"on_activity: {m}: Collected: {m.is_collected}, Watched: [Plex: {m.watched_on_plex}, Trakt: {m.watched_on_trakt}]")

        if self.add_collection and not m.is_collected:
            self.logger.info(f"on_activity: Add {activity.key} to collection: {m}")
            m.add_to_collection()

    def on_delete(self, event: TimelineEntry):
        self.logger.info(f"on_delete: Deleted on Plex: {event.item_id}: {event.title}")

        m = self.find_by_key(event.item_id)
        if not m:
            self.logger.error(f"on_delete: Not found: {event.item_id}")
            return

        if self.remove_collection:
            m.remove_from_collection()
            self.logger.info(f"on_delete: Removed {event.item_id} from Collection: {m}")

    def on_play(self, event: PlaySessionStateNotification):
        # If we already have a bound media for this session, the user was
        # already validated on the initial "playing" event — skip
        # can_scrobble() which would fail for "stopped" events because
        # the Plex session is already gone by the time we query it.
        bound = self.session_media.get(event.session_key)

        if bound is None and not self.can_scrobble(event):
            self.logger.debug(f"on_play: Rejected event {event}")
            return

        m = self.find_by_key(event.key)
        if not m:
            self.logger.debug(f"on_play: Not found: {event.key}")
            return

        if event.state == "playing":
            if bound is None:
                self.session_media[event.session_key] = m
            else:
                # Ignore spurious "playing" for wrong media
                m = bound

        else:
            # paused / stopped must use bound media
            if bound is None:
                self.logger.debug(
                    "on_play: %s for unknown session %s",
                    event.state,
                    event.session_key,
                )
                return
            m = bound

        movie = m.plex.item
        raw_percent = m.plex.watch_progress(event.view_offset)
        percent = self.clamp_percent(raw_percent)

        if percent != raw_percent:
            self.logger.debug(
                f"on_play: Invalid percent for {m}: raw {raw_percent:.3F}% clamped {percent:.3F}%",
            )

        self.logger.info(f"on_play: {movie}: {percent:.3F}%, State: {event.state}, Played: {movie.isPlayed}, LastViewed: {movie.lastViewedAt}")
        scrobbled = self.scrobble(m, percent, event)

        if event.state == "stopped":
            self.session_media.pop(event.session_key, None)

        self.logger.debug(f"Scrobbled: {scrobbled}")

    def can_scrobble(self, event: PlaySessionStateNotification):
        if self.ignore_clients:
            if event.client_identifier in self.ignore_clients:
                return False

        if not self.username_filter_enabled:
            return True

        username = self.username_filter
        if username is None:
            # Non-owner: _username_filter_resolved is True → scrobble (safe)
            # Owner: _username_filter_resolved is False → skip (fail closed)
            return self.username_filter_resolved

        return self.sessions[event.session_key] == username

    def scrobble(self, m: Media, percent: float, event: PlaySessionStateNotification):
        tm = m.trakt
        state = event.state

        if state == "playing":
            if self.progressbar is not None:
                self.progressbar.play(event.session_key, m.plex.title, percent)
            self.set_window_title(f"Watching {m.title}")

            return self.scrobblers[tm].update(percent)

        if state == "paused":
            if self.progressbar is not None:
                self.progressbar.pause(event.session_key, m.plex.title, percent)
            self.reset_title()

            return self.scrobblers[tm].pause(percent)

        if state == "stopped":
            if self.progressbar is not None:
                self.progressbar.stop(event.session_key)
            self.reset_title()

            value = self.scrobblers[tm].stop(percent)
            del self.scrobblers[tm]
            if self.sessions is not None:
                del self.sessions[event.session_key]
            return value
