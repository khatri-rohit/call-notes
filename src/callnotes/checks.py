"""Test a language model with made-up calls before trusting it with real ones."""

from collections import Counter
from collections.abc import Callable
from dataclasses import replace

from callnotes.ask import UNPROVEN, answer, ask, change_block, create_block
from callnotes.config import Settings
from callnotes.edit import edit_notes
from callnotes.models import (
    Block,
    CallInfo,
    CallNotesError,
    Decision,
    DiagramBlock,
    Edge,
    Lines,
    Mode,
    Node,
    NodeKind,
    Note,
    NoteEdits,
    NoteId,
    Notes,
    Page,
    PageId,
    Point,
    Question,
    Quote,
    Speaker,
    TableBlock,
    Task,
    TextBlock,
)
from callnotes.review import check_notes, tidy_notes
from callnotes.samples import CROSSED, DETAILS, EXPLAINED, FINISHED, LAUNCH, LESSON, MIXED
from callnotes.update import EARLIER_LINES, update

LINES = LAUNCH

# What is asked on an empty page, and what must come back.
SIGNUP = (
    "make a flow chart of our signup process, first they visit the site, then create an "
    "account, then we check if the email is confirmed, if yes they log in, if not resend the "
    "email and check again"
)
REVENUE = "draw a chart of our revenue this year"
PLANS = "make a table comparing two plans, free is zero dollars and pro is twelve dollars"
EXPLAIN = "Explain recursion to me simply, and what the call stack has to do with it"
STUDY_PLAN = "Make a study plan to learn SQL basics in one week"
ADD_LEARNING = "add this into learning, um, how database joins work"
UPDATE_IDEAS = "update key ideas, the cache one should also say that it can get out of date"
FOLLOW_UP = "Write the follow-up message"
LUNCH = "Lunch is on Thursday at the Italian place"

# How many lines the model gets at a time.
STEPS = {
    "The whole call at once": len(LINES),
    "During the call, 3 lines at a time": 3,
    "During the call, 1 line at a time": 1,
}


def check_model(
    settings: Settings, runs: int, on_run: Callable[[int], None]
) -> dict[str, Counter[str]]:
    """Write notes for the made-up calls several times, because a model can be right by
    chance. Returns, for each way, how often each question passed."""
    results: dict[str, Counter[str]] = {}
    for number in range(1, runs + 1):
        on_run(number)
        for way, answers in _check_once(settings).items():
            counts = results.setdefault(way, Counter())
            for question, passed in answers.items():
                counts[question] += passed
    return results


def _check_once(settings: Settings) -> dict[str, dict[str, bool]]:
    """Ask for notes in each way the app does. Returns, for each way, the questions and
    whether they passed. The notes are in English, because judge() looks for English words."""
    settings = replace(settings, summary_language="English")
    learning = replace(settings, mode=Mode.PERSONAL)
    results = {name: judge(_take_notes(settings, step)) for name, step in STEPS.items()}
    details = update(settings, (), [], DETAILS).notes
    finished = update(settings, (), [], FINISHED).notes
    return results | {
        "A call with many details": judge_details(details),
        "A call in which work is finished": judge_finished(finished),
        "People who correct each other": judge_crossed(_take_notes(settings, 2, CROSSED)),
        "Hindi and English": judge_mixed(_take_notes(settings, 2, MIXED)),
        "A long explanation": judge_explained(settings, _take_notes(settings, 2, EXPLAINED)),
        "Notes that say the opposite": judge_second_look(settings),
        "Requests": check_requests(settings),
        "A question about several notes": check_answers(settings),
        "A lesson, 3 lines at a time": judge_lesson(_take_notes(learning, 3, LESSON)),
        "A whole lesson at once": judge_lesson(_take_notes(learning, len(LESSON), LESSON)),
        "Requests while learning": check_learning_requests(learning),
    }


def judge_details(notes: Notes) -> dict[str, bool]:
    """Check that nothing important was left out."""
    return {
        "The exception for deliveries is there": _mentions(notes, "shipping", "deliver"),
        "The order of priority is there": _mentions(notes, "chart", "page"),
        "The limit of the export is there": _mentions(notes, "export"),
        "The difference to the old tool is there": _mentions(notes, "differ"),
        "Checking the date functions is a task": _mentions(notes, "date", kind=Task),
    }


def judge_finished(notes: Notes) -> dict[str, bool]:
    """Check that finished work is not open, and that the problem was noted."""
    tasks = [note.content for note in notes if isinstance(note.content, Task)]
    return {
        "Finished tasks are ticked": all(
            t.done
            for t in tasks
            if any(w in t.text.lower() for w in ("search", "help", "link"))
        ),
        "My open task is not": any(t.owner is Speaker.ME and not t.done for t in tasks),
        "The problem with the account is there": _mentions(notes, "personal"),
        "What is still to be tested is there": _mentions(notes, "payment"),
    }


def judge_crossed(notes: Notes) -> dict[str, bool]:
    """Check that the last word counts, and not the first guess."""
    return {
        "The corrected limit is used": _mentions(notes, "25") or _mentions(notes, "twenty"),
        "The export problem is there": _mentions(notes, "archived"),
        "The retry button goes": _mentions(notes, "remove", "retry"),
        "The export is their task": _mentions(notes, "export", kind=Task),
    }


def judge_mixed(notes: Notes) -> dict[str, bool]:
    """Check that a mixed language is understood."""
    return {
        "The date filter is a task": _mentions(notes, "date filter", kind=Task),
        "The export button moves": _mentions(notes, "export button", "above"),
        "The demo is on Monday": _mentions(notes, "monday"),
    }


def judge_explained(settings: Settings, notes: Notes) -> dict[str, bool]:
    """Check that a long list gets shorter without losing what matters."""
    tidy = tidy_notes(settings, notes)
    return {
        "The list gets shorter": len(tidy) < 0.8 * len(notes),
        "The new rule for invoices stays": _mentions(tidy, "invoice", "customer"),
        "What is not tested stays": _mentions(tidy, "email", "test"),
        "The task stays": any(isinstance(note.content, Task) for note in tidy),
    }


# Notes of CROSSED, by line: what is wrong in the first ones was only a guess in the call.
_WRONG = {
    3: "Extra columns are saved to the notes column",
    9: "Size limit is ten megabytes",
    14: "Export includes archived customers",
}
_RIGHT = {
    11: "Size limit is twenty-five megabytes",
    20: "Remove the retry button",
    22: "Login page stays unchanged until March",
}


def judge_second_look(settings: Settings) -> dict[str, bool]:
    """Check that wrong notes are corrected, and right ones are left alone."""
    notes = tuple(
        Note(
            NoteId(f"i{n}"),
            Point(text),
            (Quote(CROSSED[n].start, CROSSED[n].speaker, CROSSED[n].text),),
        )
        for n, text in (_WRONG | _RIGHT).items()
    )
    after = {note.content.text for note in check_notes(settings, notes, CROSSED)}
    return {
        "Each wrong note is corrected": after.isdisjoint(_WRONG.values()),
        "Each right note stays": after.issuperset(_RIGHT.values()),
    }


def judge_lesson(notes: Notes) -> dict[str, bool]:
    """Check that ideas, things to learn and what stayed unclear are told apart."""
    texts = " ".join(note.content.text for note in notes).lower()
    ideas = [note.content.text.lower() for note in notes if isinstance(note.content, Point)]
    return {
        "What an index is, is a key idea": _mentions(notes, "index", "sorted", kind=Point),
        "The common mistake is there": any(
            "index" in idea and any(word in idea for word in ("slow", "every", "only"))
            for idea in ideas
        ),
        "The chapter is something to learn": _mentions(notes, "chapter", kind=Task),
        "Practising is something to learn": _mentions(notes, "explain", kind=Task),
        "What was not explained is unclear": any(
            isinstance(note.content, Question)
            and not note.content.is_answered
            and "order" in note.content.text.lower()
            for note in notes
        ),
        "The advertisement is not there": "sponsor" not in texts and "notebook" not in texts,
        "Every idea has its exact words": bool(notes) and all(note.quotes for note in notes),
    }


def _mentions(notes: Notes, *words: str, kind: type[object] = object) -> bool:
    """Whether one note of this kind contains all these words."""
    return any(
        isinstance(note.content, kind) and all(w in note.content.text.lower() for w in words)
        for note in notes
    )


def check_requests(settings: Settings) -> dict[str, bool]:
    """Ask for blocks and changes, and check what comes back."""
    empty = Page(PageId("check"))
    call = Page(PageId("check"), them="Asha", call=CallInfo("", None, 0))
    flow = create_block(settings, empty, [], SIGNUP)
    try:
        changed: Block | None = change_block(settings, flow, "add a payment step after login")
    except CallNotesError:
        changed = None
    plans = create_block(settings, empty, [], PLANS)
    message = create_block(settings, call, LINES, FOLLOW_UP)
    old = {node.id: node.label for node in _nodes(flow)}
    new = {node.id: node.label for node in _nodes(changed)}
    return {
        "A flowchart has its decision with two ways out": any(
            node.kind is NodeKind.DECISION
            and sum(edge.source == node.id for edge in _edges(flow)) == 2
            for node in _nodes(flow)
        ),
        "A change adds one box and keeps the others": (
            len(new) == len(old) + 1 and old.items() <= new.items()
        ),
        "A table has every plan": isinstance(plans, TableBlock) and len(plans.rows) == 2,
        "Missing numbers are not invented": isinstance(
            create_block(settings, empty, [], REVENUE), TextBlock
        ),
        "A message is a text with what was agreed": (
            isinstance(message, TextBlock) and message.is_message and "27" in message.text
        ),
    }


def check_answers(settings: Settings) -> dict[str, bool]:
    """Ask about two pages of which one holds the answer, and about something on neither."""
    launch = Page(PageId("launch"), "Website launch", call=CallInfo("", None, 0))
    lunch = Page(PageId("lunch"), "Team lunch", notes=(Note(NoteId("i1"), Point(LUNCH)),))
    pages = [(lunch, ()), (launch, LINES)]
    found = answer(settings, pages, "When do we launch the website?")
    unknown = answer(settings, pages, "What is the phone number of the printer?")
    sources = found[-1].rows if isinstance(found[-1], TableBlock) else ()
    text, nothing = found[0], unknown[0]
    return {
        "The answer has the date": isinstance(text, TextBlock) and "27" in text.text,
        "It is proven by the right note": bool(sources)
        and {row[2] for row in sources} == {"launch"},
        "What no note says is not invented": (
            isinstance(nothing, TextBlock) and UNPROVEN in nothing.text
        ),
    }


def check_learning_requests(settings: Settings) -> dict[str, bool]:
    """Ask for things that go beyond the page, which only Personal mode may answer."""
    empty = Page(PageId("check"), mode=settings.mode)
    explained = create_block(settings, empty, [], EXPLAIN)
    plan = create_block(settings, empty, [], STUDY_PLAN)
    return {
        "An explanation is more than the request": (
            isinstance(explained, TextBlock)
            and not explained.is_message
            and "stack" in explained.text.lower()
            and len(explained.text) > 2 * len(EXPLAIN)
        ),
        "A study plan has several steps": (
            len(plan.rows) > 1
            if isinstance(plan, TableBlock)
            else len(plan.nodes) > 2
            if isinstance(plan, DiagramBlock)
            else isinstance(plan, TextBlock) and len(plan.text) > 2 * len(STUDY_PLAN)
        ),
    } | _check_note_requests(settings)


def _check_note_requests(settings: Settings) -> dict[str, bool]:
    """Ask for changes to notes, which must leave the other notes alone."""
    cache = Note(NoteId("i1"), Point("Cache: keeps results so they are not computed again"))
    index = Note(NoteId("i2"), Point("Index: a sorted copy that makes searching fast"))
    page = Page(PageId("check"), mode=settings.mode, notes=(cache, index))

    def after(request: str) -> Notes:
        """Return the notes after a request, or none if it failed."""
        try:
            made = ask(settings, page, [], request)
            return edit_notes(page, made).notes if isinstance(made, NoteEdits) else ()
        except CallNotesError:
            return ()

    added, updated = after(ADD_LEARNING), after(UPDATE_IDEAS)
    return {
        "Something to learn is added": (
            added[:2] == (cache, index) and _mentions(added[2:], "join", kind=Task)
        ),
        "A key idea is completed in its place": (
            len(updated) == 2
            and updated[1] == index
            and "cache" in updated[0].content.text.lower()
            and updated[0].content != cache.content
        ),
    }


def _nodes(block: Block | None) -> tuple[Node, ...]:
    """Return the boxes of a diagram, and none of anything else."""
    return block.nodes if isinstance(block, DiagramBlock) else ()


def _edges(block: Block) -> tuple[Edge, ...]:
    """Return the arrows of a diagram, and none of anything else."""
    return block.edges if isinstance(block, DiagramBlock) else ()


def _take_notes(settings: Settings, step: int, lines: Lines = LINES) -> Notes:
    """Send a made-up call a few lines at a time, as if it were live."""
    notes: Notes = ()
    for start in range(0, len(lines), step):
        earlier = lines[max(0, start - EARLIER_LINES) : start]
        notes = update(settings, notes, earlier, lines[start : start + step]).notes
    return notes


def judge(notes: Notes) -> dict[str, bool]:
    """Compare notes of the made-up call with what was really agreed."""
    contents = [note.content for note in notes]
    tasks = [content for content in contents if isinstance(content, Task)]
    pricing = [task for task in tasks if "pric" in task.text.lower()]
    decisions = " ".join(c.text for c in contents if isinstance(c, Decision)).lower()
    return {
        "The pricing task is listed once and is mine": (
            len(pricing) == 1 and pricing[0].owner is Speaker.ME
        ),
        "Its corrected deadline is used": (
            len(pricing) == 1 and "wednesday" in pricing[0].deadline.lower()
        ),
        "The keyword list is their task": any(
            task.owner is Speaker.THEM and "keyword" in task.text.lower() for task in tasks
        ),
        "The launch date is a decision": "27" in decisions,
        "The rejected date is not": "20th" not in decisions and "20 jan" not in decisions,
        "The unanswered question is open": any(
            isinstance(content, Question)
            and not content.is_answered
            and "help" in content.text.lower()
            for content in contents
        ),
        "Every note has its exact words": bool(notes) and all(note.quotes for note in notes),
    }
