from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class EngineeringSignals(BaseModel):
    has_readme: bool = False
    readme_length: int = 0
    has_tests: bool = False
    has_ci: bool = False
    has_docker: bool = False
    has_lint_or_types: bool = False
    has_license: bool = False
    has_env_example: bool = False
    dependency_count: int = 0
    recent_commit_count: int = 0


class QualityBreakdown(BaseModel):
    documentation: float = 0.0
    testing_qa: float = 0.0
    devops_reproducibility: float = 0.0
    engineering_hygiene: float = 0.0
    originality_activity: float = 0.0


class ScannedRepositoryResponse(BaseModel):
    id: int
    repo_name: str
    full_name: str
    repo_url: str
    description: Optional[str] = None
    is_fork: bool = False
    primary_language: Optional[str] = None
    stars: int = 0
    forks_count: int = 0
    last_pushed_at: Optional[str] = None
    detected_stack: List[str] = Field(default_factory=list)
    engineering_signals: Dict[str, Any] = Field(default_factory=dict)
    quality_score: float = 0.0
    quality_breakdown: Dict[str, Any] = Field(default_factory=dict)
    commit_highlights: List[str] = Field(default_factory=list)
    readme_summary: Optional[str] = None
    improvements: List[str] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class GitHubScanRequest(BaseModel):
    github_username: Optional[str] = Field(
        default=None,
        description="GitHub username or profile URL (e.g. 'octocat' or 'https://github.com/octocat')",
    )
    repo_urls: Optional[List[str]] = Field(
        default=None,
        description="Optional list of specific GitHub repository URLs to scan",
    )
    resume_id: Optional[int] = Field(
        default=None,
        description="Optional resume ID to auto-resolve github URL from contact_info.github",
    )
    max_repos: int = Field(default=6, ge=1, le=15)
    include_forks: bool = False


class GitHubScanResponse(BaseModel):
    id: int
    resume_id: Optional[int] = None
    github_username: str
    overall_portfolio_score: float
    repos_scanned: int
    aggregated_skills: List[str] = Field(default_factory=list)
    summary: Optional[Dict[str, Any]] = None
    rate_limit_remaining: Optional[int] = None
    scanned_at: datetime
    repositories: List[ScannedRepositoryResponse] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class RepoRoleEvaluationRequest(BaseModel):
    scan_id: Optional[int] = None
    resume_id: Optional[int] = None
    job_id: Optional[int] = None
    job_text: Optional[str] = None


class RepoMatchDetail(BaseModel):
    repo_name: str
    repo_url: str
    quality_score: float
    role_relevance_score: float
    matched_jd_skills: List[str] = Field(default_factory=list)
    improvements: List[str] = Field(default_factory=list)


class RepoRoleEvaluationResponse(BaseModel):
    scan_id: int
    github_username: str
    job_title: str
    company: Optional[str] = None
    base_ats_score: float
    repo_backed_potential_score: float
    score_uplift: float
    portfolio_quality_score: float
    matched_in_resume_and_code: List[str] = Field(default_factory=list)
    undocumented_strengths: List[str] = Field(default_factory=list)
    missing_everywhere: List[str] = Field(default_factory=list)
    repo_matches: List[RepoMatchDetail] = Field(default_factory=list)
    resume_recommendations: List[str] = Field(default_factory=list)
    repo_recommendations: List[str] = Field(default_factory=list)


class CommitToBulletsRequest(BaseModel):
    scan_id: Optional[int] = None
    repo_name: str
    target_role: Optional[str] = None
    job_text: Optional[str] = None
    max_bullets: int = Field(default=3, ge=1, le=5)


class CommitToBulletsResponse(BaseModel):
    repo_name: str
    repo_url: str
    mode: str
    verified_stack: List[str] = Field(default_factory=list)
    source_commits: List[str] = Field(default_factory=list)
    bullets: List[str] = Field(default_factory=list)
    grounding_note: str
