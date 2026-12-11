#!/usr/bin/python3
"""Calendar workflow for Alfred 6.

Two entry points:

  cal.py --filter <query>            Script Filter: result rows for list queries
                                     (days, weeks, months, a weekday, "23rd", an ISO date)
                                     or a single "open the view" row.
  cal.py <query> [nav] [week_start]  Alfred UI: prints a JSON "replace" action that
                                     redraws the component with id "content".

Query grammar (any order, case-insensitive):
  view      week | month | year   (w, m, y, wk, mo, yr also work)
  offset    1, -1, +2, last, next, this
  anchor    YYYY-MM-DD   (highlighted; sets the offset when none is given)
  lists     days [n], weeks [n], months [n], <weekday> [n], <n>th, YYYY-MM-DD

nav (UI buttons / shortcuts): prev, next, today, view:<view>, zoomin, zoomout,
  open:YYYY-MM-DD (show the date in Calendar.app)

week_start: "sunday" (default) or "monday"; the env var week_start is also honoured.
"""
import calendar
import datetime as dt
import json
import os
import re
import subprocess
import sys

SCRIPT = "./scripts/cal.py"
CONTENT_ID = "content"

VIEW_ALIASES = {
    "w": "week", "wk": "week", "week": "week",
    "m": "month", "mo": "month", "mon": "month", "month": "month",
    "y": "year", "yr": "year", "year": "year",
}
LIST_ALIASES = {
    "d": "days", "day": "days", "days": "days",
    "wks": "weeks", "weeks": "weeks",
    "months": "months", "mos": "months",
}
WORD_OFFSETS = {"last": -1, "prev": -1, "previous": -1, "this": 0, "next": 1}
WEEKDAYS = {}
for _i, _name in enumerate(calendar.day_name):          # Monday=0 ... Sunday=6
    _n = _name.lower()
    for _alias in {_n, _n[:3], _n[:4], _n[:2] + "s" if _n.startswith("tu") else _n[:3]}:
        WEEKDAYS[_alias] = _i
WEEKDAYS.update({"tues": 1, "thur": 3, "thurs": 3, "weds": 2})
ZOOM = ["week", "month", "year"]

SEL_BG = "alfredSelectedResultBackgroundColor"
SEL_FG = "alfredSelectedResultTextColor"
ISO_RE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
ORDINAL_RE = re.compile(r"(\d{1,2})(st|nd|rd|th)")
INT_RE = re.compile(r"[+-]?\d+")


# --------------------------------------------------------------------------- dates

def week_start_index(value=None):
    """Python weekday index of the first day of the week (Monday=0 ... Sunday=6)."""
    value = (value or os.environ.get("week_start") or "sunday").strip().lower()
    return 0 if value.startswith("mon") else 6


def start_of_week(day, ws):
    return day - dt.timedelta(days=(day.weekday() - ws) % 7)


def shift_month(year, month, offset):
    idx = year * 12 + (month - 1) + offset
    return idx // 12, idx % 12 + 1


def units_between(today, target, view, ws):
    """How many <view> units from today's period to the period containing target."""
    if view == "week":
        return (start_of_week(target, ws) - start_of_week(today, ws)).days // 7
    if view == "month":
        return (target.year - today.year) * 12 + target.month - today.month
    return target.year - today.year


def period_anchor(today, view, offset, ws):
    """A representative date inside the displayed period (today if it contains today)."""
    if offset == 0:
        return today
    if view == "week":
        return start_of_week(today, ws) + dt.timedelta(weeks=offset)
    if view == "month":
        y, m = shift_month(today.year, today.month, offset)
        return dt.date(y, m, 1)
    return dt.date(today.year + offset, 1, 1)


def iso_week(day):
    return day.isocalendar()[1]


def week_number(start):
    """ISO week number of the Thursday in the week starting at `start`."""
    thursday = next(start + dt.timedelta(days=i) for i in range(7)
                    if (start + dt.timedelta(days=i)).weekday() == 3)
    return iso_week(thursday)


def relative_days(delta):
    if delta == 0:
        return "today"
    if delta == 1:
        return "yesterday"
    if delta == -1:
        return "tomorrow"
    return "{} days ago".format(delta) if delta > 0 else "in {} days".format(-delta)


def relative_units(n, unit):
    if n == 0:
        return "this " + unit
    if n == 1:
        return "last " + unit
    if n == -1:
        return "next " + unit
    return "{} {}s ago".format(n, unit) if n > 0 else "in {} {}s".format(-n, unit)


def long_date(day):
    return day.strftime("%A, %B %-d, %Y")


# --------------------------------------------------------------------------- parsing

def parse_query(query, today, ws):
    """Return dict(view, offset, anchor, explicit_offset, list, count, weekday, ordinal, date, unknown)."""
    q = {"view": "month", "offset": 0, "anchor": None, "explicit": False, "list": None,
         "count": None, "weekday": None, "ordinal": None, "date": None, "unknown": []}
    for tok in query.lower().split():
        m = ISO_RE.fullmatch(tok)
        if m:
            try:
                q["date"] = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                q["anchor"] = q["date"]
            except ValueError:
                q["unknown"].append(tok)
            continue
        m = ORDINAL_RE.fullmatch(tok)
        if m and 1 <= int(m.group(1)) <= 31:
            q["ordinal"] = int(m.group(1))
            continue
        if tok in VIEW_ALIASES:
            q["view"] = VIEW_ALIASES[tok]
        elif tok in LIST_ALIASES:
            q["list"] = LIST_ALIASES[tok]
        elif tok in WEEKDAYS:
            q["weekday"] = WEEKDAYS[tok]
        elif tok in WORD_OFFSETS:
            q["offset"], q["explicit"] = WORD_OFFSETS[tok], True
        elif INT_RE.fullmatch(tok):
            q["offset"], q["explicit"] = int(tok), True
            q["count"] = tok
        else:
            q["unknown"].append(tok)
    if q["anchor"] and not q["explicit"]:
        q["offset"] = units_between(today, q["anchor"], q["view"], ws)
    return q


def make_query(view, offset, anchor=None):
    """offset None means "derive it from anchor" (used by result rows)."""
    s = view if offset is None else "{} {}".format(view, offset)
    if anchor:
        s += " " + anchor.isoformat()
    return s


# --------------------------------------------------------------------------- UI components

def label(text, **extra):
    comp = {"type": "label", "text": str(text), "textalign": "centre", "linebreak": "clip"}
    comp.update(extra)
    return comp


def script_action(query, nav, week_start, **extra):
    action = {"type": "script", "src": SCRIPT, "args": [query, nav, week_start]}
    action.update(extra)
    return action


def nav_button(text, query, nav, week_start, **extra):
    comp = {"type": "button", "text": text,
            "events": [{"triggers": "actioned", "action": script_action(query, nav, week_start)}]}
    comp.update(extra)
    return comp


def decorate_cell(cell, day, today, anchor):
    """Today gets the theme's selection colour; an anchored date gets an outline."""
    if day == today:
        cell["background"] = SEL_BG
    elif anchor and day == anchor:
        cell["border"] = {"width": 2, "colour": SEL_BG}
    return cell


def day_cell(day, today, anchor, in_scope, query, week_start, height=30, font_size="medium"):
    is_today = day == today
    text = label(day.day,
                 font={"size": font_size, "weight": "bold" if is_today or day == anchor else "regular",
                       "monospaced": "digits"},
                 colour=SEL_FG if is_today else None)
    cell = {
        "type": "view", "layout": "stack", "cornerradius": 6, "padding": 2,
        "components": [text],
        "constraints": {"size": {"width": 0, "height": height}},
        "tooltip": long_date(day),
        "events": [{"triggers": "clicked",
                    "action": script_action(query, "open:" + day.isoformat(), week_start, **{"async": True})}],
    }
    if not in_scope:
        cell["opacity"] = 0.3
    return decorate_cell(cell, day, today, anchor)


def weekday_header(ws, size="small"):
    return [label(calendar.day_abbr[(ws + i) % 7], opacity=0.6, font={"size": size, "weight": "semibold"})
            for i in range(7)]


def header(title, subtitle, query, week_start):
    comps = [
        nav_button("‹", query, "prev", week_start, tooltip="Previous (⌘←)",
                   constraints={"grid": {"col": 0, "row": 0}}),
        label(title, id="title", font={"size": "large", "weight": "bold"},
              constraints={"grid": {"col": 1, "row": 0, "colweight": 1.0}}),
        nav_button("Today", query, "today", week_start, tooltip="Back to today (⌘T)",
                   constraints={"grid": {"col": 2, "row": 0}}),
        nav_button("›", query, "next", week_start, tooltip="Next (⌘→)",
                   constraints={"grid": {"col": 3, "row": 0}}),
    ]
    rows = 1
    if subtitle:
        rows = 2
        comps.append(label(subtitle, opacity=0.6, font={"size": "small"},
                           constraints={"grid": {"col": 0, "row": 1, "colspan": 4, "colweight": 1.0}}))
    return [{"type": "view", "layout": "flex", "cols": 4, "rows": rows, "spacing": 6,
             "components": comps, "constraints": {"region": "top"}}]


def footer(view):
    parts = ["⌘← ⌘→ move", "⌘↑ ⌘↓ zoom", "⌘1 week", "⌘2 month", "⌘3 year", "⌘T today", "esc back"]
    return label("   ".join(parts), opacity=0.45, font={"size": "extrasmall"},
                 constraints={"region": "bottom"})


# --------------------------------------------------------------------------- UI views

def month_view(today, offset, anchor, ws, query, week_start):
    year, month = shift_month(today.year, today.month, offset)
    weeks = calendar.Calendar(ws).monthdatescalendar(year, month)
    cells = weekday_header(ws)
    for week in weeks:
        for day in week:
            cells.append(day_cell(day, today, anchor, day.month == month, query, week_start))
    grid = {"type": "view", "layout": "grid", "cols": 7, "rows": 1 + len(weeks), "spacing": 2,
            "components": cells, "constraints": {"region": "centre"}}
    return "{} {}".format(calendar.month_name[month], year), None, [grid]


def week_view(today, offset, anchor, ws, query, week_start):
    start = start_of_week(today, ws) + dt.timedelta(weeks=offset)
    days = [start + dt.timedelta(days=i) for i in range(7)]
    cells = []
    for day in days:
        is_today = day == today
        name = label(day.strftime("%a"), opacity=1.0 if is_today else 0.6,
                     colour=SEL_FG if is_today else None,
                     font={"size": "small", "weight": "semibold"}, constraints={"region": "top"})
        num = label(day.day, colour=SEL_FG if is_today else None,
                    font={"size": "extralarge", "weight": "bold" if is_today or day == anchor else "regular",
                          "monospaced": "digits"},
                    constraints={"region": "centre"})
        doy = label("day {}".format(day.timetuple().tm_yday), opacity=0.5,
                    colour=SEL_FG if is_today else None,
                    font={"size": "extrasmall"}, constraints={"region": "bottom"})
        cell = {
            "type": "view", "layout": "border", "padding": 6, "spacing": 2, "cornerradius": 8,
            "components": [name, num, doy],
            "constraints": {"size": {"width": 0, "height": 78}},
            "tooltip": long_date(day),
            "events": [{"triggers": "clicked",
                        "action": script_action(query, "open:" + day.isoformat(), week_start, **{"async": True})}],
        }
        cells.append(decorate_cell(cell, day, today, anchor))
    grid = {"type": "view", "layout": "grid", "cols": 7, "rows": 1, "spacing": 4,
            "components": cells, "constraints": {"region": "centre"}}
    end = days[-1]
    if start.year != end.year:
        rng = "{} – {}".format(start.strftime("%b %-d, %Y"), end.strftime("%b %-d, %Y"))
    elif start.month != end.month:
        rng = "{} – {}, {}".format(start.strftime("%b %-d"), end.strftime("%b %-d"), end.year)
    else:
        rng = "{} – {}, {}".format(start.strftime("%b %-d"), end.day, end.year)
    subtitle = "Week {} · {}".format(week_number(start), relative_units(-offset, "week"))
    return rng, subtitle, [grid]


def year_view(today, offset, anchor, ws, query, week_start):
    year = today.year + offset
    months = []
    for month in range(1, 13):
        weeks = calendar.Calendar(ws).monthdatescalendar(year, month)
        cells = weekday_header(ws, size=9)
        for week in weeks:
            for day in week:
                if day.month != month:
                    cells.append(label("", font={"size": 10}))
                elif day == today or day == anchor:
                    cell = {"type": "view", "layout": "stack", "cornerradius": 4,
                            "components": [label(day.day, colour=SEL_FG if day == today else None,
                                                 font={"size": 10, "weight": "bold", "monospaced": "digits"})]}
                    cells.append(decorate_cell(cell, day, today, anchor))
                else:
                    cells.append(label(day.day, font={"size": 10, "monospaced": "digits"}))
        while len(cells) < 7 * 7:
            cells.append(label("", font={"size": 10}))
        grid = {"type": "view", "layout": "grid", "cols": 7, "rows": 7, "spacing": 1,
                "components": cells, "constraints": {"region": "centre"}}
        first = dt.date(year, month, 1)
        name = label(calendar.month_name[month],
                     font={"size": "small", "weight": "bold" if (year, month) == (today.year, today.month) else "semibold"},
                     constraints={"region": "top"})
        months.append({"type": "view", "layout": "border", "spacing": 2, "padding": 4, "cornerradius": 8,
                       "components": [name, grid], "tooltip": "Open {} {}".format(calendar.month_name[month], year),
                       "events": [{"triggers": "clicked",
                                   "action": script_action(make_query("month", units_between(today, first, "month", ws), anchor),
                                                           "", week_start)}]})
    grid = {"type": "view", "layout": "grid", "cols": 4, "rows": 3, "spacing": 8,
            "components": months, "constraints": {"region": "centre"}}
    return str(year), None, [grid]


BUILDERS = {"month": month_view, "week": week_view, "year": year_view}


def open_in_calendar(iso_date):
    y, m, d = (int(x) for x in iso_date.split("-"))
    script = '''
        set theDate to current date
        set day of theDate to 1
        set year of theDate to {y}
        set month of theDate to {m}
        set day of theDate to {d}
        set time of theDate to 0
        tell application "Calendar"
            activate
            view calendar at theDate
        end tell
    '''.format(y=y, m=m, d=d)
    subprocess.run(["/usr/bin/osascript", "-e", script], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def apply_nav(q, nav, today, ws):
    """Return (view, offset) after a navigation command."""
    view, offset = q["view"], q["offset"]
    if nav == "prev":
        offset -= 1
    elif nav == "next":
        offset += 1
    elif nav == "today":
        offset = 0
    elif nav.startswith("view:") or nav in ("zoomin", "zoomout"):
        if nav.startswith("view:"):
            new_view = nav[5:]
        else:
            i = ZOOM.index(view) + (1 if nav == "zoomout" else -1)
            new_view = ZOOM[max(0, min(len(ZOOM) - 1, i))]
        if new_view != view:
            anchor = q["anchor"] or period_anchor(today, view, offset, ws)
            view, offset = new_view, units_between(today, anchor, new_view, ws)
    return view, offset


def build_ui(query, nav, week_start):
    today = dt.date.today()
    ws = week_start_index(week_start)
    q = parse_query(query, today, ws)
    view, offset = apply_nav(q, nav, today, ws)
    anchor = q["anchor"]
    new_query = make_query(view, offset, anchor)

    title, subtitle, body = BUILDERS[view](today, offset, anchor, ws, new_query, week_start)
    shortcuts = [
        ("⌘←", "prev"), ("⌘→", "next"), ("⌘T", "today"),
        ("⌘↑", "zoomout"), ("⌘↓", "zoomin"),
        ("⌘1", "view:week"), ("⌘2", "view:month"), ("⌘3", "view:year"),
    ]
    content = {
        "type": "view", "id": CONTENT_ID, "layout": "border", "spacing": 8,
        "shortcuts": [{"shortcut": k, "action": script_action(new_query, n, week_start)} for k, n in shortcuts],
        "components": header(title, subtitle, new_query, week_start) + body + [footer(view)],
    }
    return {"replace": {"ids": {CONTENT_ID: content}},
            "window": {"resize": {"height": "auto"}}}


# --------------------------------------------------------------------------- Script Filter

def copy_mod(value, what):
    return {"arg": str(value), "subtitle": "Copy {} “{}”".format(what, value), "valid": True}


def day_item(day, today, view="month", extra=""):
    doy = day.timetuple().tm_yday
    rel = relative_days((today - day).days)
    sub = "{} · day {} of {} · week {} · {}".format(rel, doy, day.year, iso_week(day), day.isoformat())
    if extra:
        sub = extra + " · " + sub
    return {
        "title": long_date(day),
        "subtitle": sub,
        "arg": make_query(view, None, day),
        "text": {"copy": day.isoformat(), "largetype": long_date(day)},
        "mods": {
            "cmd": copy_mod(day.strftime("%A"), "day name"),
            "alt": copy_mod(day.day, "day of month"),
            "ctrl": copy_mod(doy, "day of year"),
            "shift": copy_mod(day.isoformat(), "date"),
        },
    }


def week_item(start, today, ws):
    end = start + dt.timedelta(days=6)
    n = (start_of_week(today, ws) - start).days // 7
    if start.year != end.year:
        rng = "{} – {}".format(start.strftime("%b %-d, %Y"), end.strftime("%b %-d, %Y"))
    elif start.month != end.month:
        rng = "{} – {}, {}".format(start.strftime("%b %-d"), end.strftime("%b %-d"), end.year)
    else:
        rng = "{} – {}, {}".format(start.strftime("%b %-d"), end.day, end.year)
    wk = week_number(start)
    title = "Week {} · {}".format(wk, rng)
    return {
        "title": title,
        "subtitle": "{} · {} → {}".format(relative_units(n, "week"), start.strftime("%a %Y-%m-%d"), end.strftime("%a %Y-%m-%d")),
        "arg": make_query("week", -n),
        "text": {"copy": rng, "largetype": title},
        "mods": {
            "cmd": copy_mod(wk, "week number"),
            "alt": copy_mod(start.isoformat(), "start date"),
            "ctrl": copy_mod(rng, "range"),
            "shift": copy_mod(end.isoformat(), "end date"),
        },
    }


def month_item(year, month, today):
    first = dt.date(year, month, 1)
    ndays = calendar.monthrange(year, month)[1]
    n = (today.year - year) * 12 + today.month - month
    name = "{} {}".format(calendar.month_name[month], year)
    return {
        "title": name,
        "subtitle": "{} · {} days · starts {} · {}".format(relative_units(n, "month"), ndays, first.strftime("%A"), first.strftime("%Y-%m")),
        "arg": make_query("month", -n),
        "text": {"copy": name, "largetype": name},
        "mods": {
            "cmd": copy_mod(calendar.month_name[month], "month name"),
            "alt": copy_mod(first.strftime("%Y-%m"), "year-month"),
            "ctrl": copy_mod(ndays, "days in month"),
            "shift": copy_mod(first.isoformat(), "first day"),
        },
    }


def view_item(view, offset, today, ws, anchor=None):
    if view == "month":
        y, m = shift_month(today.year, today.month, offset)
        title = "{} {}".format(calendar.month_name[m], y)
    elif view == "week":
        start = start_of_week(today, ws) + dt.timedelta(weeks=offset)
        title = "Week {} · {} – {}".format(week_number(start), start.strftime("%b %-d"),
                                           (start + dt.timedelta(days=6)).strftime("%b %-d, %Y"))
    else:
        title = str(today.year + offset)
    return {
        "title": title,
        "subtitle": "Open {} view · {} · then ⌘←/→ move, ⌘↑/↓ zoom, ⌘1/2/3 switch, esc back".format(view, relative_units(-offset, view)),
        "arg": make_query(view, offset, anchor),
    }


def count_or(q, default, cap=366):
    try:
        n = abs(int(q["count"])) if q["count"] else default
    except ValueError:
        n = default
    return max(1, min(cap, n))


def list_span(q, default, cap=366):
    """(n, direction, explicit): direction is +1 for future ("+n"), -1 for past."""
    future = q["count"] is not None and q["count"].startswith("+")
    return count_or(q, default, cap), (1 if future else -1), q["count"] is not None


def ordered(items, explicit):
    """Nearest-first by default; with an explicit count the farthest date goes on top."""
    return items[::-1] if explicit else items


def filter_items(query):
    today = dt.date.today()
    ws = week_start_index()
    q = parse_query(query, today, ws)
    items = []

    if not query.strip():
        for view in ("month", "week", "year"):
            it = view_item(view, 0, today, ws)
            it["autocomplete"] = view + " "
            items.append(it)
        items.append({"title": "Recent days", "subtitle": "cal days [n] · cal tue · cal 23rd · cal 2026-11-23",
                      "autocomplete": "days ", "valid": False})
        items.append({"title": "Recent weeks", "subtitle": "cal weeks [n] · cal months [n]",
                      "autocomplete": "weeks ", "valid": False})
        return items

    if q["date"]:
        return [day_item(q["date"], today, q["view"])]

    if q["ordinal"]:
        d = q["ordinal"]
        for off in range(1, -7, -1):            # next month first, then back six months
            y, m = shift_month(today.year, today.month, off)
            if d <= calendar.monthrange(y, m)[1]:
                items.append(day_item(dt.date(y, m, d), today))
        return items or [{"title": "No month has a {}th".format(d), "valid": False}]

    if q["weekday"] is not None:
        n, direction, explicit = list_span(q, 8, 104)
        if direction < 0:
            gap = (today.weekday() - q["weekday"]) % 7
        else:
            gap = (q["weekday"] - today.weekday()) % 7
        nearest = today + dt.timedelta(days=direction * gap)
        for i in range(n):
            day = nearest + dt.timedelta(weeks=direction * i)
            if i == 0:
                tag = "today" if gap == 0 else "{} {}".format(
                    "last" if direction < 0 else "next", day.strftime("%A"))
            else:
                tag = relative_units((start_of_week(today, ws) - start_of_week(day, ws)).days // 7, "week")
            items.append(day_item(day, today, "week", extra=tag))
        return ordered(items, explicit)

    if q["list"] == "days":
        n, direction, explicit = list_span(q, 7)
        return ordered([day_item(today + dt.timedelta(days=direction * i), today, "week")
                        for i in range(0, n + 1)], explicit)

    if q["list"] == "weeks":
        n, direction, explicit = list_span(q, 8, 104)
        this = start_of_week(today, ws)
        return ordered([week_item(this + dt.timedelta(weeks=direction * i), today, ws)
                        for i in range(0, n + 1)], explicit)

    if q["list"] == "months":
        n, direction, explicit = list_span(q, 12, 120)
        return ordered([month_item(*shift_month(today.year, today.month, direction * i), today)
                        for i in range(0, n + 1)], explicit)

    it = view_item(q["view"], q["offset"], today, ws, q["anchor"])
    if q["unknown"]:
        it["subtitle"] = "Ignored “{}” · ".format(" ".join(q["unknown"])) + it["subtitle"]
    return [it]


# --------------------------------------------------------------------------- main

def main(argv):
    if len(argv) > 1 and argv[1] == "--filter":
        query = argv[2] if len(argv) > 2 else ""
        sys.stdout.write(json.dumps({"items": filter_items(query)}, ensure_ascii=False))
        return
    query = argv[1] if len(argv) > 1 else ""
    nav = argv[2] if len(argv) > 2 else ""
    week_start = argv[3] if len(argv) > 3 else ""
    if nav.startswith("open:"):
        open_in_calendar(nav[5:])
        return
    sys.stdout.write(json.dumps(build_ui(query, nav, week_start), ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv)
