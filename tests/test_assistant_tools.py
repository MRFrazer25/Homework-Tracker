import threading
from datetime import date, datetime, timedelta

import pytest

from src.core.assignment_manager import AssignmentManager
from src.core.assistant_tools import AssistantTools
from src.core.data_handler import DataHandler
from src.core.study_tips import StudyTipsGenerator

WEDNESDAY = date(2026, 9, 30)


@pytest.fixture
def manager(tmp_path):
    manager = AssignmentManager(DataHandler(data_dir=tmp_path))
    for name, klass, day in [("Science project", "Science", 2), ("hw #1", "Math", 1),
                             ("Essay draft", "English", 5), ("Essay final", "English", 9)]:
        manager.add_assignment({'name': name, 'class': klass, 'due_date': datetime(2026, 10, day, 23, 59),
                                'priority': "Medium", 'difficulty': 5})
    return manager


@pytest.fixture
def helper(manager):
    return AssistantTools(manager, StudyTipsGenerator(), today_provider=lambda: WEDNESDAY)


@pytest.fixture
def tools(helper):
    return {t.name: t for t in helper.build()}


def by_name(manager, name):
    return next(a for a in manager.get_assignments() if a['name'] == name)


def test_tools_are_return_direct_with_descriptions(tools):
    for t in tools.values():
        assert t.return_direct
        assert t.description
    assert "due_date" in tools["add_assignment"].args


def test_add_resolves_natural_date(tools, manager, helper):
    helper.user_message = "add a math quiz due friday, high priority"
    reply = tools["add_assignment"].invoke({"name": "Math quiz", "class_name": "Math",
                                            "due_date": "friday", "priority": "high"})
    assert "Fri Oct 2" in reply
    quiz = by_name(manager, "Math quiz")
    assert quiz['due_date'] == datetime(2026, 10, 2, 23, 59)
    assert quiz['priority'] == "High"
    assert helper.data_changed


def test_add_rejects_bad_date(tools, manager, helper):
    helper.user_message = "add X for Y due someday"
    reply = tools["add_assignment"].invoke({"name": "X", "class_name": "Y", "due_date": "someday"})
    assert "couldn't understand" in reply
    assert len(manager.get_assignments()) == 4
    assert not helper.data_changed


def test_fuzzy_name_matching(tools, manager, helper):
    helper.user_message = "finished the science projct and hw 1"
    tools["mark_complete"].invoke({"assignment_name": "the science projct"})
    assert by_name(manager, "Science project")['completed']
    tools["mark_complete"].invoke({"assignment_name": "HW #1"})
    assert by_name(manager, "hw #1")['completed']


def test_ambiguous_name_asks_which(tools, manager, helper):
    helper.user_message = "mark the essay done"
    reply = tools["mark_complete"].invoke({"assignment_name": "essay"})
    assert "more than one" in reply and "Essay draft" in reply and "Essay final" in reply
    assert not any(a['completed'] for a in manager.get_assignments())


@pytest.fixture
def two_lab_reports(manager):
    for day in (3, 12):
        manager.add_assignment({'name': "Lab report", 'class': "Chemistry", 'due_date': datetime(2026, 10, day, 23, 59),
                                'priority': "Medium", 'difficulty': 5})
    return [a for a in manager.get_assignments() if a['name'] == "Lab report"]


@pytest.mark.parametrize("message, tool, args", [
    ("I finished the lab report", "mark_complete", {"assignment_name": "Lab report"}),
    ("push the lab report to friday", "reschedule", {"assignment_name": "lab report", "new_due_date": "friday"}),
    ("push the lab report to friday", "reschedule", {"assignment_name": "hw #1", "new_due_date": "friday"}),  # Wrong model pick
    ("rename the lab report to lab writeup", "rename_assignment", {"assignment_name": "Lab report", "new_name": "Lab writeup"}),
    ("move the lab report to the biology class", "change_class", {"assignment_name": "Lab report", "new_class": "biology"}),
    ("make it urgent", "set_priority", {"assignment_name": "Lab reports", "priority": "Urgent"}),  # Partial match
    ("make it urgent", "set_priority", {"assignment_name": "lab reprot", "priority": "Urgent"}),  # Fuzzy match
])
def test_same_named_assignments_ask_which(tools, helper, manager, two_lab_reports, message, tool, args):
    before = [dict(a) for a in manager.get_assignments()]
    helper.user_message = message
    reply = tools[tool].invoke(args)
    assert "more than one" in reply and "due Sat Oct 3" in reply and "due Mon Oct 12" in reply
    assert manager.get_assignments() == before and not helper.data_changed


@pytest.mark.parametrize("message, done", [
    ("I finished the bio quiz", None),  # No class starts with a word this short for sure, so it asks
    ("finished my geo quiz", None),
    ("finished bio quiz", None),
    ("I finished the quiz for bio", None),
    ("I finished my bio class quiz", None),
    ("bio: I finished the quiz", None),
    ("I finished the quiz", "History"),  # Only the unfinished one can be finished now
    ("finished quiz", "History"),
    ("just finished my last quiz", "History"),
    ("I finally finished the quiz today", "History"),
    ("hey can you mark the quiz as done please", "History"),
    ("I finished the history quiz", "History"),
])
def test_an_unknown_class_is_not_settled_by_what_is_unfinished(tools, helper, manager, message, done):
    for klass in ("Biology", "History"):
        manager.add_assignment({'name': "Quiz", 'class': klass, 'due_date': datetime(2026, 10, 3, 23, 59),
                                'priority': "Medium", 'difficulty': 5})
    biology, history = [a for a in manager.get_assignments() if a['name'] == "Quiz"]
    biology['completed'] = True
    helper.user_message = message
    reply = tools["mark_complete"].invoke({"assignment_name": "Quiz"})
    assert bool(history.get('completed')) == (done == "History") and ("more than one" in reply) == (done is None)


@pytest.mark.parametrize("message, done", [
    ("I finished the quiz for Spanish 2", None),
    ("finished my spanish 2 quiz", None),
    ("finished my spanish 1 quiz", "Spanish 1"),
    ("finished my spanish quiz", "Spanish 1"),
    ("finished my math quiz", "Math"),
])
def test_the_number_of_a_class_counts(tools, helper, manager, message, done):
    for klass in ("Spanish 1", "Math"):
        manager.add_assignment({'name': "Quiz", 'class': klass, 'due_date': datetime(2026, 10, 3, 23, 59),
                                'priority': "Medium", 'difficulty': 5})
    helper.user_message = message
    reply = tools["mark_complete"].invoke({"assignment_name": "Quiz"})
    assert [a['class'] for a in manager.get_assignments() if a.get('completed')] == ([done] if done else [])
    if not done:
        assert "Spanish 1" in reply and "Math" in reply  # Same name and date, so the classes tell them apart


@pytest.mark.parametrize("classes, message, tool, args, changed", [
    (("Math", "History"), "move the math quiz due friday to monday", "reschedule", {"new_due_date": "monday"}, None),
    (("Math", "History"), "move the history quiz due friday to monday", "reschedule", {"new_due_date": "monday"}, 1),
    (("Math", "History"), "move the quiz due friday to monday", "reschedule", {"new_due_date": "monday"}, 1),
    (("Math", "History"), "make the math quiz due friday urgent", "set_priority", {"priority": "Urgent"}, None),
    (("Math", "History"), "I finished the math quiz due friday", "mark_complete", {}, None),
    (("AP Spanish 1", "French"), "I finished the AP Spanish 2 quiz", "mark_complete", {}, None),
    (("AP Spanish 1", "French"), "move the AP Spanish 2 quiz to monday", "reschedule", {"new_due_date": "monday"}, None),
    (("AP Spanish 1", "French"), "I finished the AP Spanish 1 quiz", "mark_complete", {}, 0),
    (("AP Spanish 1", "AP French"), "I finished the AP Spanish quiz", "mark_complete", {}, 0),
    (("AP Chemistry", "Biology"), "I finished the AP bio quiz", "mark_complete", {}, None),
    (("AP Chemistry", "Biology"), "I finished the quiz for AP bio", "mark_complete", {}, None),
    (("AP Chemistry", "Biology"), "I finished the quiz for AP chem", "mark_complete", {}, 0),
    (("AP Chemistry", "Biology"), "move the AP bio quiz to monday", "reschedule", {"new_due_date": "monday"}, None),
    (("AP History", "Biology"), "mark the quiz for AP bio as done", "mark_complete", {}, None),
    (("AP History", "Biology"), "push the quiz for AP bio back to monday", "reschedule", {"new_due_date": "monday"}, None),
    (("AP History", "Biology"), "mark the quiz for AP history as done", "mark_complete", {}, 0),
    (("AP History", "Biology"), "I finished the quiz for biology because it was short", "mark_complete", {}, None),
    (("AP History", "Chemistry"), "I finished the AP Physics 2 quiz", "mark_complete", {}, None),
    (("Math 101", "Math 102"), "I finished the Math101 quiz", "mark_complete", {}, 0),
    (("Math 101", "Math 102"), "I finished the math-102 quiz", "mark_complete", {}, 1),
    (("Math 101", "Math 102"), "I finished the math103 quiz", "mark_complete", {}, None),
    (("Math", "Biology"), "move the math quiz, due friday, to monday", "reschedule", {"new_due_date": "monday"}, None),
    (("Math", "Biology"), "move the math quiz, due tomorrow, to monday", "reschedule", {"new_due_date": "monday"}, 0),
    (("History", "Math"), "move the Spanish 2 quiz due tomorrow to friday", "reschedule", {"new_due_date": "friday"}, None),
    (("History", "Math"), "move the history quiz due tomorrow to next friday", "reschedule", {"new_due_date": "next friday"}, 0),
    (("Math", "History"), "I finished the biology quiz due tomorrow", "mark_complete", {}, None),
    (("Math", "History"), "I finished the quiz due tomorrow for biology", "mark_complete", {}, None),
    (("Math", "History"), "I finished the quiz due tomorrow, the biology one", "mark_complete", {}, None),
    (("Math", "History"), "push the quiz due tomorrow for biology to monday", "reschedule", {"new_due_date": "monday"}, None),
    (("Math", "History"), "push the quiz due tomorrow for math to monday", "reschedule", {"new_due_date": "monday"}, 0),
    (("Math", "History"), "I finished the quiz due tomorrow", "mark_complete", {}, 0),
    (("Math", "History"), "I finished the quiz \u2014 History", "mark_complete", {}, 1),
    (("Math", "History"), "I finished the quiz - biology", "mark_complete", {}, None),
    (("Math", "History"), "history: I finished the quiz", "mark_complete", {}, 1),
    (("Math", "History"), "delete the quiz. AP history", "delete_assignment", {}, None),
    (("Art History", "Art"), "I finished the Art quiz due tomorrow", "mark_complete", {}, None),
    (("Art History", "Art"), "I finished the Art history quiz due tomorrow", "mark_complete", {}, 0),
    (("Art History", "Art"), "I finished the Art quiz due friday", "mark_complete", {}, 1),
    (("Math", "History"), "move the biology quiz due friday to monday", "reschedule", {"new_due_date": "monday"}, None),
    (("Math", "History"), "push math quiz to monday", "reschedule", {"new_due_date": "monday"}, 0),
    (("Math", "History"), "can you push the quiz for history class to monday please", "reschedule", {"new_due_date": "monday"}, 1),
    (("Math", "History"), "change the math quiz from high to low priority", "set_priority", {"priority": "Low"}, 0),
    (("Math", "History"), "I finished the history quiz because it was really short", "mark_complete", {}, None),
])
def test_a_description_that_contradicts_itself_asks(tools, helper, manager, classes, message, tool, args, changed):
    for klass, day in zip(classes, (1, 2)):  # Thursday and Friday
        manager.add_assignment({'name': "Quiz", 'class': klass, 'due_date': datetime(2026, 10, day, 23, 59),
                                'priority': "Medium", 'difficulty': 5})
    before = [dict(a) for a in manager.get_assignments() if a['name'] == "Quiz"]
    helper.user_message = message
    reply = tools[tool].invoke({"assignment_name": "Quiz", **args})
    after = [a for a in manager.get_assignments() if a['name'] == "Quiz"]
    assert [i for i in range(2) if after[i] != before[i]] == ([] if changed is None else [changed])
    assert ("more than one" in reply) == (changed is None)


def test_delete_confirmation_names_the_class_when_the_rest_is_the_same(tools, helper, manager):
    for klass in ("Math", "History"):
        manager.add_assignment({'name': "Quiz", 'class': klass, 'due_date': datetime(2026, 10, 2, 23, 59),
                                'priority': "Medium", 'difficulty': 5})
    helper.user_message = "delete the math quiz"
    assert "Delete 'Quiz' for Math (due Fri Oct 2)?" in tools["delete_assignment"].invoke({"assignment_name": "Quiz"})


@pytest.mark.parametrize("message", ["I finished the science project but I haven't finished the conclusion",
                                     "finished the science project, but the last part isn't done",
                                     "I haven't finished the science project, but I finished the science project outline",
                                     "I finished the science project outline but haven't finished the science project"])
def test_a_part_that_is_not_done_keeps_the_rest_open(tools, helper, manager, message):
    helper.user_message = message
    tools["mark_complete"].invoke({"assignment_name": "Science project"})
    assert not by_name(manager, "Science project")['completed']


@pytest.mark.parametrize("tool", ["mark_complete", "mark_incomplete"])
@pytest.mark.parametrize("message", ["I haven't finished the essay, but I finished the English essay outline",
                                     "I finished the English essay outline, but I haven't finished the essay"])
def test_the_class_does_not_outweigh_not_done(tools, helper, manager, tool, message):
    manager.add_assignment({'name': "Essay", 'class': "English", 'due_date': datetime(2026, 10, 3, 23, 59),
                            'priority': "Medium", 'difficulty': 5})
    helper.user_message = message
    tools[tool].invoke({"assignment_name": "Essay"})
    assert not by_name(manager, "Essay")['completed']


def test_the_reply_says_which_of_two_with_the_same_name(tools, helper, manager):
    for klass, day in (("Math", 2), ("History", 3)):
        manager.add_assignment({'name': "Quiz", 'class': klass, 'due_date': datetime(2026, 10, day, 23, 59),
                                'priority': "Medium", 'difficulty': 5})
    next(a for a in manager.get_assignments() if a['class'] == "Math" and a['name'] == "Quiz")['completed'] = True
    helper.user_message = "I finished the quiz"
    assert tools["mark_complete"].invoke({"assignment_name": "Quiz"}) == "Marked 'Quiz' for History (due Sat Oct 3) as done."


def test_text_that_looks_like_a_placeholder(tools, helper, manager):
    helper.user_message = "mark name_999_ done"
    tools["mark_complete"].invoke({"assignment_name": "name_999_"})
    helper.user_message = "mark name_0_ done"
    tools["mark_complete"].invoke({"assignment_name": "name_0_"})
    assert not any(a.get('completed') for a in manager.get_assignments())


def test_rename_to_a_shared_name_is_refused(tools, helper, manager, two_lab_reports):
    helper.user_message = "rename hw #1 to lab report"
    assert "already have" in tools["rename_assignment"].invoke({"assignment_name": "hw #1", "new_name": "Lab report"})
    assert by_name(manager, "hw #1")


def test_user_words_override_wrong_model_choice(tools, helper, manager):
    # Seen in real use: after adding "Chem Lab", the model marked it done when the user named another assignment
    helper.user_message = "I finished the science project"
    reply = tools["mark_complete"].invoke({"assignment_name": "hw #1"})
    assert reply == "Marked 'Science project' as done."
    assert not by_name(manager, "hw #1")['completed']


def test_model_choice_kept_when_user_names_several_or_none(tools, helper, manager):
    helper.user_message = "mark hw #1 done and move the science project"
    tools["mark_complete"].invoke({"assignment_name": "hw #1"})
    assert by_name(manager, "hw #1")['completed']
    helper.user_message = "mark it as done"  # Refers back to the conversation, so trust the model
    tools["mark_complete"].invoke({"assignment_name": "Essay draft"})
    assert by_name(manager, "Essay draft")['completed']


def test_keyword_match_on_name_or_class(tools, manager, helper):
    # Seen in real use: the model called "the spanish one" "Spanish assignment"
    helper.user_message = "make the science one and the english one high priority"
    tools["set_priority"].invoke({"assignment_name": "Science assignment", "priority": "High"})
    assert by_name(manager, "Science project")['priority'] == "High"
    reply = tools["set_priority"].invoke({"assignment_name": "English one", "priority": "High"})
    assert "more than one" in reply  # Two English assignments


def test_unknown_name(tools, helper):
    helper.user_message = "I finished basket weaving"
    assert "couldn't find" in tools["mark_complete"].invoke({"assignment_name": "basket weaving"})


def test_reschedule_and_priority(tools, manager, helper):
    helper.user_message = "move hw #1 to next monday and make it urgent"
    assert "Mon Oct 5" in tools["reschedule"].invoke({"assignment_name": "hw #1", "new_due_date": "next monday"})
    assert by_name(manager, "hw #1")['due_date'] == datetime(2026, 10, 5, 23, 59)
    tools["set_priority"].invoke({"assignment_name": "hw #1", "priority": "urgent"})
    assert by_name(manager, "hw #1")['priority'] == "Urgent"
    assert "must be one of" in tools["set_priority"].invoke({"assignment_name": "hw #1", "priority": "meh"})


def test_list_is_sorted_and_hides_done(tools, helper):
    helper.user_message = "essay final is done"
    tools["mark_complete"].invoke({"assignment_name": "Essay final"})
    listing = tools["list_assignments"].invoke({})
    assert "Essay final" not in listing
    assert listing.index("hw #1") < listing.index("Science project") < listing.index("Essay draft")
    assert "Essay final" in tools["list_assignments"].invoke({"only_incomplete": False})


def test_study_helpers_run(tools):
    assert tools["get_study_plan"].invoke({})
    assert tools["get_study_tips"].invoke({}).startswith("Tips for")


def test_mention_check_uses_whole_words(manager, helper, tools):
    manager.add_assignment({'name': "Art", 'class': "Art", 'due_date': datetime(2026, 10, 3, 23, 59),
                            'priority': "Medium", 'difficulty': 3})
    helper.user_message = "I finished the chart for the science project"  # "art" inside "chart" isn't a mention
    tools["mark_complete"].invoke({"assignment_name": "Science project"})
    assert by_name(manager, "Science project")['completed']
    assert not by_name(manager, "Art")['completed']


@pytest.mark.parametrize("message, tool, args", [
    # Seen in real use: "rename X" was turned into "mark X done"
    ("rename the science project to science fair", "mark_complete", {"assignment_name": "Science project"}),
    ("what's the science project about?", "reschedule", {"assignment_name": "Science project", "new_due_date": "friday"}),
    ("tell me about the science project", "set_priority", {"assignment_name": "Science project", "priority": "Low"}),
    ("hey how's it going", "add_assignment", {"name": "Hi", "class_name": "X", "due_date": "friday"}),
])
def test_actions_need_the_user_to_ask_for_them(tools, helper, manager, message, tool, args):
    before = [dict(a) for a in manager.get_assignments()]
    helper.user_message = message
    reply = tools[tool].invoke(args)
    assert manager.get_assignments() == before
    assert not helper.data_changed
    assert "?" in reply or "not sure" in reply


def test_undo_is_allowed_when_asked(tools, helper, manager):
    helper.user_message = "I finished the science project"
    tools["mark_complete"].invoke({"assignment_name": "Science project"})
    helper.user_message = "oops, the science project isn't done yet"
    assert tools["mark_incomplete"].invoke({"assignment_name": "Science project"}) == "Marked 'Science project' as not done."


@pytest.mark.parametrize("message, model_date, expected", [
    # Seen in real use: the model dropped "next" and moved it to this Friday
    ("push hw #1 to next friday", "friday", datetime(2026, 10, 9, 23, 59)),
    ("push hw #1 to friday", "friday", datetime(2026, 10, 2, 23, 59)),
    ("move hw #1 back two weeks, so in 2 weeks", "2 weeks", datetime(2026, 10, 14, 23, 59)),
    ("move hw #1 to oct 10", "the tenth", datetime(2026, 10, 10, 23, 59)),  # Unreadable model date, one phrase said
])
def test_users_date_phrase_wins(tools, helper, manager, message, model_date, expected):
    helper.user_message = message
    tools["reschedule"].invoke({"assignment_name": "hw #1", "new_due_date": model_date})
    assert by_name(manager, "hw #1")['due_date'] == expected


def test_add_uses_users_only_date_and_default_priority(tools, helper, manager):
    # Seen in real use: "due in 2 weeks" became next week, and a priority was invented
    helper.user_message = "I have a book report for English due in 2 weeks"
    tools["add_assignment"].invoke({"name": "Book report", "class_name": "English", "due_date": "next friday",
                                    "priority": "High"})
    report = by_name(manager, "Book report")
    assert report['due_date'] == datetime(2026, 10, 14, 23, 59)
    assert report['priority'] == "Medium"


def test_didnt_finish_counts_as_undo(tools, helper, manager):
    helper.user_message = "I finished the science project"
    tools["mark_complete"].invoke({"assignment_name": "Science project"})
    helper.user_message = "wait i didn't actually finish the science project"
    # Even if the model picks "mark done", the user's "didn't finish" wins
    assert tools["mark_complete"].invoke({"assignment_name": "Science project"}) == "Marked 'Science project' as not done."


@pytest.mark.parametrize("message, model_choice", [
    # Seen in real use: the model silently picked one of several matches
    ("mark the essay as done", "Essay draft"),
    ("move my english assignment to friday", "Essay final"),
])
def test_asks_when_users_words_fit_several(tools, helper, manager, message, model_choice):
    helper.user_message = message
    tool = "mark_complete" if "done" in message else "reschedule"
    args = {"assignment_name": model_choice} | ({} if tool == "mark_complete" else {"new_due_date": "friday"})
    reply = tools[tool].invoke(args)
    assert "more than one" in reply and "Essay draft" in reply and "Essay final" in reply
    assert not helper.data_changed


def test_follow_up_without_names_trusts_the_model(tools, helper, manager):
    helper.user_message = "actually make it friday"
    assert tools["reschedule"].invoke({"assignment_name": "Essay final", "new_due_date": "friday"}).startswith("Moved")


def test_changing_class_is_not_a_move(tools, helper, manager):
    # Seen in real use: "change the class of X to Y" moved X to a made-up date
    helper.user_message = "change the class of the essay draft to writing"
    assert tools["reschedule"].invoke({"assignment_name": "Essay draft", "new_due_date": "monday"}).startswith("I'm not sure")
    assert by_name(manager, "Essay draft")['due_date'] == datetime(2026, 10, 5, 23, 59) and not helper.data_changed


@pytest.mark.parametrize("message, shown, hidden", [
    ("what's due today?", [], ["hw #1", "Science project"]),  # Nothing due Wednesday Sep 30
    ("what's due tomorrow", ["hw #1"], ["Science project"]),
    ("what do I have this week", ["hw #1", "Science project", "Essay draft"], ["Essay final"]),
    ("do I have anything for english?", ["Essay draft", "Essay final"], ["hw #1"]),
    ("any engl stuff", ["Essay draft", "Essay final"], ["hw #1"]),  # Prefixes need 4+ letters
])
def test_listing_filters_by_users_words(tools, helper, message, shown, hidden):
    helper.user_message = message
    listing = tools["list_assignments"].invoke({})
    for name in shown:
        assert name in listing
    for name in hidden:
        assert name not in listing
    if not shown:
        assert listing == "Nothing due today!"


def test_overdue_listing(tools, helper):
    helper.today_provider = lambda: date(2026, 10, 6)
    helper.user_message = "what's overdue?"
    listing = tools["list_assignments"].invoke({})
    assert "overdue" in listing and "hw #1" in listing and "Science project" in listing and "Essay final" not in listing


@pytest.mark.parametrize("message, tool, args", [
    ("is the science project done?", "mark_complete", {"assignment_name": "Science project"}),
    ("did I finish hw #1?", "mark_complete", {"assignment_name": "hw #1"}),
    ("when is hw #1 due?", "reschedule", {"assignment_name": "hw #1", "new_due_date": "friday"}),
    ("have I added a math quiz due friday?", "add_assignment", {"name": "Math quiz", "class_name": "Math", "due_date": "friday"}),
])
def test_questions_never_change_data(tools, helper, manager, message, tool, args):
    before = [dict(a) for a in manager.get_assignments()]
    helper.user_message = message
    reply = tools[tool].invoke(args)
    assert manager.get_assignments() == before and not helper.data_changed
    assert "asking" in reply


def test_polite_requests_still_work(tools, helper, manager):
    helper.user_message = "can you mark hw #1 as done?"
    assert tools["mark_complete"].invoke({"assignment_name": "hw #1"}) == "Marked 'hw #1' as done."


@pytest.mark.parametrize("message", ["mark everything as done", "move all my english stuff to friday", "set all of them to urgent"])
def test_bulk_changes_are_refused(tools, helper, manager, message):
    helper.user_message = message
    for tool, args in [("mark_complete", {"assignment_name": "Essay draft"}),
                       ("reschedule", {"assignment_name": "Essay final", "new_due_date": "friday"}),
                       ("set_priority", {"assignment_name": "hw #1", "priority": "Urgent"})]:
        assert tools[tool].invoke(args) == "I can only change specific assignments, one or two at a time. Which ones did you mean?"
    assert not helper.data_changed


def test_still_need_to_counts_as_undo(tools, helper, manager):
    helper.user_message = "finished the science project"
    tools["mark_complete"].invoke({"assignment_name": "Science project"})
    helper.user_message = "actually I still need to do the science project"
    assert tools["mark_incomplete"].invoke({"assignment_name": "Science project"}).endswith("as not done.")


@pytest.mark.parametrize("message, wrong_tool, completed_after", [
    # Seen in real use: the model picked the opposite tool
    ("unmark the science project", "mark_complete", False),
    ("I finished the science project", "mark_incomplete", True),
])
def test_opposite_completion_tool_follows_users_words(tools, helper, manager, message, wrong_tool, completed_after):
    manager.set_completion(by_name(manager, "Science project")['id'], not completed_after)
    helper.user_message = message
    tools[wrong_tool].invoke({"assignment_name": "Science project"})
    assert by_name(manager, "Science project")['completed'] is completed_after


@pytest.mark.parametrize("message", ["i finshed the science project", "complted the science project", "sumbitted the science project"])
def test_completion_words_tolerate_typos(tools, helper, manager, message):
    helper.user_message = message
    assert tools["mark_complete"].invoke({"assignment_name": "Science project"}) == "Marked 'Science project' as done."


@pytest.mark.parametrize("message, name", [
    # Seen in real use: casual phrasings were refused
    ("throw a french essay on there for next thursday", "French essay"),
    ("I need to read chapters 4 through 6 for history by sunday", "Read chapters 4-6"),
])
def test_casual_adds_work(tools, helper, manager, message, name):
    helper.user_message = message
    assert tools["add_assignment"].invoke({"name": name, "class_name": "X", "due_date": "thursday"}).startswith("Added")


@pytest.mark.parametrize("name", ["Essay draft", "essay draft", "Essay drafts"])
def test_adding_an_existing_assignment_is_refused(tools, helper, manager, name):
    # Mentioning an assignment you already have must not create a duplicate
    helper.user_message = "I have the essay draft due friday"
    reply = tools["add_assignment"].invoke({"name": name, "class_name": "English", "due_date": "friday"})
    assert "already have 'Essay draft'" in reply
    assert len(manager.get_assignments()) == 4


def test_similar_but_different_names_can_be_added(tools, helper, manager):
    helper.user_message = "add an essay outline due friday"
    assert tools["add_assignment"].invoke({"name": "Essay outline", "class_name": "English", "due_date": "friday"}).startswith("Added")


def test_move_request_never_adds(tools, helper, manager):
    helper.user_message = "push the essay to friday"
    reply = tools["add_assignment"].invoke({"name": "essay", "class_name": "English", "due_date": "friday"})
    assert "move an existing assignment" in reply
    assert len(manager.get_assignments()) == 4
    helper.user_message = "add a new essay and push it to friday"  # Explicit "add" still works
    assert tools["add_assignment"].invoke({"name": "New essay", "class_name": "English", "due_date": "friday"}).startswith("Added")


def test_move_request_the_model_tried_to_add_moves_the_one_match(tools, helper, manager):
    # Real miss: "push my essay to next monday" as a first message became add_assignment("essay")
    helper.user_message = "push my science project to oct 20"
    reply = tools["add_assignment"].invoke({"name": "science project", "class_name": "Science", "due_date": "oct 20"})
    assert reply == "Moved 'Science project' to Tue Oct 20."
    assert len(manager.get_assignments()) == 4
    assert by_name(manager, "Science project")['due_date'] == datetime(2026, 10, 20, 23, 59)


# --- Rename, change class, delete ---

@pytest.mark.parametrize("message, model_new_name, expected", [
    ("rename the science project to science fair", "Science fair", "Science fair"),  # Same words: keep the capitalization
    ("rename the science project to science fair", "Science Fair Project", "science fair"),  # User's words win
    ("rename hw #1 as Problem Set 1", "Problem Set 1", "Problem Set 1"),
])
def test_rename(tools, helper, manager, message, model_new_name, expected):
    helper.user_message = message
    assignment = "hw #1" if "hw" in message else "Science project"
    reply = tools["rename_assignment"].invoke({"assignment_name": assignment, "new_name": model_new_name})
    assert reply == f"Renamed '{assignment}' to '{expected}'."
    assert any(a['name'] == expected for a in manager.get_assignments())


def test_rename_to_an_existing_name_is_refused(tools, helper, manager):
    helper.user_message = "rename the essay draft to essay final"
    assert "already have" in tools["rename_assignment"].invoke({"assignment_name": "Essay draft", "new_name": "Essay final"})
    assert len([a for a in manager.get_assignments() if a['name'] == "Essay final"]) == 1


@pytest.mark.parametrize("message", ["move the science project to the physics class",
                                     "change the class of the science project to physics",
                                     "put the science project under my physics course"])
def test_change_class(tools, helper, manager, message):
    helper.user_message = message
    reply = tools["change_class"].invoke({"assignment_name": "Science project", "new_class": "physics"})
    assert reply == "Moved 'Science project' to the physics class."
    assert by_name(manager, "Science project")['class'] == "physics"
    assert by_name(manager, "Science project")['due_date'] == datetime(2026, 10, 2, 23, 59)  # Date untouched


def test_delete_needs_a_yes(tools, helper, manager):
    helper.user_message = "delete the science project"
    reply = tools["delete_assignment"].invoke({"assignment_name": "Science project"})
    assert reply == "Delete 'Science project' (due Fri Oct 2)? Reply 'yes' to confirm."
    assert len(manager.get_assignments()) == 4 and not helper.data_changed  # Nothing deleted yet
    assert helper.confirm_pending("yes") == ("Deleted 'Science project'.", True)
    assert [a['name'] for a in manager.get_assignments()] == ["hw #1", "Essay draft", "Essay final"]
    assert helper.confirm_pending("yes") is None  # Nothing pending anymore


@pytest.mark.parametrize("reply, expected", [
    ("no", ("Okay, I won't delete it.", False)),
    ("nah keep it", ("Okay, I won't delete it.", False)),
    ("what do I have left?", None),  # Anything else cancels silently and is handled normally
    ("ok", None),  # Not a clear yes
])
def test_anything_but_yes_cancels_delete(tools, helper, manager, reply, expected):
    helper.user_message = "delete the science project"
    tools["delete_assignment"].invoke({"assignment_name": "Science project"})
    assert helper.confirm_pending(reply) == expected
    assert helper.confirm_pending("yes") is None  # A later "yes" can't revive it
    assert len(manager.get_assignments()) == 4


def test_two_deletes_confirmed_together(tools, helper, manager):
    helper.user_message = "delete the science project and hw #1"
    tools["delete_assignment"].invoke({"assignment_name": "Science project"})
    tools["delete_assignment"].invoke({"assignment_name": "hw #1"})
    assert helper.confirm_pending("yes please") == ("Deleted 'Science project' and 'hw #1'.", True)
    assert len(manager.get_assignments()) == 2


@pytest.mark.parametrize("message, expected", [
    ("tell me about the science project", "not sure"),  # No delete words: the model can't start a delete
    ("delete everything", "one or two at a time"),
    ("did I delete the science project?", "asking"),
    ("delete the essay", "more than one"),  # Ambiguous: asks which
])
def test_delete_guards(tools, helper, manager, message, expected):
    helper.user_message = message
    assert expected in tools["delete_assignment"].invoke({"assignment_name": "Essay draft" if "essay" in message else "Science project"})
    assert helper.pending_deletes == [] and helper.confirm_pending("yes") is None
    assert len(manager.get_assignments()) == 4


@pytest.mark.parametrize("message, wrong_tool, args", [
    ("rename the science project to science fair", "add_assignment", {"name": "Science fair", "class_name": "Science", "due_date": "friday"}),
    ("delete the science project", "reschedule", {"assignment_name": "Science project", "new_due_date": "friday"}),
    ("move the science project to the physics class", "reschedule", {"assignment_name": "Science project", "new_due_date": "friday"}),
])
def test_new_actions_cant_be_mistaken_for_others(tools, helper, manager, message, wrong_tool, args):
    before = [dict(a) for a in manager.get_assignments()]
    helper.user_message = message
    tools[wrong_tool].invoke(args)
    assert manager.get_assignments() == before


@pytest.mark.parametrize("message, wrong_tool, check", [
    # Seen in real use: after several renames, "I finished X" went to the rename tool
    ("I finished the science project", "rename_assignment", lambda a: a['completed'] is True),
    ("I finished the science project", "delete_assignment", lambda a: a['completed'] is True),
    ("push the science project to oct 20", "mark_complete", lambda a: a['due_date'] == datetime(2026, 10, 20, 23, 59)),
    ("make the science project urgent", "change_class", lambda a: a['priority'] == "Urgent"),
])
def test_wrong_tool_redirects_to_the_one_clear_request(tools, helper, manager, message, wrong_tool, check):
    helper.user_message = message
    args = {"assignment_name": "Science project"}
    args |= {"rename_assignment": {"new_name": "x"}, "change_class": {"new_class": "x"}}.get(wrong_tool, {})
    tools[wrong_tool].invoke(args)
    assert check(by_name(manager, "Science project"))
    assert helper.pending_deletes == []


def test_no_redirect_when_the_request_is_unclear(tools, helper, manager):
    helper.user_message = "finished the science project, push it to friday"  # Two requests: don't guess
    reply = tools["rename_assignment"].invoke({"assignment_name": "Science project", "new_name": "x"})
    assert reply.startswith("I'm not sure") and not helper.data_changed


@pytest.mark.parametrize("new_name", ["hw #2", "Essay draft 2", "Science project part 2"])
def test_numbered_series_are_not_duplicates(tools, helper, manager, new_name):
    # Seen in review: "Calc problem set 5" was refused as a duplicate of "Calc problem set 4"
    manager.add_assignment({'name': "Essay draft 1", 'class': "English", 'due_date': datetime(2026, 10, 6, 23, 59),
                            'priority': "Medium", 'difficulty': 5})
    helper.user_message = f"add {new_name} due friday"
    assert tools["add_assignment"].invoke({"name": new_name, "class_name": "X", "due_date": "friday"}).startswith("Added")


def test_near_identical_name_is_still_a_duplicate(tools, helper, manager):
    helper.user_message = "add essay drafts due friday"
    assert "already have 'Essay draft'" in tools["add_assignment"].invoke(
        {"name": "Essay drafts", "class_name": "English", "due_date": "friday"})


@pytest.mark.parametrize("message, model_difficulty, expected", [
    ("add a quiz due friday", 0, 5),  # Not mentioned: the model's guess is ignored
    ("add a quiz due friday", 12, 5),
    ("add a really hard quiz due friday", 12, 10),  # Mentioned: used, but kept in range
    ("add a quiz due friday, difficulty 7/10", 7, 7),
])
def test_difficulty_is_grounded_and_clamped(tools, helper, manager, message, model_difficulty, expected):
    helper.user_message = message
    reply = tools["add_assignment"].invoke({"name": "Quiz", "class_name": "Math", "due_date": "friday",
                                            "difficulty": model_difficulty})
    assert reply.startswith("Added")
    assert by_name(manager, "Quiz")['difficulty'] == expected


def test_already_done_is_not_a_change(tools, helper, manager):
    helper.user_message = "I finished the science project"
    tools["mark_complete"].invoke({"assignment_name": "Science project"})
    helper.data_changed = False
    assert tools["mark_complete"].invoke({"assignment_name": "Science project"}) == "'Science project' is already marked as done."
    assert not helper.data_changed

@pytest.mark.parametrize("message, model_date, expected", [
    ("move hw #1 to the day after tomorrow", "the day after tomorrow", datetime(2026, 10, 2, 23, 59)),
    ("move hw #1 to dec 25, 2027", "dec 25, 2027", datetime(2027, 12, 25, 23, 59)),
    ("move hw #1 to the 5th of march", "the 5th of march", datetime(2027, 3, 5, 23, 59)),
    ("they moved hw #1 today, it's due in four weeks", "in four weeks", datetime(2026, 10, 28, 23, 59)),
])
def test_whole_date_phrase_is_saved(tools, helper, manager, message, model_date, expected):
    helper.user_message = message
    tools["reschedule"].invoke({"assignment_name": "hw #1", "new_due_date": model_date})
    assert by_name(manager, "hw #1")['due_date'] == expected


def test_date_that_is_not_understood_changes_nothing(tools, helper, manager):
    helper.user_message = "move hw #1 to a month from today"
    assert "couldn't understand" in tools["reschedule"].invoke({"assignment_name": "hw #1", "new_due_date": "a month from today"})
    assert by_name(manager, "hw #1")['due_date'] == datetime(2026, 10, 1, 23, 59)


def test_difficulty_rating_never_becomes_the_due_date(tools, helper, manager):
    helper.user_message = "add a lab report for Science, difficulty 8/10"
    assert "couldn't understand the date" in tools["add_assignment"].invoke(
        {"name": "Lab report", "class_name": "Science", "due_date": "", "difficulty": 8})
    assert len(manager.get_assignments()) == 4


@pytest.mark.parametrize("said, changed", [
    ("Problem Set 5", False), ("problem set 45", False), ("set 5", False),
    ("Problem Set 4", True), ("problm set 4", True), ("the problem set", True),
])
def test_a_different_number_is_a_different_assignment(tools, helper, manager, said, changed):
    manager.add_assignment({'name': "Problem Set 4", 'class': "Calculus", 'due_date': datetime(2026, 10, 6, 23, 59),
                            'priority': "Medium", 'difficulty': 5})
    helper.user_message = f"I finished {said}"
    reply = tools["mark_complete"].invoke({"assignment_name": said})
    assert by_name(manager, "Problem Set 4")['completed'] is changed
    assert ("couldn't find" in reply) is not changed


@pytest.mark.parametrize("message, completed", [
    ("I have not completed the science project", False),
    ("I did not finish the science project", False),
    ("I haven't actually submitted the science project", False),
    ("the science project isn't completed", False),
    ("I have completed the science project", True),
])
def test_not_completed_never_marks_done(tools, helper, manager, message, completed):
    manager.set_completion(by_name(manager, "Science project")['id'], not completed)
    helper.user_message = message
    tools["mark_complete" if completed else "mark_incomplete"].invoke({"assignment_name": "Science project"})
    assert by_name(manager, "Science project")['completed'] is completed


@pytest.mark.parametrize("message", [
    "I finished the science project but I haven't finished hw #1",
    "I haven't finished hw #1, but the science project is done",
    "finished the science project but still need to do hw #1",
    "I finished the science project and still need to finish hw #1",
])
def test_finished_and_unfinished_in_one_message(tools, helper, manager, message):
    manager.set_completion(by_name(manager, "hw #1")['id'], True)
    helper.user_message = message
    assert tools["mark_complete"].invoke({"assignment_name": "Science project"}) == "Marked 'Science project' as done."
    assert tools["mark_incomplete"].invoke({"assignment_name": "hw #1"}) == "Marked 'hw #1' as not done."


@pytest.mark.parametrize("message", ["the science project, I didn't finish it", "I thought I finished it, but I still need to do the science project"])
def test_not_done_still_wins_when_only_one_assignment_is_named(tools, helper, manager, message):
    manager.set_completion(by_name(manager, "Science project")['id'], True)
    helper.user_message = message
    tools["mark_complete"].invoke({"assignment_name": "Science project"})
    assert not by_name(manager, "Science project")['completed']


@pytest.mark.parametrize("message, shown, hidden", [
    ("what's due friday?", ["due Fri Oct 2:", "Science project"], ["hw #1", "Essay draft"]),
    ("what's due oct 5", ["due Mon Oct 5:", "Essay draft"], ["hw #1", "Science project"]),
    ("what's due next week?", ["due next week:", "Essay draft", "Essay final"], ["hw #1", "Science project"]),
    # Nothing that day: says so, and shows the rest
    ("what's due oct 20", ["nothing due Tue Oct 20", "hw #1", "Science project", "Essay draft", "Essay final"], []),
    # Not about a single day
    ("what do I need to finish before oct 5", ["hw #1", "Science project"], ["nothing due"]),
])
def test_listing_filters_by_the_day_asked_about(tools, helper, message, shown, hidden):
    helper.user_message = message
    listing = tools["list_assignments"].invoke({})
    assert listing.startswith("Here's what you have")
    for text in shown:
        assert text in listing
    for text in hidden:
        assert text not in listing


def test_a_finished_assignment_does_not_block_a_new_one_with_the_same_name(tools, helper, manager):
    helper.user_message = "add a science project due friday"
    args = {"name": "Science project", "class_name": "Science", "due_date": "friday"}
    assert "already have" in tools["add_assignment"].invoke(args)
    manager.set_completion(by_name(manager, "Science project")['id'], True)
    assert tools["add_assignment"].invoke(args).startswith("Added")
    assert [a['completed'] for a in manager.get_assignments() if a['name'] == "Science project"] == [True, False]


def test_rename_and_class_never_use_a_value_the_user_did_not_say(tools, helper, manager):
    helper.user_message = "rename the science project"
    assert tools["rename_assignment"].invoke({"assignment_name": "Science project", "new_name": "Volcano report"}) \
        == "What should I rename 'Science project' to?"
    helper.user_message = "change the class of the science project"
    assert tools["change_class"].invoke({"assignment_name": "Science project", "new_class": "Physics"}) \
        == "Which class should 'Science project' be in?"
    assert by_name(manager, "Science project")['class'] == "Science" and not helper.data_changed


def test_delete_is_confirmed_again_if_the_assignment_changed(tools, helper, manager):
    helper.user_message = "delete the science project"
    tools["delete_assignment"].invoke({"assignment_name": "Science project"})
    # Edited in the Assignments tab before answering
    manager.update_assignment({'id': by_name(manager, "Science project")['id'], 'name': "Science fair"})
    reply, changed = helper.confirm_pending("yes")
    assert "changed" in reply and "Science fair" in reply and not changed
    assert by_name(manager, "Science fair")
    assert helper.confirm_pending("yes") == ("Deleted 'Science fair'.", True)


@pytest.mark.parametrize("reply", ["yes, delete it", "yes delete it please", "yeah, go ahead", "Yes!"])
def test_longer_clear_yes_deletes(tools, helper, manager, reply):
    helper.user_message = "delete the science project"
    tools["delete_assignment"].invoke({"assignment_name": "Science project"})
    assert helper.confirm_pending(reply) == ("Deleted 'Science project'.", True)


@pytest.mark.parametrize("reply", ["yes, but not that one", "yes or no?", "delete it tomorrow"])
def test_unclear_yes_does_not_delete(tools, helper, manager, reply):
    helper.user_message = "delete the science project"
    tools["delete_assignment"].invoke({"assignment_name": "Science project"})
    assert helper.confirm_pending(reply) is None
    assert len(manager.get_assignments()) == 4

@pytest.mark.parametrize("message, model_new_name, expected", [
    # The model shortened what the user said
    ("rename the science project to final science report", "final", "final science report"),
    ("rename the science project to final science report", "report", "final science report"),
    ("rename the science project to final science report and mark it done", "final", "final science report"),
    # The model left out words that aren't part of the name
    ("rename the science project to volcano report and mark it done", "volcano report", "volcano report"),
    ("rename the science project to volcano report please", "volcano report", "volcano report"),
    ("rename the science project to volcano report by friday", "volcano report", "volcano report"),
    ("rename the science project to research and writing", "Research and Writing", "Research and Writing"),
    ("rename the science project to be volcano report", "volcano report", "volcano report"),
])
def test_shortened_new_name_is_completed(tools, helper, manager, message, model_new_name, expected):
    helper.user_message = message
    reply = tools["rename_assignment"].invoke({"assignment_name": "Science project", "new_name": model_new_name})
    assert reply == f"Renamed 'Science project' to '{expected}'."


def test_name_with_to_in_it_keeps_the_models_new_name(tools, helper, manager):
    manager.add_assignment({'name': "Intro to python", 'class': "CS", 'due_date': datetime(2026, 10, 6, 23, 59),
                            'priority': "Medium", 'difficulty': 5})
    helper.user_message = "rename intro to python to python basics"
    assert tools["rename_assignment"].invoke({"assignment_name": "Intro to python", "new_name": "python basics"}) \
        == "Renamed 'Intro to python' to 'python basics'."


def test_shortened_new_class_is_completed(tools, helper, manager):
    helper.user_message = "move the science project to the earth science class"
    assert tools["change_class"].invoke({"assignment_name": "Science project", "new_class": "earth"}) \
        == "Moved 'Science project' to the earth science class."



@pytest.mark.parametrize("edited", [False, True])
def test_edit_made_while_the_delete_runs_is_not_lost(tools, helper, manager, monkeypatch, edited):
    """The Assignments tab can save an edit on another thread after the "yes" is checked but before the delete."""
    helper.user_message = "delete the science project"
    tools["delete_assignment"].invoke({"assignment_name": "Science project"})
    project = by_name(manager, "Science project")
    real_delete = manager.delete_assignment
    edits, threads = [], []

    def delete_during_an_edit(assignment_id):
        if edited:
            threads.append(threading.Thread(target=lambda: edits.append(
                manager.update_assignment({'id': project['id'], 'difficulty': 9})[0])))
            threads[0].start()
            threads[0].join(0.5)
        return real_delete(assignment_id)
    monkeypatch.setattr(manager, "delete_assignment", delete_during_an_edit)
    helper.confirm_pending("yes")
    for thread in threads:
        thread.join()
    # An edit is either refused because the assignment is already gone, or the assignment is kept
    assert project not in manager.get_assignments() or edited
    assert edits != [True] or project in manager.get_assignments()


def test_nothing_is_deleted_if_one_of_two_changed(tools, helper, manager):
    helper.user_message = "delete the science project and hw #1"
    for name in ("Science project", "hw #1"):
        tools["delete_assignment"].invoke({"assignment_name": name})
    manager.update_assignment({'id': by_name(manager, "hw #1")['id'], 'difficulty': 9})
    reply, changed = helper.confirm_pending("yes")
    assert "changed since I asked" in reply and not changed and len(manager.get_assignments()) == 4
    assert helper.confirm_pending("yes")[1] and len(manager.get_assignments()) == 2


@pytest.mark.parametrize("stored, message, model_name, found", [
    ("Problem Set 4", "I finished Problem Set 5", "Problem Set 4", False),
    ("Problem Set 4", "I finished set 5", "Problem Set 4", False),
    ("Problem Set 4", "I finished Problem Set 5, it was due 10/4", "Problem Set 4", False),
    ("Problem Set", "I finished Problem Set 5", "Problem Set 5", False),
    ("Problem Set", "I finished Problem Set 5", "Problem Set", False),
    ("Problem Set 4", "I finished Problem Set 4", "Problem Set 4", True),
    ("Problem Set 4", "I finished problem set #4", "Problem Set 4", True),
    ("Problem Set 4", "I finished problem sets 3 and 4", "Problem Set 4", True),
    ("Problem Set 4", "I finished the problem set", "Problem Set 4", True),
    ("Problem Set", "I finished the problem set 2 days ago", "Problem Set", True),
    ("Problem Set", "problem set 100% done", "Problem Set", True),
    ("Problem Set", "I finished the problem set", "Problem Set", True),
])
def test_number_the_user_said_beats_the_models_choice(tools, helper, manager, stored, message, model_name, found):
    manager.add_assignment({'name': stored, 'class': "Calculus", 'due_date': datetime(2026, 10, 6, 23, 59),
                            'priority': "Medium", 'difficulty': 5})
    helper.user_message = message
    reply = tools["mark_complete"].invoke({"assignment_name": model_name})
    assert by_name(manager, stored)['completed'] is found
    assert ("couldn't find" in reply) is not found


def test_wrong_number_from_the_model_is_corrected(tools, helper, manager):
    for name in ("Problem Set 4", "Calc Problem Set 5"):
        manager.add_assignment({'name': name, 'class': "Calculus", 'due_date': datetime(2026, 10, 6, 23, 59),
                                'priority': "Medium", 'difficulty': 5})
    helper.user_message = "I finished problem set 5"
    tools["mark_complete"].invoke({"assignment_name": "Problem Set 4"})
    assert by_name(manager, "Calc Problem Set 5")['completed'] and not by_name(manager, "Problem Set 4")['completed']


def test_numbers_do_not_get_in_the_way_of_other_changes(tools, helper, manager):
    manager.add_assignment({'name': "Problem Set", 'class': "Calculus", 'due_date': datetime(2026, 10, 6, 23, 59),
                            'priority': "Medium", 'difficulty': 5})
    helper.user_message = "rename problem set to problem set 5"
    assert "Renamed" in tools["rename_assignment"].invoke({"assignment_name": "Problem Set", "new_name": "problem set 5"})
    helper.user_message = "rename problem set 5 to problem set 6"
    assert "Renamed" in tools["rename_assignment"].invoke({"assignment_name": "problem set 5", "new_name": "problem set 6"})
    helper.user_message = "move problem set 6 to 10/12"
    assert "Mon Oct 12" in tools["reschedule"].invoke({"assignment_name": "problem set 6", "new_due_date": "10/12"})


@pytest.mark.parametrize("done, message, expected", [
    ("Art", "I finished the Art quiz", "already marked"), ("Art", "I finished the Art History quiz", "Art History"),
    ("Art History", "I finished the Art quiz", "for Art (due"),
])
def test_exact_class_comes_before_a_longer_one(tools, helper, manager, done, message, expected):
    for class_name in ("Art", "Art History"):
        manager.add_assignment({"name": "Quiz", "class": class_name, "due_date": datetime(2026, 10, 2, 23, 59),
                                "priority": "Medium", "difficulty": 5})
    manager.set_completion(next(a['id'] for a in manager.get_assignments() if a.get('class') == done), True)
    helper.user_message = message
    assert expected in tools["mark_complete"].invoke({"assignment_name": "Quiz"})


@pytest.mark.parametrize("message", [
    "I still need feedback on the science project", "I still have questions about the science project",
    "I still need to print the science project",
])
def test_something_left_to_do_never_reopens_a_finished_one(tools, helper, manager, message):
    manager.set_completion(by_name(manager, "Science project")['id'], True)
    helper.user_message = message
    tools["mark_incomplete"].invoke({"assignment_name": "Science project"})
    assert by_name(manager, "Science project")['completed']


@pytest.mark.parametrize("tool", ["mark_complete", "mark_incomplete"])
@pytest.mark.parametrize("message, completed", [
    ("I thought I finished the science project, but I haven't actually finished it", False),
    ("I said I finished the science project but it's not done", False),
    ("I finished the science project but still need to do the essay draft, I haven't finished it", True),
    ("I finished the science project and it took all day", True),
    ("I haven't finished the science project but I will finish it tomorrow", False),
    ("mark the science project done, but I still need feedback on it", True),
    ("I finished the science project but I still need to print it", True),
    ("the science project is done but I still have questions about it", True),
    ("I thought I finished the science project, but I still need to finish it", False),
    ("I said I finished the science project but I still have to do it", False),
    ("I finished the science project but I'm still working on it", False),
])
def test_correction_about_the_same_assignment(tools, helper, manager, tool, message, completed):
    manager.set_completion(by_name(manager, "Science project")['id'], not completed)
    helper.user_message = message
    tools[tool].invoke({"assignment_name": "Science project"})
    assert by_name(manager, "Science project")['completed'] is completed


@pytest.mark.parametrize("message, day", [
    ("what's due a week from tomorrow?", 8), ("what's due two days after today?", 2),
    ("what's due the day after tomorrow?", 2), ("what's due tomorrow?", 1), ("what's due today?", 0),
])
def test_listing_uses_the_whole_date_phrase(tools, helper, manager, message, day):
    for offset in range(10):
        manager.add_assignment({'name': f"Reading {offset}", 'class': "History", 'priority': "Medium", 'difficulty': 5,
                                'due_date': datetime(2026, 9, 30, 23, 59) + timedelta(days=offset)})
    helper.user_message = message
    reply = tools["list_assignments"].invoke({})
    assert [offset for offset in range(10) if f"Reading {offset} " in reply] == [day]


@pytest.mark.parametrize("message, added", [
    ("add a lab for Science, difficulty 8/10", False), ("add a lab for Science due 8/10", True),
])
def test_difficulty_rating_given_as_the_date_by_the_model(tools, helper, manager, message, added):
    helper.user_message = message
    tools["add_assignment"].invoke({"name": "Lab", "class_name": "Science", "due_date": "8/10", "difficulty": 8})
    assert (len(manager.get_assignments()) == 5) is added
