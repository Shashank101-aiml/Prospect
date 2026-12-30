import base64
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from app.config import settings
from app.services.llm_client import llm_client
from app.services.resume_parser import extract_skills_nlp
from app.utils.ats_scorer import calculate_ats_score

GITHUB_API_BASE = "https://api.github.com"
ALLOWED_GITHUB_HOSTS = {"github.com", "www.github.com"}
VALID_SLUG_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,98}[A-Za-z0-9])?$")

# Maps package names in requirements.txt / pyproject.toml / package.json to canonical skill names
MANIFEST_SKILL_MAP: Dict[str, str] = {
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "sqlalchemy": "SQLAlchemy",
    "alembic": "Alembic",
    "celery": "Celery",
    "redis": "Redis",
    "psycopg2": "PostgreSQL",
    "psycopg2-binary": "PostgreSQL",
    "asyncpg": "PostgreSQL",
    "pymongo": "MongoDB",
    "chromadb": "ChromaDB",
    "pinecone": "Pinecone",
    "qdrant-client": "Qdrant",
    "langchain": "LangChain",
    "langchain-core": "LangChain",
    "langgraph": "LangGraph",
    "llama-index": "LlamaIndex",
    "torch": "PyTorch",
    "pytorch": "PyTorch",
    "tensorflow": "TensorFlow",
    "scikit-learn": "Scikit-Learn",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "pytest": "Unit Testing",
    "playwright": "Playwright",
    "@playwright/test": "Playwright",
    "selenium": "Selenium",
    "react": "React",
    "react-dom": "React",
    "next": "Next.js",
    "vue": "Vue.js",
    "@angular/core": "Angular",
    "typescript": "TypeScript",
    "tailwindcss": "TailwindCSS",
    "express": "Express",
    "graphql": "GraphQL",
    "openai": "LLM",
    "anthropic": "LLM",
    "deepeval": "Unit Testing",
}

LANGUAGE_SKILL_MAP: Dict[str, str] = {
    "python": "Python",
    "typescript": "TypeScript",
    "javascript": "JavaScript",
    "go": "Go",
    "java": "Java",
    "c++": "C++",
    "c#": "C#",
    "ruby": "Ruby",
    "rust": "Rust",
    "php": "PHP",
    "kotlin": "Kotlin",
    "swift": "Swift",
    "shell": "Bash",
    "html": "HTML",
    "css": "CSS",
}


class GitHubScannerError(Exception):
    """Raised when GitHub input validation, API access, or rate limiting fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def parse_github_username(raw_value: str) -> str:
    """
    Validates and extracts a GitHub username from a bare handle or github.com URL.
    Enforces strict host allowlisting to prevent SSRF.
    """
    if not raw_value or not raw_value.strip():
        raise GitHubScannerError("GitHub username or URL must not be empty.", status_code=400)

    cleaned = raw_value.strip()
    if cleaned.startswith("@"):
        cleaned = cleaned[1:]

    if "://" in cleaned or cleaned.lower().startswith("github.com/") or cleaned.lower().startswith("www.github.com/"):
        url_str = cleaned if "://" in cleaned else f"https://{cleaned}"
        parsed = urlparse(url_str)
        if parsed.scheme not in {"http", "https"}:
            raise GitHubScannerError("Only HTTP/HTTPS GitHub URLs are permitted.", status_code=400)
        if parsed.netloc.lower() not in ALLOWED_GITHUB_HOSTS:
            raise GitHubScannerError(
                f"Host '{parsed.netloc}' is not allowed. Only github.com URLs are permitted.",
                status_code=400,
            )
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if not parts:
            raise GitHubScannerError("GitHub URL does not contain a username.", status_code=400)
        username = parts[0]
    else:
        if "/" in cleaned or "\\" in cleaned or " " in cleaned:
            raise GitHubScannerError(f"Invalid GitHub username: '{raw_value}'.", status_code=400)
        username = cleaned

    if not VALID_SLUG_RE.match(username):
        raise GitHubScannerError(f"Invalid GitHub username format: '{username}'.", status_code=400)

    return username


def parse_github_repo_url(url: str) -> Tuple[str, str]:
    """
    Strictly validates a github.com/{owner}/{repo} URL and returns (owner, repo).
    Rejects non-GitHub hosts to prevent SSRF.
    """
    if not url or not url.strip():
        raise GitHubScannerError("Repository URL must not be empty.", status_code=400)

    cleaned = url.strip()
    url_str = cleaned if "://" in cleaned else f"https://{cleaned}"
    parsed = urlparse(url_str)
    if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() not in ALLOWED_GITHUB_HOSTS:
        raise GitHubScannerError(
            f"Unsupported repository URL '{url}'. Only github.com repository URLs are permitted.",
            status_code=400,
        )

    parts = [p for p in parsed.path.strip("/").split("/") if p]
    if len(parts) < 2:
        raise GitHubScannerError(
            f"Repository URL '{url}' must follow https://github.com/<owner>/<repo>.",
            status_code=400,
        )

    owner = parts[0]
    repo = parts[1].removesuffix(".git")
    if not VALID_SLUG_RE.match(owner) or not VALID_SLUG_RE.match(repo):
        raise GitHubScannerError(f"Invalid GitHub owner/repo slug in '{url}'.", status_code=400)

    return owner, repo


def extract_skills_from_manifests(
    requirements_txt: str = "",
    pyproject_toml: str = "",
    package_json_str: str = "",
    tree_paths: Optional[List[str]] = None,
) -> Tuple[List[str], int]:
    """
    Deterministically extracts verified technical skills and dependency counts
    from real repository manifest files and directory structure.
    """
    skills: List[str] = []
    seen = set()
    dep_count = 0

    def _add(skill: str) -> None:
        key = skill.lower()
        if key not in seen:
            seen.add(key)
            skills.append(skill)

    # 1. requirements.txt
    if requirements_txt:
        for line in requirements_txt.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("-"):
                continue
            pkg = re.split(r"[=<>!~\[\s;]", stripped, maxsplit=1)[0].strip().lower()
            if pkg:
                dep_count += 1
                if pkg in MANIFEST_SKILL_MAP:
                    _add(MANIFEST_SKILL_MAP[pkg])

    # 2. pyproject.toml (lightweight token scan for dependencies)
    if pyproject_toml:
        lower_toml = pyproject_toml.lower()
        for pkg, skill in MANIFEST_SKILL_MAP.items():
            if re.search(r'(?<![a-z0-9_-])' + re.escape(pkg) + r'(?![a-z0-9_-])', lower_toml):
                _add(skill)
                dep_count += 1

    # 3. package.json
    if package_json_str:
        try:
            pkg_data = json.loads(package_json_str)
            all_deps: Dict[str, Any] = {}
            for section in ("dependencies", "devDependencies"):
                if isinstance(pkg_data.get(section), dict):
                    all_deps.update(pkg_data[section])
            dep_count += len(all_deps)
            for dep_name in all_deps:
                key = dep_name.lower()
                if key in MANIFEST_SKILL_MAP:
                    _add(MANIFEST_SKILL_MAP[key])
        except (ValueError, TypeError):
            pass

    # 4. File-tree infrastructure signals
    for path in tree_paths or []:
        lower_p = path.lower()
        if lower_p.endswith("dockerfile") or "/dockerfile" in lower_p or "docker-compose" in lower_p:
            _add("Docker")
        if ".github/workflows/" in lower_p and (lower_p.endswith(".yml") or lower_p.endswith(".yaml")):
            _add("GitHub Actions")
            _add("CI/CD")
        if lower_p.endswith(".tf"):
            _add("Terraform")
        if "alembic" in lower_p:
            _add("Alembic")
        if "playwright.config" in lower_p:
            _add("Playwright")
        if "k8s" in lower_p or "kubernetes" in lower_p or "helm" in lower_p:
            _add("Kubernetes")

    return skills, dep_count


def analyze_repository_artifacts(
    repo_meta: Dict[str, Any],
    tree_paths: List[str],
    readme_text: str = "",
    requirements_txt: str = "",
    pyproject_toml: str = "",
    package_json_str: str = "",
    commit_messages: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Pure deterministic analyzer producing:
      - detected_stack (manifest + language + README grounded)
      - engineering_signals
      - quality_breakdown & quality_score (0-100)
      - actionable improvements
    """
    lower_paths = [p.lower() for p in tree_paths]
    commits = [c.strip().splitlines()[0] for c in (commit_messages or []) if c and c.strip()]

    # 1. Detect engineering signals from file tree
    has_readme = len(readme_text.strip()) > 0
    readme_len = len(readme_text.strip())

    has_tests = any(
        p.startswith("tests/")
        or "/tests/" in p
        or p.startswith("test/")
        or "/e2e/" in p
        or p.startswith("e2e/")
        or p.endswith(".spec.ts")
        or p.endswith(".test.ts")
        or p.endswith(".test.js")
        or re.search(r"(^|/)test_[^/]+\.py$", p)
        or p.endswith("pytest.ini")
        for p in lower_paths
    )
    has_ci = any(
        (".github/workflows/" in p and (p.endswith(".yml") or p.endswith(".yaml")))
        or p == ".gitlab-ci.yml"
        for p in lower_paths
    )
    has_docker = any(
        p.endswith("dockerfile") or "/dockerfile" in p or "docker-compose" in p
        for p in lower_paths
    )
    has_lint_or_types = any(
        p.endswith("tsconfig.json")
        or p.endswith("pyproject.toml")
        or p.endswith(".eslintrc")
        or "eslint.config" in p
        or p.endswith("ruff.toml")
        or p.endswith(".flake8")
        or p.endswith("mypy.ini")
        or p == ".gitignore"
        for p in lower_paths
    )
    has_license = any("license" in p.split("/")[-1] for p in lower_paths if "/" not in p)
    has_env_example = any(".env.example" in p or ".env.sample" in p for p in lower_paths)

    manifest_skills, dep_count = extract_skills_from_manifests(
        requirements_txt=requirements_txt,
        pyproject_toml=pyproject_toml,
        package_json_str=package_json_str,
        tree_paths=tree_paths,
    )

    # Merge primary language + manifest skills + README taxonomy skills
    detected_stack: List[str] = []
    seen = set()

    def _add_skill(skill: str) -> None:
        k = skill.lower()
        if k not in seen:
            seen.add(k)
            detected_stack.append(skill)

    primary_lang = repo_meta.get("language")
    if primary_lang:
        mapped = LANGUAGE_SKILL_MAP.get(primary_lang.lower(), primary_lang)
        _add_skill(mapped)

    for s in manifest_skills:
        _add_skill(s)

    if readme_text:
        for s in extract_skills_nlp(readme_text[:6000]):
            _add_skill(s)

    # 2. Deterministic Project Quality Rubric (0-100)
    # A. Documentation (20%)
    doc_score = 0.0
    if has_readme:
        doc_score += 40.0
        if readme_len >= 300:
            doc_score += 30.0
        if readme_len >= 1000 or re.search(r"##\s*(setup|install|architecture|usage|testing|api)", readme_text, re.I):
            doc_score += 30.0

    # B. Testing & QA Maturity (25%)
    test_score = 100.0 if has_tests else 0.0

    # C. DevOps / Reproducibility (20%)
    devops_score = 0.0
    if has_docker:
        devops_score += 45.0
    if has_ci:
        devops_score += 45.0
    if has_env_example:
        devops_score += 10.0

    # D. Engineering Hygiene (15%)
    hygiene_score = 0.0
    if has_lint_or_types:
        hygiene_score += 40.0
    if dep_count > 0:
        hygiene_score += 35.0
    if has_license:
        hygiene_score += 25.0

    # E. Originality & Activity (20%)
    is_fork = bool(repo_meta.get("fork", False))
    orig_score = 20.0 if is_fork else 60.0
    if len(commits) >= 3:
        orig_score += 25.0
    elif len(commits) >= 1:
        orig_score += 15.0
    if repo_meta.get("pushed_at"):
        orig_score += 15.0
    orig_score = min(100.0, orig_score)

    quality_score = round(
        (doc_score * 0.20)
        + (test_score * 0.25)
        + (devops_score * 0.20)
        + (hygiene_score * 0.15)
        + (orig_score * 0.20),
        2,
    )

    # 3. Actionable Improvements
    improvements: List[str] = []
    if not has_tests:
        improvements.append("Add an automated test suite (e.g. pytest or Playwright) to demonstrate production reliability.")
    if not has_ci:
        improvements.append("Add a GitHub Actions CI workflow (.github/workflows/ci.yml) to validate builds and tests automatically.")
    if not has_docker:
        improvements.append("Include a Dockerfile or docker-compose.yml for reproducible local and cloud deployment.")
    if readme_len < 300:
        improvements.append("Expand README.md with architecture overview, setup commands, and verified metrics.")
    if is_fork:
        improvements.append("This repository is a fork; highlight original commits or build an original standalone repo for stronger portfolio signal.")

    # Clean short README summary (first meaningful non-heading paragraph)
    readme_summary = repo_meta.get("description") or ""
    if not readme_summary and readme_text:
        for para in readme_text.split("\n\n"):
            p_clean = re.sub(r"[#*`>\[\]]", "", para).strip()
            if len(p_clean) >= 40 and not p_clean.lower().startswith("http"):
                readme_summary = p_clean[:320]
                break

    return {
        "repo_name": repo_meta.get("name", "unknown"),
        "full_name": repo_meta.get("full_name", repo_meta.get("name", "unknown")),
        "repo_url": repo_meta.get("html_url", ""),
        "description": repo_meta.get("description"),
        "is_fork": is_fork,
        "primary_language": primary_lang,
        "stars": int(repo_meta.get("stargazers_count", 0) or 0),
        "forks_count": int(repo_meta.get("forks_count", 0) or 0),
        "last_pushed_at": repo_meta.get("pushed_at"),
        "detected_stack": detected_stack,
        "engineering_signals": {
            "has_readme": has_readme,
            "readme_length": readme_len,
            "has_tests": has_tests,
            "has_ci": has_ci,
            "has_docker": has_docker,
            "has_lint_or_types": has_lint_or_types,
            "has_license": has_license,
            "has_env_example": has_env_example,
            "dependency_count": dep_count,
            "recent_commit_count": len(commits),
        },
        "quality_score": quality_score,
        "quality_breakdown": {
            "documentation": round(doc_score, 2),
            "testing_qa": round(test_score, 2),
            "devops_reproducibility": round(devops_score, 2),
            "engineering_hygiene": round(hygiene_score, 2),
            "originality_activity": round(orig_score, 2),
        },
        "commit_highlights": commits[:8],
        "readme_summary": readme_summary or None,
        "improvements": improvements,
    }


def _github_headers() -> Dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Prospect-Portfolio-Scanner/2.0",
    }
    if settings.GITHUB_TOKEN and settings.GITHUB_TOKEN.strip():
        headers["Authorization"] = f"Bearer {settings.GITHUB_TOKEN.strip()}"
    return headers


async def _fetch_file_content(
    client: httpx.AsyncClient,
    owner: str,
    repo: str,
    path: str,
) -> str:
    """Fetches and base64-decodes a single text file from GitHub Contents API."""
    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/contents/{path}"
    try:
        resp = await client.get(url)
        if resp.status_code != 200:
            return ""
        payload = resp.json()
        if isinstance(payload, dict) and payload.get("encoding") == "base64" and payload.get("content"):
            raw = base64.b64decode(payload["content"]).decode("utf-8", errors="ignore")
            return raw[:12000]
    except Exception:
        return ""
    return ""


async def scan_github_repositories(
    github_username: Optional[str] = None,
    repo_urls: Optional[List[str]] = None,
    max_repos: int = 6,
    include_forks: bool = False,
) -> Dict[str, Any]:
    """
    Scans a GitHub user's public repositories (or explicit GitHub repo URLs) via
    GitHub REST API without cloning repositories to disk.
    """
    headers = _github_headers()
    timeout = httpx.Timeout(float(settings.GITHUB_TIMEOUT_SECONDS), connect=8.0)
    rate_limit_remaining: Optional[int] = None
    repos_to_inspect: List[Dict[str, Any]] = []
    resolved_username = ""

    async with httpx.AsyncClient(headers=headers, timeout=timeout, follow_redirects=True) as client:
        if repo_urls:
            parsed_targets = [parse_github_repo_url(u) for u in repo_urls[:max_repos]]
            resolved_username = parsed_targets[0][0]
            for owner, repo in parsed_targets:
                resp = await client.get(f"{GITHUB_API_BASE}/repos/{owner}/{repo}")
                _check_rate_limit(resp)
                if resp.status_code == 404:
                    raise GitHubScannerError(f"Repository '{owner}/{repo}' not found or private.", status_code=404)
                if resp.status_code != 200:
                    raise GitHubScannerError(
                        f"GitHub API returned HTTP {resp.status_code} for '{owner}/{repo}'.",
                        status_code=502,
                    )
                rate_limit_remaining = _extract_rate_limit(resp)
                repos_to_inspect.append(resp.json())
        else:
            if not github_username:
                raise GitHubScannerError(
                    "Provide a GitHub username, repo_urls, or a resume containing a GitHub link.",
                    status_code=400,
                )
            resolved_username = parse_github_username(github_username)
            resp = await client.get(
                f"{GITHUB_API_BASE}/users/{resolved_username}/repos",
                params={"sort": "updated", "per_page": 30, "type": "owner"},
            )
            _check_rate_limit(resp)
            if resp.status_code == 404:
                raise GitHubScannerError(f"GitHub user '{resolved_username}' not found.", status_code=404)
            if resp.status_code != 200:
                raise GitHubScannerError(
                    f"GitHub API returned HTTP {resp.status_code} while listing repositories.",
                    status_code=502,
                )
            rate_limit_remaining = _extract_rate_limit(resp)
            raw_repos = resp.json()
            if not isinstance(raw_repos, list):
                raw_repos = []

            filtered = [
                r for r in raw_repos
                if (include_forks or not r.get("fork", False)) and not r.get("archived", False)
            ]
            # Prioritize recently pushed & starred original repositories
            filtered.sort(
                key=lambda r: (int(r.get("stargazers_count", 0) or 0), r.get("pushed_at") or ""),
                reverse=True,
            )
            repos_to_inspect = filtered[:max_repos]

        analyzed_repos: List[Dict[str, Any]] = []
        for repo_meta in repos_to_inspect:
            owner = (repo_meta.get("owner") or {}).get("login") or resolved_username
            repo_name = repo_meta.get("name", "")
            default_branch = repo_meta.get("default_branch") or "main"

            # 1. File tree (recursive=1 gives full structure in 1 API call)
            tree_paths: List[str] = []
            tree_resp = await client.get(
                f"{GITHUB_API_BASE}/repos/{owner}/{repo_name}/git/trees/{default_branch}",
                params={"recursive": "1"},
            )
            if tree_resp.status_code == 200:
                rate_limit_remaining = _extract_rate_limit(tree_resp) or rate_limit_remaining
                tree_data = tree_resp.json().get("tree", [])
                tree_paths = [item["path"] for item in tree_data[:400] if isinstance(item, dict) and "path" in item]

            # 2. Fetch key manifests only if present in tree (saves API quota!)
            path_lookup = {p.lower(): p for p in tree_paths}
            readme_path = next((p for lp, p in path_lookup.items() if lp in {"readme.md", "readme.rst", "readme.txt"}), None)
            req_path = path_lookup.get("requirements.txt")
            pyproj_path = path_lookup.get("pyproject.toml")
            pkg_path = path_lookup.get("package.json") or path_lookup.get("frontend/package.json")

            readme_text = await _fetch_file_content(client, owner, repo_name, readme_path) if readme_path else ""
            requirements_txt = await _fetch_file_content(client, owner, repo_name, req_path) if req_path else ""
            pyproject_toml = await _fetch_file_content(client, owner, repo_name, pyproj_path) if pyproj_path else ""
            package_json_str = await _fetch_file_content(client, owner, repo_name, pkg_path) if pkg_path else ""

            # 3. Recent commits (up to 8)
            commit_messages: List[str] = []
            commits_resp = await client.get(
                f"{GITHUB_API_BASE}/repos/{owner}/{repo_name}/commits",
                params={"per_page": 8},
            )
            if commits_resp.status_code == 200:
                rate_limit_remaining = _extract_rate_limit(commits_resp) or rate_limit_remaining
                for c in commits_resp.json():
                    msg = ((c.get("commit") or {}).get("message") or "").strip()
                    if msg and not msg.lower().startswith("merge "):
                        commit_messages.append(msg)

            analyzed = analyze_repository_artifacts(
                repo_meta=repo_meta,
                tree_paths=tree_paths,
                readme_text=readme_text,
                requirements_txt=requirements_txt,
                pyproject_toml=pyproject_toml,
                package_json_str=package_json_str,
                commit_messages=commit_messages,
            )
            analyzed_repos.append(analyzed)

    # Aggregate portfolio-wide skills & score
    agg_skills: List[str] = []
    seen_skills = set()
    for r in analyzed_repos:
        for s in r["detected_stack"]:
            if s.lower() not in seen_skills:
                seen_skills.add(s.lower())
                agg_skills.append(s)

    overall_score = (
        round(sum(r["quality_score"] for r in analyzed_repos) / len(analyzed_repos), 2)
        if analyzed_repos
        else 0.0
    )

    repos_with_tests = sum(1 for r in analyzed_repos if r["engineering_signals"].get("has_tests"))
    repos_with_ci = sum(1 for r in analyzed_repos if r["engineering_signals"].get("has_ci"))
    repos_with_docker = sum(1 for r in analyzed_repos if r["engineering_signals"].get("has_docker"))

    return {
        "github_username": resolved_username,
        "overall_portfolio_score": overall_score,
        "repos_scanned": len(analyzed_repos),
        "aggregated_skills": agg_skills,
        "summary": {
            "repos_with_tests": repos_with_tests,
            "repos_with_ci": repos_with_ci,
            "repos_with_docker": repos_with_docker,
            "total_stars": sum(r["stars"] for r in analyzed_repos),
        },
        "rate_limit_remaining": rate_limit_remaining,
        "repositories": analyzed_repos,
    }


def _extract_rate_limit(resp: httpx.Response) -> Optional[int]:
    val = resp.headers.get("x-ratelimit-remaining")
    if val is not None and val.isdigit():
        return int(val)
    return None


def _check_rate_limit(resp: httpx.Response) -> None:
    if resp.status_code in {403, 429}:
        remaining = _extract_rate_limit(resp)
        if remaining == 0 or "rate limit" in resp.text.lower():
            raise GitHubScannerError(
                "GitHub API rate limit exceeded. Set GITHUB_TOKEN in your .env file to increase the limit to 5,000 requests/hour.",
                status_code=429,
            )


def evaluate_portfolio_for_role(
    scan_id: int,
    github_username: str,
    overall_portfolio_score: float,
    repositories: List[Dict[str, Any]],
    resume_text: str,
    resume_profile: Dict[str, Any],
    structured_jd: Dict[str, Any],
    resume_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Compares both the candidate's resume AND their scanned GitHub repositories against a target JD.
    Surfaces undocumented strengths proven in code that are missing from the resume.
    """
    # 1. Base ATS Score (unchanged deterministic formula)
    base_feedback = calculate_ats_score(
        resume_text=resume_text,
        resume_profile=resume_profile,
        structured_jd=structured_jd,
        resume_id=resume_id,
    )

    req_skills = structured_jd.get("required_skills", [])
    pref_skills = structured_jd.get("preferred_skills", [])
    all_jd_skills = list(dict.fromkeys(req_skills + pref_skills))

    # Build union of manifest-verified repo skills
    repo_skill_map: Dict[str, List[str]] = {}
    for repo in repositories:
        for skill in repo.get("detected_stack", []):
            repo_skill_map.setdefault(skill.lower(), []).append(repo["repo_name"])

    resume_lower = resume_text.lower()
    matched_in_resume_and_code: List[str] = []
    undocumented_strengths: List[str] = []
    missing_everywhere: List[str] = []

    for skill in all_jd_skills:
        pat = r"(?<![a-zA-Z0-9])" + re.escape(skill.lower()) + r"(?![a-zA-Z0-9])"
        in_resume = bool(re.search(pat, resume_lower))
        in_code = skill.lower() in repo_skill_map
        if in_resume and in_code:
            matched_in_resume_and_code.append(skill)
        elif in_code and not in_resume:
            undocumented_strengths.append(skill)
        elif not in_resume and not in_code:
            missing_everywhere.append(skill)

    # 2. Compute Repo-Backed Potential ATS Score (if candidate adds verified repo evidence to resume)
    if undocumented_strengths:
        augmented_resume_text = resume_text + "\nVerified GitHub Project Stack: " + ", ".join(undocumented_strengths)
        potential_feedback = calculate_ats_score(
            resume_text=augmented_resume_text,
            resume_profile=resume_profile,
            structured_jd=structured_jd,
            resume_id=resume_id,
        )
        potential_score = max(base_feedback.score, potential_feedback.score)
    else:
        potential_score = base_feedback.score

    # 3. Rank each repository by JD relevance
    repo_matches: List[Dict[str, Any]] = []
    for repo in repositories:
        repo_skills_lower = {s.lower() for s in repo.get("detected_stack", [])}
        matched_jd = [s for s in all_jd_skills if s.lower() in repo_skills_lower]
        relevance = round((len(matched_jd) / len(all_jd_skills)) * 100.0, 2) if all_jd_skills else 50.0
        repo_matches.append({
            "repo_name": repo["repo_name"],
            "repo_url": repo["repo_url"],
            "quality_score": repo["quality_score"],
            "role_relevance_score": relevance,
            "matched_jd_skills": matched_jd,
            "improvements": repo.get("improvements", [])[:3],
        })

    repo_matches.sort(key=lambda r: (r["role_relevance_score"], r["quality_score"]), reverse=True)

    # 4. Actionable Recommendations
    resume_recs: List[str] = []
    if undocumented_strengths:
        sample_repos = sorted({
            rname
            for sk in undocumented_strengths[:4]
            for rname in repo_skill_map.get(sk.lower(), [])[:1]
        })
        resume_recs.append(
            f"Highlight undocumented code strengths on your resume: {', '.join(undocumented_strengths[:5])} "
            f"(verified in repositories: {', '.join(sample_repos)})."
        )
    if repo_matches and repo_matches[0]["matched_jd_skills"]:
        top_repo = repo_matches[0]
        resume_recs.append(
            f"Feature '{top_repo['repo_name']}' prominently in your Projects section — it proves "
            f"{', '.join(top_repo['matched_jd_skills'][:5])} for this role."
        )
    if missing_everywhere:
        resume_recs.append(
            f"Skills missing from both your resume and scanned repos: {', '.join(missing_everywhere[:4])}. "
            "Do not fabricate them; consider building a small focused project if targeting this role."
        )
    if not resume_recs:
        resume_recs.append("Your resume and GitHub portfolio are strongly aligned with the target role.")

    repo_recs: List[str] = []
    for rm in repo_matches[:2]:
        for imp in rm["improvements"][:2]:
            repo_recs.append(f"[{rm['repo_name']}] {imp}")
    if not repo_recs:
        repo_recs.append("Top matched repositories already exhibit strong testing, CI/CD, and documentation signals.")

    return {
        "scan_id": scan_id,
        "github_username": github_username,
        "job_title": structured_jd.get("title") or "Software Engineer",
        "company": structured_jd.get("company"),
        "base_ats_score": base_feedback.score,
        "repo_backed_potential_score": round(potential_score, 2),
        "score_uplift": round(potential_score - base_feedback.score, 2),
        "portfolio_quality_score": overall_portfolio_score,
        "matched_in_resume_and_code": matched_in_resume_and_code,
        "undocumented_strengths": undocumented_strengths,
        "missing_everywhere": missing_everywhere,
        "repo_matches": repo_matches,
        "resume_recommendations": resume_recs,
        "repo_recommendations": repo_recs,
    }


def draft_bullets_from_commits(
    repo_name: str,
    repo_url: str,
    verified_stack: List[str],
    commit_highlights: List[str],
    readme_summary: Optional[str] = None,
    target_role: Optional[str] = None,
    max_bullets: int = 3,
) -> Dict[str, Any]:
    """
    Converts verified commit messages and manifest-proven technologies into
    truthful, ATS-ready resume bullets. Never fabricates metrics, stars, or
    unverified frameworks.
    """
    commits = [c.strip() for c in commit_highlights if c and c.strip()][:8]
    stack_str = ", ".join(verified_stack[:6]) if verified_stack else "verified project stack"
    mode = "deterministic_grounded"
    bullets: List[str] = []

    if llm_client.is_configured() and commits:
        system_prompt = (
            "You are an expert technical resume writer.\n"
            "STRICT ANTI-HALLUCINATION RULES:\n"
            "1. Use ONLY technologies explicitly listed in VERIFIED STACK and work explicitly described in COMMITS or README SUMMARY.\n"
            "2. NEVER invent percentages, user counts, latency numbers, stars, or technologies not present in the input.\n"
            f"3. Return exactly {max_bullets} concise resume bullet points, each starting with '- '."
        )
        user_prompt = (
            f"Repository: {repo_name}\n"
            f"Target Role: {target_role or 'Software Engineer'}\n"
            f"VERIFIED STACK: {stack_str}\n"
            f"README SUMMARY: {readme_summary or 'N/A'}\n"
            "COMMITS:\n" + "\n".join(f"- {c}" for c in commits)
        )
        try:
            raw = llm_client.generate(prompt=user_prompt, system_prompt=system_prompt, max_tokens=500, temperature=0.1)
            parsed = [
                line.lstrip("-*• ").strip()
                for line in raw.splitlines()
                if line.strip().startswith(("-", "*", "•"))
            ]
            if parsed:
                bullets = parsed[:max_bullets]
                mode = "ai_grounded"
        except Exception:
            pass

    if not bullets:
        # Deterministic grounded synthesis directly from verified commits + stack
        if commits:
            for msg in commits[:max_bullets]:
                clean_msg = re.sub(r"^(feat|fix|chore|refactor|test|docs|ci)(\([^)]+\))?:\s*", "", msg, flags=re.I)
                clean_msg = clean_msg.rstrip(".")
                if clean_msg:
                    clean_msg = clean_msg[0].upper() + clean_msg[1:]
                    if verified_stack:
                        bullets.append(
                            f"Engineered {repo_name} enhancement: {clean_msg} using {', '.join(verified_stack[:3])}."
                        )
                    else:
                        bullets.append(f"Delivered {repo_name} improvement: {clean_msg}.")
        else:
            desc = (readme_summary or f"Built {repo_name}").rstrip(".")
            bullets.append(f"Built {repo_name} ({desc}) utilizing {stack_str}.")

    return {
        "repo_name": repo_name,
        "repo_url": repo_url,
        "mode": mode,
        "verified_stack": verified_stack,
        "source_commits": commits,
        "bullets": bullets[:max_bullets],
        "grounding_note": (
            "All drafted bullets are grounded exclusively in manifest-verified dependencies, "
            "repository structure, and commit history. No metrics or unverified skills were fabricated."
        ),
    }
