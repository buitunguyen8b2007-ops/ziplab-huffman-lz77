"""Main window: compress/extract (F1, F2), code trees (F3) and live comparison (F4)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ziplab.analysis import CodeTable, FileAnalysis, analyze_raw, analyze_zlab
from ziplab.compare import ZIPLAB_MODES, compare
from ziplab.format import decompress_bytes

from . import operations as ops
from .tasks import Task
from .theme import mono_font
from .widgets import TradeoffChart, TreeView, display_label

MODES = [
    ("lz77", "LZ77 + Huffman", "Nén tốt nhất với đa số tệp"),
    ("static", "Huffman tĩnh", "Mã chính tắc, đọc dữ liệu hai lượt"),
    ("adaptive", "Huffman thích nghi (FGK)", "Một lượt, không cần lưu bảng mã"),
    ("arithmetic", "Mã số học (mở rộng)", "Hợp với dữ liệu phân phối rất lệch"),
]
WINDOWS = [256, 1024, 4096, 8192, 16384, 32768]
SLOW_SIZE = 20_000_000  # the pure-Python core handles roughly 0.5-4 MB/s


def fmt_int(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def fmt_num(x: float, digits: int = 2) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def fmt_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024**2:
        return f"{fmt_num(n / 1024, 1)} KB ({fmt_int(n)} B)"
    return f"{fmt_num(n / 1024**2, 2)} MB ({fmt_int(n)} B)"


def fmt_speed(size: int, ms: float) -> str:
    return f"{fmt_num(size / 1000 / ms)} MB/s" if ms > 0 and size else "–"


def card(title: str = "") -> "tuple[QFrame, QVBoxLayout]":
    frame = QFrame(objectName="card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(10)
    if title:
        layout.addWidget(QLabel(title, objectName="cardTitle"))
    return frame, layout


class StatusLabel(QLabel):
    def __init__(self) -> None:
        super().__init__(objectName="status")
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)  # file names are shown literally
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    def show_state(self, text: str, state: str = "info") -> None:
        self.setText(text)
        self.setProperty("state", state)
        self.style().unpolish(self)
        self.style().polish(self)


class Metric(QFrame):
    def __init__(self, name: str) -> None:
        super().__init__(objectName="metric")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(2)
        self.name = QLabel(name, objectName="metricName")
        layout.addWidget(self.name)
        self.value = QLabel("–", objectName="metricValue")
        layout.addWidget(self.value)

    def set(self, text: str) -> None:
        self.value.setText(text)


def make_table(headers: List[str]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().hide()
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def set_row(table: QTableWidget, row: int, values: List[str], numeric_from: int = 1, numeric_to: int = 99) -> None:
    for col, text in enumerate(values):
        item = QTableWidgetItem(text)
        if numeric_from <= col <= numeric_to:
            item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        table.setItem(row, col, item)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("ZipLab – Nén tệp Huffman và LZ77")
        self.resize(1120, 780)
        self.setMinimumSize(860, 600)
        self.setAcceptDrops(True)

        self.source: Optional[ops.Source] = None
        self.last_blob: Optional[bytes] = None  # .zlab bytes the bit-flip test works on
        self.analysis: Optional[FileAnalysis] = None
        self._analysis_started = False
        self._task: Optional[Task] = None
        self._comparing = False
        self._results: List[dict] = []

        root = QWidget(objectName="page")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_header())
        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._build_compress_tab(), "Nén && Giải nén")
        self.tabs.addTab(self._build_tree_tab(), "Cây Huffman && Bảng mã")
        self.tabs.addTab(self._build_compare_tab(), "So sánh trên máy này")
        self.tabs.currentChanged.connect(lambda _index: self._analyze_if_visible())
        layout.addWidget(self.tabs, 1)
        self.setCentralWidget(root)
        self._build_menu()
        self._refresh()

    # --- Construction ---
    def _build_header(self) -> QWidget:
        header = QFrame(objectName="header")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(22, 14, 22, 14)
        layout.setSpacing(10)
        layout.addWidget(QLabel("ZipLab", objectName="appTitle"))
        layout.addSpacing(16)
        box = QVBoxLayout()
        box.setSpacing(1)
        self.source_name = QLabel(objectName="sourceName")
        self.source_info = QLabel(objectName="sourceInfo")
        for label in (self.source_name, self.source_info):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            box.addWidget(label)
        layout.addLayout(box, 1)
        self.open_file_btn = QPushButton("Mở tệp…")
        self.open_file_btn.clicked.connect(self.choose_file)
        self.open_dir_btn = QPushButton("Mở thư mục…")
        self.open_dir_btn.clicked.connect(self.choose_directory)
        layout.addWidget(self.open_file_btn)
        layout.addWidget(self.open_dir_btn)
        return header

    def _build_menu(self) -> None:
        def action(text: str, slot: Callable[[], None], shortcut: Any = None) -> QAction:
            act = QAction(text, self)
            act.triggered.connect(lambda _checked=False: slot())
            if shortcut:
                act.setShortcut(shortcut)
            return act

        menu = self.menuBar().addMenu("&Tệp")
        self.file_actions = [
            action("&Mở tệp…", self.choose_file, QKeySequence.StandardKey.Open),
            action("Mở &thư mục…", self.choose_directory, "Ctrl+Shift+O"),
        ]
        self.export_gz_action = action("&Xuất ra .gz (RFC 1952)…", self.export_gz)
        self.import_gz_action = action("&Giải nén tệp .gz…", self.import_gz)
        menu.addActions(self.file_actions)
        menu.addSeparator()
        menu.addActions([self.export_gz_action, self.import_gz_action])
        menu.addSeparator()
        menu.addAction(action("T&hoát", self.close, QKeySequence.StandardKey.Quit))

    def _build_compress_tab(self) -> QWidget:
        page = QWidget(objectName="page")
        layout = QHBoxLayout(page)
        layout.setContentsMargins(22, 20, 22, 22)
        layout.setSpacing(18)

        left, box = card("Chế độ nén")
        self.mode_group = QButtonGroup(self)
        self.mode_buttons: Dict[str, QRadioButton] = {}
        for slug, name, hint in MODES:
            radio = QRadioButton(name)
            self.mode_group.addButton(radio)
            self.mode_buttons[slug] = radio
            box.addWidget(radio)
            note = QLabel(hint, objectName="hint")
            note.setContentsMargins(24, 0, 0, 4)
            box.addWidget(note)
        self.mode_buttons["lz77"].setChecked(True)
        self.mode_group.buttonToggled.connect(lambda *_: self._refresh())
        row = QHBoxLayout()
        row.addWidget(QLabel("Cửa sổ LZ77:"))
        self.window_box = QComboBox()
        for size in WINDOWS:
            self.window_box.addItem(f"{size // 1024} KB" if size >= 1024 else f"{size} B", size)
        self.window_box.setCurrentIndex(len(WINDOWS) - 1)
        row.addWidget(self.window_box, 1)
        box.addLayout(row)
        box.addSpacing(6)
        self.compress_btn = QPushButton("Nén và lưu…", objectName="primary")
        self.compress_btn.clicked.connect(lambda: self.compress())
        self.extract_btn = QPushButton("Giải nén và lưu…", objectName="primary")
        self.extract_btn.clicked.connect(lambda: self.extract())
        self.tamper_btn = QPushButton("Thử lật 1 bit (CRC-32)")
        self.tamper_btn.setToolTip("Làm hỏng một bit của bản nén trong bộ nhớ để xem CRC-32 có phát hiện không")
        self.tamper_btn.clicked.connect(self.tamper)
        for button in (self.compress_btn, self.extract_btn, self.tamper_btn):
            box.addWidget(button)
        box.addStretch(1)
        left.setFixedWidth(310)
        layout.addWidget(left)

        right, box = card("Kết quả và kiểm chứng")
        self.status = StatusLabel()
        box.addWidget(self.status)
        grid = QGridLayout()
        grid.setSpacing(10)
        self.metrics = {
            name: Metric(name)
            for name in (
                "Kích thước gốc", "Kích thước .zlab", "Tỷ lệ nén",
                "Tiết kiệm", "Tốc độ nén", "Tốc độ giải nén",
                "Entropy H của byte gốc", "Độ dài TB L (bit/byte)", "Tổng Kraft",
            )
        }
        for i, metric in enumerate(self.metrics.values()):
            grid.addWidget(metric, i // 3, i % 3)
        box.addLayout(grid)
        self.detail_table = make_table(["Mục", "Giá trị"])
        self.detail_table.setFont(mono_font())
        box.addWidget(self.detail_table, 1)
        layout.addWidget(right, 1)
        return page

    def _build_tree_tab(self) -> QWidget:
        page = QWidget(objectName="page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 20, 22, 22)
        layout.setSpacing(14)
        top = QHBoxLayout()
        self.tree_picker = QComboBox()
        self.tree_picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.tree_picker.currentIndexChanged.connect(self._show_tree)
        self.tree_summary = QLabel()
        self.tree_summary.setWordWrap(True)
        top.addWidget(self.tree_picker)
        top.addWidget(self.tree_summary, 1)
        for text, tip, slot in (
            ("+", "Phóng to", lambda: self.tree_view.zoom(1.25)),
            ("−", "Thu nhỏ", lambda: self.tree_view.zoom(0.8)),
            ("Về gốc", "Đưa cây về vị trí ban đầu", lambda: self.tree_view.fit()),
        ):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.clicked.connect(slot)
            top.addWidget(button)
        layout.addLayout(top)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        self.tree_view = TreeView()
        self.tree_view.symbol_clicked.connect(self._select_row)
        self.code_table = make_table(["Ký hiệu", "Tần suất", "Xác suất", "Độ dài", "Từ mã"])
        self.code_table.itemSelectionChanged.connect(self._select_leaf)
        splitter.addWidget(self.tree_view)
        splitter.addWidget(self.code_table)
        splitter.setSizes([640, 420])
        layout.addWidget(splitter, 1)
        layout.addWidget(QLabel("Cuộn để phóng to, kéo để di chuyển, bấm vào lá hoặc hàng để xem đường đi từ gốc.", objectName="hint"))
        return page

    def _build_compare_tab(self) -> QWidget:
        page = QWidget(objectName="page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 20, 22, 22)
        layout.setSpacing(14)
        top = QHBoxLayout()
        self.compare_btn = QPushButton("Chạy so sánh", objectName="primary")
        self.compare_btn.clicked.connect(self.run_compare)
        self.stop_btn = QPushButton("Dừng")
        self.stop_btn.clicked.connect(self._stop)
        top.addWidget(self.compare_btn)
        top.addWidget(self.stop_btn)
        self.compare_status = StatusLabel()
        top.addWidget(self.compare_status, 1)
        layout.addLayout(top)
        self.compare_table = make_table(
            ["Thuật toán", "Kích thước nén (B)", "Tỷ lệ", "Tiết kiệm", "Bit/byte", "Nén (ms)", "Nén (MB/s)", "Giải nén (MB/s)", "SHA-256"]
        )
        self.compare_table.setMinimumHeight(255)
        self.compare_table.verticalHeader().setDefaultSectionSize(29)
        layout.addWidget(self.compare_table, 5)
        frame, box = card("Đánh đổi tỷ lệ nén – thời gian")
        self.chart = TradeoffChart()
        box.addWidget(self.chart)
        layout.addWidget(frame, 6)
        return page

    # --- State ---
    def _refresh(self) -> None:
        """Enable exactly the actions that make sense for the current source and task."""
        busy = self._task is not None
        src = self.source
        zlab = src is not None and src.kind == "zlab"
        for button in (self.open_file_btn, self.open_dir_btn):
            button.setEnabled(not busy)
        for act in self.file_actions + [self.import_gz_action]:
            act.setEnabled(not busy)
        self.export_gz_action.setEnabled(not busy and src is not None and src.kind != "directory")
        self.compress_btn.setVisible(not zlab)
        self.extract_btn.setVisible(zlab)
        self.compress_btn.setEnabled(not busy and src is not None)
        self.extract_btn.setEnabled(not busy)
        self.tamper_btn.setEnabled(not busy and self.last_blob is not None)
        for radio in self.mode_buttons.values():
            radio.setEnabled(not zlab)
        self.window_box.setEnabled(not zlab and self.current_mode() == "lz77")
        self.compare_btn.setEnabled(not busy and src is not None)
        self.stop_btn.setEnabled(busy and self._comparing)
        self.progress.setRange(0, 0 if busy else 1)

        if src is None:
            self.source_name.setText("Chưa mở tệp nào")
            self.source_info.setText("Kéo thả tệp hoặc thư mục vào cửa sổ này")
        else:
            self.source_name.setText(src.path.name or str(src.path))
            info = fmt_size(len(src.data))
            if src.kind == "directory":
                info = f"Thư mục, {src.file_count} tệp · {info}"
            elif zlab:
                info = f"Tệp đã nén bằng {src.header['mode_name']} · {info}"
            self.source_info.setText(info)

    def current_mode(self) -> str:
        return next(slug for slug, radio in self.mode_buttons.items() if radio.isChecked())

    def _run(
        self,
        func: Callable[[Task], Any],
        on_success: Callable[[Any], None],
        say: Callable[[str, str], None],
        message: str,
        comparing: bool = False,
    ) -> Optional[Task]:
        if self._task is not None:
            return None
        task = Task(func, self)
        self._task = task
        self._comparing = comparing
        say(message, "info")

        def finish() -> None:
            self._task = None
            self._comparing = False
            self._refresh()
            task.deleteLater()

        def done(result: Any) -> None:
            finish()
            on_success(result)
            self._analyze_if_visible()

        def error(text: str) -> None:
            finish()
            say(text, "error")
            self._analyze_if_visible()

        # Clear the busy state first, so a handler may start the next task
        task.succeeded.connect(done)
        task.failed.connect(error)
        self._refresh()
        task.start()
        return task

    def _stop(self) -> None:
        if self._task is not None:
            self._task.stop()
            self.compare_status.show_state("Đang dừng sau thuật toán hiện tại…")

    # --- Opening ---
    def choose_file(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Mở tệp để nén, hoặc tệp .zlab để giải nén")
        if name:
            self.open_path(name)

    def choose_directory(self) -> None:
        name = QFileDialog.getExistingDirectory(self, "Mở thư mục để nén")
        if name:
            self.open_path(name)

    def open_path(self, name: str) -> None:
        self.tabs.setCurrentIndex(0)
        self._run(lambda _t: ops.open_source(Path(name)), self._opened, self.status.show_state, "Đang đọc…")

    def _opened(self, source: ops.Source) -> None:
        self.source = source
        self.analysis = None
        self._analysis_started = False
        self.last_blob = source.data if source.kind == "zlab" else None
        self._results = []
        self.compare_table.setRowCount(0)
        self.chart.set_results([])
        self.compare_status.show_state("Đo cả 4 chế độ của ZipLab và gzip, zstd, xz có trên máy này.")
        self._clear_results()
        self._clear_tree()
        if source.kind == "zlab":
            self._show_header(source.header, source.data)
            self.status.show_state("Tệp .zlab hợp lệ. Bấm “Giải nén và lưu…” để lấy lại dữ liệu gốc.")
        elif len(source.data) > SLOW_SIZE:
            self.status.show_state(
                "Tệp khá lớn. Lõi nén viết bằng Python thuần nên có thể mất vài phút hoặc lâu hơn."
            )
        else:
            self.status.show_state("Đã sẵn sàng. Chọn chế độ rồi bấm “Nén và lưu…”.")
        self._refresh()

    def dragEnterEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        urls = event.mimeData().urls()
        if self._task is None and len(urls) == 1 and urls[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        event.acceptProposedAction()
        self.open_path(event.mimeData().urls()[0].toLocalFile())

    # --- Compress / extract ---
    def _clear_results(self) -> None:
        for metric in self.metrics.values():
            metric.set("–")
        self.detail_table.setRowCount(0)

    def _show_details(self, rows: List["tuple[str, str]"]) -> None:
        self.detail_table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            set_row(self.detail_table, i, list(row), numeric_from=99)

    def _show_header(self, header: dict, blob: bytes) -> None:
        self.metrics["Kích thước gốc"].set(fmt_size(header["original_size"]).split(" (")[0])
        self.metrics["Kích thước .zlab"].set(fmt_size(len(blob)).split(" (")[0])
        self.metrics["Tỷ lệ nén"].set(f"{fmt_num(header['ratio'], 3)}×")
        self.metrics["Tiết kiệm"].set(f"{fmt_num(header['space_saving_pct'], 1)}%")
        self._show_details(self._header_rows(header, blob))

    @staticmethod
    def _header_rows(header: dict, blob: bytes) -> List["tuple[str, str]"]:
        return [
            ("Chế độ", header["mode_name"]),
            ("Nội dung", "Thư mục" if header["is_directory"] else "Một tệp"),
            ("Kích thước gốc", f"{fmt_int(header['original_size'])} B"),
            ("Kích thước nén", f"{fmt_int(header['total_size'])} B (gồm 24 B phần đầu)"),
            ("CRC-32", header["crc32"]),
            ("24 byte phần đầu", blob[:24].hex(" ").upper()),
        ]

    def compress(self, output: Optional[Path] = None) -> None:
        source = self.source
        if source is None or source.kind == "zlab":
            return
        if output is None:
            default = source.path.with_name(source.path.name + ".zlab")
            name, _ = QFileDialog.getSaveFileName(self, "Lưu tệp nén", str(default), "Tệp ZipLab (*.zlab)")
            if not name:
                return
            output = Path(name)
        mode, window = self.current_mode(), self.window_box.currentData()
        self._run(
            lambda _t: ops.compress_to(source, output, mode, window),
            self._compressed,
            self.status.show_state,
            "Đang nén, rồi giải nén lại để kiểm chứng…",
        )

    def _compressed(self, report: ops.CompressReport) -> None:
        stats = report.stats
        self.last_blob = report.blob
        size = stats.original_size
        self._show_header(ops.inspect_zlab(report.blob), report.blob)
        self.metrics["Tốc độ nén"].set(fmt_speed(size, stats.compression_time_ms))
        self.metrics["Tốc độ giải nén"].set(fmt_speed(size, report.decompress_ms))
        self.metrics["Entropy H của byte gốc"].set(fmt_num(stats.entropy_bits, 4))
        # In LZ77 mode the code covers tokens, so its L must not be compared with the byte entropy
        length = self.metrics["Độ dài TB L (bit/byte)"]
        length.name.setText("L của mã token LZ77 (bit)" if self.current_mode() == "lz77" else "Độ dài TB L (bit/byte)")
        length.set(fmt_num(stats.avg_code_length, 4))
        has_code = self.current_mode() != "arithmetic"
        self.metrics["Tổng Kraft"].set(fmt_num(stats.kraft_sum, 4) if has_code else "–")
        rows = self._header_rows(ops.inspect_zlab(report.blob), report.blob)
        rows[4:4] = [
            ("SHA-256 bản gốc", stats.sha256),
            ("SHA-256 giải nén lại", report.restored_sha256),
        ]
        self._show_details(rows)
        if report.identical:
            self.status.show_state(
                f"Đã lưu {report.output}\nGiải nén lại từ tệp vừa lưu: giống hệt bản gốc (SHA-256 và CRC-32 khớp).", "ok"
            )
        else:
            self.status.show_state("Dữ liệu giải nén lại KHÔNG khớp bản gốc. Đừng dùng tệp nén này.", "error")
        self._refresh()

    def extract(self, output: Optional[Path] = None) -> None:
        source = self.source
        if source is None or source.kind != "zlab":
            return
        stem = source.path.name[:-5] if source.path.name.lower().endswith(".zlab") else source.path.name + ".out"
        if output is None and source.header["is_directory"]:
            parent = QFileDialog.getExistingDirectory(self, "Chọn nơi đặt thư mục giải nén", str(source.path.parent))
            if not parent:
                return
            output = Path(parent) / stem
        elif output is None:
            suggestion = ops.free_name(source.path.with_name(stem))
            name, _ = QFileDialog.getSaveFileName(self, "Lưu tệp giải nén", str(suggestion))
            if not name:
                return
            output = Path(name)
        self._run(lambda _t: ops.extract_to(source, output), self._extracted, self.status.show_state, "Đang giải nén…")

    def _extracted(self, report: ops.ExtractReport) -> None:
        self.metrics["Tốc độ giải nén"].set(fmt_speed(report.size, report.elapsed_ms))
        rows = self._header_rows(self.source.header, self.source.data)
        rows.append(("SHA-256 giải nén", report.sha256))
        if self.source.header["is_directory"]:
            rows += [("Tệp", name) for name in report.files[:500]]
        self._show_details(rows)
        count = f"{len(report.files)} tệp vào " if self.source.header["is_directory"] else ""
        self.status.show_state(f"Đã giải nén {count}{report.output}\nCRC-32 {report.crc32} khớp với phần đầu tệp.", "ok")

    def tamper(self) -> None:
        blob = self.last_blob
        if blob is not None:
            self._run(lambda _t: ops.tamper_test(blob), self._tampered, self.status.show_state, "Đang thử làm hỏng 1 bit…")

    def _tampered(self, report: ops.TamperReport) -> None:
        if report.detected:
            text = f"Đã lật 1 bit ở byte {fmt_int(report.byte_offset)} (chỉ trong bộ nhớ) và lỗi bị phát hiện:\n{report.message}"
            self.status.show_state(text, "ok")
        else:
            self.status.show_state(report.message)

    # --- gzip ---
    def export_gz(self) -> None:
        source = self.source
        if source is None:
            return
        name, _ = QFileDialog.getSaveFileName(
            self, "Xuất ra .gz", str(source.path.with_name(source.path.name.removesuffix(".zlab") + ".gz")), "Tệp gzip (*.gz)"
        )
        if name:
            self.tabs.setCurrentIndex(0)
            self._run(
                lambda _t: ops.export_gzip(source, Path(name)),
                lambda size: self.status.show_state(f"Đã lưu {name} ({fmt_int(size)} B), mở được bằng mọi công cụ gzip.", "ok"),
                self.status.show_state,
                "Đang xuất ra .gz…",
            )

    def import_gz(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Giải nén tệp .gz", "", "Tệp gzip (*.gz);;Mọi tệp (*)")
        if not name:
            return
        suggestion = ops.free_name(Path(name).with_suffix(""))
        out, _ = QFileDialog.getSaveFileName(self, "Lưu tệp giải nén", str(suggestion))
        if out:
            self.tabs.setCurrentIndex(0)
            self._run(
                lambda _t: ops.import_gzip(Path(name), Path(out)),
                lambda r: self.status.show_state(f"Đã giải nén {r.output} ({fmt_int(r.size)} B). CRC-32 {r.crc32} khớp.", "ok"),
                self.status.show_state,
                "Đang giải nén .gz…",
            )

    # --- Tree tab ---
    def _analyze_if_visible(self) -> None:
        """Analyze the source once, the first time the tree tab shows it."""
        source = self.source
        if self.tabs.currentIndex() != 1 or source is None or self._analysis_started or self._task is not None:
            return
        self._analysis_started = True
        func = analyze_zlab if source.kind == "zlab" else analyze_raw
        self._run(
            lambda _t: func(source.data),
            self._analyzed,
            lambda text, _state: self.tree_summary.setText(text),
            "Đang phân tích bảng mã…",
        )

    def _clear_tree(self) -> None:
        self.tree_picker.clear()
        self.tree_view.show_table(None)
        self.code_table.setRowCount(0)
        self.tree_summary.setText("Mở một tệp để xem cây. Với tệp .zlab, cây là cây thật được dùng trong tệp nén.")

    def _analyzed(self, analysis: FileAnalysis) -> None:
        self.analysis = analysis
        self.tree_picker.blockSignals(True)
        self.tree_picker.clear()
        self.tree_picker.addItems([t.title for t in analysis.tables])
        self.tree_picker.blockSignals(False)
        if analysis.tables:
            self._show_tree(0)
        elif analysis.data:
            self.tree_summary.setText(
                f"H = {fmt_num(analysis.entropy_bits, 4)} bit/byte. Mã số học mã hóa cả dãy thành một số, nên không có cây và bảng mã."
            )
        else:
            self.tree_summary.setText("Tệp rỗng nên không có cây.")

    def _current_table(self) -> Optional[CodeTable]:
        index = self.tree_picker.currentIndex()
        if self.analysis is None or not 0 <= index < len(self.analysis.tables):
            return None
        return self.analysis.tables[index]

    def _show_tree(self, _index: int) -> None:
        table = self._current_table()
        if table is None:
            return
        bound = {True: "H ≤ L < H+1 ✓", False: "H ≤ L < H+1 ✗", None: "cận chỉ áp dụng khi có từ 2 ký hiệu"}[table.shannon_bound_ok]
        self.tree_summary.setText(
            f"H = {fmt_num(table.entropy_bits, 4)}   ·   L = {fmt_num(table.avg_code_length, 4)} bit/ký hiệu   ·   "
            f"{bound}   ·   Tổng Kraft = {fmt_num(table.kraft_sum, 4)}"
        )
        self.code_table.blockSignals(True)
        self.code_table.clearSelection()
        self.code_table.setRowCount(len(table.rows))
        for i, row in enumerate(table.rows):
            values = [display_label(row.label), fmt_int(row.freq), f"{fmt_num(row.prob * 100, 2)}%", str(row.length), row.code]
            set_row(self.code_table, i, values, 1, 3)
            self.code_table.item(i, 0).setData(Qt.ItemDataRole.UserRole, row.symbol)
            self.code_table.item(i, 4).setFont(mono_font())
        self.code_table.blockSignals(False)
        self.tree_view.show_table(table)

    def _select_leaf(self) -> None:
        rows = self.code_table.selectionModel().selectedRows()
        if rows:
            self.tree_view.select_symbol(self.code_table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole))

    def _select_row(self, symbol: int) -> None:
        for i in range(self.code_table.rowCount()):
            if self.code_table.item(i, 0).data(Qt.ItemDataRole.UserRole) == symbol:
                self.code_table.blockSignals(True)
                self.code_table.selectRow(i)
                self.code_table.blockSignals(False)
                return

    # --- Compare tab ---
    def run_compare(self) -> None:
        source = self.source
        if source is None:
            return
        if len(source.data) > SLOW_SIZE:
            answer = QMessageBox.question(
                self, "Tệp lớn", "So sánh cả 4 chế độ trên tệp này có thể mất nhiều phút. Vẫn chạy?"
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._results = []
        self.compare_table.setRowCount(0)
        self.chart.set_results([])
        names = {slug: name for slug, name, _ in ZIPLAB_MODES}

        def work(task: Task):
            # A .zlab file is compared on its original content, not on compressed bytes
            data = decompress_bytes(source.data)[0] if source.kind == "zlab" else source.data
            _, missing = compare(
                data,
                on_start=lambda n: task.report_progress(f"Đang đo {names.get(n, n)}…"),
                on_result=task.report_partial,
                should_stop=task.stopped,
            )
            return missing, task.stopped()

        task = self._run(work, self._compared, self.compare_status.show_state, "Đang chuẩn bị…", comparing=True)
        if task is not None:
            task.progress.connect(lambda text: task.stopped() or self.compare_status.show_state(text))
            task.partial.connect(self._add_result)

    def _add_result(self, r: dict) -> None:
        self._results.append(r)
        i = self.compare_table.rowCount()
        self.compare_table.insertRow(i)
        set_row(self.compare_table, i, [
            r["display"],
            fmt_int(r["compressed_size"]),
            f"{fmt_num(r['ratio'], 3)}×",
            f"{fmt_num(r['space_saving_pct'], 1)}%",
            fmt_num(r["bits_per_byte"], 3),
            fmt_num(r["compress_ms"], 1),
            fmt_num(r["speed_mb_s"], 2),
            fmt_num(r["decompress_speed_mb_s"], 2),
            "khớp ✓",
        ], 1, 7)
        self.chart.set_results(self._results)

    def _compared(self, outcome: "tuple[List[str], bool]") -> None:
        missing, stopped = outcome
        if stopped:
            self.compare_status.show_state("Đã dừng. Bảng chỉ gồm các thuật toán đã đo xong.")
            return
        text = "Đo xong. Mọi thuật toán đều giải nén về đúng dữ liệu gốc."
        if missing:
            text += f" Không có trên máy này nên bỏ qua: {', '.join(missing)}."
        self.compare_status.show_state(text, "ok")

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._task is not None:
            answer = QMessageBox.question(self, "Đang xử lý", "Tác vụ chưa xong. Vẫn thoát ZipLab?")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            os._exit(0)  # the worker cannot be interrupted; output files are written atomically
        event.accept()
