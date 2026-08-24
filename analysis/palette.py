"""Color constants for matplotlib figures (light/paper surface only).

Values come from the repo's dataviz skill reference palette
(`references/palette.md`): an ordering of 8 categorical hues validated for
colorblind-safe adjacent contrast, plus a blue sequential ramp for ordinal/
magnitude data and a fixed good/warning/serious/critical status set.
"""

from __future__ import annotations

from .task_meta import DIFFICULTY_ORDER  # single source of truth, re-exported for convenience

# Categorical, in fixed validated order -- always slice from the front, never reorder.
CATEGORICAL = [
    "#2a78d6",  # 1 blue
    "#008300",  # 2 green
    "#e87ba4",  # 3 magenta
    "#eda100",  # 4 yellow
    "#1baf7a",  # 5 aqua
    "#eb6834",  # 6 orange
    "#4a3aa7",  # 7 violet
    "#e34948",  # 8 red
]

# Blue sequential ramp, light -> dark (for ordinal data like difficulty, or magnitude).
SEQUENTIAL_BLUE = ["#cde2fb", "#9ec5f4", "#5598e7", "#2a78d6", "#1c5cab", "#0d366b"]

STATUS = {
    "good": "#0ca30c",
    "warning": "#fab219",
    "serious": "#ec835a",
    "critical": "#d03b3b",
}

# Chart chrome (light surface only -- these figures are for a written report/paper).
SURFACE = "#fcfcfb"
INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
INK_MUTED = "#898781"
GRIDLINE = "#e1e0d9"
BASELINE = "#c3c2b7"

DIFFICULTY_COLORS = dict(zip(DIFFICULTY_ORDER, [SEQUENTIAL_BLUE[1], SEQUENTIAL_BLUE[3], SEQUENTIAL_BLUE[5]]))


def categorical_colors(labels: list[str]) -> dict[str, str]:
    """Map labels to categorical colors, cycling with 'Other' fold-in past 8."""
    colors: dict[str, str] = {}
    for i, label in enumerate(labels):
        colors[label] = CATEGORICAL[i] if i < len(CATEGORICAL) else INK_MUTED
    return colors
