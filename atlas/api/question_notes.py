"""What Atlas reads about its question in a chat, in Grok Bot's words (PR #166,
`cards/CARD-PRESSES.md` 2.1 and 2.2): the answer, marked with the question it settles (a pick as
its option's value); a reply typed instead, which may or may not answer it, or dismisses a widget
that goes once the user moves on; and a dismissal, a decline it carries on from. And how a
question shows on its card (`view`)."""

import sqlite3

from atlas.api.contracts.compose import AskedQuestion, QuestionOptionDetails
from atlas.store import question_steps, tasks
from atlas.store.question_steps import Question, questions_asked


def waiting(database: sqlite3.Connection, task: tasks.Task) -> list[Question]:
    """The questions the task's newest question step asked."""
    newest = question_steps.newest(database, task.id)
    return (questions_asked(newest[1]) or []) if newest else []


def asked(database: sqlite3.Connection, task: tasks.Task) -> str:
    """The question the task waits on, its options after it, as the notes quote it."""
    return "; ".join(
        f"{each.question} — {' / '.join(each.options)}" if each.options else each.question
        for each in waiting(database, task)
    )


def picked(database: sqlite3.Connection, task: tasks.Task, text: str) -> str:
    """The user's answer to the one question waiting, as the model reads it: a picked option's
    value (`Question.answered`); their own words, or an answer to several questions, as written."""
    questions = waiting(database, task)
    return questions[0].answered(text) if len(questions) == 1 else text


def moved_on(database: sqlite3.Connection, task: tasks.Task) -> bool:
    """Whether the question waiting is a widget a newer message of the user's dismisses
    (dismissOnMoveOn): their message is then a decline of it, never its answer."""
    return any(each.dismiss_on_move_on for each in waiting(database, task))


def view(question: Question) -> AskedQuestion:
    """A question as the question card shows it."""
    return AskedQuestion(
        question=question.question,
        options=question.options,
        presentation=question.presentation,
        option_details={
            label: QuestionOptionDetails(description=details.description, style=details.style)
            for label, details in question.option_details.items()
        },
        answer_kind=question.answer_kind,
        multi_select=question.multi_select,
        danger=question.danger,
        help_text=question.help_text,
        allow_custom=question.allow_custom,
        dismiss_on_move_on=question.dismiss_on_move_on,
    )


def answering(question_id: str, question: str) -> str:
    """The line Atlas reads above the user's answer on the card."""
    return f'[Answering your question {question_id}: "{question}"]'


def instead(database: sqlite3.Connection, task: tasks.Task) -> str:
    """Atlas's note above a message the user wrote while its question waited: a dismissal when
    the question goes once they move on, else that it may or may not answer it."""
    question = asked(database, task)
    if moved_on(database, task):
        return f"[{dismissed(question)}]"
    return typed_instead(question)


def typed_instead(question: str) -> str:
    """Atlas's note when the user wrote in the chat while its question waited."""
    return (
        f'[You asked the user a question ("{question}") and they replied in chat instead of '
        "answering on the card. Their message below may be the answer or may be about something "
        "else; decide from what they wrote. If it answers the question, act on it without asking "
        "again. If not, treat the question as skipped: continue with what you already know, and "
        "only ask again if you still genuinely need it.]"
    )


def dismissed(question: str) -> str:
    """Atlas's note on its next turn once the user dismissed its question in the chat."""
    return (
        f'The user dismissed your question ("{question}") without answering. They\'d rather not '
        "respond. Don't ask it again or wait for an answer; continue with what you already know "
        "and decide yourself."
    )
