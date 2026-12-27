"""Tests for the desktop application. The window tests run without a display."""

from __future__ import annotations

import gzip
import os
import time
from pathlib import Path

import pytest

from ziplab_desktop import operations as ops

TEXT = "Kiểm thử ứng dụng để bàn ZipLab.\n".encode("utf-8") * 60


@pytest.fixture
def sample(tmp_path: Path) -> Path:
    path = tmp_path / "ghi chú.txt"
    path.write_bytes(TEXT)
    return path


@pytest.mark.parametrize("mode", ["static", "adaptive", "lz77", "arithmetic"])
def test_compress_then_extract_file(sample: Path, tmp_path: Path, mode: str):
    report = ops.compress_to(ops.open_source(sample), tmp_path / "a.zlab", mode)
    assert report.identical
    source = ops.open_source(report.output)
    assert source.kind == "zlab"
    out = ops.extract_to(source, tmp_path / "out" / "b.txt")
    assert out.output.read_bytes() == TEXT


def test_compress_then_extract_directory(tmp_path: Path):
    src = tmp_path / "dữ liệu"
    (src / "con" / "rỗng").mkdir(parents=True)
    (src / "con" / "a.bin").write_bytes(bytes(range(256)))
    (src / "b.txt").write_bytes(TEXT)
    source = ops.open_source(src)
    assert (source.kind, source.file_count) == ("directory", 2)
    report = ops.compress_to(source, tmp_path / "d.zlab", "lz77")
    archive = ops.open_source(report.output)
    first = ops.extract_to(archive, tmp_path / "out")
    second = ops.extract_to(archive, tmp_path / "out")  # must not mix with existing files
    assert second.output.name == "out (2)"
    for root in (first.output, second.output):
        assert (root / "con" / "a.bin").read_bytes() == bytes(range(256))
        assert (root / "con" / "rỗng").is_dir()


def test_output_never_replaces_the_source(sample: Path):
    with pytest.raises(ValueError):
        ops.compress_to(ops.open_source(sample), sample, "lz77")
    assert sample.read_bytes() == TEXT


def test_failed_write_leaves_no_partial_file(sample: Path, tmp_path: Path, monkeypatch):
    target = tmp_path / "keep.bin"
    target.write_bytes(b"old")

    def fail(*_args):
        raise OSError("disk error")

    monkeypatch.setattr(ops.os, "replace", fail)
    with pytest.raises(OSError):
        ops.write_atomic(target, b"new")
    assert target.read_bytes() == b"old"
    assert not list(tmp_path.glob(".ziplab-*"))


@pytest.mark.parametrize("mode", ["static", "adaptive", "lz77", "arithmetic"])
def test_flipped_bit_is_detected(mode: str):
    blob = ops.compress_bytes(TEXT, mode=mode)[0]
    report = ops.tamper_test(blob)
    assert report.detected
    assert ops.tamper_test(ops.compress_bytes(b"", mode=mode)[0]).byte_offset >= 0


def test_gzip_export_and_import(sample: Path, tmp_path: Path):
    zlab = ops.compress_to(ops.open_source(sample), tmp_path / "a.zlab", "static").output
    ops.export_gzip(ops.open_source(zlab), tmp_path / "a.gz")
    assert gzip.decompress((tmp_path / "a.gz").read_bytes()) == TEXT
    assert ops.import_gzip(tmp_path / "a.gz", tmp_path / "back.txt").size == len(TEXT)
    with pytest.raises(ValueError):
        ops.export_gzip(ops.open_source(tmp_path), tmp_path / "dir.gz")


# --- Window ---
@pytest.fixture
def window():
    pytest.importorskip("PySide6.QtWidgets")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from ziplab_desktop.main_window import MainWindow
    from ziplab_desktop.theme import apply_theme

    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    win = MainWindow()
    win.show()
    yield win
    wait_idle(win)
    win.close()


def wait_idle(win, timeout: float = 30.0) -> None:
    from PySide6.QtWidgets import QApplication

    deadline = time.monotonic() + timeout
    while win._task is not None:
        assert time.monotonic() < deadline, "task did not finish"
        QApplication.processEvents()
        time.sleep(0.002)


def test_window_full_flow(window, sample: Path, tmp_path: Path):
    assert not window.compress_btn.isEnabled()
    window.open_path(str(sample))
    wait_idle(window)
    window.compress(tmp_path / "w.zlab")
    assert not window.compress_btn.isEnabled()  # one task at a time
    wait_idle(window)
    assert "giống hệt" in window.status.text()

    window.tamper()
    wait_idle(window)
    assert "bị phát hiện" in window.status.text()

    window.open_path(str(tmp_path / "w.zlab"))
    wait_idle(window)
    assert window.extract_btn.isVisible() and not window.compress_btn.isVisible()
    window.tabs.setCurrentIndex(1)
    wait_idle(window)
    assert window.tree_picker.count() == 2
    window.code_table.selectRow(0)
    window._select_row(window.analysis.tables[0].rows[3].symbol)
    assert window.code_table.currentRow() == 3

    window.extract(tmp_path / "w.txt")
    wait_idle(window)
    assert (tmp_path / "w.txt").read_bytes() == TEXT


def test_window_compare(window, sample: Path):
    window.open_path(str(sample))
    wait_idle(window)
    window.tabs.setCurrentIndex(2)
    window.run_compare()
    wait_idle(window)
    assert window.compare_table.rowCount() >= 6
    assert "Đo xong" in window.compare_status.text()


def test_window_reports_errors(window, tmp_path: Path):
    window.open_path(str(tmp_path / "missing.txt"))
    wait_idle(window)
    assert window.status.property("state") == "error"
    bad = tmp_path / "bad.zlab"
    bad.write_bytes(b"ZLAB" + b"\x09" * 30)
    window.open_path(str(bad))
    wait_idle(window)
    assert window.status.property("state") == "error"
    assert window.source is None


@pytest.mark.parametrize("content", [b"", b"AAAA", bytes(range(256)) * 3])
def test_window_tree_edge_cases(window, tmp_path: Path, content: bytes):
    path = tmp_path / "x.bin"
    path.write_bytes(content)
    window.open_path(str(path))
    wait_idle(window)
    window.tabs.setCurrentIndex(1)
    wait_idle(window)
    assert window.tree_summary.text()
    window.grab()  # forces every widget to paint
