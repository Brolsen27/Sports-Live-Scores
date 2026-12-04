"""
Live NBA score widget (prototype)

Setup:   py -m pip install PySide6 tzdata
Run:     py nba_scores.py

- Click a game card to pin / unpin it.
- Collapsed view: pinned games (else live + upcoming games, else everything).
- "Expand" shows every game today.
- Resize the window: cards reflow into as many columns as fit.
- ⚙ opens settings (theme and time zone, saved between launches).
"""
import sys
import json
import time
import threading
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo, available_timezones

from PySide6.QtCore import Qt, QTimer, Signal, QObject, QSettings
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QPushButton, QScrollArea, QFrame, QDialog, QComboBox, QFormLayout,
    QDialogButtonBox, QMessageBox,
)

SPORT, LEAGUE = "basketball", "nba"   # later: ("hockey", "nhl"), ("football", "nfl"), ...
URL = f"https://site.api.espn.com/apis/site/v2/sports/{SPORT}/{LEAGUE}/scoreboard"
POLL_MS = 20_000
CARD_W = 200  # minimum card width used to decide column count
SPACING = 8
SYSTEM_TZ = "System default"


# ---------- data layer (swap this out per league later) ----------

def parse(raw):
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
            "id": ev["id"],
            "status": state_map.get(st.get("state"), 1),  # 1 = upcoming, 2 = live, 3 = final
            "text": st.get("shortDetail", "").strip(),     # "5:42 - 3rd", "Final", "7:30 PM EST"
            "start": ev.get("date", ""),                   # ISO start time in UTC
            "away": team(by_side["away"]),
            "home": team(by_side["home"]),
        })
    # live first, then upcoming, then final
    order = {2: 0, 1: 1, 3: 2}
    games.sort(key=lambda g: order.get(g["status"], 3))
    return games


class Fetcher(QObject):
    done = Signal(list)
    failed = Signal(str)

    def fetch(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            req = urllib.request.Request(URL, headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
                ),
                "Accept": "application/json",
            })
            with urllib.request.urlopen(req, timeout=8) as r:
                raw = json.load(r)
            self.done.emit(parse(raw))
        except Exception as e:  # network down, endpoint changed, etc.
            self.failed.emit(str(e))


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
QScrollArea { border: none; }
QPushButton { background: @btn@; border: 1px solid @btn_border@; border-radius: 6px; padding: 4px 10px; }
QPushButton:hover { background: @btn_hover@; }
QPushButton:checked { background: #2f5fd0; border-color: #2f5fd0; color: #ffffff; }
QComboBox { background: @btn@; border: 1px solid @btn_border@; border-radius: 6px; padding: 3px 8px; }
QComboBox QAbstractItemView { background: @card@; color: @fg@; selection-background-color: #2f5fd0; selection-color: #ffffff; }
QFrame#card { background: @card@; border: 1px solid @border@; border-radius: 8px; }
QFrame#card[live="true"] { border-color: @live_border@; }
QFrame#card[pinned="true"] { background: @pinned@; }
QLabel#status { color: @muted@; font-size: 11px; }
QLabel#status_live { color: @live@; font-size: 11px; font-weight: 600; }
QLabel#team { font-weight: 600; font-size: 15px; }
QLabel#rec { color: @muted@; font-size: 11px; }
QLabel#score { font-weight: 700; font-size: 18px; }
QLabel#title { font-weight: 700; font-size: 14px; }
QLabel#hint { color: @muted@; }
"""


def make_style(theme):
    s = STYLE_TMPL
    for k, v in THEMES.get(theme, THEMES["Dark"]).items():
        s = s.replace(f"@{k}@", v)
    return s


# ---------- UI ----------

class Card(QFrame):
    clicked = Signal(str)

    def __init__(self, g, pinned, status_text):
        super().__init__()
        self.gid = g["id"]
        live = g["status"] == 2
        self.setObjectName("card")
        self.setProperty("live", live)
        self.setProperty("pinned", pinned)
        self.setCursor(Qt.PointingHandCursor)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(2)

        text = ("● " if live else "") + status_text + ("   ★" if pinned else "")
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
        self.clicked.emit(self.gid)


class SettingsDialog(QDialog):
    def __init__(self, parent, theme, tz):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(320)

        self.theme_box = QComboBox()
        self.theme_box.addItems(list(THEMES))
        self.theme_box.setCurrentText(theme)

        self.tz_box = QComboBox()
        self.tz_box.setEditable(True)  # type to search, e.g. "America/New"
        self.tz_box.addItems(tz_choices())
        self.tz_box.setCurrentText(tz)

        form = QFormLayout()
        form.addRow("Theme", self.theme_box)
        form.addRow("Time zone", self.tz_box)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(buttons)

    def values(self):
        return self.theme_box.currentText(), self.tz_box.currentText().strip()


class ScoreWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Live Scores – NBA")
        self.resize(460, 300)
        self.setMinimumSize(230, 120)

        self.store = QSettings("LiveScoresWidget", "LiveScores")
        self.theme = str(self.store.value("theme", "Dark"))
        self.tz = str(self.store.value("timezone", SYSTEM_TZ))
        if self.theme not in THEMES:
            self.theme = "Dark"

        self.games = []
        self.pins = set()
        self.expanded = False
        self.cols = 0
        self.error = None

        # header
        title = QLabel("NBA")
        title.setObjectName("title")
        self.updated = QLabel("")
        self.updated.setObjectName("hint")
        self.settings_btn = QPushButton("⚙")
        self.settings_btn.setToolTip("Settings")
        self.settings_btn.clicked.connect(self.open_settings)
        self.top_btn = QPushButton("Pin on top")
        self.top_btn.setCheckable(True)
        self.top_btn.toggled.connect(self.set_on_top)
        self.expand_btn = QPushButton("Expand")
        self.expand_btn.setCheckable(True)
        self.expand_btn.toggled.connect(self.set_expanded)

        header = QHBoxLayout()
        header.addWidget(title)
        header.addWidget(self.updated)
        header.addStretch()
        header.addWidget(self.settings_btn)
        header.addWidget(self.top_btn)
        header.addWidget(self.expand_btn)

        # card grid
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(SPACING)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setAlignment(Qt.AlignTop)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.grid_host)

        root = QVBoxLayout(self)
        root.addLayout(header)
        root.addWidget(scroll)

        # data
        self.fetcher = Fetcher()
        self.fetcher.done.connect(self.on_data)
        self.fetcher.failed.connect(self.on_error)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.fetcher.fetch)
        self.timer.start(POLL_MS)
        self.fetcher.fetch()

    # --- settings ---
    def open_settings(self):
        dlg = SettingsDialog(self, self.theme, self.tz)
        if dlg.exec() != QDialog.Accepted:
            return
        theme, tz = dlg.values()
        if tz != SYSTEM_TZ and get_tz(tz) is None:
            QMessageBox.warning(
                self, "Time zone not found",
                f"Couldn't find the time zone '{tz}'. Using the system default instead.\n\n"
                "On Windows you may need:  py -m pip install tzdata")
            tz = SYSTEM_TZ
        self.theme, self.tz = theme, tz
        self.store.setValue("theme", theme)
        self.store.setValue("timezone", tz)
        QApplication.instance().setStyleSheet(make_style(theme))
        self.render()

    # --- state changes ---
    def set_on_top(self, on):
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        self.show()  # changing flags hides the window

    def set_expanded(self, on):
        self.expanded = on
        self.expand_btn.setText("Collapse" if on else "Expand")
        self.render()

    def toggle_pin(self, gid):
        self.pins.symmetric_difference_update({gid})
        self.render()

    def on_data(self, games):
        self.games = games
        self.error = None
        tz = get_tz(self.tz)
        now = datetime.now(tz) if tz else datetime.now()
        self.updated.setText("updated " + now.strftime("%I:%M:%S %p").lstrip("0"))
        self.render()

    def on_error(self, msg):
        self.error = msg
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
        if self.expanded:
            return self.games
        pinned = [g for g in self.games if g["id"] in self.pins]
        if pinned:
            return pinned
        active = [g for g in self.games if g["status"] in (1, 2)]  # live + upcoming
        return active or self.games

    def render(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()

        games = self.visible_games()
        if not games:
            msg = "No NBA games today." if not self.error else f"Can't reach the NBA feed.\n\n{self.error}"
            lbl = QLabel(msg)
            lbl.setObjectName("hint")
            lbl.setWordWrap(True)
            self.grid.addWidget(lbl, 0, 0)
            return

        self.cols = max(1, self.width() // (CARD_W + SPACING))
        for i, g in enumerate(games):
            card = Card(g, g["id"] in self.pins, self.status_text(g))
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
    app = QApplication(sys.argv)
    win = ScoreWindow()
    app.setStyleSheet(make_style(win.theme))
    win.show()
    sys.exit(app.exec())
