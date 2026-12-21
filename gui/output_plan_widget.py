"""'Mini MKVToolNix' editor for the planned structure of the output file."""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import (
    QAbstractTableModel,
    QByteArray,
    QItemSelection,
    QItemSelectionModel,
    QMimeData,
    QModelIndex,
    Qt,
    Signal,
)
from PySide6.QtGui import QBrush, QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from core import output_plan as op
from core.output_plan import OutputTrack

_MIME = "application/x-mkvsyncdub-plan-rows"

# Column layout
(C_KEEP, C_NUM, C_TYPE, C_FROM, C_OFFSET, C_CODEC, C_LANG, C_NAME,
 C_DEFAULT, C_FORCED, C_COMMENTARY) = range(11)
_HEADERS = ["Keep", "#", "Type", "From", "Offset", "Codec", "Lang", "Name",
            "Default", "Forced", "Commentary"]
_CHECK_COLS = {C_KEEP, C_DEFAULT, C_FORCED, C_COMMENTARY}
_EDIT_COLS = {C_LANG, C_NAME, C_OFFSET}

_TYPE_LABELS = {"video": "Video", "audio": "Audio", "subtitles": "Subtitles"}
_TYPE_COLORS = {"video": "#60a5fa", "audio": "#34d399", "subtitles": "#fbbf24"}
_SOURCE_TINT = QColor(37, 99, 235, 40)


class OutputPlanModel(QAbstractTableModel):
    """Table model over a list of OutputTrack rows (the list is edited in place)."""

    plan_changed = Signal()
    source_row_removed = Signal(int)          # source track_id the user dropped
    select_rows = Signal(list)                # rows to select after a move

    def __init__(self, parent=None):
        super().__init__(parent)
        self._plan: List[OutputTrack] = []

    # ── data access ──────────────────────────────────────────────────────────
    def plan(self) -> List[OutputTrack]:
        return self._plan

    def set_plan(self, plan: List[OutputTrack]) -> None:
        self.beginResetModel()
        self._plan = plan
        self.endResetModel()
        self.plan_changed.emit()

    def _output_numbers(self) -> List[Optional[int]]:
        nums, n = [], 0
        for e in self._plan:
            if e.keep:
                nums.append(n)
                n += 1
            else:
                nums.append(None)
        return nums

    # ── Qt model API ─────────────────────────────────────────────────────────
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._plan)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(_HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return _HEADERS[section]
        if orientation == Qt.Horizontal and role == Qt.ToolTipRole:
            return {
                C_KEEP: "Include this track in the output file",
                C_NUM: "Track number in the output file",
                C_FROM: "Target = copied from the target file; Source = added from the source file with the detected sync offset",
                C_OFFSET: "Source tracks are synced automatically: 'auto' is the offset and drift "
                          "detected when you click Analyze & Mux. Nothing to fill in here.\n"
                          "Optional: double-click to add an extra adjustment in ms on top of it, "
                          "for a track that was already a little off in the source. Positive = later.",
                C_LANG: "Language code (ISO 639-2 like 'eng', or BCP 47 like 'en-US'). Double-click to edit.",
                C_NAME: "Track name shown in players. Double-click to edit.",
                C_DEFAULT: "Default track: players pick it automatically. One per type.",
                C_FORCED: "Forced display: players always show it (typically foreign-dialogue subtitles).",
                C_COMMENTARY: "Marks the track as commentary.",
            }.get(section)
        return None

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemIsDropEnabled
        f = Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled
        e = self._plan[index.row()]
        col = index.column()
        if col in _CHECK_COLS:
            if col == C_KEEP or e.keep:
                f |= Qt.ItemIsUserCheckable
        if col in _EDIT_COLS and e.keep and (col != C_OFFSET or e.from_source):
            f |= Qt.ItemIsEditable
        return f

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        e = self._plan[index.row()]
        col = index.column()

        if role == Qt.CheckStateRole and col in _CHECK_COLS:
            value = {C_KEEP: e.keep, C_DEFAULT: e.default, C_FORCED: e.forced,
                     C_COMMENTARY: e.commentary}[col]
            return Qt.Checked if value else Qt.Unchecked

        if col == C_OFFSET:
            if not e.from_source:
                return None
            if role == Qt.EditRole:
                return int(e.extra_offset_ms)
            if role == Qt.DisplayRole:
                return f"auto {e.extra_offset_ms:+d} ms" if e.extra_offset_ms else "auto"

        if role in (Qt.DisplayRole, Qt.EditRole):
            if col == C_NUM:
                n = self._output_numbers()[index.row()]
                return "" if n is None else str(n)
            if col == C_TYPE:
                return _TYPE_LABELS.get(e.type, e.type)
            if col == C_FROM:
                return f"Source #{e.track_id}" if e.from_source else f"Target #{e.track_id}"
            if col == C_CODEC:
                return f"{e.codec}  {e.details}".strip()
            if col == C_LANG:
                return e.language
            if col == C_NAME:
                return e.name
            return None

        if role == Qt.ToolTipRole:
            if col == C_FROM and e.from_source:
                extra = f" plus your {e.extra_offset_ms:+d} ms adjustment" if e.extra_offset_ms else ""
                return f"Added from the source file; the detected offset{extra} is applied to this track."
            if col == C_OFFSET and e.from_source:
                if e.extra_offset_ms:
                    return (f"Detected offset, adjusted by {e.extra_offset_ms:+d} ms. "
                            "Double-click to change; set 0 to go back to plain auto.")
                return ("Synced automatically with the detected offset. "
                        "Double-click only if you want to add an extra adjustment.")
            if col == C_NAME and e.name != e.original_name:
                return f"Renamed (was: {e.original_name or '(no name)'})"
            if col == C_LANG and not op.is_valid_language(e.language):
                return "Not a valid language code"
            return None

        if role == Qt.TextAlignmentRole and col in (C_NUM, C_TYPE, C_FROM, C_OFFSET, C_LANG):
            return Qt.AlignCenter

        if role == Qt.ForegroundRole:
            if not e.keep:
                return QBrush(QColor("#64748b"))
            if col == C_TYPE:
                return QBrush(QColor(_TYPE_COLORS.get(e.type, "#e2e8f0")))
            if col == C_LANG and not op.is_valid_language(e.language):
                return QBrush(QColor("#ef4444"))
            if col == C_OFFSET:
                return QBrush(QColor("#f59e0b" if e.extra_offset_ms else "#64748b"))
            if (col == C_NAME and e.name != e.original_name) or (
                col == C_LANG and e.language != e.original_language
            ):
                return QBrush(QColor("#f59e0b"))
            return None

        if role == Qt.BackgroundRole and e.from_source and e.keep:
            return QBrush(_SOURCE_TINT)

        if role == Qt.FontRole:
            font = QFont()
            if not e.keep:
                font.setStrikeOut(True)
            if col == C_TYPE:
                font.setBold(True)
            return font

        return None

    def setData(self, index, value, role=Qt.EditRole):
        if not index.isValid():
            return False
        row, col = index.row(), index.column()
        e = self._plan[row]

        if role == Qt.CheckStateRole and col in _CHECK_COLS:
            checked = Qt.CheckState(value) == Qt.Checked
            if col == C_KEEP:
                if e.from_source and not checked:
                    # Dropping a source track = un-selecting it in "Tracks to Mux".
                    self.source_row_removed.emit(e.track_id)
                    return True
                e.keep = checked
                if not checked:
                    e.default = False
                self._emit_all()
            elif col == C_DEFAULT:
                op.set_default(self._plan, row, checked)
                self.dataChanged.emit(self.index(0, C_DEFAULT), self.index(len(self._plan) - 1, C_DEFAULT))
            elif col == C_FORCED:
                e.forced = checked
                self.dataChanged.emit(index, index)
            elif col == C_COMMENTARY:
                e.commentary = checked
                self.dataChanged.emit(index, index)
            self.plan_changed.emit()
            return True

        if role == Qt.EditRole and col == C_OFFSET:
            if not e.from_source:
                return False
            try:
                ms = int(str(value).strip().replace("ms", "").replace("+", "").strip() or 0)
            except ValueError:
                return False
            e.extra_offset_ms = max(-op.MAX_EXTRA_OFFSET_MS, min(op.MAX_EXTRA_OFFSET_MS, ms))
            self.dataChanged.emit(self.index(row, 0), self.index(row, len(_HEADERS) - 1))
            self.plan_changed.emit()
            return True

        if role == Qt.EditRole and col in _EDIT_COLS:
            text = str(value)
            if col == C_LANG:
                text = text.strip() or "und"
                e.language = text
            else:
                e.name = text
            self.dataChanged.emit(self.index(row, 0), self.index(row, len(_HEADERS) - 1))
            self.plan_changed.emit()
            return True
        return False

    def _emit_all(self) -> None:
        if self._plan:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self._plan) - 1, len(_HEADERS) - 1))

    # ── reordering ───────────────────────────────────────────────────────────
    def move_rows(self, rows: List[int], delta: int) -> List[int]:
        new_rows = op.move(self._plan, rows, delta)
        self._emit_all()
        self.plan_changed.emit()
        return new_rows

    def move_rows_to(self, rows: List[int], dest: int) -> List[int]:
        rows = sorted(set(rows))
        moving = [self._plan[r] for r in rows]
        before = sum(1 for r in rows if r < dest)
        remaining = [e for i, e in enumerate(self._plan) if i not in set(rows)]
        dest = max(0, min(dest - before, len(remaining)))
        self._plan[:] = remaining[:dest] + moving + remaining[dest:]
        self._emit_all()
        self.plan_changed.emit()
        return list(range(dest, dest + len(moving)))

    # ── drag & drop (internal row moves) ─────────────────────────────────────
    def supportedDropActions(self):
        return Qt.MoveAction

    def supportedDragActions(self):
        return Qt.MoveAction

    def mimeTypes(self):
        return [_MIME]

    def mimeData(self, indexes):
        rows = sorted({i.row() for i in indexes if i.isValid()})
        md = QMimeData()
        md.setData(_MIME, QByteArray(",".join(map(str, rows)).encode()))
        return md

    def canDropMimeData(self, data, action, row, column, parent):
        return data.hasFormat(_MIME)

    def dropMimeData(self, data, action, row, column, parent):
        if not data.hasFormat(_MIME):
            return False
        raw = bytes(data.data(_MIME)).decode()
        rows = [int(r) for r in raw.split(",") if r]
        if not rows:
            return False
        if row < 0:
            row = parent.row() if parent.isValid() else len(self._plan)
        new_rows = self.move_rows_to(rows, row)
        self.select_rows.emit(new_rows)
        # Returning False stops the view from deleting the "moved" source rows:
        # the move is already done here.
        return False


class _OffsetDelegate(QStyledItemDelegate):
    """Spin box editor for the extra adjustment in the Offset column: ms, bounded, steps of 10."""

    def createEditor(self, parent, option, index):
        box = QSpinBox(parent)
        box.setRange(-op.MAX_EXTRA_OFFSET_MS, op.MAX_EXTRA_OFFSET_MS)
        box.setSingleStep(10)
        box.setSuffix(" ms")
        box.setAccelerated(True)
        return box

    def setEditorData(self, editor, index):
        editor.setValue(int(index.data(Qt.EditRole) or 0))

    def setModelData(self, editor, model, index):
        editor.interpretText()
        model.setData(index, editor.value(), Qt.EditRole)


class OutputPlanWidget(QWidget):
    """Table + toolbar for editing the output file's track layout."""

    plan_changed = Signal()
    source_row_removed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._model = OutputPlanModel(self)
        self._model.plan_changed.connect(self._on_plan_changed)
        self._model.source_row_removed.connect(self.source_row_removed)
        self._model.select_rows.connect(self._select_rows)

        self._view = QTableView()
        self._view.setModel(self._model)
        self._view.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self._view.setDragEnabled(True)
        self._view.setAcceptDrops(True)
        self._view.setDropIndicatorShown(True)
        self._view.setDragDropMode(QAbstractItemView.InternalMove)
        self._view.setDragDropOverwriteMode(False)
        self._view.setDefaultDropAction(Qt.MoveAction)
        self._view.setEditTriggers(
            QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
            | QAbstractItemView.SelectedClicked
        )
        self._offset_delegate = _OffsetDelegate(self._view)
        self._view.setItemDelegateForColumn(C_OFFSET, self._offset_delegate)
        self._view.verticalHeader().setVisible(False)
        self._view.verticalHeader().setDefaultSectionSize(24)
        self._view.setAlternatingRowColors(False)
        self._view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        hh = self._view.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(C_NAME, QHeaderView.Stretch)
        hh.setHighlightSections(False)
        self._view.selectionModel().selectionChanged.connect(self._update_buttons)

        self._up_btn = QPushButton("▲ Up")
        self._down_btn = QPushButton("▼ Down")
        self._reset_btn = QPushButton("Reset")
        self._up_btn.setToolTip("Move the selected track(s) up (Ctrl+Up)")
        self._down_btn.setToolTip("Move the selected track(s) down (Ctrl+Down)")
        self._reset_btn.setToolTip("Discard your edits and go back to the default layout")
        self._up_btn.clicked.connect(lambda: self._move(-1))
        self._down_btn.clicked.connect(lambda: self._move(1))
        self._reset_btn.clicked.connect(self.reset_requested)

        QShortcut(QKeySequence("Ctrl+Up"), self._view, activated=lambda: self._move(-1))
        QShortcut(QKeySequence("Ctrl+Down"), self._view, activated=lambda: self._move(1))

        self._summary = QLabel()
        self._summary.setStyleSheet("color: #94a3b8;")
        self._summary.setWordWrap(True)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self._up_btn)
        bar.addWidget(self._down_btn)
        bar.addWidget(self._reset_btn)
        bar.addSpacing(8)
        bar.addWidget(self._summary, stretch=1)

        hint = QLabel(
            "Source tracks are synced automatically (Offset: auto) · drag rows or use ▲/▼ to reorder · "
            "double-click Lang/Name to edit, or Offset to add an optional adjustment · Default is one per type · "
            "Chapters, attachments and tags of the target are kept."
        )
        hint.setStyleSheet("color: #64748b; font-size: 11px;")
        hint.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self._view)
        layout.addLayout(bar)
        layout.addWidget(hint)

        self._reset_callback = None
        self._on_plan_changed()

    # ── public API ───────────────────────────────────────────────────────────
    def plan(self) -> List[OutputTrack]:
        return self._model.plan()

    def set_plan(self, plan: List[OutputTrack]) -> None:
        self._model.set_plan(plan)

    def set_reset_callback(self, callback) -> None:
        self._reset_callback = callback

    def reset_requested(self) -> None:
        if self._reset_callback:
            self._reset_callback()

    # ── internals ────────────────────────────────────────────────────────────
    def _selected_rows(self) -> List[int]:
        return sorted({i.row() for i in self._view.selectionModel().selectedRows()})

    def _select_rows(self, rows: List[int]) -> None:
        sm = self._view.selectionModel()
        sel = QItemSelection()
        for r in rows:
            sel.select(self._model.index(r, 0), self._model.index(r, len(_HEADERS) - 1))
        sm.select(sel, QItemSelectionModel.ClearAndSelect)
        if rows:
            sm.setCurrentIndex(self._model.index(rows[0], C_NAME), QItemSelectionModel.NoUpdate)
            self._view.scrollTo(self._model.index(rows[0], 0))

    def _move(self, delta: int) -> None:
        rows = self._selected_rows()
        if not rows:
            return
        self._select_rows(self._model.move_rows(rows, delta))

    def _fit_height(self) -> None:
        """Size the table to its rows (3 to 12 visible) so it never wastes space."""
        rows = min(max(len(self._model.plan()), 3), 12)
        h = (self._view.horizontalHeader().sizeHint().height()
             + rows * self._view.verticalHeader().defaultSectionSize()
             + 2 * self._view.frameWidth() + 2)
        self._view.setFixedHeight(h)

    def _update_buttons(self, *_args) -> None:
        rows = self._selected_rows()
        n = len(self._model.plan())
        self._up_btn.setEnabled(bool(rows) and rows[0] > 0)
        self._down_btn.setEnabled(bool(rows) and rows[-1] < n - 1)
        self._reset_btn.setEnabled(n > 0)

    def _on_plan_changed(self) -> None:
        plan = self._model.plan()
        kept = [e for e in plan if e.keep]
        if not plan:
            self._summary.setText("Choose a target file to see the output layout.")
        else:
            counts = []
            for t in op.TRACK_TYPES:
                c = sum(1 for e in kept if e.type == t)
                if c:
                    counts.append(f"{c} {_TYPE_LABELS[t].lower()}")
            added = sum(1 for e in kept if e.from_source)
            adjusted = sum(1 for e in kept if e.from_source and e.extra_offset_ms)
            dropped = sum(1 for e in plan if not e.keep)
            text = f"{len(kept)} tracks: " + ", ".join(counts)
            if added:
                text += f" · {added} added from source"
            if adjusted:
                text += f" ({adjusted} with an offset adjustment)"
            if dropped:
                text += f" · {dropped} dropped"
            errors, warnings = op.validate_plan(plan)
            if errors:
                text += f"  —  ✗ {errors[0]}"
            elif warnings:
                text += f"  —  ⚠ {warnings[0]}"
            self._summary.setText(text)
        self._view.setEnabled(bool(plan))
        self._fit_height()
        self._update_buttons()
        self.plan_changed.emit()
