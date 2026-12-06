from __future__ import annotations

from functools import partial

from rich.text import Text


def _styled(text: str, style: str) -> Text:
    return Text(str(text), style=style)


title = partial(_styled, style="yellow")
prompt = partial(_styled, style="yellow")
success = partial(_styled, style="green")
error = partial(_styled, style="red")
comment = partial(_styled, style="bright_cyan")
disabled = partial(_styled, style="blue")
highlight = partial(_styled, style="bright_white")
