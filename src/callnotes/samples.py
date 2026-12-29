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

# A lesson: a guess is corrected, one question is answered and one is not, and the teacher
# recommends something to read. An advertisement is no knowledge.
_LESSON = [
    (_THEM, "Welcome back. Before we begin, this video is sponsored by a notebook shop."),
    (_THEM, "Today we look at indexes in a database."),
    (_THEM, "An index is a sorted copy of one column that points to the full rows."),
    (_ME, "So it is like the index at the end of a book?"),
    (
        _THEM,
        "Exactly. You look up the word and jump to the page instead of reading every page.",
    ),
    (
        _THEM,
        "Without an index the database reads the whole table, which is called a full scan.",
    ),
    (_ME, "Then I should put an index on every column, right?"),
    (
        _THEM,
        "No, that is a common mistake. Every index makes writing slower, because it must be updated too.",
    ),
    (_THEM, "So index only the columns that you search or join on."),
    (
        _THEM,
        "With two columns in one index the order matters. An index on city and then name does not help when you search only by name.",
    ),
    (_ME, "Hmm, I do not understand why the order matters."),
    (_THEM, "We come back to that another time, it needs its own lesson."),
    (_THEM, "To go deeper, read the chapter about B-trees in the manual."),
    (_ME, "Okay, and I want to practise with the explain command this weekend."),
    (_THEM, "Good idea. See you next time."),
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


# People guess, interrupt and correct each other. The first answer is often wrong.
_CROSSED = [
    (_THEM, "okay so i was testing the import page, the one for customer files"),
    (_ME, "yeah what did you see there"),
    (_THEM, "so when you upload a file with extra columns like the ones we do not know"),
    (_ME, "it saves them to the notes column i think, that is what it does"),
    (
        _THEM,
        "no no it is only keeping known columns right like name and email uh the other columns are deleted i guess completely deleted",
    ),
    (_ME, "hmm"),
    (_ME, "yeah"),
    (
        _THEM,
        "i do not know what i was thinking before but i checked it again and they are gone",
    ),
    (_ME, "okay so they are lost, that is not good"),
    (_THEM, "and the second thing, the size limit, i said ten megabytes last week"),
    (_ME, "ten, right"),
    (_THEM, "it is not ten, it is twenty five, ten was the old server"),
    (_ME, "oh okay twenty five then"),
    (_THEM, "and does the export include archived customers"),
    (_ME, "it should include them"),
    (_THEM, "it should but it does not, i tried it, archived ones are missing in the export"),
    (_ME, "okay that is a bug then, can you fix that one"),
    (_THEM, "yes i will fix the export this week"),
    (_ME, "and the retry button, did we say we keep it"),
    (_THEM, "we said we remove it, no? because the import retries by itself now"),
    (_ME, "right right, we remove the retry button, agreed"),
    (_THEM, "okay"),
    (_ME, "i will not touch the login page by the way, that stays as it is until march"),
    (_THEM, "fine, login stays"),
    (_THEM, "okay bye"),
    (_ME, "bye"),
]

# One side explains for a long time. Only some of it is worth finding again.
_EXPLAINED = [
    (_ME, "can you explain what changed in the billing job"),
    (_THEM, "so let me explain how the billing job works now"),
    (_THEM, "it runs every night at two"),
    (_THEM, "first it reads all open orders from the orders table"),
    (_THEM, "then it groups them by customer"),
    (_THEM, "because before it made one invoice for each order and customers complained"),
    (_THEM, "so now it is one invoice per customer per day"),
    (_THEM, "the grouping code is in its own file now"),
    (_THEM, "it was inside the job before and nobody could test it"),
    (_THEM, "we also added a lock so two jobs never run at the same time"),
    (_THEM, "before that a slow night could start a second one"),
    (_THEM, "and then customers got two invoices"),
    (_THEM, "that happened twice in november"),
    (_THEM, "the lock is a row in the database"),
    (_THEM, "it is released when the job ends or after three hours"),
    (_THEM, "then the invoice is made as a pdf"),
    (_THEM, "the pdf part did not change"),
    (_THEM, "after that it is sent by email"),
    (_THEM, "if the email fails it is tried three times"),
    (_THEM, "after three times it goes to a list that support can see"),
    (_THEM, "support did not have that list before"),
    (_THEM, "the log now has the customer number on every line"),
    (_THEM, "so you can search for one customer"),
    (_THEM, "there are fourteen new tests"),
    (_THEM, "they cover the grouping and the lock and the retries"),
    (_THEM, "the email sending itself is not tested"),
    (_THEM, "that is the main thing that is still open"),
    (_THEM, "also the job is faster, about four minutes instead of eleven"),
    (_THEM, "mostly because it reads the orders once"),
    (_THEM, "the settings did not change so nothing to do for operations"),
    (_THEM, "there is a page in the wiki that explains all of this"),
    (_ME, "great, thanks. can you test the email sending as well"),
    (_THEM, "yes, i will add a test for the email sending by thursday"),
    (_ME, "perfect"),
]

# Hindi and English in one sentence. What is asked about is not what is agreed.
_MIXED = [
    (_ME, "haan toh report wala page dekha kya"),
    (_THEM, "dekha, usme date filter kaam nahi kar raha"),
    (_ME, "achha, sirf date wala ya dono filter"),
    (_THEM, "sirf date wala, city wala theek hai"),
    (_ME, "theek hai, date filter main fix kar dunga kal tak"),
    (_THEM, "aur export button ko hatana hai kya"),
    (_ME, "nahi nahi hatana nahi hai, usko upar shift karna hai, table ke upar"),
    (_THEM, "okay toh main shift kar deta hoon"),
    (_ME, "haan tum kar do"),
    (_THEM, "aur client demo friday ko tha na"),
    (_ME, "friday nahi, monday ko ho gaya hai ab, unhone change kiya"),
    (_THEM, "okay monday final"),
    (_ME, "haan monday final. aur password reset ka kya hua"),
    (_THEM, "woh abhi pata nahi, server team se poochna padega"),
    (_ME, "theek hai pooch lena"),
    (_THEM, "haan main pooch lunga"),
    (_ME, "chalo bye"),
]


def _call(said: list[tuple[Speaker, str]]) -> Lines:
    """Give each line a time."""
    return [Utterance(number * 6, who, text) for number, (who, text) in enumerate(said)]


LAUNCH, DETAILS, FINISHED = map(_call, (_LAUNCH, _DETAILS, _FINISHED))
CROSSED, EXPLAINED, MIXED = map(_call, (_CROSSED, _EXPLAINED, _MIXED))
LESSON = _call(_LESSON)
