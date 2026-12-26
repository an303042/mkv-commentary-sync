"""The window must grow to show the track tables as soon as files are loaded."""
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

import gui.main_window as mw
from core.output_plan import MediaTrack
from core.track_utils import AudioTrack

SOURCE = [
    MediaTrack(0, "video", "H.264", "und", ""),
    MediaTrack(1, "audio", "AC-3", "eng", "Surround", channels=6),
    MediaTrack(2, "audio", "AC-3", "eng", "Commentary", channels=2),
    MediaTrack(3, "subtitles", "SRT", "eng", "English"),
]
TARGET = SOURCE[:2] + [MediaTrack(i, "subtitles", "SRT", "eng", "") for i in range(2, 25)]


def _load(monkeypatch, screen_height):
    app = QApplication.instance() or QApplication([])
    media = {"source": SOURCE, "target": TARGET}
    monkeypatch.setattr(mw, "identify_all_tracks", lambda path, _exe: media[path])
    monkeypatch.setattr(mw, "identify_tracks", lambda path, _exe: [
        AudioTrack(t.track_id, t.language, t.codec, t.channels, t.name)
        for t in media[path] if t.type == "audio"
    ])
    win = mw.MainWindow()
    area = QRect(0, 0, 2560, screen_height)
    win.screen = lambda: SimpleNamespace(availableGeometry=lambda: area)
    win.resize(1400, win.height())   # wide: no horizontal scrollbars with headless fonts
    win.show()
    # One file at a time, as a user does. Loaded together, the size hint
    # happens to be up to date and the test would miss a stale one.
    for load in (lambda: None,
                 lambda: win._load_source_tracks("source"),
                 lambda: win._load_target_tracks("target")):
        load()
        for _ in range(10):
            app.processEvents()
    return win


def _visible_rows(table):
    return table.viewport().height() // table.verticalHeader().defaultSectionSize()


def test_window_grows_to_show_tables_after_loading(monkeypatch):
    win = _load(monkeypatch, screen_height=1400)
    try:
        assert _visible_rows(win._src_ref_table) >= 2
        assert _visible_rows(win._mux_table) >= 3
        assert _visible_rows(win._plan_widget._view) >= 12
    finally:
        win.hide()
        win.deleteLater()


def test_window_growth_stops_at_the_screen(monkeypatch):
    win = _load(monkeypatch, screen_height=900)
    try:
        assert win.frameGeometry().height() <= 900
        assert _visible_rows(win._mux_table) >= 3
    finally:
        win.hide()
        win.deleteLater()
