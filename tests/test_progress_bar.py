from __future__ import annotations

from unittest.mock import MagicMock

from plextraktsync.watch.ProgressBar import ProgressBar


def test_stop_unknown_session_leaves_display_untouched():
    bar = ProgressBar()
    bar.stop("unknown")

    assert "progress" not in vars(bar)


def test_stop_removes_first_task_and_keeps_newer_playback():
    bar = ProgressBar()
    bar.progress = MagicMock()
    bar.progress.add_task.side_effect = [0, 1]
    bar.play("1", "First", 10)
    bar.play("2", "Second", 20)

    bar.stop("1")
    bar.stop("1")

    assert bar == {"2": 1}
    bar.progress.remove_task.assert_called_once_with(0)
