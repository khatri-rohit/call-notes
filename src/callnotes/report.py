"""Format times, transcripts and notes as text. Nothing here reads or writes files."""

from collections.abc import Iterable

from callnotes.models import ActionItem, CallNotes, Utterance


def format_time(seconds: float) -> str:
    """Format seconds as mm:ss, or h:mm:ss from one hour on."""
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes:02}:{secs:02}"


def format_transcript(lines: Iterable[Utterance]) -> str:
    """Write one "[time] speaker: text" line per utterance."""
    return "".join(f"[{format_time(u.start)}] {u.speaker}: {u.text}\n" for u in lines)


def format_notes(title: str, notes: CallNotes) -> str:
    """Write the notes as Markdown, most useful part first: what has to be done."""
    return (
        f"# Call notes {title}\n\n{notes.summary}\n\n"
        f"## Action items\n{_bullets(map(_format_action, notes.action_items))}\n\n"
        f"## Decisions\n{_bullets(notes.decisions)}\n\n"
        f"## Key points\n{_bullets(notes.key_points)}\n\n"
        f"## Open questions\n{_bullets(notes.open_questions)}\n\n"
    )


def format_report(notes: str, transcript: str) -> str:
    """Join formatted notes and transcript into the contents of notes.md."""
    return f"{notes}## Transcript\n```\n{transcript}```\n"


def _format_action(item: ActionItem) -> str:
    """Write one action item as "owner: task", with the deadline if there is one."""
    deadline = f" (deadline: {item.deadline})" if item.deadline else ""
    return f"**{item.owner}**: {item.task}{deadline}"


def _bullets(items: Iterable[str]) -> str:
    """Write a bullet list, or "None" so that an empty section is clearly empty."""
    return "\n".join(f"- {item}" for item in items) or "- None"
