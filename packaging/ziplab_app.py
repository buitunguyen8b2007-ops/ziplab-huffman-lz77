"""Entry point used by PyInstaller to build the standalone desktop application."""

import sys

from ziplab_desktop.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
