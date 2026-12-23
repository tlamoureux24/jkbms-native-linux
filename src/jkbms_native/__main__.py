"""Start the application."""

from __future__ import annotations

import argparse
import signal
import sys
from pathlib import Path

from . import __version__

APP_ID = "io.github.tlamoureux24.JkBmsNative"


def main() -> int:
    parser = argparse.ArgumentParser(prog="jkbms-native", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--demo", action="store_true", help="show two invented batteries")
    options, qt_options = parser.parse_known_args()

    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QApplication

    from .ui.window import DEMO, MainWindow

    app = QApplication([sys.argv[0], *qt_options])
    app.setApplicationName("jkbms-native-linux")
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("icon.svg"))))
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    window = MainWindow()
    if options.demo:
        window.port.setCurrentIndex(window.port.findData(DEMO))
        window.connect_()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
