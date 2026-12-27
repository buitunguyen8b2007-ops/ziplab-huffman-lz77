"""Start the ZipLab desktop application: `python -m ziplab_desktop [file]`."""

from __future__ import annotations

import sys


def main() -> int:
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print('Thiếu PySide6. Cài bằng lệnh: pip install "PySide6-Essentials>=6.5"', file=sys.stderr)
        return 1

    from ziplab_desktop.main_window import MainWindow
    from ziplab_desktop.theme import apply_theme

    app = QApplication(sys.argv)
    app.setApplicationName("ZipLab")
    apply_theme(app)
    window = MainWindow()
    window.show()
    if len(app.arguments()) > 1:
        window.open_path(app.arguments()[1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
