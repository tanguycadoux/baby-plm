"""Sizes and colors of the node editor."""

from PySide6.QtGui import QColor

NODE_WIDTH = 180.0
NODE_HEIGHT = 64.0
NODE_RADIUS = 8.0
NODE_PADDING = 10.0

GRID_COLUMNS = 5
GRID_SPACING_X = NODE_WIDTH + 60.0
GRID_SPACING_Y = NODE_HEIGHT + 60.0

LAYOUT_COLUMN_GAP = 80.0
"""Gap between the layers of the automatic layout, left room for the arrows."""
LAYOUT_ROW_GAP = 40.0
"""Gap between the items stacked in a layer of the automatic layout."""

ARROW_SIZE = 10.0
EDGE_WIDTH = 1.5
EDGE_SELECTED_WIDTH = 3.0
EDGE_MAIN_WIDTH = 3.0
"""Width of a main link of the automatic layout."""
PORT_LINK_WIDTH = 1.0
"""Width of the dashed links deduced between a group's ports and its children."""
EDGE_HIT_WIDTH = 12.0
"""Width of the band around an arrow where a click selects it."""

PORT_RADIUS = 5.0
PORT_HIT_RADIUS = 9.0
"""Radius of the disc where a press starts a link, larger than the drawn port."""

NODE_FILL = QColor("#ffffff")
NODE_BORDER = QColor("#5f6b7a")
NODE_BORDER_SELECTED = QColor("#2f6fde")
TEXT_PRIMARY = QColor("#1f2933")
TEXT_SECONDARY = QColor("#6b7785")
EDGE_COLOR = QColor("#5f6b7a")
EDGE_SELECTED = QColor("#2f6fde")
PORT_LINK_COLOR = QColor("#8a96a3")
PORT_FILL = QColor("#ffffff")
PORT_HOVER_FILL = QColor("#2f6fde")
LINK_PREVIEW = QColor("#5f6b7a")
LINK_VALID = QColor("#2e9d4f")
LINK_INVALID = QColor("#d64545")
LINK_HIGHLIGHT_WIDTH = 3.0
WARNING_BORDER = QColor("#e08a00")
"""Border of an item concerned by a validation warning (cycle, isolated)."""
WARNING_BORDER_WIDTH = 2.5
SCENE_BACKGROUND = QColor("#f4f5f7")

FRAME_PADDING = 16.0
FRAME_TITLE_HEIGHT = 28.0
FRAME_RADIUS = 10.0
FRAME_FILL = QColor(47, 111, 222, 18)
FRAME_TITLE_FILL = QColor(47, 111, 222, 36)
FRAME_BORDER = QColor("#8c9bb0")

COVER_MARGIN = 8.0
NODE_COVER_SIZE = NODE_HEIGHT - 2 * COVER_MARGIN
"""Side of the square where a node shows the first image of its operation."""
FRAME_COVER_SIZE = FRAME_TITLE_HEIGHT - 8.0
COVER_BORDER = QColor("#c3cad4")
COVER_BACKGROUND = QColor("#eef0f3")

TOGGLE_SIZE = 16.0
TOGGLE_MARGIN = 6.0
BADGE_FILL = QColor("#e3eaf7")
STACK_OFFSET = 4.0
