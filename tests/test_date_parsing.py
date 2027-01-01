from datetime import date

import pytest

from src.utils.date_parsing import find_date_phrases, parse_date

WEDNESDAY = date(2026, 9, 30)


@pytest.mark.parametrize("text, expected", [
    ("today", date(2026, 9, 30)),
    ("tomorrow", date(2026, 10, 1)),
    ("friday", date(2026, 10, 2)),
    ("Fri", date(2026, 10, 2)),
    ("due this friday", date(2026, 10, 2)),
    ("next friday", date(2026, 10, 9)),
    ("monday", date(2026, 10, 5)),
    ("next monday", date(2026, 10, 5)),  # No Monday left this week, so "next" is the coming one
    ("wednesday", date(2026, 9, 30)),  # Today counts
    ("next wednesday", date(2026, 10, 7)),
    ("in 3 days", date(2026, 10, 3)),
    ("in two weeks", date(2026, 10, 14)),
    ("next week", date(2026, 10, 7)),
    ("oct 10", date(2026, 10, 10)),
    ("October 10th", date(2026, 10, 10)),
    ("10 oct", date(2026, 10, 10)),
    ("sept 1", date(2027, 9, 1)),  # Already passed this year, so next year
    ("2026-12-25", date(2026, 12, 25)),
    ("10/10", date(2026, 10, 10)),
    ("1/5/27", date(2027, 1, 5)),
    ("Mon Oct 5", date(2026, 10, 5)),  # The format the assistant itself uses in replies
    ("Monday, October 5th", date(2026, 10, 5)),
    ("Friday the 10th of September", date(2027, 9, 10)),
    ("saturday the 10th", date(2026, 10, 10)),
    ("friday the 10th", None),  # October 10 is a Saturday, so one of the two is wrong: asks
    ("friday the 13th", None),
    ("friday the 13th of september 2027", None),  # A Monday
    ("monday the 13th of sept. 2027", date(2027, 9, 13)),
    ("friday the 13th of next month", None),  # Asks, rather than use this month's
])
def test_parse_date(text, expected):
    assert parse_date(text, today=WEDNESDAY) == expected


@pytest.mark.parametrize("message, phrases", [
    ("add essay due Friday the 10th of September", ["Friday the 10th of September"]),
    ("add essay due friday the 10th sept 2027 for math", ["friday the 10th sept 2027"]),
    ("the quiz on friday the 10th may be hard", ["friday the 10th"]),
    ("due the 13th of next month", ["the 13th of next month"]),
    ("due the 10th of Sept. 2028", ["the 10th of Sept. 2028"]),
    ("due friday the 10th of Sept. 2027", ["friday the 10th of Sept. 2027"]),
    ("push the chem midterm to next friday", ["next friday"]),
    ("I have a book report due in 2 weeks", ["in 2 weeks"]),
    ("move the lab to oct 10 and the essay to monday", ["oct 10", "monday"]),
    ("mark the month-end report as done", []),  # "mon" inside "month" isn't a date
    ("finish the history essay", []),
])
def test_find_date_phrases(message, phrases):
    assert find_date_phrases(message) == phrases


@pytest.mark.parametrize("text", ["", "someday", "feb 30", "2026-13-01", "whenever"])
def test_unparseable_returns_none(text):
    assert parse_date(text, today=WEDNESDAY) is None


@pytest.mark.parametrize("text, expected", [
    ("sept 25", date(2026, 9, 25)),  # 5 days ago: this year, not next (e.g. correcting a due date)
    ("9/16", date(2026, 9, 16)),  # Exactly two weeks ago: still this year
    ("9/15", date(2027, 9, 15)),  # Longer ago: next year
    ("the 10th", date(2026, 10, 10)),  # Day of month: still to come this month...
    ("the 30th", date(2026, 9, 30)),  # ...today counts...
    ("1st", date(2026, 10, 1)),  # ...or next month once it has passed
])
def test_recent_past_and_day_of_month(text, expected):
    assert parse_date(text, today=WEDNESDAY) == expected


def test_day_of_month_wraps_into_january():
    assert parse_date("the 3rd", today=date(2026, 12, 20)) == date(2027, 1, 3)


@pytest.mark.parametrize("message, phrases", [
    ("move the SAT practice test to the 10th", ["the 10th"]),  # "SAT" is a test, not Saturday
    ("I sat the exam, mark it done", []),
    ("the sun safety poster is due monday", ["monday"]),
    ("move it to sat", ["sat"]),  # Abbreviations still count when used as dates
    ("due fri", ["fri"]),
    ("push it to next fri", ["next fri"]),
])
def test_weekday_abbreviations_need_date_context(message, phrases):
    assert find_date_phrases(message) == phrases

DECEMBER_31 = date(2026, 12, 31)


@pytest.mark.parametrize("message, phrase, expected", [
    # The year used to be dropped
    ("add an essay due December 25, 2027", "December 25, 2027", date(2027, 12, 25)),
    ("add a thesis draft due march 10 2028", "march 10 2028", date(2028, 3, 10)),
    ("due 10 march 2028", "10 march 2028", date(2028, 3, 10)),
    ("due march 10", "march 10", date(2027, 3, 10)),
    # "the 5th of march" used to be cut to "the 5th" (of January)
    ("move the essay to the 5th of march", "the 5th of march", date(2027, 3, 5)),
    ("move the essay to the 5th", "the 5th", date(2027, 1, 5)),
    # Longer phrases used to be cut to the part that was understood ("tomorrow", "friday", nothing)
    ("move the essay to tomorrow", "tomorrow", date(2027, 1, 1)),
    ("move the essay to the day after tomorrow", "the day after tomorrow", date(2027, 1, 2)),
    ("push it to a week from friday", "a week from friday", date(2027, 1, 8)),
    ("push it to two weeks after monday", "two weeks after monday", date(2027, 1, 18)),
    ("make it due the day before march 10", "the day before march 10", date(2027, 3, 9)),
    ("it's due in four weeks", "in four weeks", date(2027, 1, 28)),
    ("it's due in a couple of days", "in a couple of days", date(2027, 1, 2)),
])
def test_whole_date_phrase_is_used(message, phrase, expected):
    assert find_date_phrases(message) == [phrase]
    assert parse_date(phrase, today=DECEMBER_31) == expected


@pytest.mark.parametrize("message, phrase", [
    ("push it to a month from today", "a month from today"),
    ("move it to the friday after next", "friday after next"),
    ("it's due in a few days", "in a few days"),
])
def test_unsupported_phrases_are_kept_whole_so_they_can_be_refused(message, phrase):
    assert find_date_phrases(message) == [phrase]
    assert parse_date(phrase, today=DECEMBER_31) is None


@pytest.mark.parametrize("message, phrases", [
    ("add an essay for English, difficulty 8/10", []),
    ("add an essay, difficulty is 8/10", []),
    ("add an essay, 8/10 difficulty", []),
    ("add a hard essay due 8/10", ["8/10"]),
    ("add an essay due friday, difficulty 8/10", ["friday"]),
])
def test_difficulty_rating_is_not_a_date(message, phrases):
    assert find_date_phrases(message) == phrases


@pytest.mark.parametrize("phrase, expected", [
    ("friday next week", date(2027, 1, 8)), ("friday of next week", date(2027, 1, 8)), ("next week friday", date(2027, 1, 8)),
    ("monday in 2 weeks", date(2027, 1, 11)), ("in two weeks on friday", date(2027, 1, 15)),
    ("monday, january 25", date(2027, 1, 25)), ("Oct. 10", date(2027, 10, 10)),
    ("next week", date(2027, 1, 7)), ("next friday", date(2027, 1, 8)),
])
def test_weekday_with_a_week_is_that_day_of_that_week(phrase, expected):
    assert find_date_phrases(f"move the essay to {phrase}") == [phrase]
    assert parse_date(phrase, today=DECEMBER_31) == expected


@pytest.mark.parametrize("text", ["monday in 3 days", "friday in a few weeks", "in 9999999999 days", "99999999 weeks from now"])
def test_contradicting_or_impossible_dates_are_not_guessed(text):
    assert parse_date(text, today=DECEMBER_31) is None


@pytest.mark.parametrize("message, phrases", [
    ("Add Marketing 2", []), ("add Marching 3", []), ("the octoberfest 5 poster", []), ("problem set 3 may be late", []),
    ("add Marketing 2 due March 2", ["March 2"]), ("due sept 5", ["sept 5"]), ("due 4 may", ["4 may"]),
])
def test_words_that_start_like_a_month_are_not_dates(message, phrases):
    assert find_date_phrases(message) == phrases


@pytest.mark.parametrize("message", [
    "due in four weeks and two days", "due in a week and 3 days", "due in 2 weeks and a day", "due in four weeks plus two days", "due a week and two days from friday",
])
def test_two_amounts_together_are_not_cut_short(message):
    assert [parse_date(p, today=date(2026, 9, 30)) for p in find_date_phrases(message)] == [None]


@pytest.mark.parametrize("message, expected", [
    ("due Friday 10 September 2027", date(2027, 9, 10)), ("due thursday, 1 oct", date(2026, 10, 1)),
    ("due Monday 10 September 2027", None), ("on friday 3 may be too late", date(2026, 10, 2)),
])
def test_weekday_in_front_of_day_first_date(message, expected):
    assert [parse_date(p, today=date(2026, 9, 30)) for p in find_date_phrases(message)] == [expected]


@pytest.mark.parametrize("text", ["10/5/202", "10/5/226", "0226-10-05", "10/5/1927", "10/5/2207", "the day after 10/5/202"])
def test_year_typos_are_not_understood(text):
    """Replies don't show the year, so "10/5/202" saved in the year 202 looked right."""
    assert find_date_phrases(f"due {text}") == [text]
    assert parse_date(text, today=date(2026, 9, 30)) is None


def test_a_few_years_away_is_still_understood():
    assert parse_date("10/5/2031", today=date(2026, 9, 30)) == date(2031, 10, 5)
    assert parse_date("9/1/2024", today=date(2026, 9, 30)) == date(2024, 9, 1)
