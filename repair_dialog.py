"""Qt region editor. Decode, setup and export run outside the GUI thread."""

import threading

from PySide6.QtCore import Qt, QThread, Signal, QRect, QPoint
from PySide6.QtGui import QPainter, QPen, QColor, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QWidget,
    QLabel,
    QSlider,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
)

import repair
import video_tools as tools


class Canvas(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(380, 240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.frame = QPixmap()
        self.boxes = []
        self.preview = False
        self.start = self.end = None
        self.setCursor(Qt.CursorShape.CrossCursor)

    def bounds(self):
        size = self.frame.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        result = QRect(QPoint(), size)
        result.moveCenter(self.rect().center())
        return result

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#10192d"))
        if self.frame.isNull():
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = self.bounds()
        p.drawPixmap(rect, self.frame)
        if self.preview:
            return
        p.setPen(QPen(QColor("#41e3ff"), 2))
        p.setBrush(QColor(28, 197, 249, 50))
        sx, sy = rect.width() / self.frame.width(), rect.height() / self.frame.height()
        for x, y, w, h in self.boxes:
            p.drawRect(rect.x() + round(x * sx), rect.y() + round(y * sy), round(w * sx), round(h * sy))
        if self.start is not None:
            p.drawRect(QRect(self.start, self.end).normalized())

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        if (
            event.button() == Qt.MouseButton.LeftButton
            and not self.preview
            and not self.frame.isNull()
            and len(self.boxes) < 6
            and self.bounds().contains(pos)
        ):
            self.start = self.end = pos

    def mouseMoveEvent(self, event):
        if self.start is not None:
            self.end = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event):
        if self.start is None:
            return
        bounds = self.bounds()
        r = QRect(self.start, event.position().toPoint()).normalized().intersected(bounds)
        self.start = self.end = None
        w, h = self.frame.width(), self.frame.height()
        x = max(1, round((r.left() - bounds.x()) * w / bounds.width()))
        y = max(1, round((r.top() - bounds.y()) * h / bounds.height()))
        right = min(w - 1, round((r.right() + 1 - bounds.x()) * w / bounds.width()))
        bottom = min(h - 1, round((r.bottom() + 1 - bounds.y()) * h / bounds.height()))
        if min(right - x, bottom - y) >= 4:
            self.boxes.append((x, y, right - x, bottom - y))
            self.changed.emit()
        self.update()


class FrameTask(QThread):
    message = Signal(str)

    def __init__(self, path, position, boxes, first):
        super().__init__()
        self.path, self.position, self.boxes, self.first = path, position, boxes, first
        self.stop = threading.Event()
        self.duration = 0
        self.image = None
        self.error = ""

    def run(self):
        try:
            if self.first:
                tools.runtime.prepare(self.stop, lambda kind, text: self.message.emit(text), tools.execute)
                self.duration = float(tools.probe(self.path, self.stop)["format"].get("duration", 0))
            self.message.emit("正在生成预览…")
            self.image = repair.snapshot(self.path, self.position, self.boxes, self.stop)
        except tools.Stopped:
            pass
        except Exception as e:
            self.error = str(e)[:150]


class RepairDialog(QDialog):
    def __init__(self, parent, path):
        super().__init__(parent)
        self.path = path
        self.setWindowTitle("去画面水印 · " + path.name)
        self.setStyleSheet("QDialog {background:#f3f6fb}")
        self.resize(770, min(680, int(self.screen().availableGeometry().height() * 0.86)))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 15, 18, 15)
        outer.setSpacing(10)
        title = QLabel("在画面上拖拽框选固定水印，边缘留少许余量。最多 6 处，全片生效。")
        title.setWordWrap(True)
        outer.addWidget(title)
        self.canvas = Canvas()
        self.canvas.changed.connect(self.changed)
        outer.addWidget(self.canvas, 1)
        line = QHBoxLayout()
        self.time = QLabel("0.0 s")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 0)
        self.slider.valueChanged.connect(lambda v: self.time.setText(f"{v / 1000:.1f} s"))
        self.slider.sliderReleased.connect(self.load)
        self.slider.actionTriggered.connect(self.seek)
        line.addWidget(self.time)
        line.addWidget(self.slider, 1)
        outer.addLayout(line)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setObjectName("muted")
        outer.addWidget(self.status)
        note = QLabel("只处理有权编辑的视频。修复用周围像素填补并重新编码，可能出现模糊。原片保留。")
        note.setObjectName("muted")
        note.setWordWrap(True)
        outer.addWidget(note)
        actions = QHBoxLayout()
        self.undo = QPushButton("撤销框选")
        self.undo.clicked.connect(self.remove_box)
        self.compare = QPushButton("预览修复")
        self.compare.clicked.connect(self.toggle)
        self.save = QPushButton("导出修复副本")
        self.save.setObjectName("primary")
        self.save.clicked.connect(self.accept)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        actions.addWidget(self.undo)
        actions.addWidget(self.compare)
        actions.addStretch()
        actions.addWidget(cancel)
        actions.addWidget(self.save)
        outer.addLayout(actions)
        self.task = None
        self.closing = False
        self.load()

    def seek(self, action):
        # Mouse release handles dragging. Keyboard and click jumps update here.
        if not self.slider.isSliderDown() and action != QSlider.SliderAction.SliderMove.value:
            self.slider.setValue(self.slider.sliderPosition())
            self.load()

    def load(self):
        if self.task:
            return
        self.task = FrameTask(
            self.path,
            self.slider.value() / 1000,
            list(self.canvas.boxes) if self.canvas.preview else [],
            self.canvas.frame.isNull(),
        )
        self.task.message.connect(self.status.setText)
        self.task.finished.connect(self.loaded)
        self.changed()
        self.task.start()

    def loaded(self):
        task, self.task = self.task, None
        task.deleteLater()
        if self.closing:
            super().reject()
            return
        if task.duration:
            self.slider.setMaximum(max(0, int(task.duration * 1000) - 100))
        if task.image:
            pix = QPixmap()
            if pix.loadFromData(task.image):
                self.canvas.frame = pix
            else:
                task.error = "无法显示此帧"
        if task.error:
            self.canvas.preview = False
            self.canvas.frame = QPixmap()
        self.canvas.update()
        self.changed()
        if task.error:
            self.status.setText(task.error + " · 请重试")

    def changed(self):
        ready = self.task is None
        count = len(self.canvas.boxes)
        marked = ready and bool(count) and not self.canvas.frame.isNull()
        self.canvas.setEnabled(ready)
        self.undo.setEnabled(marked and not self.canvas.preview)
        self.compare.setEnabled(marked)
        self.compare.setText("返回框选" if self.canvas.preview else "预览修复")
        self.save.setEnabled(marked)
        self.slider.setEnabled(ready and self.slider.maximum() > 0)
        self.status.setText(f"已选择 {count} 处 · 拖动进度条可检查其他时间点" if ready else "正在准备视频…")

    def toggle(self):
        self.canvas.preview = not self.canvas.preview
        self.load()

    def remove_box(self):
        self.canvas.boxes.pop()
        self.canvas.update()
        self.changed()

    def reject(self):
        if self.task:
            self.closing = True
            self.task.stop.set()
            self.status.setText("正在取消…")
        else:
            super().reject()

    def closeEvent(self, event):
        if self.task:
            self.reject()
            event.ignore()
        else:
            super().closeEvent(event)
