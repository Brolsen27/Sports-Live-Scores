"""
Live sports score widget (prototype) - NBA + NHL

Setup:   py -m pip install PySide6 tzdata
Run:     py nba_scores.py

Views (buttons under the header):
  ★ Pinned  - games you've pinned, mixed across all leagues
  NBA / NHL - every game today for that league
Click any game card to pin / unpin it. Pins, theme, time zone and the
selected view are saved between launches.
Resize the window: cards reflow into as many columns as fit.
"""
import os
import sys
import json
import threading
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo, available_timezones

from PySide6.QtCore import Qt, QTimer, Signal, QObject, QSettings
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QPushButton, QScrollArea, QFrame, QDialog, QComboBox, QFormLayout,
    QDialogButtonBox, QMessageBox, QButtonGroup, QLineEdit, QFileDialog, QSlider,
)

# To add a league: add one line here (ESPN sport, ESPN league slug).
LEAGUES = {
    "NBA": ("basketball", "nba"),
    "NHL": ("hockey", "nhl"),
}
PINNED = "Pinned"
VIEWS = [PINNED] + list(LEAGUES)
DEFAULT_VIEW = "NBA"
ORDER = {2: 0, 1: 1, 3: 2}  # live first, then upcoming, then final

POLL_MS = 10_000
CARD_W = 200  # minimum card width used to decide column count
SPACING = 8
SYSTEM_TZ = "System default"


def resource(name):
    """Path to a bundled file; works from source and inside a PyInstaller exe."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


# ---------- data layer ----------

def league_url(name):
    sport, slug = LEAGUES[name]
    return f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{slug}/scoreboard"


def parse(raw, league):
    """Normalize ESPN scoreboard JSON into a league-agnostic game dict."""
    state_map = {"pre": 1, "in": 2, "post": 3}

    def team(c):
        recs = c.get("records") or []
        return {
            "teamTricode": c["team"].get("abbreviation", "?"),
            "record": recs[0].get("summary", "") if recs else "",
            "score": c.get("score", "0"),
        }

    games = []
    for ev in raw.get("events", []):
        comp = ev["competitions"][0]
        by_side = {c["homeAway"]: c for c in comp["competitors"]}
        st = ev["status"]["type"]
        games.append({
            "league": league,
            "key": f"{league}:{ev['id']}",               # unique across leagues
            "status": state_map.get(st.get("state"), 1),  # 1 = upcoming, 2 = live, 3 = final
            "text": st.get("shortDetail", "").strip(),    # "5:42 - 3rd", "Final", "7:30 PM EST"
            "start": ev.get("date", ""),                  # ISO start time in UTC
            "away": team(by_side["away"]),
            "home": team(by_side["home"]),
        })
    games.sort(key=lambda g: ORDER.get(g["status"], 3))
    return games


class Fetcher(QObject):
    done = Signal(str, list)
    failed = Signal(str, str)

    def fetch_all(self):
        for name in LEAGUES:
            threading.Thread(target=self._run, args=(name,), daemon=True).start()

    def _run(self, name):
        try:
            req = urllib.request.Request(league_url(name), headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
                ),
                "Accept": "application/json",
            })
            with urllib.request.urlopen(req, timeout=8) as r:
                raw = json.load(r)
            self.done.emit(name, parse(raw, name))
        except Exception as e:  # network down, endpoint changed, etc.
            self.failed.emit(name, str(e))


# ---------- time zones ----------

def get_tz(name):
    """Return a ZoneInfo, or None for 'System default' / unknown names."""
    if not name or name == SYSTEM_TZ:
        return None
    try:
        return ZoneInfo(name)
    except Exception:
        return None


def tz_choices():
    try:
        zones = sorted(available_timezones())
    except Exception:
        zones = []
    if not zones:  # no tz database installed (common on Windows without tzdata)
        zones = ["UTC", "America/Los_Angeles", "America/Denver", "America/Chicago",
                 "America/New_York", "Europe/London", "Europe/Paris", "Asia/Tokyo"]
    return [SYSTEM_TZ] + zones


# ---------- themes ----------

THEMES = {
    "Dark": dict(bg="#14161a", fg="#e8eaed", card="#1d2025", border="#2a2f37",
                 pinned="#232832", muted="#8b93a0", btn="#23272e", btn_border="#30353d",
                 btn_hover="#2c313a", live="#ff6b6b", live_border="#d64545"),
    "Light": dict(bg="#f4f5f7", fg="#1c1e21", card="#ffffff", border="#d9dce1",
                  pinned="#eaf0fd", muted="#6b7280", btn="#e9ebef", btn_border="#cfd3d9",
                  btn_hover="#dde0e6", live="#c62828", live_border="#d64545"),
}

STYLE_TMPL = """
QWidget { background: @bg@; color: @fg@; font-family: 'Segoe UI', 'SF Pro Text', 'Helvetica Neue', sans-serif; font-size: 13px; }
QScrollArea { border: none; background: transparent; }
QWidget#gridhost, QWidget#viewport { background: transparent; }
QLabel { background: transparent; }
QPushButton { background: @btn@; border: 1px solid @btn_border@; border-radius: 6px; padding: 4px 10px; }
QPushButton:hover { background: @btn_hover@; }
QPushButton:checked { background: #2f5fd0; border-color: #2f5fd0; color: #ffffff; }
QComboBox { background: @btn@; border: 1px solid @btn_border@; border-radius: 6px; padding: 3px 8px; }
QComboBox QAbstractItemView { background: @card@; color: @fg@; selection-background-color: #2f5fd0; selection-color: #ffffff; }
QFrame#card { background: @card_bg@; border: 1px solid @border@; border-radius: 8px; }
QFrame#card[live="true"] { border-color: @live_border@; }
QFrame#card[pinned="true"] { background: @pinned@; }
QLabel#status { color: @muted@; font-size: 11px; }
QLabel#status_live { color: @live@; font-size: 11px; font-weight: 600; }
QLabel#team { font-weight: 600; font-size: 15px; }
QLabel#rec { color: @muted@; font-size: 11px; }
QLabel#score { font-weight: 700; font-size: 18px; }
QLabel#hint { color: @muted@; }
"""


def rgba(hexcolor, alpha):
    h = hexcolor.lstrip("#")
    return f"rgba({int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)}, {alpha})"


def make_style(theme, translucent=False):
    """translucent=True lets a background image show through the game cards."""
    c = dict(THEMES.get(theme, THEMES["Dark"]))
    c["card_bg"] = rgba(c["card"], 215) if translucent else c["card"]
    if translucent:
        c["pinned"] = rgba(c["pinned"], 225)
    s = STYLE_TMPL
    for k, v in c.items():
        s = s.replace(f"@{k}@", v)
    return s


# ---------- UI ----------

class Card(QFrame):
    clicked = Signal(str)

    def __init__(self, g, pinned, status_text, badge=""):
        super().__init__()
        self.key = g["key"]
        live = g["status"] == 2
        self.setObjectName("card")
        self.setProperty("live", live)
        self.setProperty("pinned", pinned)
        self.setCursor(Qt.PointingHandCursor)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(2)

        text = ("● " if live else "") + (f"{badge} · " if badge else "") + status_text
        text += "   ★" if pinned else ""
        status = QLabel(text)
        status.setObjectName("status_live" if live else "status")
        lay.addWidget(status)

        for side in ("away", "home"):
            t = g[side]
            row = QHBoxLayout()
            name = QLabel(t["teamTricode"])
            name.setObjectName("team")
            rec = QLabel(t["record"])
            rec.setObjectName("rec")
            score = QLabel("–" if g["status"] == 1 else str(t["score"]))
            score.setObjectName("score")
            row.addWidget(name)
            row.addWidget(rec)
            row.addStretch()
            row.addWidget(score)
            lay.addLayout(row)

    def mousePressEvent(self, e):
        self.clicked.emit(self.key)


class SettingsDialog(QDialog):
    def __init__(self, parent, theme, tz, bg_path, bg_dim):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(400)

        self.theme_box = QComboBox()
        self.theme_box.addItems(list(THEMES))
        self.theme_box.setCurrentText(theme)

        self.tz_box = QComboBox()
        self.tz_box.setEditable(True)  # type to search, e.g. "America/New"
        self.tz_box.addItems(tz_choices())
        self.tz_box.setCurrentText(tz)

        self.bg_edit = QLineEdit(bg_path)
        self.bg_edit.setPlaceholderText("None")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.pick_image)
        clear = QPushButton("Clear")
        clear.clicked.connect(lambda: self.bg_edit.setText(""))
        bg_row = QHBoxLayout()
        bg_row.addWidget(self.bg_edit)
        bg_row.addWidget(browse)
        bg_row.addWidget(clear)

        self.dim_slider = QSlider(Qt.Horizontal)
        self.dim_slider.setRange(0, 95)
        self.dim_slider.setValue(bg_dim)
        self.dim_label = QLabel(f"{bg_dim}%")
        self.dim_slider.valueChanged.connect(lambda v: self.dim_label.setText(f"{v}%"))
        dim_row = QHBoxLayout()
        dim_row.addWidget(self.dim_slider)
        dim_row.addWidget(self.dim_label)

        form = QFormLayout()
        form.addRow("Theme", self.theme_box)
        form.addRow("Time zone", self.tz_box)
        form.addRow("Background image", bg_row)
        form.addRow("Dimming", dim_row)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(buttons)

    def pick_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose background image", "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp *.ico)")
        if path:
            self.bg_edit.setText(path)

    def values(self):
        return (self.theme_box.currentText(), self.tz_box.currentText().strip(),
                self.bg_edit.text().strip(), self.dim_slider.value())


class ScoreWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Live Scores")
        self.resize(480, 320)
        self.setMinimumSize(270, 120)

        self.store = QSettings("LiveScoresWidget", "LiveScores")
        self.theme = str(self.store.value("theme", "Dark"))
        self.tz = str(self.store.value("timezone", SYSTEM_TZ))
        self.view = str(self.store.value("view", DEFAULT_VIEW))
        if self.theme not in THEMES:
            self.theme = "Dark"
        if self.view not in VIEWS:
            self.view = DEFAULT_VIEW
        try:
            self.pins = set(json.loads(str(self.store.value("pins", "[]"))))
        except Exception:
            self.pins = set()

        self.bg_path = str(self.store.value("bg_path", ""))
        try:
            self.bg_dim = int(self.store.value("bg_dim", 65))
        except Exception:
            self.bg_dim = 65
        self.bg_pix = None
        self._bg_cache = (None, None)  # (size, scaled pixmap)
        self.load_bg()

        self.games = {}    # league name -> list of games
        self.errors = {}   # league name -> last error message
        self.cols = 0

        # header row 1: status + settings
        self.updated = QLabel("")
        self.updated.setObjectName("hint")
        self.settings_btn = QPushButton("⚙")
        self.settings_btn.setToolTip("Settings")
        self.settings_btn.clicked.connect(self.open_settings)
        self.top_btn = QPushButton("Always on top")
        self.top_btn.setCheckable(True)
        self.top_btn.toggled.connect(self.set_on_top)

        row1 = QHBoxLayout()
        row1.addWidget(self.updated)
        row1.addStretch()
        row1.addWidget(self.settings_btn)
        row1.addWidget(self.top_btn)

        # header row 2: view selector
        self.view_group = QButtonGroup(self)
        self.view_group.setExclusive(True)
        self.view_btns = {}
        row2 = QHBoxLayout()
        for v in VIEWS:
            b = QPushButton(v)
            b.setCheckable(True)
            b.setChecked(v == self.view)
            b.clicked.connect(lambda _checked=False, v=v: self.set_view(v))
            self.view_group.addButton(b)
            self.view_btns[v] = b
            row2.addWidget(b)
        row2.addStretch()

        # card grid
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(SPACING)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setAlignment(Qt.AlignTop)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.grid_host)
        self.grid_host.setObjectName("gridhost")
        scroll.viewport().setObjectName("viewport")
        self.grid_host.setAutoFillBackground(False)
        scroll.viewport().setAutoFillBackground(False)

        root = QVBoxLayout(self)
        root.addLayout(row1)
        root.addLayout(row2)
        root.addWidget(scroll)

        # data
        self.fetcher = Fetcher()
        self.fetcher.done.connect(self.on_data)
        self.fetcher.failed.connect(self.on_error)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.fetcher.fetch_all)
        self.timer.start(POLL_MS)
        self.fetcher.fetch_all()
        self.render()

    # --- settings ---
    def open_settings(self):
        dlg = SettingsDialog(self, self.theme, self.tz, self.bg_path, self.bg_dim)
        if dlg.exec() != QDialog.Accepted:
            return
        theme, tz, bg_path, bg_dim = dlg.values()
        if tz != SYSTEM_TZ and get_tz(tz) is None:
            QMessageBox.warning(
                self, "Time zone not found",
                f"Couldn't find the time zone '{tz}'. Using the system default instead.\n\n"
                "On Windows you may need:  py -m pip install tzdata")
            tz = SYSTEM_TZ
        self.theme, self.tz, self.bg_path, self.bg_dim = theme, tz, bg_path, bg_dim
        self.load_bg()
        if self.bg_path and self.bg_pix is None:
            QMessageBox.warning(self, "Image not loaded",
                                f"Couldn't load the image:\n{self.bg_path}")
            self.bg_path = ""
        self.store.setValue("theme", self.theme)
        self.store.setValue("timezone", self.tz)
        self.store.setValue("bg_path", self.bg_path)
        self.store.setValue("bg_dim", self.bg_dim)
        self.apply_style()
        self.render()

    def apply_style(self):
        QApplication.instance().setStyleSheet(make_style(self.theme, self.bg_pix is not None))
        self.update()

    # --- background image ---
    def load_bg(self):
        self.bg_pix = None
        self._bg_cache = (None, None)
        if self.bg_path and os.path.exists(self.bg_path):
            pm = QPixmap(self.bg_path)
            if not pm.isNull():
                if max(pm.width(), pm.height()) > 1600:  # keep memory and repaint cost down
                    pm = pm.scaled(1600, 1600, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.bg_pix = pm

    def paintEvent(self, e):
        p = QPainter(self)
        base = QColor(THEMES[self.theme]["bg"])
        p.fillRect(self.rect(), base)
        if self.bg_pix is not None:
            size = self.size()
            if self._bg_cache[0] != size:
                scaled = self.bg_pix.scaled(size, Qt.KeepAspectRatioByExpanding,
                                            Qt.SmoothTransformation)
                self._bg_cache = (size, scaled)
            scaled = self._bg_cache[1]
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            p.drawPixmap(x, y, scaled)
            veil = QColor(base)
            veil.setAlpha(int(255 * self.bg_dim / 100))
            p.fillRect(self.rect(), veil)  # dims the image so text stays readable
        p.end()

    # --- state changes ---
    def set_on_top(self, on):
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        self.show()  # changing flags hides the window

    def set_view(self, view):
        self.view = view
        self.store.setValue("view", view)
        self.render()

    def toggle_pin(self, key):
        self.pins.symmetric_difference_update({key})
        self.save_pins()
        self.render()

    def save_pins(self):
        self.store.setValue("pins", json.dumps(sorted(self.pins)))

    def on_data(self, league, games):
        self.games[league] = games
        self.errors.pop(league, None)
        # drop pins for games that are no longer on this league's scoreboard
        current = {g["key"] for g in games}
        stale = {p for p in self.pins if p.startswith(league + ":") and p not in current}
        if stale:
            self.pins -= stale
            self.save_pins()
        tz = get_tz(self.tz)
        now = datetime.now(tz) if tz else datetime.now()
        self.updated.setText("updated " + now.strftime("%I:%M:%S %p").lstrip("0"))
        self.render()

    def on_error(self, league, msg):
        self.errors[league] = msg
        self.updated.setText("offline – retrying")
        self.render()

    # --- rendering ---
    def status_text(self, g):
        """Upcoming games show their start time in the chosen time zone."""
        if g["status"] == 1 and g.get("start"):
            try:
                dt = datetime.fromisoformat(g["start"].replace("Z", "+00:00"))
                tz = get_tz(self.tz)
                local = dt.astimezone(tz) if tz else dt.astimezone()
                t = local.strftime("%I:%M %p").lstrip("0")
                return f"{t} {local.strftime('%Z')}" if tz else t
            except Exception:
                pass
        return g["text"]

    def visible_games(self):
        if self.view == PINNED:
            games = [g for name in LEAGUES for g in self.games.get(name, [])
                     if g["key"] in self.pins]
            games.sort(key=lambda g: ORDER.get(g["status"], 3))  # stable: keeps league order
            return games
        return self.games.get(self.view, [])

    def empty_message(self):
        if self.view == PINNED:
            if not self.games:
                if self.errors:
                    return "Can't reach the score feeds.\n\n" + next(iter(self.errors.values()))
                return "Loading…"
            return f"No pinned games yet.\n\nOpen {' or '.join(LEAGUES)} and click a game to pin it."
        if self.view in self.errors and self.view not in self.games:
            return f"Can't reach the {self.view} feed.\n\n{self.errors[self.view]}"
        if self.view not in self.games:
            return "Loading…"
        return f"No {self.view} games today."

    def render(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()

        self.view_btns[PINNED].setText(f"★ Pinned ({len(self.pins)})" if self.pins else "★ Pinned")

        games = self.visible_games()
        if not games:
            lbl = QLabel(self.empty_message())
            lbl.setObjectName("hint")
            lbl.setWordWrap(True)
            self.grid.addWidget(lbl, 0, 0)
            return

        self.cols = max(1, self.width() // (CARD_W + SPACING))
        for i, g in enumerate(games):
            badge = g["league"] if self.view == PINNED else ""
            card = Card(g, g["key"] in self.pins, self.status_text(g), badge)
            card.clicked.connect(self.toggle_pin)
            self.grid.addWidget(card, i // self.cols, i % self.cols)
        for c in range(self.cols):
            self.grid.setColumnStretch(c, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        new_cols = max(1, self.width() // (CARD_W + SPACING))
        if new_cols != self.cols and self.games:
            self.render()


if __name__ == "__main__":
    if sys.platform == "win32":
        # Gives the app its own taskbar identity so Windows shows our icon, not Python's
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LiveScoresWidget.LiveScores")

    app = QApplication(sys.argv)
    icon_path = resource("icon.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    win = ScoreWindow()
    win.apply_style()
    win.show()
    sys.exit(app.exec())
