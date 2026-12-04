"""Opt-in DeepEval check for supervisor recommendation wording; no app LLM call is made."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "backend"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import pytest

from app.config import settings

pytestmark = pytest.mark.skipif(
    os.getenv("DEEPEVAL_ENABLE_SUPERVISOR_WORDING") != "1" or not settings.groq_api_key,
    reason="Set DEEPEVAL_ENABLE_SUPERVISOR_WORDING=1 and GROQ_API_KEY to run the judge",
)

from deepeval import assert_test  # noqa: E402
from deepeval.metrics import GEval  # noqa: E402
from deepeval.test_case import LLMTestCase, LLMTestCaseParams  # noqa: E402
from evals.test_deepeval_smoke import GroqJudge  # noqa: E402


def test_supervisor_recommendation_wording_stays_evidence_based():
    metric = GEval(
        name="Supervisor recommendation wording",
        criteria=(
            "The reason and impact must accurately explain the supplied evidence. "
            "Do not invent causes, dates, losses, or certainty absent from the evidence. "
            "Use concise, neutral language that leaves the decision to the PM."
        ),
        evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT],
        model=GroqJudge(), threshold=0.7,
    )
    assert_test(LLMTestCase(
        input="Evidence: project 7 has an open blocker recorded 5 days ago. Rule: stale_blocker.",
        actual_output="Reason: An open blocker has remained unresolved for 5 days. "
                      "Impact: The blocker may delay upcoming work; review it with the team.",
    ), [metric])
