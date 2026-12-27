"""Made-up calls for testing a language model. Each one holds traps that real calls had."""
# ruff: noqa: E501

from callnotes.models import Lines, Speaker, Utterance

_ME, _THEM = Speaker.ME, Speaker.THEM

# A date is rejected, a deadline is corrected, and one question stays open.
_LAUNCH = [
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

# Many small agreements, an exception to a rule, and a limit that is mentioned only once.
_DETAILS = [
    (_THEM, "Okay so let us go through the delivery report."),
    (_ME, "Yes, I have it open."),
    (
        _THEM,
        "So every order has two addresses, right, the billing address and the shipping address.",
    ),
    (_ME, "Yeah."),
    (_THEM, "The report joins on the billing address by default."),
    (_ME, "Okay, billing by default."),
    (
        _THEM,
        "So for the invoices chart we do not need to change anything, the default join is fine.",
    ),
    (_ME, "Got it."),
    (
        _THEM,
        "But for the deliveries chart you must override the join and use the shipping address.",
    ),
    (_ME, "Shipping address for deliveries. Yeah, makes sense."),
    (_THEM, "Otherwise the numbers per city are wrong."),
    (_ME, "Hmm, okay."),
    (
        _THEM,
        "Now if someone filters by a city, they want both. Orders billed there or shipped there.",
    ),
    (_ME, "So an OR between the two?"),
    (_THEM, "Yes, an OR, not an AND."),
    (_ME, "Okay, we use OR then."),
    (
        _THEM,
        "Good. Then priority. If a chart has its own join and the page has one too, the chart wins.",
    ),
    (_ME, "So first chart, then page, then the report."),
    (_THEM, "Exactly, chart, page, report. In that order."),
    (_ME, "Okay."),
    (_THEM, "Yeah yeah."),
    (_ME, "Is there any case where we combine both?"),
    (
        _THEM,
        "Yes, one measure on the chart level and one on the page level, and then the chart level wins again.",
    ),
    (_ME, "Okay okay."),
    (_THEM, "I would check that first."),
    (
        _ME,
        "I will check how the old tool handles this in its screen, and then we think about it for our app.",
    ),
    (_THEM, "Our app does not do exactly what the old tool does, so there can be differences."),
    (_ME, "Right, some differences are fine."),
    (_THEM, "If you have doubts about any combination, ask me."),
    (_ME, "Yes, I will tell you what I find."),
    (_THEM, "One more thing. If two or three measures use the same join, we combine them."),
    (_ME, "So we join only once?"),
    (_THEM, "Yes, only once in the query, it is much faster."),
    (_ME, "Okay, agreed, that is more efficient."),
    (_THEM, "And the export fails above fifty thousand rows, so keep that in mind."),
    (_ME, "Oh, I did not know that."),
    (_THEM, "I sent you the date functions yesterday. Please check them too."),
    (_ME, "Okay, I will check the date functions."),
    (_THEM, "Okay, bye."),
    (_ME, "Bye."),
]

# Work is finished during the call, and a problem is reported in passing.
_FINISHED = [
    (_ME, "Can you tell me the status of the website project?"),
    (_THEM, "Let me look at the plan. Give me a moment."),
    (
        _THEM,
        "Here it is. The shop pages are built. The search and the newsletter form are not deployed yet.",
    ),
    (_THEM, "What is still open is testing the payment with a real card."),
    (_ME, "Great. Can you deploy the search?"),
    (_THEM, "Deploying the search now."),
    (_THEM, "Done. The search is live, together with the newsletter form."),
    (_ME, "No, I wanted only the search."),
    (_THEM, "Okay, I am taking the newsletter form back."),
    (_THEM, "Corrected. Only the search is live now."),
    (_ME, "Excellent."),
    (
        _ME,
        "Now update the help text and publish it under the company account, not under your own name.",
    ),
    (_THEM, "Working on it."),
    (_THEM, "Still working on it."),
    (_ME, "And send the link to Dana after that."),
    (_THEM, "I will, once it is published."),
    (_THEM, "Done. The help text is published and the link went to Dana."),
    (
        _THEM,
        "One warning. There is no company account on this server, so I published it with your personal account instead.",
    ),
    (_THEM, "The backup also takes forty minutes now, because the images are not compressed."),
    (_ME, "Okay. I will ask Dana to create a company account next week."),
    (_THEM, "Good idea."),
    (_ME, "Thanks, bye."),
]


def _call(said: list[tuple[Speaker, str]]) -> Lines:
    """Give each line a time."""
    return [Utterance(number * 6, who, text) for number, (who, text) in enumerate(said)]


LAUNCH, DETAILS, FINISHED = map(_call, (_LAUNCH, _DETAILS, _FINISHED))
