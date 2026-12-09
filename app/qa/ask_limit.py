"""How many questions this backend answers at once, and the reply when it is full (ADR-0064).

Each question can take up to 40 seconds and makes several model calls, so without a limit a
burst piles up in the thread pool and every page slows down. Over the limit a question is refused
at once, before any model call. The safety classifier has then not run, and a question it did not
check counts as "needs the care team soon" (CLAUDE.md section 5), so the reply leads with the care
team line. The keyword emergency rules run before the limit is checked, so a keyword emergency
always gets the 911 words.
"""

import threading
from functools import lru_cache

from app.config import get_settings
from app.qa.care_lead import care_team_lead
from app.summary.profile import ConfirmedProfile

BUSY_MESSAGE = (
    "AfterCare is answering many questions right now. Please try again in a minute. "
    "If this could be an emergency, call 911."
)


class AskLimit:
    def __init__(self, max_concurrent: int) -> None:
        self._slots = threading.BoundedSemaphore(max_concurrent)

    def try_enter(self) -> bool:
        """Take a slot if one is free. Never waits."""
        return self._slots.acquire(blocking=False)

    def leave(self) -> None:
        self._slots.release()


@lru_cache
def get_ask_limit() -> AskLimit:
    """One limit for the whole process, sized by `max_concurrent_questions`."""
    return AskLimit(get_settings().max_concurrent_questions)


def busy_reply(profile: ConfirmedProfile) -> str:
    return f"{care_team_lead(profile)}\n\n{BUSY_MESSAGE}"
