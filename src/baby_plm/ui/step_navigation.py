"""Keyboard and mouse navigation shared by the presentation modes.

Keyboard: arrows, Space, Page Up / Down to move, Home / End for the
first and last steps, Escape to leave. Mouse: left click or wheel down
for the next step, right click or wheel up for the previous one.
"""

from typing import Protocol

from PySide6.QtCore import Qt

Key = Qt.Key
NEXT_KEYS = frozenset({Key.Key_Right, Key.Key_Down, Key.Key_Space, Key.Key_PageDown})
PREVIOUS_KEYS = frozenset({Key.Key_Left, Key.Key_Up, Key.Key_Backspace, Key.Key_PageUp})


class StepNavigator(Protocol):
    """A presentation moving through its steps."""

    def next_step(self) -> None: ...

    def previous_step(self) -> None: ...

    def first_step(self) -> None: ...

    def last_step(self) -> None: ...

    def close(self) -> bool: ...


def navigate_by_key(navigator: StepNavigator, key: int) -> bool:
    """Act on a key press; return whether the key is a navigation key."""
    key = Key(key)
    if key in NEXT_KEYS:
        navigator.next_step()
    elif key in PREVIOUS_KEYS:
        navigator.previous_step()
    elif key == Key.Key_Home:
        navigator.first_step()
    elif key == Key.Key_End:
        navigator.last_step()
    elif key == Key.Key_Escape:
        navigator.close()
    else:
        return False
    return True


def navigate_by_button(navigator: StepNavigator, button: Qt.MouseButton) -> bool:
    """Act on a mouse press; return whether the button moves through the steps."""
    if button == Qt.MouseButton.LeftButton:
        navigator.next_step()
    elif button == Qt.MouseButton.RightButton:
        navigator.previous_step()
    else:
        return False
    return True


def navigate_by_wheel(navigator: StepNavigator, delta: int) -> None:
    """Wheel down for the next step, wheel up for the previous one."""
    if delta < 0:
        navigator.next_step()
    elif delta > 0:
        navigator.previous_step()
