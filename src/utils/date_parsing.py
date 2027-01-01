"""Turns everyday date phrases ("friday", "next monday", "oct 10", "in 3 days") into dates.

Small language models are unreliable at calendar math, so the assistant passes dates through
exactly as the user said them and this module resolves them deterministically.
"""

import re
from datetime import date, datetime, timedelta

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WEEKDAY_ALIASES = {"mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3,
                   "fri": 4, "sat": 5, "sun": 6}
MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]

_WEEKDAY_PATTERN = "|".join(WEEKDAYS + sorted(WEEKDAY_ALIASES, key=len, reverse=True))
# Only real month names and abbreviations, so "Marketing 2" isn't March 2
_MONTH_PATTERN = "|".join(["sept", *MONTHS, *(m[:3] for m in MONTHS)])
_AMOUNTS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
            "eight": 8, "nine": 9, "ten": 10, "a couple": 2, "a couple of": 2}
_AMOUNT = r"\d+(?:\s?[-\u2013./]\s?\d+){0,2}|" + "|".join(sorted([*_AMOUNTS, "a few", "several"], key=len, reverse=True))
# "a few", "1.5", "2 to 3" and "half a" are matched so the whole phrase is seen, but have no exact number of days
AMOUNT_PATTERN = rf"half an?|(?:{_AMOUNT})(?: and a half| (?:to|or|and) (?:{_AMOUNT}))?"
# "a week and a half" and "two weeks and 3 days" too
_AND_A_HALF = rf"(?: (?:and|plus) (?:a (?:half|quarter)|(?:{_AMOUNT}) (?:days?|weeks?)))"

# Phrases that parse_date can't resolve ("in a month", "next month", "friday after next") are included on purpose: finding
# only the part it knows ("friday") would save the wrong date, while an unresolved one makes the bot ask again
_SIMPLE_DATE = (
    rf"today|tonight|tomorrow"
    rf"|(?:(?:{_WEEKDAY_PATTERN}),? )?the \d{{1,2}}(?:st|nd|rd|th) of next month"
    rf"|(?:{_WEEKDAY_PATTERN}),? the \d{{1,2}}(?:st|nd|rd|th)"
    rf"(?: (?:of )?(?:{_MONTH_PATTERN})(?:\.(?=,? 20\d{{2}}))?(?! (?:be|have|need|take|not)\b)(?:,? 20\d{{2}})?)?"
    rf"|the (?:{_WEEKDAY_PATTERN}) (?:after|before)(?! next)|the (?:week|month) (?:after|before)"
    rf"|(?:the )?following (?:day|week|month|{_WEEKDAY_PATTERN})"
    rf"|(?:{_WEEKDAY_PATTERN})(?:,? | of | on )(?:next week|in (?:{AMOUNT_PATTERN}) weeks?)"
    rf"|(?:next week|in (?:{AMOUNT_PATTERN}) weeks?)(?: on)? (?:{_WEEKDAY_PATTERN})"
    rf"|next week|in (?:{AMOUNT_PATTERN}) (?:days?|weeks?|months?){_AND_A_HALF}?"
    rf"|next (?:month|year|semester|term|quarter|weekend)|(?:this|the) weekend|later this (?:week|month)"
    rf"|(?:the )?end of (?:the |this |next )?(?:month|year|semester|term|quarter)"
    rf"|(?:(?:{_WEEKDAY_PATTERN}),? )?(?:{_MONTH_PATTERN})\.? \d{{1,2}}(?:st|nd|rd|th)?(?:,? 20\d{{2}})?"
    rf"|(?:{_WEEKDAY_PATTERN}),? \d{{1,2}}(?:st|nd|rd|th)? (?:of )?(?:{_MONTH_PATTERN})(?:\.(?=,? 20\d{{2}}))?(?! (?:be|have|need|take|not)\b)(?:,? 20\d{{2}})?"
    rf"|(?:next |this )?(?:{_WEEKDAY_PATTERN})(?: after next)?"
    rf"|(?:the )?\d{{1,2}}(?:st|nd|rd|th)? (?:of )?(?:{_MONTH_PATTERN})(?:\.(?=,? 20\d{{2}}))?(?! (?:be|have|need|take|not)\b)(?:,? 20\d{{2}})?"
    rf"|\d{{4}}-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?(?! (?:day|week|month)s?\b)"
    rf"|the \d{{1,2}}(?:st|nd|rd|th)")
_DATE_PHRASE = re.compile(
    rf"\b(?:(?:(?:{AMOUNT_PATTERN}) (?:days?|weeks?|months?){_AND_A_HALF}?|(?:the )?day) (?:from|after|before) (?:now|{_SIMPLE_DATE})"
    rf"|{_SIMPLE_DATE})\b",
    re.IGNORECASE)

# Weekday abbreviations are also ordinary words ("I sat the exam", "the SAT"), so on their own they only
# count as dates after a word that introduces a date ("due fri", "move it to sat")
_DATE_LEAD_WORDS = {"on", "by", "due", "until", "till", "til", "for", "to", "before", "after", "from", "next", "this"}

# "difficulty 8/10" or "8/10 difficulty" is a rating, not August 10
_RATING_BEFORE = re.compile(r"\b(difficult\w*|rated|rating)\W+(?:(?:is|of|level|rating|about)\W+)*$", re.IGNORECASE)
_RATING_AFTER = re.compile(r" difficult", re.IGNORECASE)

# Within this many days in the past, a month/day without a year means this year ("it was due oct 1")
RECENT_PAST_DAYS = 14
# A year further away than this is a typo ("10/5/202", "10/5/2207"), and replies don't show the year
MAX_YEARS_AWAY = 10


def find_date_phrases(text):
    """Returns the date phrases in a message, e.g. "push it to next friday" -> ["next friday"]."""
    return [match.group(0) for match in find_date_matches(text)]


def find_date_matches(text):
    """Like find_date_phrases, but returns the regex matches, which also say where each phrase is."""
    matches = []
    for match in _DATE_PHRASE.finditer(text or ""):
        phrase = match.group(0)
        preceding = re.findall(r"[a-z]+", text[:match.start()].lower())
        introduced = bool(preceding) and preceding[-1] in _DATE_LEAD_WORDS
        if phrase.lower() in WEEKDAY_ALIASES and not introduced:
            continue
        if re.fullmatch(r"\d{1,2}/10", phrase) and not introduced and (
                _RATING_BEFORE.search(text[:match.start()]) or _RATING_AFTER.match(text[match.end():])):
            continue
        matches.append(match)
    return matches


def _weekday_index(word):
    word = word.lower()
    if word in WEEKDAYS:
        return WEEKDAYS.index(word)
    return WEEKDAY_ALIASES.get(word)


def amount_of(word):
    """The number for "3", "three" or "a couple", or None if it has no exact amount ("a few")."""
    return int(word) if word.isdigit() else _AMOUNTS.get(word)


def _safe_date(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _upcoming(year, month, day, today):
    """
    A month/day with no year means the next time that date comes around, unless it was within the last
    couple of weeks ("it was due oct 1" said on Oct 2 means this year, not next).
    """
    candidate = _safe_date(year, month, day)
    if candidate and candidate < today - timedelta(days=RECENT_PAST_DAYS):
        candidate = _safe_date(year + 1, month, day)
    return candidate


def parse_date(text, today=None):
    """Resolves a date phrase (see _parse_date), or returns None if it isn't recognised or is out of range."""
    try:
        found = _parse_date(text, today)
        if found and abs(found.year - (today or date.today()).year) > MAX_YEARS_AWAY:
            return None
        return found
    except (OverflowError, ValueError):  # "in 9999999999 days"
        return None


def _parse_date(text, today):
    """
    Resolve a date phrase relative to `today`.

    Weekday names mean the next occurrence (today counts), and "next <weekday>" means the
    occurrence after that only when that weekday is still to come this week, e.g. on a
    Wednesday "friday" is in 2 days and "next friday" is in 9 days, while "next monday" is
    in 5 days because there is no Monday left this week.

    Returns:
        date | None: The resolved date, or None if the text isn't recognised.
    """
    if today is None:
        today = date.today()
    if isinstance(today, datetime):
        today = today.date()
    if isinstance(text, (date, datetime)):
        return text.date() if isinstance(text, datetime) else text
    if not text:
        return None

    s = text.strip().lower()

    # "the day after tomorrow", "a week from friday", "2 days before oct 10"
    match = re.fullmatch(rf"(?:({AMOUNT_PATTERN}) (day|week)s?|(?:the )?day) (from|after|before) (.+)", s)
    if match:
        amount = amount_of(match.group(1) or "one")
        base = today if match.group(4) == "now" else parse_date(match.group(4), today)
        if not amount or not base:
            return None
        days = amount * (7 if match.group(2) == "week" else 1)
        return base + timedelta(days=-days if match.group(3) == "before" else days)

    # "the 10th": that day this month, or next month if it has already passed. "thursday the 10th" must be a Thursday
    match = re.fullmatch(rf"(?:({_WEEKDAY_PATTERN}),?\s+)?(?:the\s+)?(\d{{1,2}})(?:st|nd|rd|th)", s)
    if match:
        day = int(match.group(2))
        year, month = (today.year, today.month) if day >= today.day else (
            (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1))
        found = _safe_date(year, month, day)
        if found and match.group(1) and found.weekday() != _weekday_index(match.group(1)):
            return None
        return found

    s = re.sub(r"[,.]", " ", s)
    s = re.sub(r"\b(due|by|on|the|this|of|at|end of day|eod)\b", " ", s)
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s)
    s = " ".join(s.split())

    if s in ("today", "tonight"):
        return today
    if s == "tomorrow":
        return today + timedelta(days=1)
    if s in ("next week", "a week", "in a week", "1 week"):
        return today + timedelta(days=7)

    match = re.fullmatch(rf"in ({AMOUNT_PATTERN}) (day|days|week|weeks)", s)
    if match:
        amount = amount_of(match.group(1))
        if amount is None:
            return None
        return today + timedelta(days=amount * (7 if match.group(2).startswith("week") else 1))

    match = re.fullmatch(rf"(next )?({_WEEKDAY_PATTERN})", s)
    if match:
        target = _weekday_index(match.group(2))
        days_ahead = (target - today.weekday()) % 7
        if match.group(1) and target > today.weekday():
            days_ahead += 7  # "next friday" said on a Wednesday skips this week's Friday
        elif match.group(1) and days_ahead == 0:
            days_ahead = 7
        return today + timedelta(days=days_ahead)

    # "friday next week", "next week on friday", "monday in 2 weeks": that day of that calendar week
    week = rf"next week|in (?:{AMOUNT_PATTERN}) weeks?"
    match = re.fullmatch(rf"(?P<day>{_WEEKDAY_PATTERN}) (?P<week>{week})", s) or \
        re.fullmatch(rf"(?P<week>{week}) (?P<day>{_WEEKDAY_PATTERN})", s)
    if match:
        weeks = 1 if match.group("week") == "next week" else amount_of(re.sub(r"^in | weeks?$", "", match.group("week")))
        if weeks is None:
            return None
        return today + timedelta(days=7 * weeks - today.weekday() + _weekday_index(match.group("day")))

    # A weekday in front of a full date ("Mon Oct 5", "Monday, October 5") must be that date's weekday.
    # In front of anything else ("monday in 3 days") it may contradict it, so that isn't guessed
    match = re.fullmatch(rf"({_WEEKDAY_PATTERN}) (.*(?:{_MONTH_PATTERN}|[/-]).*)", s)
    if match:
        found = parse_date(match.group(2), today)
        return found if found and found.weekday() == _weekday_index(match.group(1)) else None

    match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if match:
        return _safe_date(*map(int, match.groups()))

    match = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", s)  # US style month/day[/year]
    if match:
        month, day, year = match.groups()
        if year:
            year = int(year) + (2000 if len(year) == 2 else 0)
            return _safe_date(year, int(month), int(day))
        return _upcoming(today.year, int(month), int(day), today)

    match = re.fullmatch(rf"({_MONTH_PATTERN}) (\d{{1,2}})(?: (\d{{4}}))?", s)  # "oct 10", "october 10 2027"
    if not match:
        match = re.fullmatch(rf"(\d{{1,2}}) ({_MONTH_PATTERN})(?: (\d{{4}}))?", s)  # "10 oct"
        if match:
            match_groups = (match.group(2), match.group(1), match.group(3))
        else:
            match_groups = None
    else:
        match_groups = match.groups()
    if match_groups:
        month_word, day, year = match_groups
        month = next(i + 1 for i, m in enumerate(MONTHS) if month_word.startswith(m[:3]))
        if year:
            return _safe_date(int(year), month, int(day))
        return _upcoming(today.year, month, int(day), today)

    return None
