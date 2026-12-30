from unittest.mock import AsyncMock, patch
import pytest

from app.services.github_scanner import (
    GitHubScannerError,
    analyze_repository_artifacts,
    draft_bullets_from_commits,
    evaluate_portfolio_for_role,
    extract_skills_from_manifests,
    parse_github_repo_url,
    parse_github_username,
)
from app.vector_store.chroma_client import chroma_client


def test_parse_github_username_valid_and_ssrf_blocked():
    assert parse_github_username("octocat") == "octocat"
    assert parse_github_username("@octocat") == "octocat"
    assert parse_github_username("https://github.com/Shashank101-aiml") == "Shashank101-aiml"
    assert parse_github_username("github.com/octocat/hello-world") == "octocat"

    with pytest.raises(GitHubScannerError):
        parse_github_username("http://169.254.169.254/latest/meta-data")
    with pytest.raises(GitHubScannerError):
        parse_github_username("https://evil.example.com/octocat")
    with pytest.raises(GitHubScannerError):
        parse_github_username("")


def test_parse_github_repo_url_valid_and_ssrf_blocked():
    assert parse_github_repo_url("https://github.com/octocat/prospect.git") == ("octocat", "prospect")
    assert parse_github_repo_url("github.com/octocat/api-service") == ("octocat", "api-service")

    with pytest.raises(GitHubScannerError):
        parse_github_repo_url("https://gitlab.com/octocat/prospect")
    with pytest.raises(GitHubScannerError):
        parse_github_repo_url("https://github.com/octocat")


def test_extract_skills_from_manifests_and_tree():
    req_txt = "fastapi>=0.110.0\nsqlalchemy>=2.0\nchromadb>=0.5\npytest>=8.0\n"
    pkg_json = '{"dependencies": {"react": "^19.0.0", "typescript": "^5.0.0"}, "devDependencies": {"@playwright/test": "^1.50.0"}}'
    tree = ["Dockerfile", ".github/workflows/ci.yml", "alembic.ini", "frontend/playwright.config.ts"]

    skills, dep_count = extract_skills_from_manifests(
        requirements_txt=req_txt,
        package_json_str=pkg_json,
        tree_paths=tree,
    )
    assert dep_count >= 7
    for expected in ["FastAPI", "SQLAlchemy", "ChromaDB", "React", "TypeScript", "Playwright", "Docker", "GitHub Actions"]:
        assert expected in skills


def test_quality_rubric_distinguishes_production_repo_from_bare_fork():
    strong = analyze_repository_artifacts(
        repo_meta={
            "name": "prospect",
            "full_name": "dev/prospect",
            "html_url": "https://github.com/dev/prospect",
            "description": "AI career platform with FastAPI and React",
            "fork": False,
            "language": "Python",
            "stargazers_count": 12,
            "pushed_at": "2026-12-20T10:00:00Z",
        },
        tree_paths=[
            "README.md",
            "Dockerfile",
            "docker-compose.yml",
            ".github/workflows/ci.yml",
            ".env.example",
            "LICENSE",
            "tests/test_api.py",
            "pytest.ini",
            "requirements.txt",
        ],
        readme_text="# Prospect\n\n## Architecture\n" + ("Detailed engineering setup and API docs. " * 30),
        requirements_txt="fastapi\npytest\nchromadb\n",
        commit_messages=[
            "feat: add ATS compatibility scorer",
            "test: add Playwright E2E workflows",
            "ci: configure GitHub Actions pipeline",
        ],
    )

    weak_fork = analyze_repository_artifacts(
        repo_meta={
            "name": "tutorial-fork",
            "full_name": "dev/tutorial-fork",
            "html_url": "https://github.com/dev/tutorial-fork",
            "fork": True,
            "language": "Python",
        },
        tree_paths=["main.py"],
        readme_text="",
        commit_messages=[],
    )

    assert strong["quality_score"] >= 85.0
    assert weak_fork["quality_score"] <= 35.0
    assert strong["engineering_signals"]["has_tests"] is True
    assert strong["engineering_signals"]["has_ci"] is True
    assert strong["engineering_signals"]["has_docker"] is True
    assert len(weak_fork["improvements"]) >= 3


def test_evaluate_portfolio_for_role_surfaces_undocumented_strengths():
    repos = [
        {
            "repo_name": "prospect",
            "repo_url": "https://github.com/dev/prospect",
            "detected_stack": ["Python", "FastAPI", "Docker", "Playwright", "GitHub Actions", "PostgreSQL"],
            "quality_score": 92.0,
            "improvements": [],
        }
    ]
    resume_text = "Alex Rivera\nalex@example.com\nBackend developer experienced with Python and SQL."
    resume_profile = {
        "contact_info": {"name": "Alex Rivera", "email": "alex@example.com"},
        "skills": ["Python", "SQL"],
        "experience": [{"title": "Software Engineer", "duration": "2022 - Present"}],
    }
    structured_jd = {
        "title": "Senior QA & Backend Engineer",
        "company": "CloudScale",
        "required_skills": ["Python", "FastAPI", "Docker", "Playwright"],
        "preferred_skills": ["GitHub Actions", "Kubernetes"],
        "min_years_experience": 2,
        "keywords": ["Python", "FastAPI", "Docker", "Playwright"],
    }

    result = evaluate_portfolio_for_role(
        scan_id=1,
        github_username="dev",
        overall_portfolio_score=92.0,
        repositories=repos,
        resume_text=resume_text,
        resume_profile=resume_profile,
        structured_jd=structured_jd,
    )

    assert "Python" in result["matched_in_resume_and_code"]
    assert "FastAPI" in result["undocumented_strengths"]
    assert "Docker" in result["undocumented_strengths"]
    assert "Playwright" in result["undocumented_strengths"]
    assert "Kubernetes" in result["missing_everywhere"]
    assert result["repo_backed_potential_score"] > result["base_ats_score"]
    assert result["score_uplift"] > 0


def test_chroma_repo_scan_indexing_and_search():
    test_scan_id = 9991
    repos = [
        {
            "repo_name": "prospect-platform",
            "detected_stack": ["Python", "FastAPI", "Playwright", "ChromaDB"],
            "readme_summary": "Automated AI evaluation and full-stack testing platform using FastAPI and Playwright.",
            "commit_highlights": ["Add DeepEval hallucination guardrails", "Add Playwright E2E suite"],
            "quality_score": 94.0,
        }
    ]
    chroma_client.add_repo_scan(test_scan_id, repos, resume_id=1)
    try:
        hits = chroma_client.search_similar_repo_evidence("Playwright browser testing FastAPI", scan_id=test_scan_id, n_results=2)
        assert len(hits) >= 1
        assert "prospect-platform" in hits[0]["text"]
    finally:
        chroma_client.delete_repo_scan(test_scan_id)


def test_github_api_endpoints_mocked_flow(client):
    mocked_scan_payload = {
        "github_username": "synthetic-dev",
        "overall_portfolio_score": 91.5,
        "repos_scanned": 1,
        "aggregated_skills": ["Python", "FastAPI", "Docker", "Playwright", "GitHub Actions"],
        "summary": {"repos_with_tests": 1, "repos_with_ci": 1, "repos_with_docker": 1, "total_stars": 5},
        "rate_limit_remaining": 4990,
        "repositories": [
            {
                "repo_name": "prospect-demo",
                "full_name": "synthetic-dev/prospect-demo",
                "repo_url": "https://github.com/synthetic-dev/prospect-demo",
                "description": "AI evaluation platform",
                "is_fork": False,
                "primary_language": "Python",
                "stars": 5,
                "forks_count": 1,
                "last_pushed_at": "2026-12-25T00:00:00Z",
                "detected_stack": ["Python", "FastAPI", "Docker", "Playwright", "GitHub Actions"],
                "engineering_signals": {
                    "has_readme": True,
                    "readme_length": 1500,
                    "has_tests": True,
                    "has_ci": True,
                    "has_docker": True,
                    "has_lint_or_types": True,
                    "has_license": True,
                    "has_env_example": True,
                    "dependency_count": 12,
                    "recent_commit_count": 3,
                },
                "quality_score": 91.5,
                "quality_breakdown": {
                    "documentation": 100.0,
                    "testing_qa": 100.0,
                    "devops_reproducibility": 100.0,
                    "engineering_hygiene": 100.0,
                    "originality_activity": 85.0,
                },
                "commit_highlights": [
                    "feat: add GitHub repository scanner and role-fit analyzer",
                    "test: add Playwright browser E2E suite",
                ],
                "readme_summary": "AI evaluation platform built with FastAPI and Playwright.",
                "improvements": [],
            }
        ],
    }

    with patch("app.api.routes_github.scan_github_repositories", new=AsyncMock(return_value=mocked_scan_payload)):
        scan_resp = client.post("/api/v1/github/scan", json={"github_username": "synthetic-dev"})
        assert scan_resp.status_code == 200
        scan_data = scan_resp.json()
        scan_id = scan_data["id"]
        assert scan_data["github_username"] == "synthetic-dev"
        assert scan_data["repos_scanned"] == 1
        assert "Playwright" in scan_data["aggregated_skills"]

    latest_resp = client.get("/api/v1/github/scans/latest")
    assert latest_resp.status_code == 200
    assert latest_resp.json()["id"] == scan_id

    bullets_resp = client.post(
        "/api/v1/github/commits-to-bullets",
        json={"scan_id": scan_id, "repo_name": "prospect-demo", "target_role": "Backend Engineer", "max_bullets": 2},
    )
    assert bullets_resp.status_code == 200
    bdata = bullets_resp.json()
    assert len(bdata["bullets"]) == 2
    assert "prospect-demo" in bdata["bullets"][0]

    eval_resp = client.post(
        "/api/v1/github/evaluate-role",
        json={
            "scan_id": scan_id,
            "job_text": "Title: QA Automation & Backend Engineer\nRequirements: Python, FastAPI, Docker, Playwright, GitHub Actions",
        },
    )
    assert eval_resp.status_code == 200
    edata = eval_resp.json()
    assert edata["scan_id"] == scan_id
    assert edata["repo_backed_potential_score"] >= edata["base_ats_score"]
    assert len(edata["repo_matches"]) == 1
