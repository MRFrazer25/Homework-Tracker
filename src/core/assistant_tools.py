"""LangChain tools that let the assistant read and change assignments."""

import difflib
import re
from datetime import date, datetime, timedelta

from langchain_core.tools import tool

from src.core.data_handler import DUE_TIME
from src.core.request_wording import (DONE, NEGATION, NOT_DONE, QUESTION, UNCLEAR, asks_for_something_else, has_condition,
                                      is_explicitly_unfinished, is_ruled_out, plain_apostrophes, read_clauses, takes_it_back, without_listing)
from src.utils.date_parsing import (AMOUNT_PATTERN, MONTHS, WEEKDAY_ALIASES, WEEKDAYS, amount_of, find_date_matches,
                                    find_date_phrases, parse_date)
from src.utils.helpers import ALLOWED_PRIORITIES


# Words that say nothing about which assignment is meant
GENERIC_WORDS = {"the", "my", "a", "an", "one", "that", "this", "assignment", "assignments", "task", "thing", "for", "class"}
# Words that can be added to an assignment's name without meaning a different one ("the essay homework")
FILLER_WORDS = GENERIC_WORDS | {"homework", "hw", "work", "stuff", "due", "on", "in", "of", "from", "and", "to", "subject", "course"}
# Words around a name that don't say which class it's for ("hey, I finally finished my last quiz")
NOT_A_CLASS = {"finish", "finished", "complete", "completed", "did", "done", "submit", "submitted", "turned", "handed", "mark",
               "marked", "unmark", "undo", "reopen", "change", "back", "it", "is", "was", "s", "ve", "m", "t", "d", "ll", "have",
               "had", "has", "haven", "hasn", "didn", "isn", "don", "not", "yet", "actually", "still", "unfinished", "incomplete",
               "uncompleted", "undone", "all", "last", "big", "whole", "hey", "hi", "hello", "ok", "okay", "yes", "yeah", "yay",
               "so", "can", "could", "would", "will", "you", "me", "we", "our", "be", "got", "am", "are", "off", "out",
               "make", "get", "rid", "call", "name", "level", "upcoming", "thanks", "thank", "tonight", "earlier", "morning", "afternoon", "evening", "night", "ago", "right"}
# Right after a name, these make it a different assignment: "essay draft" isn't the one called "Essay"
KIND_WORDS = r"(?:draft|outline|final|presentation|revision|rewrite|quiz|test|exam|report|project|summary)"
# Words in a part of the message that only lists assignments ("I finished X and also Y")
LIST_WORDS = GENERIC_WORDS | {"and", "also", "too", "both", "as", "well", "or", "of", "mark", "set", "i", "finally", "just", "already",
                              "today", "yesterday", "homework", "hw", "with", "in", "now", "please", "ones", "up"}

# A small model sometimes maps a request onto the wrong action (e.g. "rename X" became "mark X done"),
# so each change only runs if the user's message actually asks for that kind of change. Whether something is
# done or not is read by request_wording; the other kinds are recognized by these words.
# Changes are made to specific assignments, never to everything at once
BULK_WORDS = re.compile(r"\b(everything|all (of )?(my|the|them|those|these)\b(?! name_\d)|every (assignment|one|single))", re.IGNORECASE)
BULK = "I can only change specific assignments, one or two at a time. Which ones did you mean?"
QUESTION_REPLY = ("It sounds like you're asking rather than telling me to change something. Ask \"what do I have left?\" "
                  "to see your list, or tell me what to change, like \"mark the essay done\".")
ACTION_WORDS = {
    # Moving also needs a date phrase or one of these verbs ("change" alone isn't enough: "change the class of...")
    "reschedule": re.compile(r"\b(move\w*|push\w*|reschedul\w*|delay\w*|postpone\w*|extend\w*|bump\w*|shift\w*)\b", re.IGNORECASE),
    "priority": re.compile(r"\b(priority|urgent|important|high|low|medium)\b", re.IGNORECASE),
    "add": re.compile(r"\b(add\w*|new|create\w*|have|got|gotta|assigned|due|put|throw|need to|have to|must)\b", re.IGNORECASE),
    "rename": re.compile(r"\b(renam\w*|call it|change (the |its )?name)\b", re.IGNORECASE),
    "change_class": re.compile(r"\b(class|subject|course)\b", re.IGNORECASE),
    "delete": re.compile(r"\b(delet\w*|remov\w*|erase|get rid of|drop|trash)\b", re.IGNORECASE),
}
# A specific priority level the user named ("important" alone doesn't say which)
PRIORITY_WORDS = re.compile(r"\b(urgent|high|medium|low)\b", re.IGNORECASE)
# Moving words win over adding unless the user explicitly says to add ("push X to friday" is never a new X)
EXPLICIT_ADD = re.compile(r"\b(add\w*|new|create\w*)\b", re.IGNORECASE)
# "rename the econ case study to econ project" -> "econ project"; the user's own words beat the model's
RENAME_TARGET = re.compile(r"\b(?:renam\w*|call)\b.*?\b(?:to|as)\b\s+(.+?)\s*[.!?]*$", re.IGNORECASE)
# "move the art sketches to the design class" / "change the class of X to design" -> "design"
CLASS_TARGET = re.compile(r"\bto (?:the |my |a )?(.+?) (?:class|subject|course)\b"
                          r"|\b(?:class|subject|course)\b.*?\bto\b\s+(.+?)\s*[.!?]*$", re.IGNORECASE)
CLARIFY = ("I'm not sure what you'd like me to do with '{name}'. I can mark it done or not done, change its due date "
           "or priority, rename it, change its class, or delete it.")
# A pending delete only happens on a clear yes in the very next message; anything else cancels it
CONFIRM_YES = re.compile(r"\s*(yes|yeah|yep|yup|y|sure|confirm|do it|delete it|go ahead)"
                         r"([\s,.!]+(please|do it|delete it|go ahead))*[\s.!]*", re.IGNORECASE)
CONFIRM_NO = re.compile(r"\s*(no|nope|nah|n|cancel|don'?t|stop|never ?mind|wait|keep it)\b.*", re.IGNORECASE)
# Where a message may switch from one assignment to another ("I finished X but still need to do Y")
CLAUSE_BREAK = re.compile(r"[,;.!?]+(?:\s|$)|\b(?:but|and|while|though|although|however)\b", re.IGNORECASE)

# A date without a word for moving only counts as a move with one of these ("actually make it friday")
SCHEDULE_WORDS = re.compile(r"\b(due|deadline|make|set|chang\w*|instead|now|actually|until|till?|is|are|put)\b|'s\b", re.IGNORECASE)
# Words before a date that describe the assignment as it is now ("the essay due friday"), and ones that give a new date
CURRENT_DATE = re.compile(r"(\b(was|were|which is|currently|originally|from)|\b(that's|that is))(\s+(due|on|by|for))*\s+$")
DUE_BEFORE = re.compile(r"\bdue( on| by)?\s+$")
NEW_DUE = re.compile(r"\b(it's|its|is|are|be|now|make|made|date|and|to)\s+(\w+ly\s+)?due( on| by)?\s+$")
NEGATED_DATE = re.compile(rf"{NEGATION}(\s+(due|on|for|to|in|by|be|the|a))*\s+$")
NOT_HAPPENING = re.compile(r"\b(there('s| is| are) no|cancell?ed)\b")
# How far to move a due date from where it is now ("push it back a week", "2 days earlier")
OFFSET = re.compile(rf"(?<!in )(?<!next )\b({AMOUNT_PATTERN}|another)(?: more| extra| whole| full)? (day|week|month)s?\b"
                    r"(?! (?:from|after|before|ago|of|or|and a (?:half|quarter))\b)")
EARLIER = re.compile(r"\b(earlier|sooner|early|up(?! to\b)|closer|(bring|brought)\b.*\bforward)\b")
LATER = re.compile(r"\b(back|later|out|off|longer|extra|more|another|push\w*|delay\w*|postpone\w*|extend\w*)\b")
UNCLEAR_DIRECTION = re.compile(r"\b(forward|ahead)\b")
# A part of a message that goes on to another new assignment ("... and a history essay")
NEW_ITEM = re.compile(r"\s*(?:(?:also|then|please|i|i've|have|need|got|add|there's|do|write|to|for)\s+)*(?:an?|another|my|the)\s+"
                      r"(?!\d|half|quarter|few|couple|bit|lot|day|week|month)\w", re.IGNORECASE)
# When something is due, even in words that aren't understood as a date ("due christmas")
SAYS_WHEN = re.compile(r"\b(?:due|by|until|till?|after|before)\s+\w", re.IGNORECASE)
# What a message says it isn't about ("the lab report, not the chemistry one")
LEFT_OUT = re.compile(r"\b(?:not (?:the|my|for)|except|excluding|instead of|rather than|besides|apart from|other than|unlike)\b[^,.;]*")
# Telling assignments with the same name apart by whether they're done ("the finished math quiz"), or asking to undo one
IS_FINISHED = r"(?:finished|completed|done|submitted)"
IS_UNFINISHED = r"(?:unfinished|incomplete|uncompleted|undone)"
UNDO_REQUEST = re.compile(r"\b(?:undo|unmark|reopen|mark\w*|set|change)\b")

NO_DATE = "I couldn't understand the date, or you didn't give one. Try something like 'friday' or 'oct 10'."

# The number after an assignment's name ("problem set 5"), but not an amount ("push the essay 3 days", "100% done")
_SAID_NUMBER = r"(?:\s*#?\s*(\d+)\b(?!\s*(?:[/%:]|(?:percent|days?|weeks?|months?|hours?|hrs?|min(?:ute)?s?|pages?|words?|am|pm)\b)))"
# "I thought I finished it, but it's not done": the second part is still about the same assignment
SAME_ASSIGNMENT = re.compile(r"\b(it|it'?s|that|this)\b", re.IGNORECASE)
# The same for "..., and I'm finally done" or "..., I finished it", but not "I finished that reading"
STILL_ABOUT_IT = re.compile(r"\b(it|it's)\b|\b(done|finished|completed|submitted|that|this)\W*$")
# Words that stand for an assignment from earlier in the conversation
REFERS_BACK = re.compile(r"\b(it|it's|its|that|this|them|those|these|one|ones|both)\b", re.IGNORECASE)

# What comes before a date in "what's due ..." ("by friday", "before monday", "from monday to friday")
RANGE_WORD = re.compile(r"\b(by|before|until|till?|through|after|since|from|between|(?:not? )?later than)\s+(?:the )?(?:end of )?(?:the )?$")
FROM_ON = {"after", "later than", "from", "since"}
UP_TO = {"before", "by", "until", "til", "till", "through", "no later than", "not later than"}
# "in the next week" is the coming 7 days, while "next week" on its own starts on Monday
COMING_WEEK = re.compile(r"\b(?:(?:this|the) week(?! of| after)|(?:in|over|within|during|for) the next week|(?:the )?next (?:7|seven) days)\b")

# Users rarely rate difficulty; only use the model's number when they did, and keep it in range
DIFFICULTY_WORDS = re.compile(r"\b(difficult\w*|hard|harder|easy|easier|tough|simple|\d+\s*(/|out of)\s*10)\b", re.IGNORECASE)


def _usable_difficulty(value):
    """Clamps a model-supplied difficulty to 1-10, falling back to 5 if it isn't a number."""
    try:
        return min(10, max(1, int(value)))
    except (TypeError, ValueError):
        return 5


def _format_due(due):
    if not isinstance(due, datetime):
        return "no due date"
    return due.strftime("%a %b %d").replace(" 0", " ")


def _name_of(assignment):
    return plain_apostrophes(assignment.get('name') or "").lower()


def _words(text):
    return set(re.findall(r"\w+", text.lower()))


def _same_word(a, b):
    """Whether two words are the same apart from a typo, an ending, or being cut short ("chem" and "chemistry")."""
    if a.isdigit() or b.isdigit():
        return a == b
    return min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a)) or difflib.SequenceMatcher(None, a, b).ratio() >= 0.75


def _numbers(text):
    return set(re.findall(r"\d+", text))


def _options(assignments):
    """Lists assignments for a "which one?" question; ones sharing a name are told apart by due date, and then by class."""
    names = [(a.get('name') or "").lower() for a in assignments]
    days = [(n, _format_due(a.get('due_date'))) for a, n in zip(assignments, names)]
    return ", ".join(f"'{a['name']}'{' for ' + str(a.get('class') or 'no class') if days.count(day) > 1 else ''} due {day[1]}"
                     f"{' (done)' if a.get('completed') else ''}"
                     if names.count(day[0]) > 1 else f"'{a['name']}'" for a, day in zip(assignments, days))


class AssistantTools:
    """Builds the tool list for the agent and records whether any tool changed data."""

    def __init__(self, assignment_manager, study_tips_generator, today_provider=date.today):
        self.assignment_manager = assignment_manager
        self.study_tips_generator = study_tips_generator
        self.today_provider = today_provider
        self.data_changed = False
        self.user_message = ""
        self.pending_deletes = []  # Assignments waiting for the user's "yes" before they're deleted
        self._redirecting = False  # Guards _clarify against redirecting more than once

    @property
    def user_message(self):
        """The request being handled; used to sanity-check the model's choices."""
        return self._user_message

    @user_message.setter
    def user_message(self, message):
        self._user_message = re.sub(r"[ \t]+", " ", plain_apostrophes(message))

    # --- Helpers ---
    def find_assignment(self, name, action=None):
        """
        Returns (assignment, None) on a unique match, else (None, error_message). For a change whose new value could
        be mistaken for a description ("move the lab to friday"), `action` is the kind of change (see ACTION_WORDS).
        """
        name = plain_apostrophes(name)
        assignment, error = self._match_assignment(name, action)
        said = self._other_number_said(assignment) if assignment else None
        if said:  # The model picked "problem set 4", but the user said "problem set 5"
            assignment, error = self._match_assignment(said, action)
            if assignment and self._other_number_said(assignment):
                return None, f"I couldn't find an assignment called '{said}'."
        if error:
            return None, error
        stored = re.escape(_name_of(assignment))
        kinds = re.findall(rf"(?<!\w){stored}(?!\w)(?:\s+({KIND_WORDS})\b)?", self.user_message.lower())
        if kinds and all(kinds):  # The model shortened "essay draft" to the one called "Essay"
            return None, self._not_found(f"{_name_of(assignment)} {kinds[0]}", assignment)
        # The user named other assignments and the model picked one they didn't mention
        named = {_name_of(a) for a in self._named_in_message()}
        if len(named) > 1 and _name_of(assignment) not in named and not REFERS_BACK.search(self.user_message) \
                and not self._words_for(assignment) & _words(self.user_message):
            return None, f"I'm not sure which assignment you mean. Is it '{assignment['name']}'?"
        # The model sometimes silently picks one of several assignments the user's words fit
        # ("the history essay" when there's a draft and a final), so check against what was actually said.
        others = self._also_fits_user_words(assignment)
        if others and self._pick_same_named([assignment] + others, action) != [assignment]:
            return None, f"That could be more than one assignment ({_options([assignment] + others)}). Which one did you mean?"
        return assignment, None

    @staticmethod
    def _not_found(name, closest=None):
        return f"I couldn't find an assignment called '{name}'." + (f" Did you mean '{closest['name']}'?" if closest else "")

    def _named_in_message(self):
        """The assignments whose full name is in the message."""
        said = self.user_message.lower()
        return [a for a in self.assignment_manager.get_assignments()
                if _name_of(a) and re.search(rf"(?<!\w){re.escape(_name_of(a))}(?!\w)", said)]

    @staticmethod
    def _words_for(assignment):
        """The words that identify an assignment: its name and class."""
        return _words(f"{_name_of(assignment)} {assignment.get('class') or ''}") - GENERIC_WORDS

    def _other_number_said(self, chosen):
        """What the user called the assignment if they gave it a different number than `chosen` has, else None."""
        said = self.user_message.lower()
        for phrase in find_date_phrases(said):
            said = said.replace(phrase, ";")  # The 4 in "due 10/4" isn't an assignment's number
        name = _name_of(chosen)
        numbers = re.findall(r"\d+", name)
        if not numbers:
            # "problem set 5" isn't the one called just "problem set"
            mentions = re.findall(rf"(?<!\w){re.escape(name)}(?!\w){_SAID_NUMBER}?", said)
            return f"{name} {mentions[0]}" if mentions and all(mentions) else None
        for before, number in re.findall(r"([a-z]+)\W*(\d+)", name):
            other = re.search(rf"\b{before}{_SAID_NUMBER}", said)
            if other and not re.search(rf"(?<!\d){number}(?!\d)", said):
                return re.sub(rf"\b({before}\W*){number}\b", rf"\g<1>{other.group(1)}", name)
        return None

    def _also_fits_user_words(self, chosen):
        """Other assignments that fit the words the user used for `chosen` just as well."""
        said = self.user_message.lower()
        if re.search(rf"(?<!\w){re.escape(_name_of(chosen))}(?!\w)", said):
            return []  # They said its full name
        words = lambda a: set(re.findall(r"\w+", f"{a.get('name', '')} {a.get('class', '')}".lower()))
        overlap = (words(chosen) & set(re.findall(r"\w+", said))) - GENERIC_WORDS
        if not overlap:
            return []  # e.g. "make it urgent": refers back to the conversation, so trust the model
        return [a for a in self.assignment_manager.get_assignments() if a is not chosen and overlap <= words(a)]

    def _pick_same_named(self, matches, action):
        """
        Narrows down assignments that share a name by the due date or class the user described them with ("the math
        quiz due friday"), or by which of them the request makes sense for. Returns all of them if nothing settles it.
        """
        name = _name_of(matches[0])
        if len(matches) < 2 or any(_name_of(a) != name for a in matches):
            return matches
        candidates = matches
        # Only what's said about this name: in "the math quiz and my history essay", history isn't the quiz's class
        others = [_words(_name_of(a)) - GENERIC_WORDS for a in self.assignment_manager.get_assignments() if _name_of(a) != name]

        def describes_it(clause):
            """True for "due tomorrow" or "History" in "I finished the quiz - History"."""
            words = self._clause_words(clause)
            return re.match(r"\W*due\b", clause.text) or not clause.status and len(words - FILLER_WORDS) <= 3 \
                and not any(words & other for other in others)

        said = "".join(c.raw for c in self._clauses()
                       if _words(name) & self._clause_words(c) or REFERS_BACK.search(c.text) or describes_it(c))
        said = re.sub(r"\bname_(\d+)_", lambda m: _name_of(self.assignment_manager.get_assignments()[int(m.group(1))]), said)
        new_value = {"rename": RENAME_TARGET, "change_class": CLASS_TARGET}.get(action)
        target = new_value.search(said) if new_value else None
        if target:
            said = said[:target.start(target.lastindex)]
        said = LEFT_OUT.sub(" ", said)
        one = rf"(?:{re.escape(name)}|one)(?!\w)"

        moving = bool(ACTION_WORDS["reschedule"].search(said))
        for match in find_date_matches(said):
            before, after = said[:match.start()], said[match.end():]
            if CURRENT_DATE.search(before) or after.startswith("'s") or re.match(rf"\s+{one}", after) \
                    or (DUE_BEFORE.search(before) and moving and not NEW_DUE.search(before) if action == "reschedule"
                        else re.search(r"\b(?:due(?: on| by)?|for)\s+$", before)):
                matches = [a for a in matches if self._is_due(a, match.group(0))]
        undated = said
        for match in reversed(find_date_matches(said)):
            undated = undated[:match.start()] + " , " + undated[match.end():]
        words = set(re.findall(r"[a-z]+", undated)) - _words(name) - FILLER_WORDS

        def class_words(assignment):
            """What was said of this assignment's class: "chem" for "chemistry"."""
            return {s for w in _words(assignment.get('class') or "") - _words(name) - GENERIC_WORDS for s in words
                    if w == s or len(s) >= 4 and w.startswith(s)}

        said_of_class = set().union(*map(class_words, candidates))
        # All of it has to fit: "AP Spanish" isn't "AP French", and "Spanish 2" isn't "Spanish 1"
        in_class = [a for a in matches if said_of_class and class_words(a) == said_of_class and all(
            set(re.findall(rf"\b{s}[\s#-]*(\d+)\b", said)) <= _numbers(a['class']) for s in said_of_class)]
        # "Art" is the class called just that before it's "Art History"
        exact = [a for a in candidates if _words(a.get('class') or "") - GENERIC_WORDS == said_of_class]
        in_class = [a for a in in_class if not exact or a in exact]
        # Any other word may say which one is meant ("the AP bio quiz", "the one for physics"), so it asks
        unknown = {w for w in words - said_of_class - LIST_WORDS - NOT_A_CLASS
                   if not any(p.fullmatch(w) for p in ACTION_WORDS.values())}
        if said_of_class and not in_class or unknown:
            return candidates  # "the math quiz due friday" when the one due friday is for history
        matches = in_class or matches
        for state, completed in ((IS_FINISHED, True), (IS_UNFINISHED, False)):
            if re.search(rf"\b(?:the|my) {state} {one}", said):
                matches = [a for a in matches if bool(a.get('completed')) is completed]
        if len(matches) > 1 and action == "complete":
            status = self._said_status(matches[0])
            # Only an unfinished one can be finished now. "I haven't finished it" doesn't say which, but "unmark it" does
            if status == DONE or status == NOT_DONE and UNDO_REQUEST.search(said):
                matches = [a for a in matches if bool(a.get('completed')) is (status == NOT_DONE)]
        return matches

    def _is_due(self, assignment, phrase):
        """Whether an assignment is due on the day the user described it with. "oct 3" can be one that has passed."""
        due, day = assignment.get('due_date'), parse_date(phrase, today=self.today_provider())
        if not day or not isinstance(due, datetime):
            return False
        names_a_day = re.search(r"\d", phrase) and not re.search(r"\d{4}|^in ", phrase)
        return due.date() == day or bool(names_a_day) and (due.month, due.day) == (day.month, day.day)

    def _match_assignment(self, name, action=None):
        assignments = self.assignment_manager.get_assignments()
        if not assignments:
            return None, "You don't have any assignments yet."
        query = (name or "").strip().lower()
        # Names aren't unique (the Assignments tab allows duplicates), so every match is kept
        name_of = _name_of

        def only_match(matches):
            picked = self._pick_same_named(matches, action)
            if len(picked) == 1:
                return picked[0], None
            return None, f"'{name}' matches more than one assignment ({_options(matches)}). Which one did you mean?"

        def same_or_ask(match):
            """The match, unless the name has a word that fits neither it nor its class ("essay draft" for "Essay")."""
            extra = [w for w in _words(query) - FILLER_WORDS if not w.isdigit()
                     and not any(_same_word(w, known) for known in self._words_for(match))]
            return (None, self._not_found(name, match)) if extra else (match, None)

        # Small models sometimes pick an assignment from earlier in the conversation instead of the one
        # the user just named. If the message names exactly one assignment and the model chose something
        # the user didn't say, trust the user's words.
        said = self.user_message.lower()
        mentioned = self._named_in_message()
        if len({name_of(a) for a in mentioned}) == 1 and query not in said:
            return only_match(mentioned)

        exact = [a for a in assignments if name_of(a) == query]
        if exact:
            return only_match(exact)
        # "problem set 5" is never "problem set 4", however similar the names are
        partial = [a for a in assignments if query and name_of(a)
                   and (query in name_of(a) and _numbers(query) <= _numbers(name_of(a))
                        or name_of(a) in query and _numbers(name_of(a)) <= _numbers(query))]
        if len(partial) == 1:
            return same_or_ask(partial[0])
        if partial:
            return only_match(partial)
        names = sorted({name_of(a) for a in assignments if _numbers(query) <= _numbers(name_of(a))})
        close = difflib.get_close_matches(query, names, n=1, cutoff=0.6)
        if close:
            matches = [a for a in assignments if name_of(a) == close[0]]
            return same_or_ask(matches[0]) if len(matches) == 1 else only_match(matches)

        # Last resort: shared keywords with the name or class ("the spanish one" -> "Spanish vocab quiz")
        keywords = set(re.findall(r"\w+", query)) - GENERIC_WORDS
        by_keyword = [a for a in assignments
                      if keywords & set(re.findall(r"\w+", f"{a.get('name', '')} {a.get('class', '')}".lower()))
                      and _numbers(query) <= _numbers(f"{a.get('name', '')} {a.get('class', '')}")]
        if len(by_keyword) == 1:
            return same_or_ask(by_keyword[0])
        if len(by_keyword) > 1:
            return None, f"'{name}' could be more than one assignment ({_options(by_keyword)}). Which one did you mean?"
        return None, self._not_found(name)

    def _filter_by_user_words(self, assignments):
        """
        Filters a listing by time ("today", "friday", "oct 10", "this week", "overdue") and class ("chemistry", "chem")
        when the user's message mentions them. Returns (assignments, description of the filter or "").
        """
        said = self.user_message.lower()
        today = self.today_provider()
        due = lambda a: a['due_date'].date() if isinstance(a.get('due_date'), datetime) else None
        scopes = []
        periods, day_text = self._periods_asked_about(self._mask_names(said), today)
        late = re.search(r"\b(overdue|late|past due|missed)\b", said)
        if late:
            late_ones = [a for a in assignments if due(a) and due(a) < today and not a.get('completed')]
            if not (periods and re.search(r"\b(and|or|plus)\b|[,&]", said)):  # "due today or overdue" asks for both
                periods = None
                assignments = late_ones
                scopes.append("overdue")
        if periods:
            in_period = [a for a in assignments if due(a) and any(first <= due(a) <= last for first, last in periods)
                         or late and any(a is other for other in late_ones)]
            one_day = len(periods) == 1 and periods[0][0] == periods[0][1]
            if late:
                day_text = f"overdue or {day_text}"
            if in_period or not one_day or day_text in ("due today", "due tomorrow"):
                assignments = in_period
                scopes.append(day_text)
            elif assignments:  # Nothing that day: say so, and show the rest
                scopes.append(f"(nothing {day_text})")

        said_words = [w for w in re.findall(r"[a-z]+", said) if len(w) >= 4 and w not in GENERIC_WORDS]
        classes = {(a.get('class') or "").lower() for a in self.assignment_manager.get_assignments()} - {""}
        asked_classes = {c for c in classes if re.search(rf"\b{re.escape(c)}\b", said)
                         or any(c.startswith(w) for w in said_words)}  # "chem" -> "chemistry"
        if asked_classes:
            assignments = [a for a in assignments if (a.get('class') or "").lower() in asked_classes]
            scopes.append("for " + " and ".join(sorted(c.title() for c in asked_classes)))
        return assignments, " ".join(scopes)

    @staticmethod
    def _periods_asked_about(said, today):
        """
        The dates a listing request is about ("today and tomorrow", "before friday", "next week").

        Returns:
            tuple: (list of (first day, last day), description), or (None, "") if it's not about certain dates.
        """
        periods, labels, kinds = [], [], []

        said = re.sub(r"\b(between|from) now\b", r"\1 today", said)

        def add(first, last, label, before, joined=False):
            range_word = RANGE_WORD.search(before)
            kind = range_word.group(1) if range_word else ""
            if kinds and (joined or kinds[-1] in ("from", "since", "between")
                          and re.search(r"\b(to|and|until|till?|through)\s+$|-\s*$", before)):
                periods[-1] = (periods[-1][0], last)  # "from monday to friday"
                labels[-1] += f" to {label}"
                kinds[-1] = "range"
                return
            if kind in UP_TO - {"before"}:
                first, label = date.min, f"by {label}"
            elif kind == "before":
                first, last, label = date.min, first - timedelta(days=1), f"before {label}"
            elif kind in ("after", "later than"):
                first, last, label = last + timedelta(days=1), date.max, f"after {label}"
            elif kind in ("since", "from", "between"):
                last, label = date.max, f"from {label}"
            periods.append((first, last))
            labels.append(label)
            kinds.append(kind)

        week = COMING_WEEK.search(said)
        if week:
            add(today, today + timedelta(days=6), "this week", said[:week.start()])
            said = said[:week.start()] + " " * len(week.group(0)) + said[week.end():]
        started, previous = None, None
        for match in find_date_matches(said):
            phrase = match.group(0)
            before = said[:match.start()]
            # "monday through friday", without "from"
            joined = bool(previous) and bool(re.fullmatch(r"\s*(?:to|through|[-\u2013])\s*", said[previous.end():match.start()]))
            previous = match
            if phrase == "next week":
                monday = today + timedelta(days=7 - today.weekday())
                add(monday, monday + timedelta(days=6), phrase, before)
                continue
            day = parse_date(phrase, today=today)
            if not day:
                return None, ""
            # "from monday to friday" said on a Wednesday ends on the Friday after that Monday
            if phrase in WEEKDAYS and (started and day < started and not re.search(r"\bor\b", before) or joined and periods and day < periods[-1][0]):
                day += timedelta(days=7)
            started = day if re.search(r"\b(from|since|between|after|(?<!no )(?<!not )later than)\s+$", before) else None
            label = {"today": "today", "tonight": "today", "tomorrow": "tomorrow"}.get(
                phrase, _format_due(datetime.combine(day, DUE_TIME)))
            add(day, day, label, before, joined)
        if not periods:
            return None, ""
        between_labels = " or "
        if any(first > last for first, last in periods):
            return None, ""  # "from jan 10 to jan 5": it isn't clear which days are meant
        if len(periods) == 2 and FROM_ON & set(kinds) and UP_TO & set(kinds) and not re.search(r"\bor\b", said):  # "after monday and before friday"
            periods = [(max(p[0] for p in periods), min(p[1] for p in periods))]
            between_labels = " and "
            if periods[0][0] - timedelta(days=1) > periods[0][1]:
                return None, ""  # Not even the next day, like "after thursday and before friday" would be
        return periods, "due " + between_labels.join(labels)

    def _clarify(self, name):
        """
        Called when the model picked a tool the user's message doesn't ask for. If the message clearly asks for
        exactly one simple change instead ("I finished X" after a run of renames), make that change; otherwise ask.
        """
        if not self._redirecting:
            kinds = [k for k in ("complete", "undo", "reschedule", "priority") if self._asked_for(k)]
            dates = find_date_phrases(self._request("reschedule"))
            priorities = PRIORITY_WORDS.findall(self.user_message)
            if len(kinds) == 1 and (kinds[0] != "reschedule" or len(dates) < 2) and (kinds[0] != "priority" or len(priorities) == 1):
                self._redirecting = True
                try:
                    if kinds[0] == "reschedule":
                        return self._reschedule(name, dates[0] if dates else "")
                    if kinds[0] == "priority":
                        return self._set_priority(name, priorities[0])
                    return self._set_completion(name)
                finally:
                    self._redirecting = False
        return CLARIFY.format(name=name)

    def _refuse_change(self):
        """A reply refusing any change for this message, or None if changes are allowed."""
        if QUESTION.match(self.user_message):
            return QUESTION_REPLY
        if BULK_WORDS.search(self._mask_names(self.user_message)):
            return BULK
        return None

    def _mask_names(self, message):
        """Replaces full assignment names with "name_0_" etc., so words in them ("Do Not Go Gentle") aren't read as a request."""
        assignments = self.assignment_manager.get_assignments()
        message = re.sub(r"\bname_(\d+)_", r"name \1", message, flags=re.IGNORECASE)  # Typed by the user
        for index, assignment in sorted(enumerate(assignments), key=lambda item: -len(_name_of(item[1]))):
            name = _name_of(assignment)
            if name and name not in ("done", "finished", "complete", "completed"):
                message = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", f"name_{index}_", message, flags=re.IGNORECASE)
        return message

    def _clauses(self):
        """The parts of the message that could ask for a change, each with what it says about being done."""
        known = set().union(LIST_WORDS, *(self._words_for(a) for a in self.assignment_manager.get_assignments()))
        return without_listing(read_clauses(self._mask_names(self.user_message), known))

    def _clause_words(self, clause):
        """The words in a clause, including those of the assignments it names."""
        words = _words(clause.text)
        assignments = self.assignment_manager.get_assignments()
        for index in re.findall(r"\bname_(\d+)_", clause.text):
            words |= _words(_name_of(assignments[int(index)]))
        return words

    def _names_another(self, clause, assignment):
        """Whether a clause is about some other assignment rather than this one."""
        words = self._clause_words(clause) - GENERIC_WORDS
        mine = self._words_for(assignment)
        return not words & mine and any(words & self._words_for(a) for a in self.assignment_manager.get_assignments())

    def _said_status(self, assignment):
        """
        What the message says about this assignment being done ("I finished X but still need to do Y"):
        DONE, NOT_DONE, or None if it says nothing or isn't clear.
        """
        clauses = self._clauses()
        overlaps = [len(self._words_for(assignment) & self._clause_words(c)) for c in clauses]
        best = max(overlaps, default=0)
        if not best:  # "mark it as done": what it refers to is in an earlier message
            said = {c.status for c in clauses if c.status and not self._names_another(c, assignment)}
            return said.pop() if len(said) == 1 and UNCLEAR not in said else None
        about_it = [i for i, overlap in enumerate(overlaps) if overlap == best]
        named = [i for i, c in enumerate(clauses) if i in about_it or _words(_name_of(assignment)) <= self._clause_words(c)
                 and not self._names_another(c, assignment)]
        if {DONE, NOT_DONE} <= {clauses[i].status for i in named}:
            return None  # "I haven't finished the essay, but I finished the essay outline"
        status = next((clauses[i].status for i in reversed(about_it) if clauses[i].status), None)
        for clause in clauses[about_it[-1] + 1:]:
            if self._names_another(clause, assignment):
                break  # A later "it" is about that one too
            if takes_it_back(clause.text):
                return None
            if not clause.status:
                continue
            if status is None:
                if STILL_ABOUT_IT.search(clause.text):
                    status = clause.status
            elif not SAME_ASSIGNMENT.search(clause.text):
                if status == DONE and clause.status == NOT_DONE:
                    return None  # "I finished the essay but I haven't finished the conclusion"
                break
            elif clause.status == NOT_DONE and (status != DONE or is_explicitly_unfinished(clause.text)):
                status = NOT_DONE  # "I thought I finished it, but it's not done"
            elif clause.status != status:
                return None
        return None if status == UNCLEAR else status

    def _request_clauses(self, action):
        """The parts of the message that could ask for this kind of change, without "don't move it" or "I finished X"."""
        words = ACTION_WORDS[action]
        clauses = [c for c in self._clauses() if not is_ruled_out(words, c.text)]
        if action == "add":
            clauses = [c for c in clauses if not NOT_HAPPENING.search(c.text)]
        if action in ("reschedule", "add") and not EXPLICIT_ADD.search(self.user_message):
            # The date in "I finished the lab on friday" isn't a new one
            clauses = [c for c in clauses if c.status not in (DONE, UNCLEAR) or words.search(c.text) and action == "reschedule"]
        if action in ("reschedule", "add"):
            # Renaming or deleting one assignment is never a move or an add, but another part of the message can be
            clauses = [c for c in clauses if not ACTION_WORDS["rename"].search(c.text) and not ACTION_WORDS["delete"].search(c.text)]
        if action == "reschedule":
            clauses = [c for c in clauses if words.search(c.text) or not re.search(r"\b(?:add|create)\b", c.text)]
        return clauses

    def _request(self, action):
        return "".join(c.raw for c in self._request_clauses(action))

    def _asked_for(self, action):
        """Whether the user's message asks for this kind of change."""
        if action in ("complete", "undo"):
            return any(c.status == (DONE if action == "complete" else NOT_DONE) for c in self._clauses())
        said = self._request(action)
        if any(has_condition(c.text) for c in self._clauses()):
            return False  # "if I can't finish it, move it to friday"
        if action in ("reschedule", "add"):
            dates = find_date_phrases(said)
            if action == "reschedule":
                # "move X to the design class" isn't a new date
                if ACTION_WORDS["change_class"].search(said) and not dates:
                    return False
                # A date on its own is enough in a short reply ("friday"), otherwise it may just be mentioned
                return bool(ACTION_WORDS[action].search(said)
                            or dates and (SCHEDULE_WORDS.search(said) or len(said.split()) <= 4) and not said.rstrip().endswith("?"))
            # A date in the message is a strong sign of adding ("throw a french essay on there for thursday")
            return bool(ACTION_WORDS[action].search(said) or dates)
        return bool(ACTION_WORDS[action].search(said))

    def _existing_assignments_named(self, name):
        """Existing assignments with (nearly) this name, so adding or renaming to it would create a duplicate."""
        query = (name or "").strip().lower()
        assignments = self.assignment_manager.get_assignments()
        names = sorted({(a.get('name') or "").lower() for a in assignments})
        close = [query] if query in names else difflib.get_close_matches(query, names, n=1, cutoff=0.85)
        # Numbered series ("problem set 4" vs "problem set 5") look nearly identical but are different assignments
        if close and re.findall(r"\d+", close[0]) != re.findall(r"\d+", query):
            close = []
        return [a for a in assignments if close and (a.get('name') or "").lower() == close[0]]

    def _part_to_add(self, name, class_name):
        """
        The part of the message that says when this new assignment is due, or None if only another one's date is given.
        In "a math quiz due friday and a history essay due next month", friday says nothing about the essay.
        """
        clauses = self._request_clauses("add")
        items = []
        for clause in clauses:
            after = re.search(r"(?:\b(and|plus)|[,;.\n])\s*$", items[-1].lower()) if items else None
            # Also without "a", as long as it names something with a date of its own ("... and chem test jan 11")
            dates = find_date_matches(clause.text)
            named = after and after.group(1) and dates and _words(clause.text[:dates[0].start()]) - FILLER_WORDS - LIST_WORDS - {"again"}
            if after and (named or NEW_ITEM.match(clause.text)) and not REFERS_BACK.search(clause.text):
                items.append(clause.raw)
            else:
                items[-1:] = ["".join(items[-1:]) + clause.raw]
        words = _words(f"{name} {class_name or ''}") - GENERIC_WORDS
        fits = [len(words & _words(item)) for item in items]
        best = max(fits, default=0)
        elsewhere = max((len(words & self._clause_words(c)) for c in self._clauses() if c not in clauses), default=0)
        if elsewhere > best and not EXPLICIT_ADD.search("".join(items)):
            return None  # "rename the lab to lab writeup, due friday" doesn't add a lab writeup
        if len(items) < 2 or not best or fits.count(best) > 1:
            return "".join(items)
        own = fits.index(best)
        if not find_date_phrases(items[own]) and SAYS_WHEN.search(items[own]):
            return None
        dated = [item for item in items[own:] if find_date_phrases(item)]  # "a math quiz and a history essay due friday"
        if dated:
            return dated[0]
        shared = find_date_matches(items[0])  # "for friday, add a math quiz and a history essay"
        if shared and re.fullmatch(r"\W*(?:(?:for|by|on|due)\s+)?", items[0][:shared[0].start()].lower()):
            return items[0]
        return None if any(find_date_phrases(item) for item in items) else "".join(items)

    def _due_to_add(self, name, class_name, model_text):
        """The due date for a new assignment, or None if the user didn't give one that's understood."""
        said = self._part_to_add(name, class_name)
        if said is None:
            return None
        return self._pick_date([m.group(0) for m in self._dates_said(said)], model_text, said)

    @staticmethod
    def _dates_said(said):
        """The dates in a message, without ones it rules out ("not friday")."""
        return [m for m in find_date_matches(said) if not NEGATED_DATE.search(said[:m.start()].lower())]

    def _pick_date(self, phrases, model_text, said):
        """
        Resolves the model's date text to one of the date phrases the user said. If there's just one, or the
        model shortened one ("friday" when the user said "next friday"), the user's own phrase wins.
        """
        today = self.today_provider()
        model_text = (model_text or "").strip().lower()
        containing = [p for p in phrases if model_text and model_text in p.lower()]
        if len(phrases) == 1:
            text = phrases[0]  # Only one date in the message, so that's the one they meant
            if model_text and model_text in said.lower() and not containing and text.lower() not in model_text \
                    and not parse_date(model_text, today=today):
                text = None  # Unless the model points at other words that aren't understood ("christmas")
        elif any(re.search(rf"{re.escape(a)},? or (?:\w+ )?{re.escape(b)}", said) for a, b in zip(phrases, phrases[1:])):
            text = None  # "friday or saturday"
        elif len(containing) == 1:
            text = containing[0]
        elif phrases:
            day = parse_date(model_text, today=today)
            text = model_text if day and day in [parse_date(p, today=today) for p in phrases] else None
        else:
            # Dates in the message that were left out ("not friday") aren't ones to use
            text = model_text if not find_date_phrases(said) and self._date_was_said(model_text, said) else None
        parsed = parse_date(text, today=today)
        return datetime.combine(parsed, DUE_TIME) if parsed else None

    @staticmethod
    def _date_was_said(model_text, said):
        """
        Whether a date the model gave is in the message in a form find_date_phrases doesn't know, such as a typo
        ("firday") or "10-12". Models also fill in a date when the user gave none, and that must not be saved.
        """
        if re.fullmatch(r"\d{1,2}/10", model_text) and model_text in said:
            return False  # The user's difficulty rating ("8/10"), not August 10
        said_words = re.findall(r"[a-z]+|\d+", said.lower())
        if re.fullmatch(r"[\d/.-]+", model_text):
            return bool(re.search(r"(?<!\d)" + r"\s*[/.-]\s*".join(re.findall(r"\d+", model_text)) + r"(?!\d)", said))

        def was_said(word):
            if word in MONTHS and word in said_words:
                return False  # Spelled right but not found as a date ("problem set 3, may be late")
            if word in said_words or word in ("next", "this", "on", "the", "of", "due", "by"):
                return True
            if word in WEEKDAYS and any(WEEKDAY_ALIASES.get(w) == WEEKDAYS.index(word) for w in said_words if w not in ("sat", "sun")):
                return True
            if word == "tomorrow" and {"tmrw", "tmr", "tmw"} & set(said_words):
                return True
            # Shorter words are too easily mistaken for others ("match" for "march")
            return (word in WEEKDAYS or word == "tomorrow" or word in MONTHS and len(word) > 5) \
                and bool(difflib.get_close_matches(word, said_words, n=1, cutoff=0.8))
        words = re.findall(r"[a-z]+|\d+", model_text)
        names_a_day = any(w in WEEKDAYS or w in WEEKDAY_ALIASES or w in MONTHS or w == "tomorrow" for w in words)
        return names_a_day and all(was_said(w) for w in words)

    def _new_due_date(self, assignment, model_text):
        """The date the user wants this assignment moved to, or None if that isn't clear."""
        clauses = self._request_clauses("reschedule")
        said = "".join(c.raw for c in clauses)
        # In "push the lab a week and the essay to friday", each date is for one of them
        own = "".join(c.raw for c in clauses if not self._names_another(c, assignment))
        if find_date_phrases(own) or OFFSET.search(own):
            said = own
        elif own != said and not self._is_only_listed(assignment, clauses):
            return None  # "push the lab to friday and the essay to christmas"
        current = assignment.get('due_date') if isinstance(assignment.get('due_date'), datetime) else None
        moving = bool(ACTION_WORDS["reschedule"].search(said))
        new, old = [], []
        for match in self._dates_said(said):
            before = said[:match.start()]
            is_old = CURRENT_DATE.search(before) or said[match.end():].startswith("'s") \
                or moving and DUE_BEFORE.search(before) and not NEW_DUE.search(before)
            (old if is_old else new).append(match.group(0))
        if new:
            return self._pick_date(new, model_text, said)
        offsets = OFFSET.findall(said)
        if offsets:
            amount = amount_of(offsets[0][0]) if offsets[0][0] != "another" else 1
            earlier = bool(EARLIER.search(said))
            if len(offsets) > 1 or not amount or offsets[0][1] == "month" or not current:
                return None
            if not earlier and (UNCLEAR_DIRECTION.search(said) or not LATER.search(said)):
                return None
            # "the essay due friday" when it isn't: they may be thinking of another date or assignment
            if any(parse_date(p, today=self.today_provider()) != current.date() for p in old):
                return None
            days = amount * (7 if offsets[0][1] == "week" else 1)
            try:
                return current + timedelta(days=-days if earlier else days)
            except OverflowError:
                return None
        return None if old else self._pick_date([], model_text, said)

    def _is_only_listed(self, assignment, clauses):
        """
        Whether a date given for other assignments is also for this one: nothing else is said about it ("the lab to
        friday and the essay too"), or that part also says "it" ("the essay isn't done so move it to friday with the lab").
        """
        mine = self._words_for(assignment)
        known = set().union(LIST_WORDS, *(self._words_for(a) for a in self.assignment_manager.get_assignments()))
        mentions = [c for c in self._clauses() if mine & self._clause_words(c)]
        if not mentions or any(REFERS_BACK.search(c.text) for c in clauses if self._names_another(c, assignment)
                               and (find_date_phrases(c.text) or OFFSET.search(c.text))):
            return True
        words = [word.strip("'") for word in re.findall(r"[\w']+", mentions[-1].text)]
        index = self.assignment_manager.get_assignments().index(assignment)
        last = max((i for i, word in enumerate(words) if word == f"name_{index}_" or word.removesuffix("'s") in mine
                    or word.startswith("name_") and mine & self._clause_words(mentions[-1])), default=-1)
        return mentions[-1] in clauses and all(w in known or re.fullmatch(r"name_\d+_", w) for w in words[last + 1:])

    # --- Tools ---
    def build(self):
        """Returns the LangChain tools. All are return_direct so a request needs only one model call."""

        @tool(return_direct=True, parse_docstring=True)
        def list_assignments(only_incomplete: bool = True) -> str:
            """List the user's assignments, soonest due first.

            Args:
                only_incomplete: Only show assignments that are not done yet.
            """
            assignments = [a for a in self.assignment_manager.get_assignments()
                           if not (only_incomplete and a.get('completed'))]
            # Narrow the list by what the user asked about, read from their own words
            assignments, scope = self._filter_by_user_words(assignments)
            if not assignments:
                if scope:
                    return f"Nothing {scope}!"
                return "Nothing left to do!" if only_incomplete else "You don't have any assignments yet."
            assignments.sort(key=lambda a: a['due_date'] if isinstance(a.get('due_date'), datetime) else datetime.max)
            header = "Here's what you have:" if only_incomplete else "All of your assignments:"
            lines = [f"Here's what you have {scope}:" if scope else header]
            for a in assignments:
                status = " (done)" if a.get('completed') else ""
                lines.append(f"- {a['name']} ({a.get('class', 'N/A')}) - due {_format_due(a.get('due_date'))}, "
                             f"{a.get('priority', 'N/A')} priority{status}")
            return "\n".join(lines)

        @tool(return_direct=True, parse_docstring=True)
        def add_assignment(name: str, class_name: str, due_date: str,
                           priority: str = "Medium", difficulty: int = 5) -> str:
            """Add a new assignment. Use this whenever the user mentions an assignment they have, got, or need to do
            that isn't in their list yet, e.g. "I have a quiz due friday".

            Args:
                name: Assignment name.
                class_name: The class or project it belongs to.
                due_date: The due date exactly as the user said it, e.g. "friday", "next monday", "oct 10".
                priority: One of Low, Medium, High, Urgent.
                difficulty: How hard it is, from 1 to 10.
            """
            refusal = self._refuse_change()
            if refusal:
                return refusal
            if ACTION_WORDS["reschedule"].search(self.user_message) and not EXPLICIT_ADD.search(self.user_message):
                # The model sometimes adds what the user asked to move ("push my essay to monday" -> a new "essay").
                # If the name fits exactly one existing assignment and the message has one date, move that instead.
                dates = find_date_phrases(self.user_message)
                if len(dates) == 1 or not dates and OFFSET.search(self.user_message):
                    assignment, error = self.find_assignment(name, "reschedule")
                    if not error:
                        return self._reschedule(assignment['name'], dates[0] if dates else "")
                return ("Did you want to move an existing assignment? Try something like 'move the essay to friday', "
                        "or say 'add' if it's a new one.")
            if not self._asked_for("add"):
                return "Did you want me to add a new assignment? If so, say something like 'add a math quiz due friday'."
            # One that's already done doesn't count: "add a math quiz due friday" after last month's math quiz
            existing = [a for a in self._existing_assignments_named(name) if not a.get('completed')]
            if existing:
                return (f"You already have '{existing[0]['name']}' (due {_format_due(existing[0].get('due_date'))}). "
                        f"Did you want to move it instead? Try 'move {existing[0]['name']} to friday'.")
            if not ACTION_WORDS["priority"].search(self.user_message):
                priority = "Medium"  # The model sometimes invents a priority the user never mentioned
            difficulty = _usable_difficulty(difficulty) if DIFFICULTY_WORDS.search(self.user_message) else 5
            due = self._due_to_add(name, class_name, due_date)
            if not due:
                return NO_DATE
            priority = priority.capitalize() if priority and priority.capitalize() in ALLOWED_PRIORITIES else "Medium"
            ok, result = self.assignment_manager.add_assignment({
                'name': name, 'class': class_name or "General", 'due_date': due,
                'priority': priority, 'difficulty': difficulty,
            })
            if not ok:
                return result
            self.data_changed = True
            return f"Added '{name}' ({class_name or 'General'}), due {_format_due(due)}, {priority} priority."

        @tool(return_direct=True, parse_docstring=True)
        def mark_complete(assignment_name: str) -> str:
            """Mark an assignment as done, when the user says they finished it.

            Args:
                assignment_name: Name of the assignment.
            """
            return self._set_completion(assignment_name)

        @tool(return_direct=True, parse_docstring=True)
        def mark_incomplete(assignment_name: str) -> str:
            """Mark an assignment as NOT done, when the user says it isn't finished yet or wants to undo marking it done.

            Args:
                assignment_name: Name of the assignment.
            """
            return self._set_completion(assignment_name)

        @tool(return_direct=True, parse_docstring=True)
        def reschedule(assignment_name: str, new_due_date: str) -> str:
            """Change an assignment's due date.

            Args:
                assignment_name: Name of the assignment.
                new_due_date: The new date exactly as the user said it, e.g. "friday", "next monday", "oct 10".
            """
            return self._reschedule(assignment_name, new_due_date)

        @tool(return_direct=True, parse_docstring=True)
        def set_priority(assignment_name: str, priority: str) -> str:
            """Change an assignment's priority.

            Args:
                assignment_name: Name of the assignment.
                priority: One of Low, Medium, High, Urgent.
            """
            return self._set_priority(assignment_name, priority)

        @tool(return_direct=True, parse_docstring=True)
        def rename_assignment(assignment_name: str, new_name: str) -> str:
            """Rename an assignment.

            Args:
                assignment_name: Current name of the assignment.
                new_name: The new name, exactly as the user said it.
            """
            refusal = self._refuse_change()
            if refusal:
                return refusal
            if not self._asked_for("rename"):
                return self._clarify(assignment_name)
            assignment, error = self.find_assignment(assignment_name, "rename")
            if error:
                return error
            new_name = self._users_wording(new_name, RENAME_TARGET)
            if not new_name:
                return f"What should I rename '{assignment['name']}' to?"
            existing = [a for a in self._existing_assignments_named(new_name) if a is not assignment]
            if existing:
                return f"You already have an assignment called '{existing[0]['name']}'."
            old_name = assignment['name']  # The update changes the assignment in place
            ok, message = self.assignment_manager.update_assignment({'id': assignment['id'], 'name': new_name})
            if not ok:
                return message
            self.data_changed = True
            return f"Renamed '{old_name}' to '{new_name}'."

        @tool(return_direct=True, parse_docstring=True)
        def change_class(assignment_name: str, new_class: str) -> str:
            """Change which class (subject) an assignment belongs to.

            Args:
                assignment_name: Name of the assignment.
                new_class: The new class, exactly as the user said it.
            """
            refusal = self._refuse_change()
            if refusal:
                return refusal
            if not self._asked_for("change_class"):
                return self._clarify(assignment_name)
            assignment, error = self.find_assignment(assignment_name, "change_class")
            if error:
                return error
            new_class = self._users_wording(new_class, CLASS_TARGET)
            if not new_class:
                return f"Which class should '{assignment['name']}' be in?"
            ok, message = self.assignment_manager.update_assignment({'id': assignment['id'], 'class': new_class})
            if not ok:
                return message
            self.data_changed = True
            return f"Moved '{assignment['name']}' to the {new_class} class."

        @tool(return_direct=True, parse_docstring=True)
        def delete_assignment(assignment_name: str) -> str:
            """Delete an assignment. The user is asked to confirm first.

            Args:
                assignment_name: Name of the assignment.
            """
            refusal = self._refuse_change()
            if refusal:
                return refusal
            if not self._asked_for("delete"):
                return self._clarify(assignment_name)
            assignment, error = self.find_assignment(assignment_name)
            if error:
                return error
            # Deleting can't be undone, so it only happens after a "yes" in the next message (see confirm_pending)
            if assignment['id'] not in [a['id'] for a in self.pending_deletes]:
                self.pending_deletes.append(dict(assignment))  # A copy, to notice edits made before the "yes"
            return self._confirm_question([assignment])

        @tool(return_direct=True)
        def get_study_plan() -> str:
            """Suggest what to work on and how to split the time, plus any workload warnings."""
            active = [a for a in self.assignment_manager.get_assignments() if not a.get('completed')]
            if not active:
                return "You're all caught up, nothing to plan!"
            parts = self.study_tips_generator.get_workload_warning(active)
            parts += self.study_tips_generator.generate_schedule_suggestion(active)
            return "\n".join(parts)

        @tool(return_direct=True)
        def get_study_tips() -> str:
            """Give study tips for the user's most pressing assignment."""
            active = [a for a in self.assignment_manager.get_assignments() if not a.get('completed')]
            if not active:
                return "You're all caught up, enjoy the free time!"
            focus = self.study_tips_generator.most_pressing(active)
            tips = self.study_tips_generator.get_enhanced_study_tips(active, focus)
            return f"Tips for '{focus['name']}':\n" + "\n".join(f"- {t}" for t in tips[:5])

        return [list_assignments, add_assignment, mark_complete, mark_incomplete, reschedule, set_priority,
                rename_assignment, change_class, delete_assignment, get_study_plan, get_study_tips]

    def _users_wording(self, model_value, pattern):
        """The model's value if the user actually said it, otherwise what the user's message says, or "" if nothing."""
        value = (model_value or "").strip().strip("'\"")
        match = pattern.search(self.user_message)
        said = next(group for group in match.groups() if group).strip().strip("'\".!?") if match else ""
        if value and value.lower() in self.user_message.lower():
            return self._complete_wording(value, said)
        return said

    @staticmethod
    def _complete_wording(value, said):
        """The whole name the user said if the model kept only part of it ("final" of "final essay")."""
        before, found, after = said.lower().partition(value.lower())
        if not found:
            return value
        # What surrounds the name in "... to be X", "... to X please" or "... to X and mark it done" isn't part of it
        starts = not before.strip(" '\"") or re.search(r"\b(to|as|be|the|my)\s+['\"]?$", before)
        ends = not after.strip(" '\"") or CLAUSE_BREAK.match(after.strip(" '\"")) or re.match(r"['\"]?\s+(please|then|instead|now|by|due)\b", after)
        if starts and ends:
            return value
        return CLAUSE_BREAK.split(said)[0].strip()

    def _confirm_question(self, assignments):
        def same(a, b):
            return _name_of(a) == _name_of(b) and _format_due(a.get('due_date')) == _format_due(b.get('due_date'))
        everything = self.assignment_manager.get_assignments()
        return " ".join(f"Delete '{a['name']}'{' for ' + str(a.get('class') or 'no class') if sum(same(a, b) for b in everything) > 1 else ''}"
                        f" (due {_format_due(a.get('due_date'))})?" for a in assignments) \
            + " Reply 'yes' to confirm."

    def confirm_pending(self, message):
        """
        Handles the reply to a pending delete. Any reply clears it: a clear "yes" deletes, a "no" cancels, and
        anything else ("no, mark it done instead") cancels silently so the message can be handled normally.

        Returns:
            tuple | None: (reply, data_changed), or None if there was nothing to confirm or the reply wasn't yes/no.
        """
        if not self.pending_deletes:
            return None
        message = plain_apostrophes(message)
        pending, self.pending_deletes = self.pending_deletes, []
        if CONFIRM_YES.fullmatch(message):
            changed, deleted = self.assignment_manager.delete_if_unchanged(pending)
            if changed:
                current = [self.assignment_manager.get_assignment_by_id(a['id']) for a in pending]
                self.pending_deletes = [dict(a) for a in current if a]
                return "That changed since I asked. " + self._confirm_question(self.pending_deletes), False
            if not deleted:
                return "I couldn't delete that; it may already be gone.", False
            return "Deleted " + " and ".join(f"'{n}'" for n in deleted) + ".", True
        if CONFIRM_NO.fullmatch(message) and not asks_for_something_else(message):
            return "Okay, I won't delete it.", False
        return None

    def _reschedule(self, assignment_name, new_due_date):
        refusal = self._refuse_change()
        if refusal:
            return refusal
        if not self._asked_for("reschedule"):
            return self._clarify(assignment_name)
        assignment, error = self.find_assignment(assignment_name, "reschedule")
        if error:
            return error
        due = self._new_due_date(assignment, new_due_date)
        if not due:
            return NO_DATE
        ok, message = self.assignment_manager.update_assignment({'id': assignment['id'], 'due_date': due})
        if not ok:
            return message
        self.data_changed = True
        return f"Moved '{assignment['name']}' to {_format_due(due)}."

    def _set_priority(self, assignment_name, priority):
        refusal = self._refuse_change()
        if refusal:
            return refusal
        if not self._asked_for("priority"):
            return self._clarify(assignment_name)
        assignment, error = self.find_assignment(assignment_name)
        if error:
            return error
        priority = (priority or "").capitalize()
        if priority not in ALLOWED_PRIORITIES:
            return f"Priority must be one of: {', '.join(ALLOWED_PRIORITIES)}."
        ok, message = self.assignment_manager.update_assignment({'id': assignment['id'], 'priority': priority})
        if not ok:
            return message
        self.data_changed = True
        return f"Set '{assignment['name']}' to {priority} priority."

    def _set_completion(self, assignment_name):
        refusal = self._refuse_change()
        if refusal:
            return refusal
        assignment, error = self.find_assignment(assignment_name, "complete")
        if error:
            return error
        # The model sometimes picks the opposite tool ("unmark X" -> mark done); follow the user's words instead
        said = self._said_status(assignment)
        if not said:
            return self._clarify(assignment_name)
        completed = said == DONE
        state = 'done' if completed else 'not done'
        if bool(assignment.get('completed')) == completed:
            return f"'{assignment['name']}' is already marked as {state}."
        ok, message = self.assignment_manager.set_completion(assignment['id'], completed)
        if not ok:
            return message
        self.data_changed = True
        shared = sum(_name_of(a) == _name_of(assignment) for a in self.assignment_manager.get_assignments()) > 1
        which = f" for {assignment.get('class') or 'no class'} (due {_format_due(assignment.get('due_date'))})" if shared else ""
        return f"Marked '{assignment['name']}'{which} as {state}."
