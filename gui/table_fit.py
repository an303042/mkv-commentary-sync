"""Tables whose height follows their number of rows.

Each table asks for enough height to show its rows (up to ``max_rows``) and
never lets the layout squeeze it below ``min_rows``. When the window is too
short for everything, the tables shrink together instead of one of them
collapsing to a single row.
"""
from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QSizePolicy, QTableView, QTableWidget

ROW_HEIGHT = 26


class _FitRowsMixin:
    _min_rows = 2
    _max_rows = 10

    def fit_rows(self, min_rows: int, max_rows: int) -> None:
        """Call once, after the model is set."""
        self._min_rows = min_rows
        self._max_rows = max_rows
        self.verticalHeader().setMinimumSectionSize(ROW_HEIGHT)
        self.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        model = self.model()
        for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset):
            signal.connect(self._rows_changed)

    def _rows_changed(self, *_args) -> None:
        self.updateGeometry()

    def _height_for(self, limit: int) -> int:
        rows = min(max(self.model().rowCount(), 2), limit)
        return (self.horizontalHeader().sizeHint().height()
                + rows * ROW_HEIGHT + 2 * self.frameWidth() + 2)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        return QSize(super().sizeHint().width(), self._height_for(self._max_rows))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt naming)
        return QSize(super().minimumSizeHint().width(), self._height_for(self._min_rows))


class FitTableWidget(_FitRowsMixin, QTableWidget):
    pass


class FitTableView(_FitRowsMixin, QTableView):
    pass
