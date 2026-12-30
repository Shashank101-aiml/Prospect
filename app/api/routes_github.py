from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.database import get_async_db
from app.models.github_scan import GitHubProfileScan, ScannedRepository
from app.models.job import Job
from app.models.resume import Resume
from app.schemas.github_scan import (
    CommitToBulletsRequest,
    CommitToBulletsResponse,
    GitHubScanRequest,
    GitHubScanResponse,
    RepoRoleEvaluationRequest,
    RepoRoleEvaluationResponse,
)
from app.schemas.job import StructuredJobDescription
from app.services.github_scanner import (
    GitHubScannerError,
    draft_bullets_from_commits,
    evaluate_portfolio_for_role,
    scan_github_repositories,
)
from app.utils.jd_parser import normalize_jd
from app.vector_store.chroma_client import chroma_client

router = APIRouter()


@router.post("/github/scan", response_model=GitHubScanResponse)
async def scan_github_profile(
    req: GitHubScanRequest,
    db: AsyncSession = Depends(get_async_db),
):
    """
    Scans a GitHub user's public repositories (or explicit GitHub repo URLs),
    extracts manifest-verified stacks & engineering hygiene signals, stores the scan,
    and indexes repository evidence into ChromaDB.
    """
    resolved_username = req.github_username
    resolved_resume_id = req.resume_id

    # Auto-resolve GitHub URL from specified or active resume if not provided explicitly
    if not resolved_username and not req.repo_urls:
        resume_obj = None
        if req.resume_id:
            res = await db.execute(select(Resume).where(Resume.id == req.resume_id))
            resume_obj = res.scalar_one_or_none()
            if not resume_obj:
                raise HTTPException(status_code=404, detail=f"Resume ID {req.resume_id} not found.")
        else:
            res = await db.execute(select(Resume).where(Resume.is_active == True).order_by(Resume.created_at.desc()))
            resume_obj = res.scalar_one_or_none()
            if not resume_obj:
                res = await db.execute(select(Resume).order_by(Resume.created_at.desc()))
                resume_obj = res.scalar_one_or_none()

        if resume_obj:
            resolved_resume_id = resume_obj.id
            gh_link = (resume_obj.structured_profile or {}).get("contact_info", {}).get("github")
            if gh_link:
                resolved_username = gh_link

    if not resolved_username and not req.repo_urls:
        raise HTTPException(
            status_code=400,
            detail="No GitHub username or repository URLs provided, and no GitHub link found on the active resume.",
        )

    try:
        scan_result = await scan_github_repositories(
            github_username=resolved_username,
            repo_urls=req.repo_urls,
            max_repos=req.max_repos,
            include_forks=req.include_forks,
        )
    except GitHubScannerError as gse:
        raise HTTPException(status_code=gse.status_code, detail=str(gse))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"GitHub scan failed: {str(exc)}")

    scan_db = GitHubProfileScan(
        resume_id=resolved_resume_id,
        github_username=scan_result["github_username"],
        overall_portfolio_score=scan_result["overall_portfolio_score"],
        repos_scanned=scan_result["repos_scanned"],
        aggregated_skills=scan_result["aggregated_skills"],
        summary=scan_result["summary"],
        rate_limit_remaining=scan_result["rate_limit_remaining"],
    )
    db.add(scan_db)
    await db.flush()

    for repo_data in scan_result["repositories"]:
        db.add(
            ScannedRepository(
                scan_id=scan_db.id,
                repo_name=repo_data["repo_name"],
                full_name=repo_data["full_name"],
                repo_url=repo_data["repo_url"],
                description=repo_data["description"],
                is_fork=repo_data["is_fork"],
                primary_language=repo_data["primary_language"],
                stars=repo_data["stars"],
                forks_count=repo_data["forks_count"],
                last_pushed_at=repo_data["last_pushed_at"],
                detected_stack=repo_data["detected_stack"],
                engineering_signals=repo_data["engineering_signals"],
                quality_score=repo_data["quality_score"],
                quality_breakdown=repo_data["quality_breakdown"],
                commit_highlights=repo_data["commit_highlights"],
                readme_summary=repo_data["readme_summary"],
                improvements=repo_data["improvements"],
            )
        )

    await db.commit()
    await db.refresh(scan_db)

    # Index repository evidence into ChromaDB (non-fatal)
    try:
        chroma_client.add_repo_scan(
            scan_id=scan_db.id,
            repositories=scan_result["repositories"],
            resume_id=resolved_resume_id,
        )
    except Exception as exc:
        print(f"Warning: Failed to index GitHub scan in ChromaDB: {exc}")

    return scan_db


@router.get("/github/scans/latest", response_model=GitHubScanResponse)
async def get_latest_github_scan(db: AsyncSession = Depends(get_async_db)):
    """Returns the most recent saved GitHub repository portfolio scan."""
    res = await db.execute(select(GitHubProfileScan).order_by(GitHubProfileScan.scanned_at.desc()).limit(1))
    scan_db = res.scalar_one_or_none()
    if not scan_db:
        raise HTTPException(status_code=404, detail="No GitHub scans found. Run a scan first.")
    return scan_db


@router.get("/github/scans/{scan_id}", response_model=GitHubScanResponse)
async def get_github_scan(scan_id: int, db: AsyncSession = Depends(get_async_db)):
    """Returns a specific GitHub portfolio scan by ID."""
    res = await db.execute(select(GitHubProfileScan).where(GitHubProfileScan.id == scan_id))
    scan_db = res.scalar_one_or_none()
    if not scan_db:
        raise HTTPException(status_code=404, detail=f"GitHub scan ID {scan_id} not found.")
    return scan_db


@router.post("/github/evaluate-role", response_model=RepoRoleEvaluationResponse)
async def evaluate_github_for_role(
    req: RepoRoleEvaluationRequest,
    db: AsyncSession = Depends(get_async_db),
):
    """
    Evaluates a candidate's scanned GitHub repositories alongside their resume
    against a target job description to quantify repo-backed role fit and
    surface undocumented code strengths.
    """
    # 1. Resolve GitHub Scan
    if req.scan_id:
        s_res = await db.execute(select(GitHubProfileScan).where(GitHubProfileScan.id == req.scan_id))
        scan_db = s_res.scalar_one_or_none()
    else:
        s_res = await db.execute(select(GitHubProfileScan).order_by(GitHubProfileScan.scanned_at.desc()).limit(1))
        scan_db = s_res.scalar_one_or_none()

    if not scan_db:
        raise HTTPException(status_code=404, detail="No GitHub scan found. Scan a GitHub profile first.")

    # 2. Resolve Resume
    resume_obj = None
    if req.resume_id:
        r_res = await db.execute(select(Resume).where(Resume.id == req.resume_id))
        resume_obj = r_res.scalar_one_or_none()
        if not resume_obj:
            raise HTTPException(status_code=404, detail=f"Resume ID {req.resume_id} not found.")
    else:
        r_res = await db.execute(select(Resume).where(Resume.is_active == True).order_by(Resume.created_at.desc()))
        resume_obj = r_res.scalar_one_or_none()
        if not resume_obj:
            r_res = await db.execute(select(Resume).order_by(Resume.created_at.desc()))
            resume_obj = r_res.scalar_one_or_none()

    if not resume_obj:
        raise HTTPException(status_code=400, detail="No resume available. Upload a resume first.")

    # 3. Resolve Target Job Description
    structured: StructuredJobDescription
    if req.job_id:
        j_res = await db.execute(select(Job).where(Job.id == req.job_id))
        job_obj = j_res.scalar_one_or_none()
        if not job_obj:
            raise HTTPException(status_code=404, detail=f"Job ID {req.job_id} not found.")
        structured = (
            StructuredJobDescription(**job_obj.structured_jd)
            if job_obj.structured_jd
            else normalize_jd(job_obj.raw_description, source_url=job_obj.source_url)
        )
    elif req.job_text and len(req.job_text.strip()) >= 20:
        structured = normalize_jd(req.job_text.strip())
    else:
        raise HTTPException(status_code=400, detail="Provide job_id or job_text (at least 20 characters).")

    repo_dicts = [
        {
            "repo_name": r.repo_name,
            "repo_url": r.repo_url,
            "detected_stack": r.detected_stack or [],
            "quality_score": r.quality_score,
            "improvements": r.improvements or [],
        }
        for r in scan_db.repositories
    ]

    result = evaluate_portfolio_for_role(
        scan_id=scan_db.id,
        github_username=scan_db.github_username,
        overall_portfolio_score=scan_db.overall_portfolio_score,
        repositories=repo_dicts,
        resume_text=resume_obj.raw_text,
        resume_profile=resume_obj.structured_profile or {},
        structured_jd=structured.model_dump(),
        resume_id=resume_obj.id,
    )
    return RepoRoleEvaluationResponse(**result)


@router.post("/github/commits-to-bullets", response_model=CommitToBulletsResponse)
async def convert_commits_to_bullets(
    req: CommitToBulletsRequest,
    db: AsyncSession = Depends(get_async_db),
):
    """
    Drafts grounded, anti-hallucination resume bullets from a scanned repository's
    commit history and manifest-verified tech stack.
    """
    if req.scan_id:
        s_res = await db.execute(select(GitHubProfileScan).where(GitHubProfileScan.id == req.scan_id))
        scan_db = s_res.scalar_one_or_none()
    else:
        s_res = await db.execute(select(GitHubProfileScan).order_by(GitHubProfileScan.scanned_at.desc()).limit(1))
        scan_db = s_res.scalar_one_or_none()

    if not scan_db:
        raise HTTPException(status_code=404, detail="No GitHub scan found. Scan a GitHub profile first.")

    target_repo = next(
        (r for r in scan_db.repositories if r.repo_name.lower() == req.repo_name.strip().lower()),
        None,
    )
    if not target_repo:
        raise HTTPException(
            status_code=404,
            detail=f"Repository '{req.repo_name}' not found in scan #{scan_db.id}.",
        )

    drafted = draft_bullets_from_commits(
        repo_name=target_repo.repo_name,
        repo_url=target_repo.repo_url,
        verified_stack=target_repo.detected_stack or [],
        commit_highlights=target_repo.commit_highlights or [],
        readme_summary=target_repo.readme_summary or target_repo.description,
        target_role=req.target_role,
        max_bullets=req.max_bullets,
    )
    return CommitToBulletsResponse(**drafted)
