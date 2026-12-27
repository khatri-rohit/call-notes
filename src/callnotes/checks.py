"""Test a language model with a made-up call before trusting it with real ones."""

from dataclasses import replace

from callnotes.config import Settings
from callnotes.models import Decision, Notes, Question, Speaker, Task, Utterance
from callnotes.update import EARLIER_LINES, update

_ME, _THEM = Speaker.ME, Speaker.THEM
# A date is rejected, a deadline is corrected, and one question stays open.
SAMPLE_CALL = [
    (_ME, "Hi, thanks for joining. Let us settle the website launch and who does what."),
    (_THEM, "Sure. The homepage is almost finished. We only need the pricing text from you."),
    (_ME, "Okay, I will send the pricing text by Tuesday."),
    (_THEM, "Great. Then we finish the homepage by Friday."),
    (_ME, "What about the launch? I was thinking the 20th of January."),
    (_THEM, "The 20th is tight for us, because testing takes one full week."),
    (_ME, "Right. So should we say the 27th?"),
    (_THEM, "Yes, the 27th of January works for us."),
    (_THEM, "One more thing. Who is writing the help pages?"),
    (_ME, "I am not sure yet. Let me think about that one."),
    (_THEM, "Okay. I will prepare a list of search keywords by Monday."),
    (_ME, "Actually, Tuesday is too early for me. I will send the pricing text on Wednesday."),
    (_THEM, "Wednesday is fine. The homepage date does not change."),
    (_ME, "Great, that is everything. Thanks a lot."),
]


LINES = [Utterance(i * 6, who, text) for i, (who, text) in enumerate(SAMPLE_CALL)]

# How many lines the model gets at a time.
STEPS = {"The whole call at once": len(LINES), "During the call, 3 lines at a time": 3}


def check_model(settings: Settings) -> dict[str, dict[str, bool]]:
    """Write notes for the made-up call in each way the app does. Returns, for each way,
    the questions and whether they passed. The notes are in English, because judge() looks
    for English words."""
    settings = replace(settings, summary_language="English")
    return {name: judge(_take_notes(settings, step)) for name, step in STEPS.items()}


def _take_notes(settings: Settings, step: int) -> Notes:
    """Send the made-up call a few lines at a time, as if it were live."""
    notes: Notes = ()
    for start in range(0, len(LINES), step):
        earlier = LINES[max(0, start - EARLIER_LINES) : start]
        notes = update(settings, notes, earlier, LINES[start : start + step]).notes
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
