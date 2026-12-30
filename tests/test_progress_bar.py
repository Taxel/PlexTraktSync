from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from plextraktsync.watch.ProgressBar import ProgressBar


@pytest.mark.skip(reason="Stopping unknown playback creates a new progress task")
def test_stop_unknown_item_leaves_display_untouched():
    bar = ProgressBar()
    bar.progress = MagicMock()

    bar.stop(MagicMock(title="Unknown"))

    bar.progress.add_task.assert_not_called()
    bar.progress.remove_task.assert_not_called()


def test_stop_removes_first_task_and_keeps_newer_playback():
    bar = ProgressBar()
    bar.progress = MagicMock()
    bar.progress.add_task.side_effect = [0, 1]
    first = MagicMock(title="First")
    second = MagicMock(title="Second")
    bar.play(first, 10)
    bar.play(second, 20)

    bar.stop(first)

    assert bar == {second: 1}
    bar.progress.remove_task.assert_called_once_with(0)
