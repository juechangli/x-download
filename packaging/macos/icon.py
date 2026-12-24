"""Render the project SVG at the macOS icon sizes."""
from pathlib import Path
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

app = QGuiApplication([])
svg = QSvgRenderer(str(Path(__file__).with_name("icon.svg")))
assert svg.isValid()
out = Path("build/Download.iconset")
out.mkdir(exist_ok=True, parents=True)
for size in (16, 32, 128, 256, 512):
    for scale in (1, 2):
        side = size * scale
        im = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
        im.fill(Qt.GlobalColor.transparent)
        painter = QPainter(im)
        svg.render(painter, QRectF(side*.09, side*.09, side*.82, side*.82))
        painter.end()
        suffix = "@2x" if scale == 2 else ""
        assert im.save(str(out / f"icon_{size}x{size}{suffix}.png"))
