import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
LIVE = os.environ.get("KALIGLASS_LIVE") == "1"
if not LIVE:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["XDG_CURRENT_DESKTOP"] = ""

import pytest  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A throwaway home, so tests never touch real settings."""
    monkeypatch.setenv("HOME", str(tmp_path))
    for v in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME"):
        monkeypatch.delenv(v, raising=False)
    return tmp_path


@pytest.fixture(scope="session")
def app():
    from PySide6.QtWidgets import QApplication
    from kaliglass.ui.glass import load_fonts
    a = QApplication.instance() or QApplication([])
    a.setStyle("Fusion")
    load_fonts()
    return a


def pump(until=lambda: False, seconds=1.0):
    """Run the event loop; sleep() lets worker threads have Python too."""
    from PySide6.QtCore import QCoreApplication, QEvent
    end = time.time() + seconds
    while time.time() < end and not until():
        QCoreApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        time.sleep(.01)
    return until()
