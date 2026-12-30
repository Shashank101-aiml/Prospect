from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Text, Boolean, Float, JSON, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.database import Base


class GitHubProfileScan(Base):
    __tablename__ = "github_profile_scans"

    id = Column(Integer, primary_key=True, index=True)
    resume_id = Column(Integer, ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True, index=True)
    github_username = Column(String(120), nullable=False, index=True)
    overall_portfolio_score = Column(Float, default=0.0, nullable=False)
    repos_scanned = Column(Integer, default=0, nullable=False)
    aggregated_skills = Column(JSON, default=list)
    summary = Column(JSON, nullable=True)
    rate_limit_remaining = Column(Integer, nullable=True)
    scanned_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    repositories = relationship(
        "ScannedRepository",
        back_populates="scan",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class ScannedRepository(Base):
    __tablename__ = "scanned_repositories"

    id = Column(Integer, primary_key=True, index=True)
    scan_id = Column(Integer, ForeignKey("github_profile_scans.id", ondelete="CASCADE"), nullable=False, index=True)
    repo_name = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=False)
    repo_url = Column(String(512), nullable=False)
    description = Column(Text, nullable=True)
    is_fork = Column(Boolean, default=False, nullable=False)
    primary_language = Column(String(64), nullable=True)
    stars = Column(Integer, default=0, nullable=False)
    forks_count = Column(Integer, default=0, nullable=False)
    last_pushed_at = Column(String(64), nullable=True)
    detected_stack = Column(JSON, default=list)
    engineering_signals = Column(JSON, default=dict)
    quality_score = Column(Float, default=0.0, nullable=False)
    quality_breakdown = Column(JSON, default=dict)
    commit_highlights = Column(JSON, default=list)
    readme_summary = Column(Text, nullable=True)
    improvements = Column(JSON, default=list)

    scan = relationship("GitHubProfileScan", back_populates="repositories")
