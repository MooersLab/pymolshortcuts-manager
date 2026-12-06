#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generate the animated GIFs that illustrate each tab in README.md.

The script drives the real plugin dialog with synthetic mouse and keyboard
events, grabs the dialog after every step, and writes one GIF per tab to
``docs/images`` plus ``Operation.gif``, which shows the dialog beside a
ray-traced PyMOL view so that the effect of each shortcut is visible.

Nothing is mocked. The dialog is the one in ``pymolshortcuts_manager.py``,
the shortcuts are run by a headless PyMOL, and the molecule images come
from ``cmd.png``. Three things are drawn by this script and are not part of
the plugin: the mouse pointer, the title bars, and the caption strip.

The run is isolated from your own configuration. HOME points at a scratch
directory and QSettings is redirected to an INI file inside it, so your
history, favorites, tags, and preferences are never read or written.

Requirements
------------
PyMOL with PyQt5 (``pip install pymol-open-source-whl PyQt5`` works on
Linux), Pillow, and psico (required by ``pymolshortcuts.py``). The
``pyqtdarktheme`` package is optional; the Settings GIF uses it when present.
Network access is needed once to fetch the demonstration structures.

Usage
-----
    python tools/make_readme_gifs.py                 # every GIF
    python tools/make_readme_gifs.py --only Shortcuts Operation
    python tools/make_readme_gifs.py --outdir /tmp/gifs

The Qt ``offscreen`` platform is selected automatically, so no display
server is needed.

Author: Blaine Mooers
License: MIT
"""

import argparse
import math
import os
import shutil
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------------------
# Isolation. This must happen before PyMOL or Qt is imported.
# ---------------------------------------------------------------------------
DEMO_HOME = os.environ.get("GIF_DEMO_HOME") or tempfile.mkdtemp(prefix="gifdemo_")
os.makedirs(DEMO_HOME, exist_ok=True)
os.environ["HOME"] = DEMO_HOME
os.environ["USERPROFILE"] = DEMO_HOME
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("XDG_RUNTIME_DIR", os.path.join(DEMO_HOME, ".runtime"))
os.makedirs(os.environ["XDG_RUNTIME_DIR"], mode=0o700, exist_ok=True)

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

import pymol  # noqa: E402

pymol.finish_launching(["pymol", "-cq"])
from pymol import cmd  # noqa: E402
from pymol.Qt import QtCore, QtGui, QtWidgets  # noqa: E402

try:
    from PyQt5 import QtTest
except ImportError:  # pragma: no cover - depends on the PyMOL build
    from PyQt6 import QtTest

QTest = QtTest.QTest
Qt = QtCore.Qt

SETTINGS_INI = os.path.join(DEMO_HOME, "settings.ini")
_RealQSettings = QtCore.QSettings


class _IsolatedSettings(_RealQSettings):
    """QSettings that always lands in the scratch INI file."""

    def __init__(self, *args, **kwargs):
        super().__init__(SETTINGS_INI, _RealQSettings.IniFormat)


QtCore.QSettings = _IsolatedSettings

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

sys.path.insert(0, REPO)
import pymolshortcuts_manager as psm  # noqa: E402

# ---------------------------------------------------------------------------
# Geometry and colors
# ---------------------------------------------------------------------------
WIN_W, WIN_H = 1000, 800
# Three tabs hold more controls than fit in 800 pixels, so their GIFs are
# recorded in a taller window.
TALL_H = 1010
TITLE_H = 28
CAPTION_H = 46
SIDE_W = 420
VIEW_H = 400

COL_TITLE = (222, 224, 228)
COL_TITLE_TEXT = (50, 54, 60)
COL_CAPTION = (31, 41, 51)
COL_CAPTION_TEXT = (255, 255, 255)
COL_SIDE = (24, 26, 30)
COL_BORDER = (120, 124, 130)
COL_CLICK = (255, 140, 0)

STRUCTURE = "1lw9"


def _font(size, mono=False, bold=False):
    """Return a TrueType font, trying a few common families."""
    if mono:
        names = ["DejaVuSansMono.ttf", "Menlo.ttc", "Consolas.ttf", "cour.ttf"]
    elif bold:
        names = ["DejaVuSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf",
                 "Helvetica.ttc"]
    else:
        names = ["DejaVuSans.ttf", "Arial.ttf", "arial.ttf", "Helvetica.ttc"]
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


FONT_CAPTION = _font(19)
FONT_TITLE = _font(14, bold=True)
FONT_MONO = _font(14, mono=True)
FONT_SMALL = _font(13)


def pump(ms=0):
    """Let Qt process pending events, optionally for ``ms`` milliseconds."""
    APP.processEvents()
    if ms:
        QTest.qWait(ms)
        APP.processEvents()


def qimage_to_pil(widget):
    pixmap = widget.grab()
    image = pixmap.toImage().convertToFormat(QtGui.QImage.Format_RGBA8888)
    ptr = image.constBits()
    ptr.setsize(image.byteCount())
    return Image.frombuffer(
        "RGBA", (image.width(), image.height()), bytes(ptr), "raw", "RGBA",
        image.bytesPerLine(), 1,
    ).convert("RGB")


# ---------------------------------------------------------------------------
# PyMOL side: a command log and a ray-traced view
# ---------------------------------------------------------------------------
class PymolSide(object):
    """Record the commands the plugin sends and render the scene on demand."""

    def __init__(self):
        self.log = []
        self.image = None
        self.dirty = True
        self._real_do = cmd.do
        self.scratch = os.path.join(DEMO_HOME, "render")
        os.makedirs(self.scratch, exist_ok=True)

    def install(self):
        side = self

        def logged_do(commands, *args, **kwargs):
            for line in str(commands).splitlines():
                if line.strip():
                    side.log.append(line.strip())
            side.dirty = True
            return side._real_do(commands, *args, **kwargs)

        cmd.do = logged_do

    def reset(self, load=True):
        """Return PyMOL to a clean state and reload the shortcuts."""
        self._real_do("reinitialize")
        self._real_do("run %s" % os.path.join(REPO, "pymolshortcuts.py"))
        self.log = []
        if load:
            self.load_structure()
        self.dirty = True

    def load_structure(self):
        os.chdir(self.scratch)
        try:
            cmd.fetch(STRUCTURE, async_=0, quiet=1)
        except Exception as exc:  # pragma: no cover - network dependent
            print("fetch failed (%s); building a helix instead" % exc)
        if cmd.count_atoms() == 0:
            cmd.fab("ACDEFGHIKLMNPQRSTVWYACDEFGHIKLMNPQRSTVWY", "demo", ss=1)
        cmd.orient()
        self.log.append("fetch %s" % STRUCTURE)

    def render(self):
        if not self.dirty and self.image is not None:
            return self.image
        path = os.path.join(self.scratch, "view.png")
        if os.path.exists(path):
            os.remove(path)
        if cmd.count_atoms() == 0:
            self.image = Image.new("RGB", (SIDE_W, VIEW_H), (0, 0, 0))
        else:
            cmd.png(path, width=SIDE_W, height=VIEW_H, dpi=-1, ray=1, quiet=1)
            shot = Image.open(path).convert("RGBA")
            backdrop = Image.new("RGBA", shot.size, (0, 0, 0, 255))
            backdrop.alpha_composite(shot)
            self.image = backdrop.convert("RGB")
        self.dirty = False
        return self.image


SIDE = PymolSide()


# ---------------------------------------------------------------------------
# Recorder
# ---------------------------------------------------------------------------
class Recorder(object):
    """Collect frames of the dialog while a scene script drives it."""

    def __init__(self, dialog, with_side=False):
        self.dialog = dialog
        self.with_side = with_side
        self.frames = []
        self.side_views = []
        self.caption_text = ""
        self.win_h = dialog.height()
        self.x0 = SIDE_W + 1 if with_side else 0
        self.y0 = TITLE_H
        self.cursor = (self.x0 + WIN_W * 0.55, self.y0 + self.win_h * 0.6)
        self.width = self.x0 + WIN_W
        self.height = TITLE_H + self.win_h + CAPTION_H

    # -- geometry ----------------------------------------------------------
    def _origin(self):
        return self.dialog.mapToGlobal(QtCore.QPoint(0, 0))

    def to_canvas(self, widget, pos=None):
        if pos is None:
            pos = widget.rect().center()
        point = widget.mapToGlobal(pos) - self._origin()
        return (self.x0 + point.x(), self.y0 + point.y())

    # -- frame assembly ----------------------------------------------------
    def _overlays(self):
        result = []
        for widget in APP.topLevelWidgets():
            if widget is self.dialog or not widget.isVisible():
                continue
            if widget.width() < 4 or widget.height() < 4:
                continue
            result.append(widget)
        return result

    def _draw_bar(self, draw, x, y, width, text, height=TITLE_H):
        draw.rectangle([x, y, x + width - 1, y + height - 1], fill=COL_TITLE)
        draw.line([x, y + height - 1, x + width - 1, y + height - 1],
                  fill=COL_BORDER)
        box = draw.textbbox((0, 0), text, font=FONT_TITLE)
        draw.text((x + (width - (box[2] - box[0])) // 2,
                   y + (height - (box[3] - box[1])) // 2 - box[1]),
                  text, font=FONT_TITLE, fill=COL_TITLE_TEXT)

    def _draw_side(self, canvas, draw):
        self._draw_bar(draw, 0, 0, SIDE_W, "PyMOL viewer (ray traced)")
        draw.rectangle([0, TITLE_H, SIDE_W - 1, TITLE_H + self.win_h - 1],
                       fill=COL_SIDE)
        view = SIDE.render()
        if not any(view is seen for seen in self.side_views):
            self.side_views.append(view)
        canvas.paste(view, (0, TITLE_H))
        top = TITLE_H + VIEW_H
        draw.line([0, top, SIDE_W - 1, top], fill=COL_BORDER)
        draw.text((10, top + 8), "Commands sent to PyMOL", font=FONT_SMALL,
                  fill=(160, 166, 174))
        line_h = 20
        room = (TITLE_H + self.win_h - (top + 32)) // line_h
        for i, line in enumerate(SIDE.log[-room:]):
            text = "PyMOL> " + line
            if len(text) > 46:
                text = text[:45] + "…"
            draw.text((10, top + 32 + i * line_h), text, font=FONT_MONO,
                      fill=(120, 230, 140))
        draw.line([SIDE_W, 0, SIDE_W, TITLE_H + self.win_h - 1], fill=COL_BORDER)

    def compose(self, ripple=False):
        pump()
        canvas = Image.new("RGB", (self.width, self.height), COL_SIDE)
        draw = ImageDraw.Draw(canvas)
        if self.with_side:
            self._draw_side(canvas, draw)
        self._draw_bar(draw, self.x0, 0, WIN_W, self.dialog.windowTitle())
        canvas.paste(qimage_to_pil(self.dialog), (self.x0, self.y0))

        overlays = self._overlays()
        if any(isinstance(w, QtWidgets.QDialog) for w in overlays):
            shade = Image.new("RGB", (WIN_W, self.win_h), (0, 0, 0))
            region = canvas.crop((self.x0, self.y0, self.x0 + WIN_W,
                                  self.y0 + self.win_h))
            canvas.paste(Image.blend(region, shade, 0.28), (self.x0, self.y0))
        for widget in overlays:
            x, y = self.to_canvas(widget, QtCore.QPoint(0, 0))
            shot = qimage_to_pil(widget)
            is_dialog = isinstance(widget, QtWidgets.QDialog)
            bar = 24 if is_dialog else 0
            draw.rectangle([x - 1, y - bar - 1, x + shot.width,
                            y + shot.height], outline=COL_BORDER)
            canvas.paste(shot, (x, y))
            if is_dialog:
                self._draw_bar(draw, x, y - bar, shot.width,
                               widget.windowTitle(), height=bar)

        # Caption strip
        top = TITLE_H + self.win_h
        draw.rectangle([0, top, self.width, self.height], fill=COL_CAPTION)
        if self.caption_text:
            box = draw.textbbox((0, 0), self.caption_text, font=FONT_CAPTION)
            draw.text(((self.width - (box[2] - box[0])) // 2,
                       top + (CAPTION_H - (box[3] - box[1])) // 2 - box[1]),
                      self.caption_text, font=FONT_CAPTION,
                      fill=COL_CAPTION_TEXT)

        cx, cy = self.cursor
        if ripple:
            ring = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            ring_draw = ImageDraw.Draw(ring)
            ring_draw.ellipse([cx - 16, cy - 16, cx + 16, cy + 16],
                              fill=COL_CLICK + (110,),
                              outline=COL_CLICK + (230,), width=2)
            canvas = Image.alpha_composite(canvas.convert("RGBA"),
                                           ring).convert("RGB")
            draw = ImageDraw.Draw(canvas)
        arrow = [(0, 0), (0, 17), (4.5, 13), (8, 20.5), (10.5, 19.3),
                 (7.2, 12), (12.5, 12)]
        draw.polygon([(cx + ax * 1.25, cy + ay * 1.25) for ax, ay in arrow],
                     fill=(255, 255, 255), outline=(0, 0, 0))
        return canvas

    # -- recording primitives ---------------------------------------------
    def snap(self, ms=60, ripple=False):
        self.frames.append((self.compose(ripple=ripple), int(ms)))

    def hold(self, seconds):
        self.snap(ms=seconds * 1000)

    def caption(self, text, seconds=0.0):
        self.caption_text = text
        if seconds:
            self.hold(seconds)

    def move(self, widget, pos=None):
        target = self.to_canvas(widget, pos)
        sx, sy = self.cursor
        distance = math.hypot(target[0] - sx, target[1] - sy)
        steps = int(max(3, min(12, distance / 45)))
        for i in range(1, steps + 1):
            t = i / float(steps)
            ease = t * t * (3 - 2 * t)
            self.cursor = (sx + (target[0] - sx) * ease,
                           sy + (target[1] - sy) * ease)
            self.snap(ms=35)

    def click(self, widget, pos=None, modal=None, double=False, settle=0.35):
        """Move to ``widget``, click it, and record the result.

        ``modal`` is a callable that drives a dialog the click opens. It
        runs inside the dialog's event loop and must close the dialog.
        """
        self.move(widget, pos)
        self.snap(ms=110, ripple=True)
        if pos is None:
            pos = widget.rect().center()
        if modal is not None:
            QtCore.QTimer.singleShot(150, lambda: self._run_modal(modal))
        if double:
            QTest.mouseDClick(widget, Qt.LeftButton, Qt.NoModifier, pos)
        else:
            QTest.mouseClick(widget, Qt.LeftButton, Qt.NoModifier, pos)
        pump(20)
        self.hold(settle)

    def _run_modal(self, script):
        box = APP.activeModalWidget()
        if box is None:
            return
        try:
            centre = self.dialog.mapToGlobal(self.dialog.rect().center())
            box.move(centre - box.rect().center())
            pump(30)
            script(box)
        finally:
            if box.isVisible():
                box.close()

    def press_modal_button(self, box, label):
        """Click the button of a modal dialog whose text contains ``label``."""
        for button in box.findChildren(QtWidgets.QAbstractButton):
            if label.lower() in button.text().replace("&", "").lower():
                self.click(button, settle=0.05)
                return
        box.close()

    def type(self, widget, text, chunk=1, ms=55, focus_click=True):
        if focus_click:
            self.click(widget, settle=0.15)
        widget.setFocus()
        i = 0
        while i < len(text):
            piece = text[i:i + chunk]
            for ch in piece:
                if ch == "\n":
                    QTest.keyClick(widget, Qt.Key_Return)
                else:
                    QTest.keyClicks(widget, ch)
            i += chunk
            self.snap(ms=ms)

    def clear_text(self, widget):
        self.click(widget, settle=0.1)
        widget.clear()
        self.hold(0.3)

    def tab(self, tab_widget, index):
        bar = tab_widget.tabBar()
        tab_widget.setCurrentIndex(tab_widget.currentIndex())
        self.click(bar, bar.tabRect(index).center(), settle=0.5)

    def pick(self, combo, text):
        """Open a combo box and choose the entry ``text``."""
        self.click(combo, settle=0.5)
        index = combo.findText(text)
        view = combo.view()
        if index >= 0 and view.isVisible():
            model_index = combo.model().index(index, combo.modelColumn())
            view.scrollTo(model_index)
            pump()
            self.snap(ms=200)
            rect = view.visualRect(model_index)
            self.click(view.viewport(), rect.center(), settle=0.05)
        combo.hidePopup()
        if index >= 0 and combo.currentIndex() != index:
            combo.setCurrentIndex(index)
        pump(30)
        self.hold(0.6)

    def row(self, view, model_index, double=False, settle=0.6, modal=None):
        view.scrollTo(model_index)
        pump()
        rect = view.visualRect(model_index)
        pos = QtCore.QPoint(rect.left() + min(rect.width() // 2, 40),
                            rect.center().y())
        self.click(view.viewport(), pos, double=double, settle=settle,
                   modal=modal)

    def scroll(self, bar, value, seconds=0.8):
        start = bar.value()
        value = max(bar.minimum(), min(bar.maximum(), value))
        steps = max(2, int(seconds / 0.1))
        for i in range(1, steps + 1):
            t = i / float(steps)
            ease = t * t * (3 - 2 * t)
            bar.setValue(int(start + (value - start) * ease))
            self.snap(ms=100)

    # -- output ------------------------------------------------------------
    def save(self, path, dither=False):
        frames = []
        for image, ms in self.frames:
            if frames and frames[-1][0].tobytes() == image.tobytes():
                frames[-1] = (frames[-1][0], frames[-1][1] + ms)
            else:
                frames.append((image, ms))

        # One shared palette keeps flat interface colors stable across frames.
        sample = frames[:: max(1, len(frames) // 16)][:16]
        thumb_w = self.width // 2
        thumb_h = self.height // 2
        # The molecule images get a row of their own at full size. They are
        # on screen for few frames, and without this their colors would be
        # crowded out of the palette by the grays of the dialog.
        views = self.side_views if self.with_side else []
        sheet = Image.new("RGB", (max(thumb_w * 4, SIDE_W * len(views)),
                                  thumb_h * 4 + (VIEW_H if views else 0)))
        for i, (image, _) in enumerate(sample):
            sheet.paste(image.resize((thumb_w, thumb_h)),
                        ((i % 4) * thumb_w, (i // 4) * thumb_h))
        for i, view in enumerate(views):
            sheet.paste(view, (i * SIDE_W, thumb_h * 4))
        palette = sheet.quantize(colors=255, method=Image.MEDIANCUT)
        mode = Image.FLOYDSTEINBERG if dither else Image.NONE
        indexed = [image.quantize(palette=palette, dither=mode)
                   for image, _ in frames]
        durations = [max(20, ms) for _, ms in frames]
        indexed[0].save(path, save_all=True, append_images=indexed[1:],
                        duration=durations, loop=0, optimize=False,
                        disposal=1)
        total = sum(durations) / 1000.0
        print("  wrote %s  (%d frames, %.1f s, %.0f kB)" % (
            os.path.relpath(path, REPO), len(indexed), total,
            os.path.getsize(path) / 1024.0))


# ---------------------------------------------------------------------------
# Scene support
# ---------------------------------------------------------------------------
def reset_state():
    """Remove everything a previous scene stored."""
    for name in ("history.json", "favorites.json", "tags.json"):
        path = os.path.join(DEMO_HOME, ".pymolshortcuts", name)
        if os.path.exists(path):
            os.remove(path)
    shutil.rmtree(os.path.join(DEMO_HOME, ".pymolshortcuts", "agent"),
                  ignore_errors=True)
    if os.path.exists(SETTINGS_INI):
        os.remove(SETTINGS_INI)


def new_dialog(history=(), favorites=(), height=WIN_H):
    reset_state()
    dialog = psm.PyMOLShortcutsPlugin()
    dialog.resize(WIN_W, height)
    dialog.show()
    pump(50)
    for name in history:
        dialog.history_tab.add_to_history(name)
    for name, category in favorites:
        dialog.favorites_tab.add_favorite(name, category)
    pump(20)
    return dialog


def close_dialog(dialog):
    for widget in APP.topLevelWidgets():
        if widget is not dialog and widget.isVisible():
            widget.close()
    dialog.close()
    dialog.deleteLater()
    pump(30)


def shortcut_index(tab, name):
    """Return the proxy-model index of the shortcut called ``name``."""
    proxy = tab.proxy_model
    for row in range(proxy.rowCount()):
        index = proxy.index(row, 0)
        if str(proxy.data(index)) == name:
            return index
    raise LookupError("shortcut %s is not in the filtered table" % name)


def select_main_tab(rec, dialog, widget):
    rec.tab(dialog.tabs, dialog.tabs.indexOf(widget))


# ---------------------------------------------------------------------------
# Scenes, one per tab
# ---------------------------------------------------------------------------
def scene_shortcuts(rec, dialog):
    tab = dialog.shortcuts_tab
    count = len(tab.shortcuts)
    rec.caption("The Shortcuts tab lists all %d shortcuts" % count, 1.6)
    rec.caption("Type in the search box to filter by name, tag, or description")
    rec.type(tab.search_edit, "ambient", ms=110)
    rec.hold(1.0)
    rec.caption("Select a row to read its documentation")
    rec.row(tab.table_view, shortcut_index(tab, "AO"), settle=1.6)
    bar = tab.details_text.verticalScrollBar()
    rec.scroll(bar, bar.maximum(), seconds=1.4)
    rec.hold(0.8)
    rec.caption("Star the shortcut to keep it on the Favorites tab")
    rec.click(tab.favorite_btn, settle=1.2)
    rec.caption("Execute Shortcut runs it in PyMOL")
    rec.click(tab.execute_btn, settle=1.2)
    rec.caption("Clear the search, then filter by tag instead")
    rec.clear_text(tab.search_edit)
    rec.pick(tab.tag_filter_combo, "publication")
    rec.hold(0.8)
    rec.caption("Send to Prompt copies the PML code so that you can edit it first")
    rec.row(tab.table_view, tab.proxy_model.index(0, 0), settle=0.8)

    def prompt_dialog(box):
        rec.hold(2.6)
        rec.press_modal_button(box, "OK")

    rec.click(tab.send_to_prompt_btn, modal=prompt_dialog, settle=1.0)


def scene_add_shortcut(rec, dialog):
    tab = dialog.add_shortcut_tab
    select_main_tab(rec, dialog, tab)
    scroll_area = tab.findChild(QtWidgets.QScrollArea)
    bar = scroll_area.verticalScrollBar()

    def show(widget):
        target = widget.mapTo(scroll_area.widget(), QtCore.QPoint(0, 0)).y()
        rec.scroll(bar, target - 60, seconds=0.5)

    rec.caption("Fill in the form to write a new shortcut", 1.2)
    rec.type(tab.name_edit, "whiteBg", ms=70)
    rec.type(tab.desc_edit,
             "Set a white background and turn off depth cueing.", chunk=3)
    show(tab.tags_edit)
    rec.caption("Tags come from a controlled vocabulary")
    rec.type(tab.tags_edit, "rendering, publication", chunk=2)
    tab.tags_edit.completer().popup().hide()
    show(tab.usage_edit)
    rec.type(tab.usage_edit, "whiteBg", chunk=2)
    show(tab.example_edit)
    rec.type(tab.example_edit, "whiteBg", chunk=2)
    show(tab.pml_h_edit)
    rec.caption("Give the PML form and the Python form of the commands")
    rec.type(tab.pml_h_edit, "bg_color white; set depth_cue, 0", chunk=3)
    show(tab.python_edit)
    rec.type(tab.python_edit,
             "def whiteBg():\n    cmd.bg_color('white')\n"
             "    cmd.set('depth_cue', 0)", chunk=3)
    rec.hold(0.8)
    rec.caption("Preview Code assembles the docstring and the cmd.extend line")

    def preview_dialog(box):
        rec.hold(1.4)
        text = box.findChild(QtWidgets.QTextEdit)
        text_bar = text.verticalScrollBar()
        rec.scroll(text_bar, text_bar.maximum(), seconds=2.2)
        rec.hold(1.6)
        rec.press_modal_button(box, "OK")

    rec.click(tab.preview_btn, modal=preview_dialog, settle=0.8)
    rec.caption("Submit Pull Request sends the shortcut to the GitHub repository")
    rec.move(tab.submit_btn)
    rec.hold(2.2)


def scene_ai_assistant(rec, dialog):
    tab = dialog.ai_tab
    select_main_tab(rec, dialog, tab)
    rec.caption("Choose a provider: Claude, OpenAI, Ollama, Gemini, or a custom API", 1.2)
    for index in (1, 2, 3, 4, 0):
        rec.tab(tab.provider_tabs, index)
    rec.caption("Index Shortcuts builds the retrieval index from the shortcuts file")
    rec.click(tab.index_button, settle=2.6)
    rec.caption("Ask a question in plain language")
    rec.type(tab.query_edit,
             "How do I make a black-and-white cartoon for a journal figure?",
             chunk=2)
    rec.hold(0.8)
    rec.caption("Ask AI sends the question and the best matching passages "
                "(an API key is required)")
    rec.move(tab.ask_button)
    rec.hold(3.0)


def scene_agentic_ai(rec, dialog):
    tab = dialog.agentic_tab
    select_main_tab(rec, dialog, tab)
    rec.caption("Harness: point the plugin at a coding agent such as Claude Code or Pi", 1.6)
    rec.pick(tab.harness_combo, tab.harness_combo.itemText(1))
    rec.pick(tab.harness_combo, tab.harness_combo.itemText(0))
    rec.caption("Workbench: describe the shortcut that you want")
    rec.tab(tab.panes, 1)
    rec.type(tab.goal_edit,
             "Color an RNA duplex by base-pair type and look down the "
             "helical axis.", chunk=3)
    rec.type(tab.name_edit, "rnaPairs", ms=70)
    rec.hold(0.6)
    workbench_scroll = tab.panes.widget(1).findChild(QtWidgets.QScrollArea)
    bar = workbench_scroll.verticalScrollBar()
    rec.caption("Generate, write tests, and document, then validate the candidate")
    rec.scroll(bar, bar.maximum() * 0.55, seconds=1.4)
    rec.hold(1.4)
    rec.caption("Nothing touches your shortcuts file until you click an Integrate button")
    rec.scroll(bar, bar.maximum(), seconds=1.2)
    rec.hold(1.6)
    rec.caption("Skills: check the skills that a run may use")
    rec.tab(tab.panes, 2)
    if tab.skills_table.rowCount():
        item = tab.skills_table.item(0, 0)
        rect = tab.skills_table.visualItemRect(item)
        rec.click(tab.skills_table.viewport(),
                  QtCore.QPoint(rect.left() + 12, rect.center().y()),
                  settle=0.2)
        item.setCheckState(Qt.Checked)
        rec.hold(1.2)
    rec.caption("Runs: every stage is logged with its scratch directory")
    rec.tab(tab.panes, 3)
    rec.hold(1.8)


def scene_history(rec, dialog):
    tab = dialog.history_tab
    select_main_tab(rec, dialog, tab)
    rec.caption("The History tab records each shortcut that you run", 2.0)
    rec.caption("Double-click an entry to run it again")
    table = tab.history_table
    row = 0
    for r in range(table.rowCount()):
        if table.item(r, 0).text() == "BW":
            row = r
    index = table.model().index(row, 0)
    rec.row(table, index, settle=0.8)

    def confirm(box):
        rec.hold(1.2)
        rec.press_modal_button(box, "Yes")

    rec.row(table, index, double=True, modal=confirm, settle=0.6)
    rec.caption("The use count and the time stamp are updated", 2.6)


def scene_favorites(rec, dialog):
    tab = dialog.favorites_tab
    select_main_tab(rec, dialog, tab)
    rec.caption("The Favorites tab holds the shortcuts that you starred", 1.8)
    rec.caption("Sort favorites into categories of your own")
    items = tab.favorites_list
    rec.row(items, items.model().index(items.count() - 1, 0), settle=0.6)
    buttons = dict((b.text(), b)
                   for b in tab.findChildren(QtWidgets.QPushButton))

    def category(box):
        rec.hold(0.6)
        edit = box.findChild(QtWidgets.QLineEdit)
        edit.selectAll()
        rec.type(edit, "Figures", ms=80, focus_click=False)
        rec.hold(0.5)
        rec.press_modal_button(box, "OK")

    rec.click(buttons["Set Category"], modal=category, settle=1.0)
    rec.caption("Filter the list by category")
    rec.pick(tab.category_filter, "Figures")
    rec.hold(0.6)
    rec.caption("Execute runs the selected favorite in PyMOL")
    rec.row(items, items.model().index(0, 0), settle=0.5)
    rec.click(buttons["Execute"], settle=1.2)
    rec.pick(tab.category_filter, "All Categories")
    rec.hold(1.2)


def scene_tutorial(rec, dialog):
    tab = dialog.tutorial_tab
    tab.tutorial_list.setCurrentRow(1)
    select_main_tab(rec, dialog, tab)
    rec.caption("The Tutorial tab has seven short walkthroughs", 1.6)
    items = tab.tutorial_list
    for row in (3, 5):
        rec.row(items, items.model().index(row, 0), settle=1.5)
    rec.caption("Run Example sends the listed commands to PyMOL")
    rec.click(tab.run_btn, settle=0.4)
    rec.hold(3.0)
    rec.caption("Copy Commands puts them on the clipboard instead")
    rec.click(tab.copy_btn, settle=1.6)


def scene_citation(rec, dialog):
    tab = dialog.citation_tab
    select_main_tab(rec, dialog, tab)
    rec.caption("The Citation tab has the reference in BibTeX and EndNote formats", 2.0)
    bar = tab.bibtex_text.verticalScrollBar()
    rec.move(tab.bibtex_text)
    rec.scroll(bar, bar.maximum(), seconds=1.2)
    rec.hold(0.6)
    buttons = dict((b.text(), b)
                   for b in tab.findChildren(QtWidgets.QPushButton))
    rec.caption("Copy an entry to the clipboard or save it as a file")
    rec.click(buttons["Copy BibTeX"], settle=1.0)
    rec.click(buttons["Copy EndNote"], settle=1.0)
    rec.move(buttons["Save as .bib file"])
    rec.hold(1.8)


def scene_settings(rec, dialog):
    tab = dialog.settings_tab
    select_main_tab(rec, dialog, tab)
    scroll_area = tab.findChild(QtWidgets.QScrollArea)
    bar = scroll_area.verticalScrollBar()
    rec.caption("The Settings tab keeps preferences between PyMOL sessions", 1.6)
    rec.scroll(bar, bar.maximum(), seconds=2.4)
    rec.hold(0.8)
    rec.caption("Change the theme and the font size")
    rec.pick(tab.theme, "Dark")
    up = QtCore.QPoint(tab.font_size.width() - 8, 6)
    for _ in range(2):
        rec.click(tab.font_size, up, settle=0.2)
    buttons = dict((b.text(), b)
                   for b in tab.findChildren(QtWidgets.QPushButton))

    def saved(box):
        rec.hold(1.4)
        rec.press_modal_button(box, "OK")

    rec.caption("Save Settings applies the change at once")
    rec.click(buttons["Save Settings"], modal=saved, settle=1.0)
    rec.scroll(bar, 0, seconds=1.6)
    rec.hold(1.0)
    rec.caption("The whole dialog follows the new theme")
    select_main_tab(rec, dialog, dialog.shortcuts_tab)
    rec.hold(2.2)


def scene_links(rec, dialog):
    tab = dialog.links_tab
    select_main_tab(rec, dialog, tab)
    rec.caption("The Links tab collects documentation and related resources", 1.8)
    bar = tab.links_browser.verticalScrollBar()
    rec.move(tab.links_browser)
    rec.caption("Each link opens in your web browser")
    rec.scroll(bar, bar.maximum() * 0.5, seconds=2.4)
    rec.hold(1.0)
    rec.scroll(bar, bar.maximum(), seconds=2.4)
    rec.hold(1.8)


def scene_installation(rec, dialog):
    tab = dialog.install_tab
    select_main_tab(rec, dialog, tab)
    rec.caption("The Installation tab reports the system and the active shortcuts file", 2.2)
    rec.caption("Load another copy from a local file or from GitHub")
    rec.click(tab.github_radio, QtCore.QPoint(10, tab.github_radio.height() // 2),
              settle=1.4)
    rec.click(tab.local_file_radio,
              QtCore.QPoint(10, tab.local_file_radio.height() // 2), settle=1.0)
    rec.caption("Check whether the psico package is present")
    rec.click(tab.check_psico_btn, settle=2.0)
    rec.caption("Check whether pyqtdarktheme is present")
    rec.click(tab.check_darktheme_btn, settle=2.4)


def scene_operation(rec, dialog):
    tab = dialog.shortcuts_tab
    rec.caption("Plugin > PyMOL Shortcuts Manager opens the dialog beside the viewer", 2.2)
    rec.caption("Find a shortcut by typing part of its name, tag, or description")
    rec.type(tab.search_edit, "ambient", ms=110)
    rec.row(tab.table_view, shortcut_index(tab, "AO"), settle=1.0)
    rec.caption("Execute Shortcut sends AO to PyMOL: ambient occlusion in one click")
    rec.click(tab.execute_btn, settle=3.0)
    rec.caption("Try another: BW makes a black-and-white cartoon")
    rec.clear_text(tab.search_edit)
    rec.type(tab.search_edit, "black", ms=110, focus_click=False)
    rec.row(tab.table_view, shortcut_index(tab, "BW"), settle=0.8)
    rec.caption("A double-click on the row runs it as well")
    rec.row(tab.table_view, shortcut_index(tab, "BW"), double=True, settle=3.0)
    rec.caption("Star the ones that you use most")
    rec.click(tab.favorite_btn, settle=1.0)
    select_main_tab(rec, dialog, dialog.favorites_tab)
    rec.hold(1.4)
    rec.caption("Every run is logged on the History tab")
    select_main_tab(rec, dialog, dialog.history_tab)
    rec.hold(2.6)


SCENES = [
    # name, function, options
    ("Operation", scene_operation, dict(side=True, load=True)),
    ("Shortcuts", scene_shortcuts, dict(load=True)),
    ("AddShortcut", scene_add_shortcut, dict()),
    ("AIAssistant", scene_ai_assistant, dict(height=TALL_H)),
    ("AgenticAI", scene_agentic_ai, dict(height=TALL_H)),
    ("History", scene_history, dict(load=True, history=("AO", "BW", "CBSS"))),
    ("Favorites", scene_favorites, dict(
        load=True,
        favorites=(("AO", "Uncategorized"), ("CBSS", "Uncategorized"),
                   ("BW", "Uncategorized")))),
    ("Tutorial", scene_tutorial, dict(side=True, load=False)),
    ("Citation", scene_citation, dict()),
    ("Settings", scene_settings, dict()),
    ("Links", scene_links, dict()),
    ("Installation", scene_installation, dict(height=TALL_H)),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--outdir",
                        default=os.path.join(REPO, "docs", "images"))
    parser.add_argument("--only", nargs="*", default=None,
                        help="scene names, for example: Shortcuts Operation")
    args = parser.parse_args()
    os.makedirs(args.outdir, exist_ok=True)

    SIDE.install()
    psm.cmd = cmd
    wanted = set(args.only) if args.only else None
    unknown = (wanted or set()) - set(name for name, _, _ in SCENES)
    if unknown:
        parser.error("unknown scene: %s" % ", ".join(sorted(unknown)))

    selected = [name for name, _, _ in SCENES
                if not wanted or name in wanted]
    if len(selected) > 1:
        # One process per scene, so that no PyMOL or Qt state carries over.
        import subprocess
        failed = []
        for name in selected:
            code = subprocess.call([sys.executable, os.path.abspath(__file__),
                                    "--outdir", args.outdir, "--only", name],
                                   env=dict(os.environ, GIF_DEMO_HOME=DEMO_HOME))
            if code:
                failed.append(name)
        if failed:
            print("FAILED: %s" % ", ".join(failed))
        sys.stdout.flush()
        os._exit(1 if failed else 0)

    for name, scene, options in SCENES:
        if name not in selected:
            continue
        print("%s" % name)
        started = time.time()
        SIDE.reset(load=options.get("load", False))
        dialog = new_dialog(history=options.get("history", ()),
                            favorites=options.get("favorites", ()),
                            height=options.get("height", WIN_H))
        SIDE.log = [line for line in SIDE.log if line.startswith("fetch")]
        recorder = Recorder(dialog, with_side=options.get("side", False))
        try:
            scene(recorder, dialog)
            recorder.save(os.path.join(args.outdir, name + ".gif"),
                          dither=options.get("side", False))
        finally:
            close_dialog(dialog)
        print("  %.0f s" % (time.time() - started))

    # Leave without waiting for PyMOL's own threads.
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
