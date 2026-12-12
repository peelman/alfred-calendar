# Calendar

A calendar for [Alfred 6](https://www.alfredapp.com). Type `cal` and get a week, month or year grid drawn inside Alfred, plus result-list lookups for the questions a calendar usually answers: what date was last Tuesday, what day of the week did the 23rd fall on, which week number is this.

Built on Alfred 6's native [Alfred UI](https://www.alfredapp.com/help/alfredui/) toolkit, so the grid is a real view with keyboard navigation, not a text approximation. No dependencies beyond macOS's bundled Python 3.

![The week grid inside Alfred](images/week.png)

## Grid views

| Query | Shows |
| --- | --- |
| `cal month` | This month, today highlighted |
| `cal month 2`, `cal month -1` | Two months ahead, last month |
| `cal week`, `cal week -6` | This week, six weeks ago |
| `cal year`, `cal year 1` | This year, next year |
| `cal next week`, `cal last month` | Words work too |
| `cal m 2026-11-23` | November 2026 with the 23rd outlined |

Inside the grid:

* <kbd>⌘</kbd><kbd>←</kbd> / <kbd>⌘</kbd><kbd>→</kbd> previous / next period
* <kbd>⌘</kbd><kbd>↑</kbd> / <kbd>⌘</kbd><kbd>↓</kbd> zoom out / in through week, month, year
* <kbd>⌘</kbd><kbd>1</kbd> <kbd>⌘</kbd><kbd>2</kbd> <kbd>⌘</kbd><kbd>3</kbd> jump to week, month, year
* <kbd>⌘</kbd><kbd>T</kbd> back to today
* <kbd>esc</kbd> back to the Alfred results

Switching views keeps your place: zooming out from a week shows its month, zooming in on a month shows its first week (or the current week if today is in it). Click any day to open it in Calendar.app; click a month in the year view to open that month.

![The year grid](images/year.png)

## Lists

These render as ordinary result rows. <kbd>↩</kbd> opens the grid at that date.

![cal tue listing recent Tuesdays](images/weekday.png)

| Query | Shows |
| --- | --- |
| `cal days`, `cal days 14` | Today and the previous 7 (or 14) days |
| `cal tue`, `cal fri 12` | The last 8 (or 12) Tuesdays / Fridays |
| `cal 23rd` | The 23rd of next month and the six months before it |
| `cal 2026-11-23` | One date |
| `cal weeks`, `cal weeks 20` | Recent weeks with week numbers and date ranges |
| `cal months`, `cal months 24` | Recent months with day counts and starting weekday |

Use `+n` to look forward instead: `cal days +5`, `cal tue +3`, `cal weeks +2`. Without a number the nearest date is on top; with a number (`10`, `-10` or `+10`) the farthest date is on top, since that is the one you asked for.

Every day row shows the relative distance ("3 days ago"), day of year, ISO week and ISO date. Modifiers copy a piece of it:

* <kbd>⌘</kbd><kbd>↩</kbd> day name (or week number)
* <kbd>⌥</kbd><kbd>↩</kbd> day of month (or week start date)
* <kbd>⌃</kbd><kbd>↩</kbd> day of year (or week date range)
* <kbd>⇧</kbd><kbd>↩</kbd> ISO date
* <kbd>⌘</kbd><kbd>C</kbd> ISO date, <kbd>⌘</kbd><kbd>L</kbd> the long date in Large Type

A bare `cal` shows a menu of the above.

![cal days listing recent days](images/days.png)

## Configuration

Choose whether weeks start on Sunday or Monday in the workflow's Configuration pane. Week numbers are ISO 8601 either way. An unassigned hotkey is included if you want to open the month grid without typing.

## Install

Download `Calendar.alfredworkflow` from the [latest release](https://github.com/peelman/alfred-calendar/releases/latest) and open it. Requires Alfred 6 (for Alfred UI) and macOS's `/usr/bin/python3`, which comes with the Xcode Command Line Tools.

## How it works

`src/calendar.alfredui/ui.json` is a tiny skeleton whose `preload` event runs `scripts/cal.py`. The script lays out the whole header, grid and footer as Alfred UI JSON and returns a `replace` action; every button and shortcut calls the same script with the next query baked into its arguments, so there is no UI state to keep. The Script Filter is the same script with `--filter`.

## Build

`./build.sh` packages `src/` into `dist/Calendar.alfredworkflow`.

## Disclosure

The workflow was written with help from Claude (Anthropic's LLM, via Claude Code), then reviewed and tested by the author in Alfred 6.

## Licence

MIT. See [LICENCE](LICENCE).
