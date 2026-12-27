"""Colors and style sheet, matching the ZipLab web demo."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

NAVY = "#0B315E"
GOLD = "#D4A74A"
TEAL = "#0E7C6B"
RED = "#B42318"
INK = "#1B2430"
MUTED = "#566173"
PAPER = "#F6F5F0"
SURFACE = "#FFFFFF"
SURFACE_ALT = "#F1EEE7"
BORDER = "#DDD8CC"

ALGO_COLORS = {
    "static": "#0B315E",
    "adaptive": "#3B6FA0",
    "lz77": "#0E7C6B",
    "arithmetic": "#B45309",
    "gzip": "#64748B",
    "zstd": "#0284C7",
    "xz": "#334155",
}

STYLE = f"""
QWidget {{ color: {INK}; }}
QMainWindow, #page {{ background: {PAPER}; }}
#header {{ background: {NAVY}; border-bottom: 3px solid {GOLD}; }}
#header QLabel {{ color: white; }}
#appTitle {{ font-size: 19px; font-weight: 700; }}
#sourceName {{ font-size: 14px; font-weight: 600; }}
#sourceInfo {{ color: #C9D6E6; }}
#header QPushButton {{ background: transparent; color: white; border: 1px solid #6F8BAC; }}
#header QPushButton:hover {{ background: #1B4678; }}
QTabWidget::pane {{ border: 0; }}
QTabBar {{ background: {SURFACE}; }}
QTabBar::tab {{ padding: 11px 20px; color: {MUTED}; border-bottom: 3px solid transparent; }}
QTabBar::tab:selected {{ color: {NAVY}; font-weight: 600; border-bottom: 3px solid {NAVY}; }}
QTabBar::tab:hover {{ color: {NAVY}; }}
#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; }}
#cardTitle {{ font-size: 14px; font-weight: 600; }}
#hint {{ color: {MUTED}; }}
#metric {{ background: {SURFACE_ALT}; border-radius: 8px; }}
#metricValue {{ font-size: 18px; font-weight: 700; color: {NAVY}; }}
#metricName {{ color: {MUTED}; }}
QPushButton {{ background: {SURFACE}; border: 1px solid #C9C3B4; border-radius: 7px; padding: 8px 14px; font-weight: 500; }}
QPushButton:hover {{ background: {SURFACE_ALT}; }}
QPushButton:focus {{ border: 2px solid {GOLD}; padding: 7px 13px; }}
QPushButton:disabled {{ color: #9AA2AE; background: #F3F2EE; border-color: #E4E0D6; }}
QPushButton#primary {{ background: {NAVY}; color: white; border-color: {NAVY}; }}
QPushButton#primary:hover {{ background: #16447A; }}
QPushButton#primary:disabled {{ background: #A9B6C6; border-color: #A9B6C6; color: white; }}
#status {{ border-radius: 7px; padding: 10px 12px; background: #EDF2F9; color: {NAVY}; }}
#status[state="ok"] {{ background: #E6F4F1; color: #0A5D50; }}
#status[state="error"] {{ background: #FCECEA; color: {RED}; }}
QTableWidget {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px; gridline-color: #EEEAE0;
    selection-background-color: #DCE7F4; selection-color: {INK}; }}
QHeaderView::section {{ background: {SURFACE_ALT}; color: {MUTED}; border: 0; border-bottom: 1px solid {BORDER};
    padding: 7px 8px; font-weight: 600; }}
QGraphicsView {{ background: #FCFCFA; border: 1px solid {BORDER}; border-radius: 6px; }}
QTableWidget::item {{ padding: 0 6px; }}
QProgressBar {{ border: 0; background: #E4E0D6; max-height: 4px; }}
QProgressBar::chunk {{ background: {GOLD}; }}
"""


def mono_font(size: int = 0) -> QFont:
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    if size:
        font.setPointSize(size)
    return font


def apply_theme(app: QApplication) -> None:
    # A fixed light palette: the style sheet would be unreadable over a dark system theme
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(PAPER))
    palette.setColor(QPalette.ColorRole.Base, QColor(SURFACE))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(SURFACE_ALT))
    palette.setColor(QPalette.ColorRole.Button, QColor(SURFACE))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(NAVY))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("white"))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        palette.setColor(role, QColor(INK))
    app.setPalette(palette)
    app.setStyleSheet(STYLE)
