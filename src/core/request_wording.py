"""Reads what the user's message says, so a change is only made when their own words ask for it.

A message is split into clauses ("I finished the lab" / "but not the essay"), and each one is judged on its own.
Anything unclear is reported as unclear, so the assistant asks instead of guessing.
"""

import re
from dataclasses import dataclass

DONE, NOT_DONE, UNCLEAR = "done", "not done", "unclear"

_APOSTROPHES = re.compile("[\u2018\u2019\u02bc\u00b4`\uff07]")


def plain_apostrophes(text):
    """Phones and word processors type curly apostrophes ("didn\u2019t"); everything here looks for straight ones."""
    return _APOSTROPHES.sub("'", text or "")


_GREETING = (r"(?:(?:hey|hi|hello|ok|okay|so|wait|um|uh|well|btw|oh|hmm|oops|actually|also|and|then|but|or|yes|yeah|yep"
             r"|now|just|please|pls|sorry)\b[\s,:]*)*")
_POLITE = r"(?:(?:can|could|would|will) you\b[\s,]*(?:please\b\s*|just\b\s*|go ahead and\b\s*)*)?"

# Negations, also without the apostrophe ("didnt")
NEGATION = (r"\b(?:\w+n't|(?:is|are|was|were|did|do|does|have|has|had|wo|ca|could|would|should|ai|must|need)nt"
            r"|cannot|not|never|neither|nor|without|unable|no need|no longer|nowhere near)\b")
# Negative words that don't say anything is unfinished
_IDIOMS = re.compile(r"\b(?:(?:can|could)(?:'?t|n'?t|not) believe|(?:don't|dont|do not) (?:worry|mind)|not (?:gonna|going to) lie"
                     r"|not to brag|not only|not bad|(?:don't|dont|do not) forget to(?= (?:mark|move|push|add|check))"
                     r"|if (?:you (?:can|could|would|like|want|(?:don't|dont|do not) mind)|possible|that's ok(?:ay)?|it's ok(?:ay)?)"
                     r"|in case i forget|when(?:ever)? you (?:can|get (?:a|the) chance|have (?:a )?(?:time|sec\w*|minute|moment)))\b")

# Yes/no and wh- questions ("is X done?", "when is X due?") ask about data, so they never change it.
# Polite requests ("can you move X to friday?") don't start this way and still work. People also leave out "I"
# ("have a math quiz due friday", "was assigned an essay", "did the essay, mark it done"), which isn't a question.
_SUBJECT = r"(?:i|you|we|they|he|she|it|the|my|this|that|these|those|any|all|both|everyone|name_\d+_)"
_HAVE_QUESTION = rf"(?:have|has)\b(?= {_SUBJECT}\b|[^,;.]*(?:\?|\bbeen\b))"
_DID_QUESTION = (r"did\b(?! (?!(?:i|you|we|they|he|she)\b)[^,;.?!]{1,60}(?:[,;.!]|\band\b|\bso\b)"
                 r"[\s,]*(?:(?:so|and|please|pls|now|can you)\s+)*(?:mark|check off|set)\b)")
_WAS_QUESTION = r"(?:was|were)\b(?! (?:just |also )?(?:assigned|given)\b)"
QUESTION = re.compile(
    rf"^\s*(?:(?:is|are|does|do|when|what|which|where|why|how|should|who)\b|{_HAVE_QUESTION}|{_DID_QUESTION}|{_WAS_QUESTION}"
    rf"|{_GREETING}(?:(?:is|are|does|should|am|what|which|where|why|how|who)\b(?! (?:not|finish|complet|submit))|{_DID_QUESTION}|{_WAS_QUESTION}"
    rf"|when (?:is|are|was|were|do|did)\b|(?:do|have|has|had) (?:i|you|we)\b"
    rf"|(?:is|are|was|were|did|do|does|have|has)n'?t (?:i|you|we|it|he|she|they|the|my|that|this|name_\d+_)\b))",
    re.IGNORECASE)
# Requests to see the list rather than change it ("show me what's due friday")
LISTING_REQUEST = re.compile(
    rf"^\s*{_GREETING}{_POLITE}(?:(?:i want to|i'd like to|i need to|let me)\s+)?"
    r"(?:show|list|see(?! if you)|view|display|tell me|give me(?! (?:until|till?|more|an? ext|another))|any|anything)\b",
    re.IGNORECASE)
# How a later part of a listing request asks for a change ("show me my list and mark the essay done")
_COMMAND_START = re.compile(
    rf"^\s*{_GREETING}{_POLITE}(?:i(?:'ve| have)? (?:just |finally )?finished|mark|move|push|reschedul|delay|postpone|extend|bump"
    r"|shift|add|create|renam|delet|remov|change|make|set|finish|complet)", re.IGNORECASE)

# Forms of finishing, tolerating common typos ("finshed", "complted", "sumbitted") but not "complicated" or "completely"
_COMPL = r"(?!compl(?:ic|ex|im|em|ain|ian|etely|etion))compl"
_FINISHED = rf"(?:done|fini?sh\w*[dt]|{_COMPL}\w*t\w*d|su[bm]{{2}}it\w*d|turned in|handed in|wrapped up|checked off)"
_FINISHING = rf"(?:fini?shing|{_COMPL}\w*ting|su[bm]{{2}}it\w*ing)"
_COMPLETE = rf"{_COMPL}\w*te?s?"
_FINISH = rf"(?:fini?sh(?:es)?|{_COMPLETE}|su[bm]{{2}}its?|turn in|hand in|wrap up|check off)"
_ANY_FINISH = rf"\b(?:{_FINISHED}|{_FINISHING}|{_FINISH})\b"
_finished = re.compile(rf"\b{_FINISHED}\b")
_any_finish = re.compile(_ANY_FINISH)

_THING = r"(?:the|my|it|this|that|a|an|name_\d+_)"
_PERSON = r"(?:i|i'm|i've|we|we've|he|she|they|you)"

# "if I finish the essay", "when it's done", "before I finish it" say nothing about now
_CONDITIONAL = re.compile(rf"\b(?:if|when|once|after|before|until|till|unless|whether|as soon as|by the time)\s+"
                          rf"(?:{_PERSON}|it's|{_THING})\b(?:(?!\bi\b).)*{_ANY_FINISH}")
_UNSURE = re.compile(r"\b(?:maybe|perhaps|probably|unsure|not (?:\w+ )?sure|(?:don't|dont|do not|can't|cant|cannot) (?:know|remember|recall)"
                     r"|(?:would|could)(?: have|'ve)|doubt\w*|dream\w*"
                     rf"|wonder\w*|pretend\w*|imagine|wish|hopefully|i thought)\b.*{_ANY_FINISH}")
_SOMEONE_ELSE = re.compile(r"\b(?:he|she|they|nobody|no one|everyone|everybody|friends?|classmates?|brother|sister|roommate|partner)"
                           rf"(?:'s|'ve| has| have)? (?:already |just |finally )?{_FINISHED}\b")
_PARTLY = re.compile(r"\d/\d (?:of|done)\b|\bdone for (?:now|today|tonight|the (?:day|night))\b"
                     rf"|{_ANY_FINISH}(?: \S+){{0,4}}? (?:half|part|parts|most|some|bit|portion|sections?|pages?|paragraphs?|outline"
                     r"|intro|introduction|draft|notes|prompt|instructions|rubric)(?: \S+)? (?:of|for|to|on)\b"
                     rf"|\b{_FINISHED} (?:research|outlin|plann|draft|brainstorm)ing\b")
_PERCENT = re.compile(rf"{_ANY_FINISH} (?:(?:about|around|like|only|just|maybe|roughly|up to) )*(?!100\b)\d+(?:\.\d+)?\s*(?:%|percent\b)")
# "two paragraphs of the essay": whatever comes before "of" is only part of it (see _only_part)
_PART_OF = re.compile(rf"{_ANY_FINISH} ((?:\S+ ){{1,5}}?)of {_THING}(?!\w)")
_SMALL_WORDS = {"the", "a", "an", "my", "one", "with", "up", "also", "just", "already", "in", "now", "of", "and", "to", "for"}
_WHOLE_WORDS = {"all", "every", "both", "rest", "remainder", "last", "whole", "100", "it", "this", "that"}
# "have the essay done by friday" is a plan or an instruction, unlike "have finished the essay"
_HAVE_DONE = re.compile(rf"^\s*{_GREETING}have (?!(?:\w+ )?{_FINISHED}\b).*\b{_FINISHED}\b")
_NEEDS = re.compile(r"\b(?:needs?|wants?|have|get)\b")
_NO_VERB_DONE = re.compile(rf"\s*(?:(?!(?:i|i'm|i've|is|are|was|were|it's|mark|got|{_FINISHED})\b)[\w#-]+ )+{_FINISHED}\b")
_LATER = re.compile(rf"\b(?:{_FINISHED}|{_COMPLETE})\s+(?:by )?(?:tomorrow(?!')|later|soon)\b")
# "don't mark it done", "don't undo that"
_NEGATED_MARK = re.compile(rf"{NEGATION}(?: \w+){{0,2}} (?:mark\w*|check off|undo|unmark|reopen)\b|\b(?:don't|dont|do not) (?:have|need) to\b")
# Plain statements that it's unfinished, or should no longer count as finished
_UNFINISHED = re.compile(
    rf"{NEGATION}.*{_ANY_FINISH}|{NEGATION}(?: (?!want)\w+){{0,3}} (?:do|start\w*)\b|\bnothing {_FINISHED}\b|{_ANY_FINISH} (?:neither|none|nothing)\b"
    r"|\bstill (?:need|have|has|got|gotta|working|doing|in progress)\b"
    r"|\b(?:undo|unmark|incomplete|unfinished|uncompleted|reopen|not (?:yet|quite|really|entirely|fully))\b"
    rf"|\b(?:almost|nearly|half|halfway|mostly|partly|partially|barely|hardly|just about|practically|close to|far from|quarters?)"
    rf"(?: \w+){{0,3}} {_ANY_FINISH}|(?<![\d.])\d{{1,2}}\s*(?:%|percent\b).*{_ANY_FINISH}")
# "I still need feedback on it", "I still have to print it" don't say whether it's finished
_STILL_SOMETHING = re.compile(rf"\bstill (?:need|have|has|got|gotta)\b(?!.*(?:{_ANY_FINISH}|\b(?:do|start\w*|work\w*|writ\w*|typ\w*)\b))")
# It's something to do, so it isn't done
_TO_DO = (r"(?:(?:needs?|have|has|got|want|going|plan\w*|hop\w+|try\w*|about|yet|fail(?:ed|s)?|forgot|supposed) to"
          r"|gotta|gonna|must|should|will|\w+'ll|might)")
_PLANNED = re.compile(
    rf"\b{_TO_DO}(?: \w+){{0,3}}? (?:{_FINISH}|do)\b"
    rf"|\b{_TO_DO}(?: (?:also|still|really|probably|hopefully))* (?:be|get|have)\b.*{_ANY_FINISH}"
    rf"|\bto be {_FINISHED}\b|\b(?:needs?|wants?) {_THING} .*\b{_FINISHED}\b|\bget(?:ting)?\b.*\b{_FINISHED}\b"
    rf"|\b(?:i'm|am|still|is|are|needs?)(?: \w+)? {_FINISHING}\b")
# "mark it done", "change the essay to complete"
_MARK_AS_DONE = re.compile(
    rf"\bmark\w*\b(?:(?!\bto\b).)*\b(?:{_FINISHED}|{_COMPLETE})\b|\bcheck off\b"
    rf"|\b(?:mark\w*|set|chang\w*|switch\w*|list|put|count)\b.*\b(?:as|to) (?:{_FINISHED}|{_COMPLETE})\b(?! {_THING}\b)")
_MANAGED = re.compile(rf"\b(?:did|managed to|able to|got around to)(?: \w+ly| just)? {_FINISH}\b")
_IS_COMPLETE = re.compile(rf"(?<!\bto )(?<!\bi )(?<!\bme )(?<!\byou )\b{_COMPLETE}\b(?! {_THING}\b)")
# "finish hw #1" on its own is a short way of asking to mark it done, unless it says when it will be finished
_BARE_FINISH = re.compile(rf"^\s*{_GREETING}{_POLITE}(?:{_FINISH})\b")
_BARE_FINISHED = re.compile(rf"^\s*{_GREETING}(?:{_FINISH}|{_FINISHED})\b")
_WHEN = re.compile(r"(?<!due )(?<!for )(?<!from )\b(?:today|tonight|tomorrow|later|soon|this week(?:end)?|next week|by|on (?:mon|tue|wed|thu|fri|sat|sun)\w*"
                   r"|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b(?!'s)")
_TAKEN_BACK = re.compile(r"\s*(?:jk|just kidding|i wish|never ?mind|or not|nope|no|almost|nearly)\s*[.!]*\s*")

# A condition on the whole request ("if I can't finish, move it to friday"), but not "tell me if ..."
_WHETHER = re.compile(r"\b(?:(?:tell|show|remind) me|let me know|see|check|ask|wonder\w*|sure|know|remember) if\b")
_CONDITION = re.compile(rf"\b(?:if|unless|in case|as soon as(?! possible)|as long as|depending on"
                        rf"|(?:provided|assuming) (?:that|{_PERSON}|{_THING}))\b|^\s*{_GREETING}once (?:{_PERSON}|{_THING})\b")
# Asking to mark something done is also for later with these ("when I get home", "tomorrow, ...")
_NOT_NOW = re.compile(rf"^\s*{_GREETING}(?:after|when|whenever|until|till) (?:{_PERSON}|{_THING})(?!\w)")
_LATER_DAY = re.compile(rf"^\s*{_GREETING}(?:tomorrow|tonight|later|next week"
                        r"|(?:on|by|next|this) (?:mon|tues|wednes|thurs|fri|satur|sun)day)\b(?!'s)")
_WAITS = re.compile(r"\b(?:when|whenever|once|after(?! all\b)|until|till) \w")
_MARK_REQUEST = re.compile(r"\b(?:mark|unmark|undo|reopen|check off|set|change|switch|list|put|count)\b")
_MAYBE = r"(?:\b(?:might|maybe|perhaps|thinking (?:of|about)|considering|wish i could|there's no|there is no)\b)"

# Where a message may switch from one assignment to another ("I finished X but still need to do Y").
# A comma inside a date ("December 25, 2027", "Monday, October 5") isn't one of them.
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
_EXCEPT = rf"(?:not (?:{_THING})|except|excluding|instead of|rather than|besides|apart from|other than|unlike|minus)\b"
_BREAK = re.compile(
    rf",(?!\s*(?:20\d\d\b|{_MONTH}[a-z]*\.? \d))(?=\s|$)|[;.!?\u2026]+(?=\s|$)|\u2014|\s[-\u2013]+(?=\s)|\n"
    rf"|\b(?:but|and|while|though|although|however|because|cuz|cause|since|then|plus|so(?! far))\b|(?<=\s)(?={_EXCEPT})")
_LIST_BREAK = re.compile(r"\s*(?:,|and|plus)?\s*")
_TAG_QUESTION = re.compile(r",?\s*\b(?:right|correct|yeah|no|isn't it|didn't i|haven't i|don't i)\s*\?")


@dataclass
class Clause:
    text: str  # Lower case, without what ended it
    raw: str  # With what ended it, so joining the clauses gives back the whole message
    status: str | None = None  # DONE, NOT_DONE, UNCLEAR, or None if it says nothing about being done


def completion_status(said):
    """Whether one clause says something is done: DONE, NOT_DONE, UNCLEAR, or None if it isn't about that."""
    said = " ".join(_IDIOMS.sub(" ", said).split())
    said = _STILL_SOMETHING.sub(" ", said)
    about_finishing = _any_finish.search(said)
    if about_finishing and (QUESTION.match(said) or any(p.search(said) for p in (
            _CONDITIONAL, _UNSURE, _SOMEONE_ELSE, _PARTLY, _LATER))) or _NEGATED_MARK.search(said):
        return UNCLEAR
    if _UNFINISHED.search(said):
        return NOT_DONE
    if _PERCENT.search(said) or _HAVE_DONE.match(said):
        return UNCLEAR
    if _MARK_AS_DONE.search(said):
        return DONE
    if _PLANNED.search(said):
        return NOT_DONE
    if not about_finishing:
        return None
    if _finished.search(said) or _MANAGED.search(said):
        return DONE
    if _BARE_FINISH.match(said):
        return UNCLEAR if _WHEN.search(said) else DONE
    return DONE if _IS_COMPLETE.search(said) else UNCLEAR


def has_condition(said):
    """Whether a clause makes the request depend on something ("if mom says ok"), so it isn't for now."""
    return bool(_CONDITION.search(_WHETHER.sub(" ", _IDIOMS.sub(" ", said))))


def _only_part(said, listed_words):
    """True for "I finished two paragraphs of the essay", but not "all of the essay" or "Lord of the Flies"."""
    match = _PART_OF.search(said)
    words = set(re.findall(r"\w+", match.group(1))) if match else set()
    return bool(words) and not words & _WHOLE_WORDS and not any(
        w in listed_words and w not in _SMALL_WORDS or w.startswith("name_") for w in words)


def asks_for_something_else(reply):
    """Whether a "no" also asks for something ("no, mark it done instead"), so that isn't dropped."""
    parts = [part for part in _BREAK.split(plain_apostrophes(reply).lower()) if part.strip()]
    # After "don't" or "cancel", the rest of that part is what not to do
    parts[0] = re.sub(r"^\s*(?:(?:no|nope|nah|n|wait|never ?mind)\b\s*)+|^.*", "", parts[0], count=1)
    return any(_COMMAND_START.match(part) or QUESTION.match(part) or LISTING_REQUEST.match(part)
               or completion_status(part) == DONE for part in parts if part.strip())


def is_explicitly_unfinished(said):
    """True for "it's not done" or "I still need to do it", but not for a plan ("I'll submit it tomorrow")."""
    return bool(_UNFINISHED.search(_IDIOMS.sub(" ", said)))


def takes_it_back(said):
    """True for a clause like "just kidding" or "never mind"."""
    return bool(_TAKEN_BACK.fullmatch(said))


def read_clauses(message, listed_words):
    """
    Splits a message into clauses and works out what each says about being done.

    Args:
        message: What the user said, with assignment names replaced (see AssistantTools).
        listed_words: Words that can appear in a clause that only lists an assignment ("... and the essay").
    """
    message = _TAG_QUESTION.sub("?", message.lower())
    clauses, breaks, start = [], [], 0
    for match in [*_BREAK.finditer(message), None]:
        text = message[start:match.start() if match else None]
        end = match.end() if match else len(message)
        if text.strip() or not clauses:
            clauses.append(Clause(text, message[start:end]))
            breaks.append(match.group(0) if match else "")
        else:
            clauses[-1].raw += message[start:end]
            breaks[-1] += match.group(0) if match else ""
        start = end

    for index, (clause, ended_by) in enumerate(zip(clauses, breaks)):
        clause.status = completion_status(clause.text)
        if "?" in ended_by and clause.status in (DONE, NOT_DONE) and not re.match(
                rf"\s*{_GREETING}(?:(?:can|could|would|will) you|mark)\b", clause.text):
            clause.status = UNCLEAR  # "the essay is done?"
        if clause.status == DONE and _only_part(clause.text, listed_words):
            clause.status = UNCLEAR
        # In "I need to finish and submit the essay", the second part is still about the first part's "need to"
        if clause.status == DONE and index and _BARE_FINISHED.match(clause.text) and not clause.text.lstrip().startswith("done"):
            before = clauses[index - 1]
            if before.status == NOT_DONE and not re.search(r"\bname_\d+_", before.text):
                clause.status = NOT_DONE
            elif re.search(rf"{NEGATION}|\b{_TO_DO}\b", _IDIOMS.sub(" ", before.text)):
                clause.status = UNCLEAR
        # The same for "I need the lab and the essay done by friday"
        elif clause.status == DONE and index and clauses[index - 1].status is None and _NEEDS.search(clauses[index - 1].text) \
                and _NO_VERB_DONE.match(clause.text):
            clause.status = UNCLEAR

    # "if I pass the test, mark the essay done" isn't for now, but "once I got home I finished it, mark it done" is
    waiting = any(c.status != DONE and (has_condition(c.text) or _NOT_NOW.match(_IDIOMS.sub(" ", c.text)))
                  or _LATER_DAY.fullmatch(c.text.strip()) for c in clauses)
    for clause in clauses:
        said = _IDIOMS.sub(" ", clause.text)
        if clause.status and (_MARK_REQUEST.search(said) or _BARE_FINISH.match(said)) and (
                waiting or has_condition(said) or _WAITS.search(said) or _LATER_DAY.match(said)):
            clause.status = UNCLEAR

    def only_lists(clause):
        return clause.status is None and all(w in listed_words or w.isdigit() or re.fullmatch(r"name_\d+_", w)
                                             for w in re.findall(r"\w+", clause.text))

    # "I finished X, Y and Z" goes for all three, and "I finished X but not Y" says the opposite about Y
    for index, clause in enumerate(clauses):
        left_out = re.match(rf"\s*(?:{_EXCEPT})", clause.text)
        if left_out and index:
            rest = Clause(re.sub(r"^\s*(?:not|except|excluding|instead of|rather than|besides|apart from|other than|unlike|minus)\b(?: for)?",
                                 "", clause.text), "")
            if only_lists(rest) and clause.status is None:
                clause.status = NOT_DONE if clauses[index - 1].status == DONE else UNCLEAR
            elif clause.status is None and clauses[index - 1].status == DONE and not re.match(r"\s*(?:instead|rather|unlike)", clause.text):
                clauses[index - 1].status = UNCLEAR  # "I finished the essay except the conclusion"
        elif index and only_lists(clause) and _LIST_BREAK.fullmatch(breaks[index - 1]):
            clause.status = clauses[index - 1].status
    for index in range(len(clauses) - 2, -1, -1):  # "X and Y are done"
        if only_lists(clauses[index]) and _LIST_BREAK.fullmatch(breaks[index]):
            clauses[index].status = clauses[index + 1].status
    return clauses


def is_ruled_out(action_words, said):
    """Whether a clause says NOT to do this kind of change ("don't move it", "I might move it")."""
    said = _IDIOMS.sub(" ", said.lower())
    filler = (r"(?:\s+(?:want|need|have|mean|try\w*|going|you|me|to|please|ever|even|actually|really|ask\w*|supposed|it|be|being"
              r"|get|got|that|a|an|any|very|too|so|all|i|i'm|i'll|as|time|yet))*\s+")
    return bool(re.search(rf"(?:{NEGATION}|{_MAYBE}){filler}(?:{action_words.pattern}|(?:make|chang\w*|set|put|switch|give)\b)",
                          said, re.IGNORECASE))


def without_listing(clauses):
    """The clauses that could ask for a change; "show me ..." only does if a later part starts with a command."""
    if not LISTING_REQUEST.match("".join(c.raw for c in clauses)):
        return clauses
    for index, clause in enumerate(clauses[1:], start=1):
        if _COMMAND_START.match(clause.text):
            return clauses[index:]
    return []
