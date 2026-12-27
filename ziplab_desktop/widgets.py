"""Custom widgets: zoomable Huffman tree and the ratio/time trade-off chart (N2)."""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView, QSizePolicy, QWidget

from ziplab.analysis import CodeTable
from ziplab.huffman_static import HuffmanNode

from .theme import ALGO_COLORS, BORDER, GOLD, INK, MUTED, NAVY, TEAL

_LEAF_GAP = 46.0
_LEVEL_GAP = 62.0
_MIN_FIT_SCALE = 0.85  # below this the labels are too small to read
_SYMBOL_KEY = 0


class TreeView(QGraphicsView):
    """Draws a prefix-code tree. Wheel zooms, dragging pans, clicking a leaf selects it."""

    symbol_clicked = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self._edges: Dict[int, List] = {}  # symbol -> edge items from the root to its leaf
        self._leaves: Dict[int, QGraphicsEllipseItem] = {}
        self._selected: Optional[int] = None
        self._press = QPointF()
        self._root_pos: Optional[QPointF] = None

    def show_table(self, table: Optional[CodeTable]) -> None:
        scene = self.scene()
        scene.clear()
        self._edges.clear()
        self._leaves.clear()
        self._selected = None
        self.resetTransform()
        if table is None or table.root is None:
            scene.setSceneRect(QRectF())
            return
        self._draw(table, table.root)
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-40, -30, 40, 30))
        self.fit()

    def fit(self) -> None:
        """Show the whole tree when it stays readable, otherwise start at the root."""
        rect = self.scene().sceneRect()
        if rect.isEmpty():
            return
        view = self.viewport().rect()
        scale = min(view.width() / rect.width(), view.height() / rect.height(), 1.2)
        self.resetTransform()
        self.scale(max(scale, _MIN_FIT_SCALE), max(scale, _MIN_FIT_SCALE))
        if scale >= _MIN_FIT_SCALE:
            self.centerOn(rect.center())
        elif self._root_pos is not None:
            self.centerOn(self._root_pos.x(), self._root_pos.y() + view.height() / _MIN_FIT_SCALE / 2 - 30)

    def _draw(self, table: CodeTable, root: HuffmanNode) -> None:
        # Post-order layout with an explicit stack: leaves left to right, parents centered
        pos: Dict[int, QPointF] = {}
        next_x = 0.0
        stack: List[Tuple[HuffmanNode, int, bool]] = [(root, 0, False)]
        while stack:
            node, depth, done = stack.pop()
            children = [c for c in (node.left, node.right) if c is not None]
            if not children:
                pos[id(node)] = QPointF(next_x, depth * _LEVEL_GAP)
                next_x += _LEAF_GAP
            elif done:
                xs = [pos[id(c)].x() for c in children]
                x = xs[0] + _LEAF_GAP / 2 if len(xs) == 1 else sum(xs) / 2
                pos[id(node)] = QPointF(x, depth * _LEVEL_GAP)
            else:
                stack.append((node, depth, True))
                stack.extend((c, depth + 1, False) for c in reversed(children))
        self._root_pos = pos[id(root)]

        scene = self.scene()
        edge_pen = QPen(QColor("#B7B0A0"), 1.4)
        muted = QBrush(QColor(MUTED))
        path_stack: List[Tuple[HuffmanNode, List]] = [(root, [])]
        while path_stack:
            node, path = path_stack.pop()
            p = pos[id(node)]
            for bit, child in ((0, node.left), (1, node.right)):
                if child is None:
                    continue
                c = pos[id(child)]
                line = scene.addLine(p.x(), p.y(), c.x(), c.y(), edge_pen)
                line.setZValue(0)
                self._text(str(bit), (p + c) / 2 + QPointF(-8 if bit == 0 else 8, 0), muted, 8)
                path_stack.append((child, path + [line]))
            if node.symbol is None:
                self._circle(p, 13, QColor("white"), QColor(NAVY))
                self._text(_short(node.freq), p, QBrush(QColor(INK)), 7)
            else:
                leaf = self._circle(p, 16, QColor("#E6F4F1"), QColor(TEAL))
                leaf.setData(_SYMBOL_KEY, node.symbol)
                leaf.setCursor(Qt.CursorShape.PointingHandCursor)
                label = display_label(table.label_of(node.symbol))
                leaf.setToolTip(f"{label}: tần suất {node.freq:,}, độ sâu {len(path)}")
                wide = len(label) > 4
                self._text(label if not wide else str(node.symbol), p, QBrush(QColor(INK)), 8)
                self._text(_short(node.freq), p + QPointF(0, 25), muted, 7)
                self._leaves[node.symbol] = leaf
                self._edges[node.symbol] = path

    def _circle(self, center: QPointF, r: float, fill: QColor, stroke: QColor) -> QGraphicsEllipseItem:
        item = self.scene().addEllipse(center.x() - r, center.y() - r, 2 * r, 2 * r, QPen(stroke, 1.6), QBrush(fill))
        item.setZValue(1)
        return item

    def _text(self, text: str, center: QPointF, brush: QBrush, size: int) -> None:
        item = QGraphicsSimpleTextItem(text)
        font = item.font()
        font.setPointSize(size)
        item.setFont(font)
        item.setBrush(brush)
        rect = item.boundingRect()
        item.setPos(center.x() - rect.width() / 2, center.y() - rect.height() / 2)
        item.setZValue(2)
        item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.scene().addItem(item)

    def select_symbol(self, symbol: int, center: bool = True) -> None:
        for sym, on in ((self._selected, False), (symbol, True)):
            if sym is None or sym not in self._leaves:
                continue
            for line in self._edges[sym]:
                line.setPen(QPen(QColor(GOLD), 4) if on else QPen(QColor("#B7B0A0"), 1.4))
            self._leaves[sym].setBrush(QColor("#FBEFD0") if on else QColor("#E6F4F1"))
        self._selected = symbol
        if center and symbol in self._leaves:
            self.centerOn(self._leaves[symbol])

    def zoom(self, factor: float) -> None:
        if 0.03 < self.transform().m11() * factor < 6:
            self.scale(factor, factor)

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self.zoom(1.0015 ** event.angleDelta().y())

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._press = event.position()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(event)
        if (event.position() - self._press).manhattanLength() > 4:
            return  # it was a drag
        for item in self.items(event.position().toPoint()):
            symbol = item.data(_SYMBOL_KEY)
            if symbol is not None:
                self.select_symbol(symbol, center=False)
                self.symbol_clicked.emit(symbol)
                return


def display_label(label: str) -> str:
    """The "symbol for space" glyph is unreadable in most interface fonts."""
    return "cách" if label == "␠" else label


def _short(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1e6:.1f}M"
    return f"{n / 1000:.0f}k" if n >= 10_000 else str(n)


class TradeoffChart(QWidget):
    """Scatter plot of compression ratio against compression time (log scale)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(250)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._results: List[dict] = []

    def set_results(self, results: List[dict]) -> None:
        self._results = list(results)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        plot = QRectF(62, 18, self.width() - 86, self.height() - 70)
        if not self._results:
            painter.setPen(QColor(MUTED))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Biểu đồ sẽ hiện khi có kết quả so sánh")
            return

        times = [max(r["compress_ms"], 0.01) for r in self._results]
        lo = math.floor(math.log10(min(times)))
        hi = max(math.ceil(math.log10(max(times))), lo + 1)
        top = max(r["ratio"] for r in self._results) * 1.15 or 1.0

        def x_of(ms: float) -> float:
            return plot.left() + (math.log10(max(ms, 0.01)) - lo) / (hi - lo) * plot.width()

        def y_of(ratio: float) -> float:
            return plot.bottom() - ratio / top * plot.height()

        grid = QPen(QColor(BORDER), 1)
        for exp in range(lo, hi + 1):
            x = x_of(10.0**exp)
            painter.setPen(grid)
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            painter.setPen(QColor(MUTED))
            label = (f"{10 ** (exp - 3):g} s" if exp >= 3 else f"{10.0 ** exp:g} ms").replace(".", ",")
            painter.drawText(QRectF(x - 40, plot.bottom() + 5, 80, 18), Qt.AlignmentFlag.AlignHCenter, label)
        for i in range(5):
            value = top * i / 4
            painter.setPen(grid)
            painter.drawLine(QPointF(plot.left(), y_of(value)), QPointF(plot.right(), y_of(value)))
            painter.setPen(QColor(MUTED))
            painter.drawText(
                QRectF(0, y_of(value) - 9, plot.left() - 8, 18),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{value:.1f}×".replace(".", ","),
            )
        painter.drawText(
            QRectF(plot.left(), self.height() - 24, plot.width(), 20),
            Qt.AlignmentFlag.AlignHCenter,
            "Thời gian nén (thang log, càng trái càng nhanh)  ·  Trục đứng: tỷ lệ nén, càng cao càng tốt",
        )

        metrics = QFontMetricsF(painter.font())
        # Start with the points themselves, so that no label covers a point
        placed: List[QRectF] = [
            QRectF(x_of(r["compress_ms"]) - 8, y_of(r["ratio"]) - 8, 16, 16) for r in self._results
        ]
        for r in sorted(self._results, key=lambda r: r["compress_ms"]):
            center = QPointF(x_of(r["compress_ms"]), y_of(r["ratio"]))
            color = QColor(ALGO_COLORS.get(r["algo"], INK))
            text = r["algo"]
            width = metrics.horizontalAdvance(text)
            left = center.x() + 11 if center.x() + 14 + width < self.width() else center.x() - 11 - width
            # Try positions above and below until the label overlaps no earlier one
            for dy in (0, -16, 16, -32, 32, -48, 48):
                box = QRectF(left, center.y() - 8 + dy, width, 16)
                if box.top() >= 0 and box.bottom() <= plot.bottom() and not any(box.intersects(q) for q in placed):
                    break
            placed.append(box)
            if abs(box.center().y() - center.y()) > 1:
                painter.setPen(QPen(color, 1))
                painter.drawLine(center, QPointF(left if left > center.x() else left + width, box.center().y()))
            painter.setPen(QPen(color, 2.5))
            painter.setBrush(QColor("white") if r["family"] == "external" else color)
            painter.drawEllipse(center, 6, 6)
            painter.setPen(QColor(INK))
            painter.drawText(box, Qt.AlignmentFlag.AlignVCenter, text)
