"""Test a language model with a made-up call before trusting it with real ones."""

from callnotes.config import Settings
from callnotes.models import CallNotes, Speaker, Utterance
from callnotes.report import format_transcript
from callnotes.summary import summarize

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


def check_model(settings: Settings) -> dict[str, bool]:
    """Write notes for the made-up call. Returns each question and whether it passed."""
    lines = [Utterance(i * 6, who, text) for i, (who, text) in enumerate(SAMPLE_CALL)]
    return judge(summarize(settings, format_transcript(lines), lambda *_: None))


def judge(notes: CallNotes) -> dict[str, bool]:
    """Compare notes of the made-up call with what was really agreed."""
    pricing = [item for item in notes.action_items if "pric" in item.task.lower()]
    decisions = " ".join(notes.decisions).lower()
    return {
        "The pricing task is listed once and is mine": (
            len(pricing) == 1 and pricing[0].owner == Speaker.ME
        ),
        "Its corrected deadline is used": (
            len(pricing) == 1
            and "wednesday" in f"{pricing[0].task} {pricing[0].deadline}".lower()
        ),
        "The keyword list is their task": any(
            item.owner == Speaker.THEM and "keyword" in item.task.lower()
            for item in notes.action_items
        ),
        "The launch date is a decision": "27" in decisions,
        "The rejected date is not": "20th" not in decisions and "20 jan" not in decisions,
        "The unanswered question is open": any(
            "help" in question.lower() for question in notes.open_questions
        ),
    }
