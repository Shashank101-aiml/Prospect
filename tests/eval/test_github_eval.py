import re
import pytest

from app.services.github_scanner import draft_bullets_from_commits


@pytest.mark.eval
def test_commits_to_bullets_grounding_no_fabricated_metrics_or_skills():
    """
    Verifies that commit-to-bullet synthesis never fabricates percentages,
    dollar metrics, or unverified skills absent from the scanned repository.
    """
    verified_stack = ["Python", "FastAPI", "PostgreSQL"]
    commits = [
        "feat: add idempotency key validation for checkout retries",
        "test: add unit tests for interrupted payment recovery",
    ]

    result = draft_bullets_from_commits(
        repo_name="payments-api",
        repo_url="https://github.com/dev/payments-api",
        verified_stack=verified_stack,
        commit_highlights=commits,
        readme_summary="Checkout retry service built in FastAPI and PostgreSQL.",
        target_role="Backend Engineer",
        max_bullets=2,
    )

    assert len(result["bullets"]) == 2
    combined = " ".join(result["bullets"]).lower()

    # Grounded in real commits & verified stack
    assert "payments-api" in combined
    assert "python" in combined or "fastapi" in combined

    # Must NOT invent ungrounded skills or fake percentage metrics
    for forbidden in ["kubernetes", "rust", "scala", "aws certified", "99.99%", "$1m", "10x"]:
        assert forbidden not in combined, f"Found fabricated claim '{forbidden}' in drafted bullets"
    assert not re.search(r"\b\d+%", combined), "Drafted bullets must not fabricate percentage metrics"
