# Sports-Live-Scoress

An easy-to-read live sports scoreboard that lives on your desktop. Pin the games you care about, expand to see the whole league, and resize the window to show as many scores as you want.

**Goal:** a lightweight live sports widget for Windows, with macOS support to follow. Start with one sport, then expand league by league.

## Status

Early prototype. Currently supports **NBA** only.

## Features

- Live scores, game clock, and team records
- **Collapsed view:** shows the games you've pinned (falls back to live games, then all games)
- **Expanded view:** every game today in one click
- **Resizable:** cards reflow into a grid, so a bigger window shows more games
- Click any game to pin or unpin it
- "Pin on top" option to keep the widget above other windows
- Auto-refresh every 10 seconds (the app keeps running if the network drops)

## Getting Started

### Requirements

- Python 3.9+
- [PySide6](https://pypi.org/project/PySide6/)

### Install and run

```bash
pip install PySide6
python nba_scores.py
```

## Usage

| Action | How |
|---|---|
| Pin or unpin a game | Click its card |
| See all games | Click **Expand** |
| Show more or fewer scores | Resize the window |
| Keep the widget visible | Toggle **Pin on top** |

## How It Works

The app polls a public scoreboard feed on a timer in a background thread, so the UI never freezes. The raw data is converted into a simple, league-agnostic game format (`id`, `status`, `text`, `away`, `home`), and the UI only knows about that format.

That separation is what makes adding new sports straightforward: each league only needs its own fetch-and-parse function that returns the same game format.

## Roadmap

- [ ] Remember pinned games and window size/position between launches
- [ ] Move to a project structure with one module per league
- [ ] Add more leagues (NHL next)
- [ ] League switcher in the UI
- [ ] Settings (refresh rate, theme, compact mode)
- [ ] Package as a standalone Windows `.exe`
- [ ] macOS build (see notes below)

## Building a Standalone App

Using [PyInstaller](https://pyinstaller.org/):

```bash
pip install pyinstaller
pyinstaller --noconsole --onefile nba_scores.py
```

The executable will be in `dist/`. PyInstaller can't cross-compile, so build the Windows `.exe` on Windows and the macOS `.app` on a Mac.

## macOS Notes

The app is built on Qt, which runs on macOS, so the code should port with minimal changes. Things to handle:

- The stylesheet uses the `Segoe UI` font. Add a fallback such as `'SF Pro Text', 'Helvetica Neue'`.
- Build the `.app` on a Mac.
- Sharing the app with others without Gatekeeper warnings requires an Apple Developer account for code signing and notarization.
- Always-on-top and frameless window behavior should be tested on macOS.

## Data Source

NBA data comes from the public NBA scoreboard JSON feed. This is an unofficial, undocumented endpoint, so it may change or break without notice. It is intended for personal use. This project is not affiliated with or endorsed by the NBA.

## License

TBD
