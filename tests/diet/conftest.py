# Patient 1 confirmed, and no real model, drug service or internet for any Ask call (as in the
# Ask tests).
from tests.qa.test_ask_api import pretend_outside  # noqa: F401  (autouse fixture)
from tests.summary.conftest import confirmed_patient  # noqa: F401  (fixture)
