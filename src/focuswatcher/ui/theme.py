"""Impeccable design tokens and Qt stylesheet builder for FocusWatcher."""

from __future__ import annotations

BG_CANVAS = "#0D110F"
BG_SURFACE = "#131916"
BG_ELEVATED = "#1A221E"
BG_HOVER = "#212B26"

BORDER_HAIRLINE = "#242F29"
BORDER_STRONG = "#33433B"

TEXT_PRIMARY = "#EDF2EF"
TEXT_SECONDARY = "#9AA8A0"
TEXT_MUTED = "#6E7E75"

ACCENT_EMERALD = "#34D399"
ACCENT_EMERALD_FILL = "#10B981"
ACCENT_EMERALD_HOVER = "#34D399"
TEXT_ON_ACCENT = "#042419"

ACCENT_AMBER = "#FBBF24"
AMBER_SURFACE = "#211B0F"
AMBER_BORDER = "#4D3B16"
AMBER_TEXT = "#FDE68A"

ACCENT_DANGER = "#F87171"
DANGER_SURFACE = "#241415"
DANGER_HOVER = "#32181A"
DANGER_BORDER = "#562628"
DANGER_TEXT = "#FECACA"

ACCENT_INFO = "#7DD3FC"
SLATE_MOSS = "#6E7E75"

FONT_UI = "'Segoe UI Variable Text', 'Segoe UI', sans-serif"
FONT_MONO = "'Cascadia Mono', 'Consolas', monospace"


def build_stylesheet() -> str:
    """Return the calibrated Impeccable QSS for the main desktop window."""
    return f"""
    QMainWindow, QWidget#RootWidget {{
        background-color: {BG_CANVAS};
        color: {TEXT_PRIMARY};
        font-family: {FONT_UI};
        font-size: 13.5px;
    }}
    QScrollArea, QScrollArea > QWidget > QWidget {{
        background-color: transparent;
        border: none;
    }}
    QFrame#HairlineDivider {{
        background-color: {BORDER_HAIRLINE};
        max-height: 1px;
        min-height: 1px;
        border: none;
    }}
    QFrame#VerticalDivider {{
        background-color: {BORDER_HAIRLINE};
        max-width: 1px;
        min-width: 1px;
        border: none;
    }}
    QFrame#SegmentedSwitch {{
        background-color: {BG_SURFACE};
        border: 1px solid {BORDER_HAIRLINE};
        border-radius: 10px;
    }}
    QPushButton.NavSegment {{
        background-color: transparent;
        color: {TEXT_SECONDARY};
        border: none;
        border-radius: 7px;
        padding: 6px 16px;
        font-size: 13px;
        font-weight: 600;
        min-height: 24px;
    }}
    QPushButton.NavSegment:hover {{
        color: {TEXT_PRIMARY};
        background-color: {BG_ELEVATED};
    }}
    QPushButton.NavSegment:checked {{
        background-color: {BG_HOVER};
        color: {ACCENT_EMERALD};
        border: 1px solid {BORDER_STRONG};
    }}
    QFrame.SurfacePanel {{
        background-color: {BG_SURFACE};
        border: 1px solid {BORDER_HAIRLINE};
        border-radius: 12px;
    }}
    QLabel.Overline {{
        color: {TEXT_MUTED};
        font-size: 10.5px;
        font-weight: 700;
        letter-spacing: 1px;
    }}
    QLabel.FieldLabel {{
        color: {TEXT_SECONDARY};
        font-size: 13px;
        font-weight: 500;
    }}
    QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {{
        background-color: {BG_ELEVATED};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_HAIRLINE};
        border-radius: 9px;
        padding: 7px 12px;
        min-height: 24px;
        font-size: 13.5px;
        selection-background-color: {ACCENT_EMERALD_FILL};
        selection-color: {TEXT_ON_ACCENT};
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {{
        border: 1px solid {ACCENT_EMERALD};
        background-color: {BG_SURFACE};
    }}
    QLineEdit#GoalInput {{
        font-size: 14px;
        min-height: 28px;
        padding: 8px 14px;
    }}
    QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: 26px;
        border-left: 1px solid {BORDER_HAIRLINE};
        background-color: transparent;
    }}
    QSpinBox::up-button, QSpinBox::down-button {{
        background-color: {BG_SURFACE};
        border-left: 1px solid {BORDER_HAIRLINE};
        width: 22px;
    }}
    QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
        background-color: {BG_HOVER};
    }}
    QComboBox QAbstractItemView {{
        background-color: {BG_SURFACE};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_STRONG};
        selection-background-color: {BG_HOVER};
        selection-color: {ACCENT_EMERALD};
        outline: none;
    }}
    QPushButton {{
        background-color: {BG_ELEVATED};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_HAIRLINE};
        border-radius: 9px;
        padding: 7px 14px;
        min-height: 24px;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton:hover {{
        background-color: {BG_HOVER};
        border-color: {BORDER_STRONG};
    }}
    QPushButton:disabled {{
        color: {TEXT_MUTED};
        background-color: {BG_SURFACE};
        border-color: {BORDER_HAIRLINE};
    }}
    QPushButton#PrimaryBtn {{
        background-color: {ACCENT_EMERALD_FILL};
        border: 1px solid {ACCENT_EMERALD};
        color: {TEXT_ON_ACCENT};
        min-height: 28px;
        padding: 8px 18px;
        font-weight: 700;
    }}
    QPushButton#PrimaryBtn:hover {{
        background-color: {ACCENT_EMERALD_HOVER};
    }}
    QPushButton#DangerBtn {{
        background-color: {DANGER_SURFACE};
        border: 1px solid {DANGER_BORDER};
        color: {DANGER_TEXT};
        min-height: 28px;
        padding: 8px 18px;
        font-weight: 700;
    }}
    QPushButton#DangerBtn:hover {{
        background-color: {DANGER_HOVER};
        border-color: {ACCENT_DANGER};
    }}
    QPushButton#GhostBtn {{
        background-color: transparent;
        border: 1px solid transparent;
        color: {TEXT_SECONDARY};
        padding: 5px 10px;
        font-size: 12px;
    }}
    QPushButton#GhostBtn:hover {{
        background-color: {BG_ELEVATED};
        border-color: {BORDER_HAIRLINE};
        color: {TEXT_PRIMARY};
    }}
    QCheckBox {{
        color: {TEXT_PRIMARY};
        spacing: 8px;
        font-size: 13.5px;
    }}
    QCheckBox::indicator {{
        width: 18px;
        height: 18px;
        border-radius: 5px;
        border: 1px solid {BORDER_STRONG};
        background-color: {BG_ELEVATED};
    }}
    QCheckBox::indicator:checked {{
        background-color: {ACCENT_EMERALD_FILL};
        border-color: {ACCENT_EMERALD};
    }}
    QSlider::groove:horizontal {{
        height: 6px;
        background-color: {BG_ELEVATED};
        border: 1px solid {BORDER_HAIRLINE};
        border-radius: 3px;
    }}
    QSlider::sub-page:horizontal {{
        background-color: {ACCENT_EMERALD_FILL};
        border-radius: 3px;
    }}
    QSlider::handle:horizontal {{
        background-color: {TEXT_PRIMARY};
        border: 2px solid {ACCENT_EMERALD};
        width: 16px;
        height: 16px;
        margin: -6px 0;
        border-radius: 9px;
    }}
    QSlider::handle:horizontal:hover {{
        background-color: {ACCENT_EMERALD};
    }}
    QListWidget {{
        background-color: {BG_SURFACE};
        border: 1px solid {BORDER_HAIRLINE};
        border-radius: 12px;
        padding: 6px;
        outline: none;
    }}
    QListWidget::item {{
        padding: 7px 10px;
        border-radius: 7px;
        color: {TEXT_PRIMARY};
    }}
    QListWidget::item:hover {{
        background-color: {BG_ELEVATED};
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 4px 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {BORDER_STRONG};
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: transparent;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 8px;
        margin: 2px 4px;
    }}
    QScrollBar::handle:horizontal {{
        background: {BORDER_STRONG};
        border-radius: 4px;
        min-width: 28px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
        background: transparent;
    }}
    QToolTip {{
        background-color: {BG_ELEVATED};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_STRONG};
        border-radius: 6px;
        padding: 4px 8px;
        font-family: {FONT_UI};
        font-size: 12px;
    }}
    QListView {{
        background-color: {BG_SURFACE};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_STRONG};
        border-radius: 8px;
        padding: 4px;
        outline: none;
    }}
    QListView::item {{
        padding: 6px 10px;
        border-radius: 6px;
    }}
    QListView::item:selected, QListView::item:hover {{
        background-color: {BG_HOVER};
        color: {ACCENT_EMERALD};
    }}
    """
