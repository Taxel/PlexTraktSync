from __future__ import annotations

from unittest.mock import MagicMock

from rich.progress import Progress

from plextraktsync.plex.PlexLibraryItem import PlexLibraryItem
from plextraktsync.watch.events import PlaySessionStateNotification
from plextraktsync.watch.ProgressBar import ProgressBar


def test_play_updates_existing_paused_session():
    bar = ProgressBar()
    bar.progress = Progress()

    bar.pause(PlaySessionStateNotification(sessionKey="1"), MagicMock(spec=PlexLibraryItem, title="First"), 10)
    (task,) = bar.progress.tasks
    assert (task.description, task.completed, task.fields["play_state"]) == ("First", 10, bar.ICONS["paused"])

    bar.play(PlaySessionStateNotification(sessionKey="1"), MagicMock(spec=PlexLibraryItem, title="Second"), 20)
    assert bar.progress.task_ids == [task.id]
    assert (task.description, task.completed, task.fields["play_state"]) == ("Second", 20, bar.ICONS["playing"])


def test_stop_unknown_session_leaves_display_untouched():
    bar = ProgressBar()
    bar.stop("unknown")

    assert "progress" not in vars(bar)


def test_stop_removes_first_task_and_keeps_newer_playback():
    bar = ProgressBar()
    bar.progress = MagicMock()
    bar.progress.add_task.side_effect = [0, 1]
    bar.play(PlaySessionStateNotification(sessionKey="1"), MagicMock(spec=PlexLibraryItem, title="First"), 10)
    bar.play(PlaySessionStateNotification(sessionKey="2"), MagicMock(spec=PlexLibraryItem, title="Second"), 20)

    bar.stop("1")
    bar.stop("1")

    assert bar == {"2": 1}
    bar.progress.remove_task.assert_called_once_with(0)
