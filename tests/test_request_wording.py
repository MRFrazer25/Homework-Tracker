"""The assistant only changes what the user's own words clearly ask for, whichever tool the model picks."""

from datetime import date, datetime, timedelta

import pytest

from src.core.assignment_manager import AssignmentManager
from src.core.assistant_tools import AssistantTools
from src.core.data_handler import DataHandler
from src.core.study_tips import StudyTipsGenerator

THURSDAY = date(2026, 12, 31)


def due(month, day, year=2027):
    return datetime(year, month, day, 23, 59)


class Chat:
    """Says a message and runs the tool the model picked."""
    def __init__(self, data_dir):
        self.manager = AssignmentManager(DataHandler(data_dir=data_dir))
        for name, klass, day in [("Essay", "English", 12), ("Lab report", "Science", 13),
                                 ("Never Let Me Go paper", "English", 14), ("Pride and Prejudice quiz", "English", 15)]:
            self.manager.add_assignment({'name': name, 'class': klass, 'due_date': due(1, day), 'priority': "Medium", 'difficulty': 5})
        self.helper = AssistantTools(self.manager, StudyTipsGenerator(), today_provider=lambda: THURSDAY)
        self.tools = {t.name: t for t in self.helper.build()}

    def get(self, name):
        return next(a for a in self.manager.get_assignments() if a['name'] == name)

    def snapshot(self):
        return [dict(a) for a in self.manager.get_assignments()]

    def say(self, message, tool, **args):
        self.helper.user_message = message
        return self.tools[tool].invoke(args)


@pytest.fixture
def chat(tmp_path):
    return Chat(tmp_path)


def completed_after(chat, message, name="Essay"):
    """The result for each model choice and starting state, checking that nothing else changed."""
    results = {}
    for tool in ("mark_complete", "mark_incomplete"):
        for start in (False, True):
            chat.manager.set_completion(chat.get(name)['id'], start)
            others = [a for a in chat.snapshot() if a['name'] != name]
            chat.say(message, tool, assignment_name=name)
            assert [a for a in chat.snapshot() if a['name'] != name] == others
            results[tool, start] = chat.get(name)['completed']
    return results


SAYS_DONE = [
    "just wrapped up the essay",
    "got the essay done",
    "I finished the essay even though I wasn't feeling well",
    "Essay: done",
    "all done with the essay",
    "I finished the essay", "I've finished the essay!", "I\u2019ve finished the essay", "essay is done",
    "essay done", "done with the essay", "I'm done with the essay", "mark the essay as done",
    "can you mark the essay done?", "please mark essay complete", "could you please mark the essay as complete",
    "set the essay to complete", "change the essay to complete", "I need to mark the essay as done",
    "I forgot to mark the essay as done", "don't forget to mark the essay done",
    "I can't believe I finished the essay!", "I can\u2019t believe I finished the essay",
    "finally finished the essay", "I did finish the essay", "I managed to finish the essay",
    "I was able to finish the essay", "turned in the essay", "I submitted my essay last night",
    "I finished the essay before dinner", "I finished the essay without any help", "the essay is complete",
    "essay complete!", "the essay is finally finished", "don't worry, I finished the essay",
    "not gonna lie, I finished the essay", "yes I finished the essay", "ok so I finished the essay",
    "complete the essay", "finish the essay", "I finished the essay and the lab report",
    "the lab report and the essay are done", "mark the lab report and essay as done",
    "I finished the lab report, the essay, and the pride and prejudice quiz",
    "I haven't finished the lab report but I finished the essay", "I didn't sleep but the essay is finished",
    "the essay wasn't easy but I finished it", "the essay, I finished it",
    "I finished the essay, not the lab report", "I completed the essay on friday",
    "I finished the essay for tomorrow", "I finshed the essay", "I was done with the essay yesterday",
    "essay's done", "I just submitted the essay, so mark it done", "I turned in my essay so mark it as done please",
    "finished the essay and it took all day", "I finished the essay, what's next?", "I think I finished the essay",
    "both the essay and the lab report are done", "I have finished the essay", "the essay has been submitted",
    "i want to mark the essay as done", "I'd like to mark the essay as complete", "the essay is 100% done",
]
SAYS_NOT_DONE = [
    "I got nothing done on the essay",
    "I didn\u2019t get the essay done",
    "essay not finished",
    "the essay still needs to be submitted",
    "I didn't finish the essay", "I didn\u2019t finish the essay", "I didnt finish the essay",
    "I haven\u2019t finished the essay", "the essay isn\u2019t done", "the essay isn`t done",
    "I failed to finish the essay", "I'm not quite done with the essay", "I\u2019m not quite done with the essay",
    "I need to finish the essay", "I finished the lab report, but not the essay",
    "I finished the lab report but not the essay", "I finished the lab report, not the essay",
    "I finished the lab report except the essay", "I still need to finish the essay", "I couldn't finish the essay",
    "I can't finish the essay", "I was unable to finish the essay", "I never finished the essay",
    "I'm almost done with the essay", "the essay is nearly finished", "the essay is half done",
    "the essay is 80% done", "I have to finish the essay tonight", "I will finish the essay tomorrow",
    "I'll finish the essay tomorrow", "I'm going to finish the essay", "gonna finish the essay later",
    "I should finish the essay", "I must submit the essay by friday", "I want to finish the essay",
    "trying to finish the essay", "I'm about to finish the essay", "I have yet to finish the essay",
    "I forgot to submit the essay", "still working on the essay", "I'm finishing the essay",
    "the essay needs to be finished", "the essay needs to be done by friday", "I need to get the essay done",
    "I need the essay done by friday", "I want the essay done by friday", "the essay will be done friday",
    "unmark the essay", "the essay is unfinished", "the essay is incomplete", "mark the essay as not done",
    "mark the essay incomplete", "mark the essay as unfinished", "reopen the essay",
    "I don't think I finished the essay", "the essay is not complete", "nope, the essay isn't done yet",
    "I am not done with the essay", "the essay hasn't been submitted", "the essay was not submitted",
    "I have not yet finished the essay", "I need to finish and submit the essay",
    "I'm nowhere near done with the essay", "I barely started and haven't finished the essay",
    "I thought I finished the essay but it isn\u2019t done", "I said I finished the essay but it\u2019s not done",
    "I finished neither the essay nor the lab report", "neither the essay nor the lab report is done",
    "the essay and the lab report aren't done", "the essay, still not done", "I ain't done with the essay",
    "I cannot say I finished the essay", "hoping to finish the essay", "I plan to finish the essay",
    "far from finished with the essay", "I have to finish the essay, it is hard",
]
UNCLEAR = [
    "I would have finished the essay if I had time",
    "I doubt I finished the essay",
    "I finished researching the essay",
    "I finished reading the prompt for the essay",
    "once I'm done with the essay I'll nap",
    "if I finish the essay I can go out", "when I finish the essay, remind me", "once the essay is done I'll rest",
    "don't mark the essay as done", "don\u2019t mark the essay as done", "do not mark the essay done",
    "maybe I finished the essay", "I'm not sure if I finished the essay", "did I finish the essay?",
    "hey, did I finish the essay?", "isn't the essay done?", "isn\u2019t the essay done?",
    "should I finish the essay?", "the essay is done?", "the essay is done, right?", "my friend finished the essay",
    "she finished the essay", "I finished half of the essay", "I finished most of the essay",
    "I finished the first page of the essay", "I finished the intro to the essay", "help me finish the essay",
    "how do I finish the essay", "remind me to finish the essay", "the essay is complicated",
    "I completely forgot the essay", "I finished the lab report and the essay is hard",
    "I finished the lab report but the essay is due friday", "the essay is due friday",
    "I finished the essay, just kidding", "I finished my lunch, the essay is next", "finish the essay by friday",
    "finish the essay tomorrow", "before I finish the essay I need help", "I don't have to finish the essay",
    "don't unmark the essay", "show me finished essays", "list the essay and everything I finished",
    "until the essay is done I can't sleep", "I wish I finished the essay", "pretend I finished the essay",
    "I finished 1/2 of the essay", "what happens when the essay is done",
]


@pytest.mark.parametrize("message", SAYS_DONE)
def test_says_it_is_done(chat, message):
    assert set(completed_after(chat, message).values()) == {True}


@pytest.mark.parametrize("message", SAYS_NOT_DONE)
def test_says_it_is_not_done(chat, message):
    assert set(completed_after(chat, message).values()) == {False}


@pytest.mark.parametrize("message", UNCLEAR)
def test_unclear_about_being_done_changes_nothing(chat, message):
    assert all(after == start for (_, start), after in completed_after(chat, message).items())


@pytest.mark.parametrize("message, name, completed", [
    ("I finished the Never Let Me Go paper", "Never Let Me Go paper", True),
    ("the Never Let Me Go paper is done", "Never Let Me Go paper", True),
    ("I haven't finished the never let me go paper", "Never Let Me Go paper", False),
    ("I finished the Pride and Prejudice quiz", "Pride and Prejudice quiz", True),
    ("I didn\u2019t finish the Pride and Prejudice quiz", "Pride and Prejudice quiz", False),
    ("it\u2019s done", "Essay", True), ("finished it!", "Essay", True), ("it's not done", "Essay", False), ("not done yet", "Essay", False),
])
def test_names_with_ordinary_words_and_follow_ups(chat, message, name, completed):
    assert set(completed_after(chat, message, name).values()) == {completed}


# Essay is due Tue Jan 12 and Lab report Wed Jan 13
@pytest.mark.parametrize("message, model_date, name, expected", [
    ("move the essay to friday", "friday", "Essay", due(1, 1)),
    ("can you move the essay to friday?", "friday", "Essay", due(1, 1)),
    ("move lab report to friday", "friday", "Lab report", due(1, 1)),
    ("don\u2019t move the essay to friday", "friday", "Essay", None),
    ("do not push the essay to friday", "friday", "Essay", None),
    ("I don't want to move the essay to friday", "friday", "Essay", None),
    ("never move the essay to friday", "friday", "Essay", None),
    ("no need to move the essay to friday", "friday", "Essay", None),
    ("maybe move the essay to friday", "friday", "Essay", None),
    ("I might push the essay to friday", "friday", "Essay", None),
    ("should I move the essay to friday?", "friday", "Essay", None),
    ("if I can't finish the essay, move it to friday", "friday", "Essay", None),
    ("don't forget to move the essay to friday", "friday", "Essay", due(1, 1)),
    ("I didn't finish the essay, move it to friday", "friday", "Essay", due(1, 1)),
    ("I can't finish the essay so push it to friday", "friday", "Essay", due(1, 1)),
    ("Show me assignments due Friday", "friday", "Essay", None),
    ("please show me what's due friday", "friday", "Essay", None),
    ("can you list the essays due friday", "friday", "Essay", None),
    ("anything due friday", "friday", "Essay", None),
    ("show me the essay and move it to friday", "friday", "Essay", due(1, 1)),
    ("list my homework for friday", "friday", "Essay", None),
    ("give me until friday for the essay", "friday", "Essay", due(1, 1)),
    ("I need to finish the essay by friday", "friday", "Essay", None),
    ("I worked on the essay friday", "friday", "Essay", None),
    ("the essay is due friday", "friday", "Essay", due(1, 1)),
    ("the essay is due friday now", "friday", "Essay", due(1, 1)),
    ("make the essay due friday", "friday", "Essay", due(1, 1)),
    ("friday", "friday", "Essay", due(1, 1)),
    ("actually make it friday", "friday", "Essay", due(1, 1)),
    ("change the essay to friday", "friday", "Essay", due(1, 1)),
    ("the essay isn't due friday", "friday", "Essay", None),
    ("the essay isn\u2019t due friday, it's due monday", "friday", "Essay", due(1, 4)),
    ("move the essay to monday, not friday", "friday", "Essay", due(1, 4)),
    ("move the essay to friday next week", "friday next week", "Essay", due(1, 8)),
    ("move the essay to friday next week", "friday", "Essay", due(1, 8)),
    ("move the essay to monday in 2 weeks", "monday in 2 weeks", "Essay", due(1, 11)),
    ("move the essay to next week friday", "next week", "Essay", due(1, 8)),
    ("move the essay to next week", "next week", "Essay", due(1, 7)),
    ("push my essay back a week", "a week", "Essay", due(1, 19)),
    ("push the essay a week", "a week", "Essay", due(1, 19)),
    ("delay the essay by 3 days", "in 3 days", "Essay", due(1, 15)),
    ("postpone the essay two weeks", "2 weeks", "Essay", due(1, 26)),
    ("extend the essay by a couple of days", "2 days", "Essay", due(1, 14)),
    ("move the essay up 2 days", "2 days", "Essay", due(1, 10)),
    ("move the essay 2 days earlier", "2 days", "Essay", due(1, 10)),
    ("bump the essay back another week", "a week", "Essay", due(1, 19)),
    ("move the essay a day later", "1 day", "Essay", due(1, 13)),
    ("bring the essay forward a day", "a day", "Essay", None),
    ("move the essay forward a day", "a day", "Essay", None),
    ("push the essay back a month", "a month", "Essay", None),
    ("push the essay back a few days", "a few days", "Essay", None),
    ("push the essay back a day or two", "1 day", "Essay", None),
    ("push the essay back", "tomorrow", "Essay", None),
    ("move my essay", "tomorrow", "Essay", None),
    ("reschedule the essay please", "friday", "Essay", None),
    ("push the essay due friday back a week", "friday", "Essay", None),
    ("push the essay due tuesday back a week", "tuesday", "Essay", None),
    ("push the essay due jan 12 back a week", "jan 12", "Essay", due(1, 19)),
    ("push the essay that's due jan 12 back a week", "a week", "Essay", due(1, 19)),
    ("move the essay due jan 12 to jan 20", "jan 12", "Essay", due(1, 20)),
    ("move the essay from jan 12 to jan 20", "jan 12", "Essay", due(1, 20)),
    ("move the essay that was due friday to monday", "friday", "Essay", due(1, 4)),
    ("push the essay to a week from friday", "friday", "Essay", due(1, 8)),
    ("push the essay a week and the lab report to friday", "a week", "Essay", due(1, 19)),
    ("push the essay a week and the lab report to friday", "a week", "Lab report", due(1, 1)),
    ("move the lab report to jan 20 and the essay to monday", "jan 20", "Essay", due(1, 4)),
    ("move the essay to January 25, 2027", "january 25", "Essay", due(1, 25)),
    ("move the essay to monday, january 25", "monday", "Essay", due(1, 25)),
    ("move the essay to firday", "friday", "Essay", due(1, 1)),
    ("move the essay to tmrw", "tomorrow", "Essay", due(1, 1)),
    ("move the essay to tommorow", "tomorrow", "Essay", due(1, 1)),
    ("move the essay to Oct. 10", "october 10", "Essay", due(10, 10)),
    ("move essay to 1-20", "1/20", "Essay", due(1, 20)),
    ("match the essay with the lab, move it", "march 5", "Essay", None),
    ("move the essay to sunday study group", "sunday", "Essay", due(1, 3)),
    ("push the essay back to next week", "next week", "Essay", due(1, 7)),
    ("the essay got moved to friday", "friday", "Essay", due(1, 1)),
    ("move the essay and the lab report to friday", "friday", "Essay", due(1, 1)),
    ("move the essay and the lab report to friday", "friday", "Lab report", due(1, 1)),
    ("move the essay to in 9999999999 days", "in 9999999999 days", "Essay", None),
    ("push the essay back 9999999999 days", "x", "Essay", None),
    ("push the essay back 99999999 weeks", "x", "Essay", None),
    ("I'd like to move the essay to friday", "friday", "Essay", due(1, 1)),
    ("I want to move the essay to friday", "friday", "Essay", due(1, 1)),
    ("I have to move the essay to friday", "friday", "Essay", due(1, 1)),
    ("could you push the essay to friday please", "friday", "Essay", due(1, 1)),
    ("my teacher moved the essay to friday", "friday", "Essay", due(1, 1)),
    ("the essay isn't due until friday", "friday", "Essay", due(1, 1)),
    ("move Essay Draft to friday", "friday", "Essay", None),
    ("move the never let me go paper to friday", "friday", "Never Let Me Go paper", due(1, 1)),
    ("the essay deadline is friday", "friday", "Essay", due(1, 1)),
])
def test_move(chat, message, model_date, name, expected):
    others = [a for a in chat.snapshot() if a['name'] != name]
    before = dict(chat.get(name))
    reply = chat.say(message, "reschedule", assignment_name=name, new_due_date=model_date)
    assert [a for a in chat.snapshot() if a['name'] != name] == others
    assert chat.get(name) == (before | {'due_date': expected} if expected else before)
    assert reply.startswith("Moved") is bool(expected) and chat.helper.data_changed is bool(expected)


def test_finished_on_a_day_is_not_a_move(chat):
    chat.say("I finished the essay on friday", "reschedule", assignment_name="Essay", new_due_date="friday")
    assert chat.get("Essay")['due_date'] == due(1, 12) and chat.get("Essay")['completed']


def test_push_back_sent_to_the_add_tool_moves_it(chat):
    assert chat.say("push the essay back a week", "add_assignment", name="Essay", class_name="English", due_date="a week") \
        == "Moved 'Essay' to Tue Jan 19."


@pytest.mark.parametrize("message, name, model_date, expected", [
    ("add a math quiz for algebra", "Math quiz", "tomorrow", None),
    ("add a math quiz due friday", "Math quiz", "friday", due(1, 1)),
    ("I have a book report due in 2 weeks", "Book report", "in 2 weeks", due(1, 14)),
    ("I have a quiz friday", "Quiz", "friday", due(1, 1)),
    ("Add Marketing 2", "Marketing 2", "", None),
    ("Add Marketing 2", "Marketing 2", "march 2", None),
    ("Add Marketing 2 due friday", "Marketing 2", "friday", due(1, 1)),
    ("add march 5 quiz", "Quiz", "march 5", due(3, 5)),
    ("don't add a math quiz due friday", "Math quiz", "friday", None),
    ("I don\u2019t have a math quiz due friday", "Math quiz", "friday", None),
    ("there's no math quiz friday", "Math quiz", "friday", None),
    ("show me the quizzes due friday", "Quiz", "friday", None),
    ("do I have a quiz friday", "Quiz", "friday", None),
    ("I need to do a french worksheet for friday", "French worksheet", "friday", due(1, 1)),
    ("I need to finish a french worksheet by friday", "French worksheet", "friday", due(1, 1)),
    ("I have to submit a poster by friday", "Poster", "friday", due(1, 1)),
    ("add a poster, must be completed by friday", "Poster", "friday", due(1, 1)),
    ("remind me to do the poster friday", "Poster", "friday", due(1, 1)),
    ("add a quiz due firday", "Quiz", "friday", due(1, 1)),
    ("add a quiz due friday next week", "Quiz", "friday next week", due(1, 8)),
    ("I finished the essay and I have a quiz friday", "Quiz", "friday", due(1, 1)),
    ("I finished a poster friday", "Poster", "friday", None),
    ("add a hard quiz, difficulty 8/10", "Quiz", "8/10", None),
    ("add problem set 3, may be late", "Problem set 3", "may 3", None),
    ("I sat the exam, add a review sheet", "Review sheet", "saturday", None),
    ("add a quiz", "Quiz", "2026-12-31", None),
    ("add a quiz on 2027-01-20", "Quiz", "2027-01-20", due(1, 20)),
])
def test_add(chat, message, name, model_date, expected):
    reply = chat.say(message, "add_assignment", name=name, class_name="X", due_date=model_date)
    added = chat.manager.get_assignments()[4:]
    assert [a['due_date'] for a in added] == ([expected] if expected else [])
    assert reply.startswith("Added") is bool(expected)


@pytest.mark.parametrize("message, model_name, changed", [
    ("I finished Essay Draft", "Essay Draft", None),
    ("I finished Essay Draft", "Essay", None),
    ("I finished the history essay", "history essay", None),
    ("I finished the english essay", "english essay", "Essay"),
    ("I finished my essay homework", "essay homework", "Essay"),
    ("I finished the essays", "essays", "Essay"),
    ("I finished the esay", "esay", "Essay"),
    ("I finished the lab", "lab", "Lab report"),
    ("I finished the lab quiz", "lab quiz", None),
    ("I finished the science one", "science assignment", "Lab report"),
    ("I finished the science quiz", "science quiz", None),
    ("I finished my essay outline", "Essay", None),
])
def test_only_the_assignment_that_was_named(chat, message, model_name, changed):
    reply = chat.say(message, "mark_complete", assignment_name=model_name)
    assert [a['name'] for a in chat.manager.get_assignments() if a['completed']] == ([changed] if changed else [])
    assert reply.startswith("Marked") or "couldn't find" in reply or "more than one" in reply


def test_model_pick_that_the_user_did_not_name(chat):
    before = chat.snapshot()
    assert "not sure" in chat.say("I finished the lab report and the pride and prejudice quiz", "mark_complete", assignment_name="Essay")
    assert chat.snapshot() == before


@pytest.mark.parametrize("message, tool, args, asked", [
    ("don't make the essay urgent", "set_priority", {"priority": "Urgent"}, False),
    ("the essay isn\u2019t urgent", "set_priority", {"priority": "Urgent"}, False),
    ("show me high priority essays", "set_priority", {"priority": "High"}, False),
    ("don't rename the essay to paper", "rename_assignment", {"new_name": "paper"}, False),
    ("don't change the class of the essay to art", "change_class", {"new_class": "art"}, False),
    ("don\u2019t delete the essay", "delete_assignment", {}, False),
    ("make the essay urgent", "set_priority", {"priority": "Urgent"}, True),
    ("the essay is not hard but it's urgent", "set_priority", {"priority": "Urgent"}, True),
    ("rename the essay to paper", "rename_assignment", {"new_name": "paper"}, True),
    ("I don't like it, delete the essay", "delete_assignment", {}, True),
])
def test_things_the_user_says_not_to_do(chat, message, tool, args, asked):
    before = chat.snapshot()
    chat.say(message, tool, assignment_name="Essay", **args)
    assert (chat.snapshot() != before or bool(chat.helper.pending_deletes)) is asked


# Days from today (a Thursday) that should be listed; something is due on every one of range(-2, 20)
@pytest.mark.parametrize("only_incomplete", [True, False])
@pytest.mark.parametrize("message, days", [
    ("What's due today and tomorrow?", range(0, 2)),
    ("what's due by tomorrow?", range(-2, 2)),
    ("what's due before friday?", range(-2, 1)),
    ("what's due friday and saturday", range(1, 3)),
    ("what's due friday or monday", [1, 4]),
    ("what's due after monday", range(5, 20)),
    ("what's due this week?", range(0, 7)),
    ("what's due in the next seven days", range(0, 7)),
    ("what's due in the next week", range(0, 7)),
    ("what's due in the next 7 days", range(0, 7)),
    ("what's due next week", range(4, 11)),
    ("what's due friday next week", range(8, 9)),
    ("what's due from friday to monday", range(1, 5)),
    ("between friday and monday", range(1, 5)),
    ("what's due until friday", range(-2, 2)),
    ("what's due after friday and before tuesday", range(2, 5)),
    ("what's due this week and next week", range(0, 11)),
    ("what's overdue", range(-2, 0)),
    ("what's overdue or due today", range(-2, 1)),
    ("what do I have", range(-2, 20)),
    ("what's due by the end of next week", range(-2, 11)),
    ("what's due today?", range(0, 1)),
    ("what's due a week from tomorrow?", range(8, 9)),
    ("what's due after tomorrow", range(2, 20)),
    ("what's due from monday", range(4, 20)),
    ("what's due no later than friday", range(-2, 2)),
    ("what's due not later than friday", range(-2, 2)),
    ("what's due later than friday", range(2, 20)),
    ("what's due after today and by tomorrow", range(1, 2)),
    ("what's due from today through this week", range(0, 7)),
    ("what's due later than saturday and before monday", range(3, 4)),
    ("what's due later than monday and before friday", range(5, 8)),
    ("what's due after monday or before friday", [*range(-2, 1), *range(5, 20)]),
    ("what do I have to do by the end of the week", range(-2, 7)),
])
def test_listing_covers_the_days_asked_about(tmp_path, message, days, only_incomplete):
    chat = Chat(tmp_path / "other")
    chat.manager.assignments[:] = [{'id': i + 3, 'name': f"Reading {i}", 'class': "History", 'completed': False,
                                    'due_date': due(12, 31, 2026) + timedelta(days=i)} for i in range(-2, 20)]
    listing = chat.say(message, "list_assignments", only_incomplete=only_incomplete)
    assert [i for i in range(-2, 20) if f"Reading {i} " in listing] == list(days)
    assert ("All of your assignments" in listing) is (not only_incomplete and message == "what do I have")


@pytest.mark.parametrize("only_incomplete", [True, False])
def test_listing_says_when_nothing_is_due_that_day(chat, only_incomplete):
    listing = chat.say("what's due friday, including finished ones", "list_assignments", only_incomplete=only_incomplete)
    assert listing.startswith("Here's what you have (nothing due Fri Jan 1):")


def test_very_long_messages_are_read_quickly(chat):
    import time
    start = time.perf_counter()
    for message in ("not " * 400, " " * 5000 + "done", "I need to " * 200, "9" * 5000):
        chat.say(message, "mark_complete", assignment_name="Essay")
    assert time.perf_counter() - start < 5


@pytest.mark.parametrize("message, expected", [
    ("I finished 50% of the essay", None), ("I finished about 50 percent of the essay", None),
    ("I finished two paragraphs of the essay", None), ("I finished a chunk of the essay", None),
    ("I finished a third of my essay", None), ("I finished 50% on the essay", None),
    ("I finished all of the essay", True), ("I finished the rest of the essay", True), ("I finished 100% of the essay", True),
    ("I finished the essay ahead of the deadline", True), ("I finished the lab ahead of the deadline", None),
    ("I finished the essay with 90% on the rubric", True),
    ("I finished the essay except the conclusion", None), ("I finished the essay but not the bibliography", None),
    ("completed the essay minus the bibliography", None), ("I finished the essay, not the lab report", True),
])
def test_part_of_an_assignment_is_not_all_of_it(chat, message, expected):
    chat.say(message, "mark_complete", assignment_name="Essay")
    assert chat.get("Essay")['completed'] is bool(expected)


@pytest.mark.parametrize("message, done", [
    ("If I pass the test, mark the essay done", False), ("mark the essay done if I pass the test", False),
    ("mark the essay done if mom says it's ok", False), ("once the teacher grades it, mark the essay done", False),
    ("after I get home, mark the essay done", False), ("mark the essay done when I get home", False),
    ("as long as I pass, mark the essay done", False), ("provided my teacher signs off, mark the essay done", False),
    ("mark the essay done in case I forget", True),
    ("unless it rains, mark the essay as complete", False), ("tomorrow, mark the essay done", False), ("mark the essay done after class", False),
    ("depending on my grade, mark the essay done", False),
    ("mark the essay done if you can", True), ("if you don't mind, mark the essay done", True),
    ("mark the essay done when you get a chance", True), ("before I forget, mark the essay done", True),
    ("mark the essay done and tell me if I have anything left", True),
    ("once I got home I finished the essay, so mark it done", True),
    ("after lunch I finished the essay, mark it done", True),
])
def test_a_condition_is_not_a_request_for_now(chat, message, done):
    reply = chat.say(message, "mark_complete", assignment_name="Essay")
    assert chat.get("Essay")['completed'] is done and reply.startswith("Marked") is done


@pytest.mark.parametrize("message, moved", [
    ("if mom says ok, move the essay to friday", False), ("once I get the rubric, move the essay to friday", False),
    ("move the essay to friday if you can", True), ("move the essay to friday as soon as possible", True),
])
def test_a_condition_on_a_move(chat, message, moved):
    chat.say(message, "reschedule", assignment_name="Essay", new_due_date="friday")
    assert chat.get("Essay")['due_date'] == (due(1, 1) if moved else due(1, 12))


@pytest.mark.parametrize("message, name, model_date, expected", [
    ("add a math quiz due Friday and a history essay due next month", "Math quiz", "friday", due(1, 1)),
    ("add a math quiz due Friday and a history essay due next month", "History essay", "next month", None),
    ("add a math quiz due Friday and a history essay due next month", "History essay", "friday", None),
    ("add a math quiz due friday and a history essay due christmas", "History essay", "christmas", None),
    ("add a math quiz due friday and a history essay after break", "History essay", "friday", None),
    ("add a history essay due christmas and a math quiz due friday", "History essay", "friday", None),
    ("add a math quiz due friday and a history essay", "History essay", "friday", None),
    ("add a math quiz due friday and a history essay due monday", "History essay", "friday", due(1, 4)),
    ("add a math quiz due friday and a history essay due monday", "Math quiz", "monday", due(1, 1)),
    ("got bio test jan 8 and chem test jan 11", "Chem test", "jan 8", due(1, 11)),
    ("I have a quiz on friday and monday", "Quiz", "monday", due(1, 4)),
    ("I have a quiz friday, no wait, monday", "Quiz", "monday", due(1, 4)),
    ("add a quiz for friday or monday", "Quiz", "friday", None),
    ("add a math quiz and a history essay due friday", "Math quiz", "friday", due(1, 1)),
    ("add a math quiz and a history essay due friday", "History essay", "friday", due(1, 1)),
    ("for friday, add a math quiz and a history essay", "History essay", "friday", due(1, 1)),
    ("for friday I need a math quiz and a history essay", "History essay", "friday", due(1, 1)),
    ("I have a quiz on friday, add it as math quiz", "Math quiz", "friday", due(1, 1)),
    ("I have a big history essay, the due date is friday", "History essay", "friday", due(1, 1)),
    ("add a history essay due the end of the month", "History essay", "", None),
    ("add a history essay due in a week and a half", "History essay", "a week", None),
    ("add a history essay due 1.5 weeks from now", "History essay", "in 5 weeks", None),
    ("add a history essay due in 2-3 weeks", "History essay", "in 3 weeks", None),
    ("add a history essay due half a week from friday", "History essay", "friday", None),
    ("add a history essay this weekend, I'm busy friday", "History essay", "this weekend", None),
])
def test_each_new_assignment_gets_its_own_date(chat, message, name, model_date, expected):
    chat.say(message, "add_assignment", name=name, class_name="", due_date=model_date)
    assert [a['due_date'] for a in chat.manager.get_assignments()[4:]] == ([expected] if expected else [])


@pytest.mark.parametrize("message, model_date, name, expected", [
    ("push the lab report to friday and the essay to next month", "friday", "Essay", None),
    ("push the lab report to friday and the essay to christmas", "friday", "Essay", None),
    ("push the lab report to friday and the essay to next month", "friday", "Lab report", due(1, 1)),
    ("move the lab report to friday and the essay is hard", "friday", "Essay", None),
    ("I finished the essay and push the lab report to friday", "friday", "Essay", None),
    ("move the lab report to friday and the essay too", "friday", "Essay", due(1, 1)),
    ("move the lab report to friday and the 'essay' is hard", "friday", "Essay", None),
    ("move the lab report to friday and 'essay stuff' too", "friday", "Essay", None),
    ("add a math quiz due friday and push the essay to monday", "friday", "Essay", due(1, 4)),
    ("the essay isn't done so move it to friday along with the lab report", "friday", "Essay", due(1, 1)),
    ("push the essay back 1.5 weeks", "1.5 weeks", "Essay", None),
    ("push the essay back 1/2 week", "a week", "Essay", None),
    ("push the essay back a week and a half", "a week", "Essay", None),
    ("push the essay back half a week", "a week", "Essay", None),
    ("push the essay back 2-3 days", "3 days", "Essay", None),
    ("push the essay back 2 to 3 days", "3 days", "Essay", None),
    ("move the essay to friday or saturday", "friday", "Essay", None),
    ("move the essay to either monday or on tuesday", "monday", "Essay", None),
    ("move the essay to thursday the 14th", "thursday", "Essay", due(1, 14)),
    ("move the essay to the friday after winter break", "friday", "Essay", None),
    ("move the essay to friday after class", "friday", "Essay", due(1, 1)),
    ("move the essay to the following week", "next week", "Essay", None),
    ("push the essay back 5 days", "5 days", "Essay", due(1, 17)),
    ("push the essay back one week", "one week", "Essay", due(1, 19)),
])
def test_dates_that_belong_to_another_assignment_or_are_not_exact(chat, message, model_date, name, expected):
    before = [dict(a) for a in chat.manager.get_assignments()]
    chat.say(message, "reschedule", assignment_name=name, new_due_date=model_date)
    assert chat.manager.get_assignments() == [a | {'due_date': expected} if expected and a['name'] == name else a for a in before]


def test_unknown_date_in_a_listing_shows_everything(chat):
    assert "Essay" in chat.say("what's due friday or next month", "list_assignments")


# Days from today (a Thursday)
@pytest.mark.parametrize("message, days", [
    ("what's due from monday to friday?", range(4, 9)), ("what's due between monday and friday", range(4, 9)),
    ("what's due after monday and before friday", range(5, 8)), ("what's due from friday to saturday", range(1, 3)),
    ("what's due after thursday and before friday", []), ("what's due monday through friday", range(4, 9)),
    ("what's due monday - friday", range(4, 9)), ("anything due between now and monday", range(0, 5)),
    ("what's due from tomorrow to today", range(-2, 20)), ("what's due after jan 10 and before jan 5", range(-2, 20)),
    ("what's due from jan 10 to jan 5", range(-2, 20)),  # Makes no sense, so nothing is left out
    ("what's due today or overdue?", range(-2, 1)), ("what's due tomorrow and anything late", [-2, -1, 1]),
    ("anything overdue, due today", range(-2, 1)), ("anything overdue today?", range(-2, 0)),
])
def test_listing_keeps_every_day_asked_about(tmp_path, message, days):
    test_listing_covers_the_days_asked_about(tmp_path, message, days, True)


@pytest.mark.parametrize("message, expected", [
    ("Have a math quiz due friday", "Added"), ("Have to write a math quiz by friday", "Added"),
    ("have math homework due friday", "Added"), ("Was assigned a math quiz due friday", "Added"),
    ("have I got a math quiz due friday", "It sounds"), ("have the quizzes for friday been added", "It sounds"),
    ("have a math quiz friday?", "It sounds"), ("did the teacher add a math quiz for friday", "It sounds"),
])
def test_statements_that_start_like_a_question(chat, message, expected):
    assert chat.say(message, "add_assignment", name="Math quiz", class_name="Math", due_date="friday").startswith(expected)


@pytest.mark.parametrize("message, done", [
    ("Did the essay, mark it done", True), ("did the essay so mark it done please", True), ("Have finished the essay", True),
    ("did the essay get submitted", False), ("did I do the essay, mark it done", False),
    ("have the essay done by friday", False), ("hey have the lab and the essay done by friday", False),
    ("has the essay been submitted", False), ("I need the lab report and the essay done by friday", False),
    ("I had lunch and the essay is done", True),
])
def test_did_and_have_about_being_done(chat, message, done):
    chat.say(message, "mark_complete", assignment_name="Essay")
    assert chat.get("Essay")['completed'] is done


@pytest.mark.parametrize("message", ["delete the lab report and push the essay to friday", "push the essay to friday and delete the lab report",
                                     "rename the lab report to lab writeup and move the essay to friday"])
def test_move_next_to_a_delete_or_rename(chat, message):
    lab = dict(chat.get("Lab report"))
    assert chat.say(message, "reschedule", assignment_name="Lab report", new_due_date="friday").startswith("Moved") is False
    assert chat.get("Lab report") == lab
    assert chat.say(message, "reschedule", assignment_name="Essay", new_due_date="friday") == "Moved 'Essay' to Fri Jan 1."


@pytest.mark.parametrize("message, name, added", [
    ("Delete the lab report and add a math quiz due friday", "Math quiz", True),
    ("rename the lab report to lab writeup and I have a math quiz due friday", "Math quiz", True),
    ("rename the lab report to lab writeup, due friday", "Lab writeup", False),
    ("delete the math quiz due friday", "Math quiz", False),
])
def test_add_next_to_a_delete_or_rename(chat, message, name, added):
    reply = chat.say(message, "add_assignment", name=name, class_name="X", due_date="friday")
    assert (len(chat.manager.get_assignments()) == 5) is added and reply.startswith("Added") is added


@pytest.mark.parametrize("reply, handled", [
    ("no, mark it done instead", True), ("wait, move it to friday", True), ("no mark it done", True),
    ("don't delete it, move it to friday", True), ("never mind, what's due friday?", True), ("no, I finished it", True),
    ("no, don't delete it", False), ("don't delete it", False), ("no thanks", False), ("no, I still need it", False),
    ("wait no", False), ("cancel the delete", False), ("stop", False),
])
def test_no_with_another_request_is_not_dropped(chat, reply, handled):
    chat.say("delete the essay", "delete_assignment", assignment_name="Essay")
    answer = chat.helper.confirm_pending(reply)
    assert answer == (None if handled else ("Okay, I won't delete it.", False))
    assert chat.helper.confirm_pending("yes") is None and len(chat.manager.get_assignments()) == 4


def test_other_request_after_a_no_is_done(chat):
    chat.say("delete the essay", "delete_assignment", assignment_name="Essay")
    chat.helper.confirm_pending("no, mark it done instead")
    assert chat.say("no, mark it done instead", "mark_complete", assignment_name="Essay") == "Marked 'Essay' as done."


@pytest.mark.parametrize("name, message, changed", [
    ("All My Sons essay", "mark All My Sons essay done", True), ("Everything Burns report", "mark everything burns report done", True),
    ("All My Sons essay", "mark all my essays done", False),
])
def test_names_that_sound_like_everything(chat, name, message, changed):
    chat.manager.add_assignment({'name': name, 'class': "English", 'due_date': due(1, 20), 'priority': "Medium", 'difficulty': 5})
    chat.say(message, "mark_complete", assignment_name=name)
    assert chat.get(name)['completed'] is changed


# Two called "Math quiz": an algebra one due Jan 1 (a Friday) and a geometry one due Jan 5
@pytest.mark.parametrize("finished, message, tool, args, picked", [
    (None, "mark the math quiz due friday done", "mark_complete", {}, 0),
    (None, "mark the math quiz due jan 5 done", "mark_complete", {}, 1),
    (None, "I finished friday's math quiz", "mark_complete", {}, 0),
    (None, "I finished the geometry math quiz", "mark_complete", {}, 1),
    (None, "push the math quiz due friday to jan 20", "reschedule", {"new_due_date": "jan 20"}, 0),
    (None, "push the geometry math quiz to friday", "reschedule", {"new_due_date": "friday"}, 1),
    (None, "make the math quiz due friday urgent", "set_priority", {"priority": "Urgent"}, 0),
    (None, "rename the algebra math quiz to algebra quiz", "rename_assignment", {"new_name": "algebra quiz"}, 0),
    (0, "I finished the math quiz", "mark_complete", {}, 1),
    (0, "unmark the math quiz", "mark_incomplete", {}, 0),
    (0, "push the unfinished math quiz to jan 20", "reschedule", {"new_due_date": "jan 20"}, 1),
    (None, "I finished the math quiz, the geometry one", "mark_complete", {}, 1),
    (None, "I finished the math quiz, it was due friday", "mark_complete", {}, 0),
    (None, "I finished the math quiz and my geometry worksheet", "mark_complete", {}, None),
    (None, "mark the math quiz done and make the essay due friday urgent", "mark_complete", {}, None),
    (None, "I finished the math quiz", "mark_complete", {}, None),
    (None, "I finished the math quiz on friday", "mark_complete", {}, None),
    (None, "I finished the math quiz, not the geometry one", "mark_complete", {}, None),
    (None, "push the math quiz to friday", "reschedule", {"new_due_date": "friday"}, None),
    (None, "make the math quiz due friday", "reschedule", {"new_due_date": "friday"}, None),
    (None, "mark the math quiz due jan 9 done", "mark_complete", {}, None),
    (None, "move the math quiz to the geometry class", "change_class", {"new_class": "geometry"}, None),
    (None, "rename the math quiz to geometry quiz", "rename_assignment", {"new_name": "geometry quiz"}, None),
    (0, "I haven't finished the math quiz", "mark_incomplete", {}, None),
    (0, "push the math quiz to jan 20", "reschedule", {"new_due_date": "jan 20"}, None),
])
def test_same_name_is_settled_by_date_class_or_being_done(chat, finished, message, tool, args, picked):
    for klass, day in (("Algebra", 1), ("Geometry", 5)):
        chat.manager.add_assignment({'name': "Math quiz", 'class': klass, 'due_date': due(1, day), 'priority': "Medium", 'difficulty': 5})
    quizzes = chat.manager.get_assignments()[4:]
    if finished is not None:
        quizzes[finished]['completed'] = True
    before = chat.snapshot()
    reply = chat.say(message, tool, assignment_name="Math quiz", **args)
    changed = [i for i, (old, new) in enumerate(zip(before, chat.manager.get_assignments())) if old != new]
    assert changed == ([] if picked is None else [4 + picked])
    assert ("more than one" in reply) is (picked is None)
