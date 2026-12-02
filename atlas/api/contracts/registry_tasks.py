"""Durable tasks: the RPC descriptors of answering, sharing, listing and stopping them."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.tasks import (
    TaskAnsweredParams,
    TaskAnsweredResult,
    TaskAnswerParams,
    TaskContinueChangeParams,
    TaskContinueParams,
    TaskContinueResult,
    TaskDismissQuestionParams,
    TaskListParams,
    TaskListResult,
    TaskQuestionsResult,
    TaskResolveParams,
    TaskTodoPageView,
    TaskTodosParams,
)

TASK_ANSWER = MethodContract(
    "task.answer",
    TaskAnswerParams,
    TaskContinueResult,
    "Answer an owned task question and queue the same execution to continue.",
)
TASK_ANSWERED = MethodContract(
    "task.answered",
    TaskAnsweredParams,
    TaskAnsweredResult,
    "Read a chat's answered questions: what each asked and the user's answer to each.",
)
TASK_DISMISS_QUESTION = MethodContract(
    "task.dismiss_question",
    TaskDismissQuestionParams,
    TaskContinueResult,
    "Dismiss the question a chat's task waits on: the task ends, and Atlas is told on its next"
    " turn to carry on without an answer.",
)
TASK_QUESTIONS = MethodContract(
    "task.questions",
    TaskContinueParams,
    TaskQuestionsResult,
    "Read a task's persisted pending questions.",
)
TASK_DELETE = MethodContract(
    "task.delete",
    TaskContinueChangeParams,
    TaskContinueResult,
    "Revoke and delete a task family, retaining billed usage and retrying cloud cleanup.",
)
TASK_RESOLVE = MethodContract(
    "task.resolve",
    TaskResolveParams,
    TaskContinueResult,
    "Record a verified outcome for an unknown step.",
)
TASK_TODOS = MethodContract(
    "task.todos",
    TaskTodosParams,
    TaskTodoPageView,
    "Read one bounded page of a retained Task checklist.",
)
TASK_LIST = MethodContract(
    "task.list",
    TaskListParams,
    TaskListResult,
    "Inspect persistent task progress.",
)
TASK_CONTINUE = MethodContract(
    "task.continue",
    TaskContinueChangeParams,
    TaskContinueResult,
    "Explicitly continue saved work.",
)
TASK_STOP = MethodContract(
    "task.stop",
    TaskContinueChangeParams,
    TaskContinueResult,
    "Stop a task and its descendants.",
)

TASK_METHODS = (
    TASK_ANSWER,
    TASK_ANSWERED,
    TASK_DISMISS_QUESTION,
    TASK_QUESTIONS,
    TASK_DELETE,
    TASK_RESOLVE,
    TASK_TODOS,
    TASK_LIST,
    TASK_CONTINUE,
    TASK_STOP,
)
