import React, { useEffect, useState } from 'react';
import {
  GitBranch,
  Search,
  Sparkles,
  CheckCircle2,
  AlertTriangle,
  ExternalLink,
  Code2,
  ShieldCheck,
  Wand2,
  Copy,
  Check,
  Star,
  Layers,
} from 'lucide-react';
import { githubApi } from '../services/githubApi';
import { jobsApi } from '../services/jobsApi';
import {
  CommitToBulletsResponse,
  GitHubScanResponse,
  Job,
  RepoRoleEvaluationResponse,
} from '../types';
import { LoadingSpinner } from '../components/ui/LoadingSpinner';
import { extractErrorMessage } from '../lib/api';

export const PortfolioPage: React.FC = () => {
  const [usernameInput, setUsernameInput] = useState('');
  const [maxRepos, setMaxRepos] = useState(6);
  const [includeForks, setIncludeForks] = useState(false);

  const [scanning, setScanning] = useState(false);
  const [loadingLatest, setLoadingLatest] = useState(true);
  const [scan, setScan] = useState<GitHubScanResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Role-Fit Evaluation state
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<number | ''>('');
  const [useCustomJd, setUseCustomJd] = useState(false);
  const [customJdText, setCustomJdText] = useState('');
  const [evaluatingRole, setEvaluatingRole] = useState(false);
  const [roleEval, setRoleEval] = useState<RepoRoleEvaluationResponse | null>(null);

  // Commit-to-bullet state
  const [draftingRepo, setDraftingRepo] = useState<string | null>(null);
  const [bulletResult, setBulletResult] = useState<CommitToBulletsResponse | null>(null);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  useEffect(() => {
    async function init() {
      try {
        const [latestScan, jobsResp] = await Promise.allSettled([
          githubApi.getLatestScan(),
          jobsApi.listJobs({ limit: 50 }),
        ]);
        if (latestScan.status === 'fulfilled') {
          setScan(latestScan.value);
          setUsernameInput(latestScan.value.github_username);
        }
        if (jobsResp.status === 'fulfilled') {
          setJobs(jobsResp.value.items);
        }
      } finally {
        setLoadingLatest(false);
      }
    }
    init();
  }, []);

  const handleScanSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setScanning(true);
      setError(null);
      setSuccessMsg(null);
      setRoleEval(null);
      setBulletResult(null);

      const res = await githubApi.scanProfile({
        github_username: usernameInput.trim() || undefined,
        max_repos: maxRepos,
        include_forks: includeForks,
      });
      setScan(res);
      setUsernameInput(res.github_username);
      setSuccessMsg(
        `Scanned ${res.repos_scanned} repositories for @${res.github_username} (Portfolio Score: ${res.overall_portfolio_score}/100).`
      );
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setScanning(false);
    }
  };

  const handleEvaluateRole = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!scan) return;
    if (!useCustomJd && !selectedJobId) {
      setError('Please select a saved job or paste a custom job description.');
      return;
    }
    if (useCustomJd && customJdText.trim().length < 20) {
      setError('Job description must be at least 20 characters.');
      return;
    }

    try {
      setEvaluatingRole(true);
      setError(null);
      const res = await githubApi.evaluateRole({
        scan_id: scan.id,
        job_id: useCustomJd ? undefined : Number(selectedJobId),
        job_text: useCustomJd ? customJdText.trim() : undefined,
      });
      setRoleEval(res);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setEvaluatingRole(false);
    }
  };

  const handleDraftBullets = async (repoName: string) => {
    if (!scan) return;
    try {
      setDraftingRepo(repoName);
      setError(null);
      const res = await githubApi.commitsToBullets({
        scan_id: scan.id,
        repo_name: repoName,
        target_role: roleEval?.job_title,
        max_bullets: 3,
      });
      setBulletResult(res);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setDraftingRepo(null);
    }
  };

  const handleCopyBullet = (text: string, idx: number) => {
    navigator.clipboard?.writeText(text);
    setCopiedIdx(idx);
    setTimeout(() => setCopiedIdx(null), 1500);
  };

  return (
    <div className="space-y-8 max-w-6xl mx-auto">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold text-slate-900 tracking-tight flex items-center gap-2.5">
          <GitBranch className="w-6 h-6 text-indigo-600" />
          GitHub Repository & Portfolio Scanner
        </h1>
        <p className="text-sm text-slate-500 mt-1">
          Inspect public GitHub repositories via dependency manifests, CI/CD, tests, and commit history to surface
          verified engineering strengths and measure role fit.
        </p>
      </div>

      {/* Alerts */}
      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 flex items-start gap-3 text-rose-800 text-sm">
          <AlertTriangle className="w-5 h-5 flex-shrink-0 text-rose-600 mt-0.5" />
          <div className="flex-1">
            <p className="font-semibold">Scanner Alert</p>
            <p className="text-rose-600 mt-0.5 whitespace-pre-wrap">{error}</p>
          </div>
        </div>
      )}

      {successMsg && (
        <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex items-start gap-3 text-emerald-800 text-sm">
          <CheckCircle2 className="w-5 h-5 flex-shrink-0 text-emerald-600 mt-0.5" />
          <div className="flex-1">
            <p className="font-semibold">{successMsg}</p>
          </div>
        </div>
      )}

      {/* Scan Form */}
      <div className="bg-white p-6 sm:p-8 rounded-2xl border border-slate-200 shadow-sm">
        <form onSubmit={handleScanSubmit} className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4 items-end">
            <div className="md:col-span-2">
              <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                GitHub Username or Profile URL
              </label>
              <input
                type="text"
                value={usernameInput}
                onChange={(e) => setUsernameInput(e.target.value)}
                placeholder="e.g. octocat or https://github.com/octocat (leave blank to use active resume)"
                className="w-full px-3.5 py-2.5 text-sm border border-slate-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                Max Repositories
              </label>
              <select
                value={maxRepos}
                onChange={(e) => setMaxRepos(Number(e.target.value))}
                className="w-full px-3.5 py-2.5 text-sm border border-slate-200 rounded-xl bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
              >
                <option value={4}>Top 4 repos</option>
                <option value={6}>Top 6 repos</option>
                <option value={10}>Top 10 repos</option>
              </select>
            </div>

            <div>
              <button
                type="submit"
                disabled={scanning}
                className="w-full px-5 py-2.5 text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 rounded-xl shadow-sm transition-colors disabled:opacity-50 flex items-center justify-center gap-2"
              >
                {scanning ? (
                  <>
                    <LoadingSpinner size="sm" className="p-0 text-white" />
                    <span>Scanning Repos...</span>
                  </>
                ) : (
                  <>
                    <Search className="w-4 h-4" />
                    <span>Scan GitHub Portfolio</span>
                  </>
                )}
              </button>
            </div>
          </div>

          <label className="inline-flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
            <input
              type="checkbox"
              checked={includeForks}
              onChange={(e) => setIncludeForks(e.target.checked)}
              className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
            />
            <span>Include forked repositories (excluded by default to measure original work)</span>
          </label>
        </form>
      </div>

      {loadingLatest && !scan && (
        <LoadingSpinner message="Checking for recent GitHub portfolio scans..." />
      )}

      {/* Scan Overview & Repositories */}
      {scan && (
        <div className="space-y-6">
          {/* KPI Summary Row */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
              <span className="text-xs font-semibold text-slate-500 uppercase">Portfolio Quality</span>
              <div className="text-3xl font-bold text-indigo-700 mt-1">
                {scan.overall_portfolio_score}
                <span className="text-sm font-medium text-slate-400"> / 100</span>
              </div>
              <p className="text-xs text-slate-500 mt-1">@{scan.github_username}</p>
            </div>

            <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
              <span className="text-xs font-semibold text-slate-500 uppercase">Repos Analyzed</span>
              <div className="text-3xl font-bold text-slate-900 mt-1">{scan.repos_scanned}</div>
              <p className="text-xs text-slate-500 mt-1">
                {scan.summary?.repos_with_tests ?? 0} with automated tests
              </p>
            </div>

            <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
              <span className="text-xs font-semibold text-slate-500 uppercase">DevOps Maturity</span>
              <div className="text-3xl font-bold text-emerald-700 mt-1">
                {scan.summary?.repos_with_ci ?? 0} CI · {scan.summary?.repos_with_docker ?? 0} Docker
              </div>
              <p className="text-xs text-slate-500 mt-1">Verified workflow & container files</p>
            </div>

            <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm">
              <span className="text-xs font-semibold text-slate-500 uppercase">Verified Tech Stack</span>
              <div className="text-3xl font-bold text-slate-900 mt-1">{scan.aggregated_skills.length}</div>
              <p className="text-xs text-slate-500 mt-1">Skills proven in manifests & code</p>
            </div>
          </div>

          {/* Aggregated Verified Stack */}
          {scan.aggregated_skills.length > 0 && (
            <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm">
              <h2 className="text-sm font-bold text-slate-900 mb-3 flex items-center gap-2">
                <Layers className="w-4 h-4 text-indigo-600" />
                Manifest-Verified Technologies ({scan.aggregated_skills.length})
              </h2>
              <div className="flex flex-wrap gap-2">
                {scan.aggregated_skills.map((skill, idx) => (
                  <span
                    key={idx}
                    className="px-2.5 py-1 text-xs font-semibold bg-indigo-50 text-indigo-700 rounded-lg border border-indigo-100"
                  >
                    {skill}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Role-Fit Evaluator Card */}
          <div className="bg-white p-6 sm:p-8 rounded-2xl border border-slate-200 shadow-sm space-y-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
                  <Sparkles className="w-5 h-5 text-indigo-600" />
                  Evaluate Portfolio & Resume Fit Against a Target Role
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Quantifies your current ATS score vs. potential score if verified GitHub strengths are highlighted.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setUseCustomJd((prev) => !prev)}
                className="text-xs font-semibold text-indigo-600 hover:text-indigo-800 self-start sm:self-auto"
              >
                {useCustomJd ? 'Select Saved Job' : '+ Paste Custom JD'}
              </button>
            </div>

            <form onSubmit={handleEvaluateRole} className="space-y-4">
              {useCustomJd ? (
                <textarea
                  rows={4}
                  value={customJdText}
                  onChange={(e) => setCustomJdText(e.target.value)}
                  placeholder="Paste target job description requirements (Python, FastAPI, Docker, Playwright, etc.)..."
                  className="w-full px-3.5 py-2.5 text-sm border border-slate-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              ) : (
                <select
                  value={selectedJobId}
                  onChange={(e) => setSelectedJobId(e.target.value ? Number(e.target.value) : '')}
                  className="w-full px-3.5 py-2.5 text-sm border border-slate-200 rounded-xl bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                >
                  <option value="">-- Choose a saved job --</option>
                  {jobs.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.title} at {j.company || 'Company'}
                    </option>
                  ))}
                </select>
              )}

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={evaluatingRole}
                  className="px-5 py-2.5 text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-700 rounded-xl shadow-sm transition-colors disabled:opacity-50 flex items-center gap-2"
                >
                  {evaluatingRole ? 'Analyzing Role Fit...' : 'Analyze Code + Resume Fit'}
                </button>
              </div>
            </form>

            {roleEval && (
              <div className="pt-4 border-t border-slate-100 space-y-5">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div className="p-4 bg-slate-50 rounded-xl border border-slate-200">
                    <span className="text-xs text-slate-500 block">Base Resume ATS Score</span>
                    <span className="text-2xl font-bold text-slate-800">{roleEval.base_ats_score}%</span>
                  </div>
                  <div className="p-4 bg-emerald-50 rounded-xl border border-emerald-200">
                    <span className="text-xs text-emerald-700 font-semibold block">Repo-Backed Potential Score</span>
                    <span className="text-2xl font-bold text-emerald-800">
                      {roleEval.repo_backed_potential_score}%
                    </span>
                    {roleEval.score_uplift > 0 && (
                      <span className="ml-2 text-xs font-bold text-emerald-700">
                        (+{roleEval.score_uplift} pts)
                      </span>
                    )}
                  </div>
                  <div className="p-4 bg-indigo-50 rounded-xl border border-indigo-200">
                    <span className="text-xs text-indigo-700 font-semibold block">Undocumented Code Strengths</span>
                    <span className="text-2xl font-bold text-indigo-900">
                      {roleEval.undocumented_strengths.length}
                    </span>
                    <span className="text-xs text-indigo-600 block">Proven in GitHub, missing on CV</span>
                  </div>
                </div>

                {roleEval.undocumented_strengths.length > 0 && (
                  <div className="p-4 bg-amber-50/70 rounded-xl border border-amber-200">
                    <h3 className="text-xs font-bold text-amber-900 uppercase mb-2">
                      Hidden Strengths Found in Your Repositories
                    </h3>
                    <div className="flex flex-wrap gap-1.5">
                      {roleEval.undocumented_strengths.map((sk, i) => (
                        <span
                          key={i}
                          className="px-2.5 py-1 text-xs font-semibold bg-white text-amber-900 border border-amber-300 rounded-lg"
                        >
                          + {sk}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                  <div className="p-4 bg-slate-50 rounded-xl border border-slate-200 space-y-1.5">
                    <h3 className="font-bold text-slate-900">Resume Upgrade Recommendations</h3>
                    <ul className="list-disc list-inside text-slate-700 space-y-1">
                      {roleEval.resume_recommendations.map((rec, i) => (
                        <li key={i}>{rec}</li>
                      ))}
                    </ul>
                  </div>
                  <div className="p-4 bg-slate-50 rounded-xl border border-slate-200 space-y-1.5">
                    <h3 className="font-bold text-slate-900">Repository Upgrade Recommendations</h3>
                    <ul className="list-disc list-inside text-slate-700 space-y-1">
                      {roleEval.repo_recommendations.map((rec, i) => (
                        <li key={i}>{rec}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Grounded Commit-to-Bullet Output Panel */}
          {bulletResult && (
            <div className="bg-indigo-950 text-white p-6 rounded-2xl shadow-md space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-indigo-300">
                    Grounded Commit-to-Bullet Synthesis · {bulletResult.mode}
                  </span>
                  <h3 className="text-lg font-bold mt-0.5">{bulletResult.repo_name}</h3>
                </div>
                <ShieldCheck className="w-6 h-6 text-emerald-400" />
              </div>

              <ul className="space-y-2.5">
                {bulletResult.bullets.map((b, idx) => (
                  <li
                    key={idx}
                    className="p-3 bg-white/10 rounded-xl border border-white/15 flex items-start justify-between gap-3 text-xs leading-relaxed"
                  >
                    <span>• {b}</span>
                    <button
                      type="button"
                      onClick={() => handleCopyBullet(b, idx)}
                      className="p-1.5 rounded-lg bg-white/10 hover:bg-white/20 text-indigo-100 flex-shrink-0"
                      title="Copy bullet"
                    >
                      {copiedIdx === idx ? <Check className="w-3.5 h-3.5 text-emerald-300" /> : <Copy className="w-3.5 h-3.5" />}
                    </button>
                  </li>
                ))}
              </ul>
              <p className="text-[11px] text-indigo-200 italic">{bulletResult.grounding_note}</p>
            </div>
          )}

          {/* Scanned Repository Cards */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {scan.repositories.map((repo) => (
              <div
                key={repo.id}
                className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm flex flex-col justify-between gap-4"
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <a
                        href={repo.repo_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-base font-bold text-slate-900 hover:text-indigo-600 inline-flex items-center gap-1.5"
                      >
                        <Code2 className="w-4 h-4 text-indigo-600" />
                        <span>{repo.repo_name}</span>
                        <ExternalLink className="w-3.5 h-3.5 text-slate-400" />
                      </a>
                      <p className="text-xs text-slate-500 mt-1 line-clamp-2">
                        {repo.description || repo.readme_summary || 'No description provided.'}
                      </p>
                    </div>
                    <div className="text-right flex-shrink-0">
                      <span className="inline-block px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-700 font-bold text-xs border border-indigo-100">
                        {repo.quality_score}/100
                      </span>
                      <div className="text-[11px] text-slate-400 mt-1 inline-flex items-center gap-1 justify-end w-full">
                        <Star className="w-3 h-3 text-amber-400" />
                        <span>{repo.stars}</span>
                      </div>
                    </div>
                  </div>

                  {/* Engineering Signal Pills */}
                  <div className="flex flex-wrap gap-1.5 text-[11px] font-semibold">
                    <span
                      className={`px-2 py-0.5 rounded-md border ${
                        repo.engineering_signals.has_tests
                          ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                          : 'bg-slate-50 text-slate-400 border-slate-200'
                      }`}
                    >
                      {repo.engineering_signals.has_tests ? '✓ Tests' : '× No Tests'}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-md border ${
                        repo.engineering_signals.has_ci
                          ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                          : 'bg-slate-50 text-slate-400 border-slate-200'
                      }`}
                    >
                      {repo.engineering_signals.has_ci ? '✓ CI/CD' : '× No CI'}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-md border ${
                        repo.engineering_signals.has_docker
                          ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                          : 'bg-slate-50 text-slate-400 border-slate-200'
                      }`}
                    >
                      {repo.engineering_signals.has_docker ? '✓ Docker' : '× No Docker'}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-md border ${
                        repo.engineering_signals.has_readme
                          ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                          : 'bg-slate-50 text-slate-400 border-slate-200'
                      }`}
                    >
                      {repo.engineering_signals.has_readme ? '✓ README' : '× No README'}
                    </span>
                  </div>

                  {/* Detected Stack */}
                  {repo.detected_stack.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {repo.detected_stack.slice(0, 8).map((s, idx) => (
                        <span
                          key={idx}
                          className="px-2 py-0.5 text-[11px] font-medium bg-slate-100 text-slate-700 rounded-md"
                        >
                          {s}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                <div className="pt-3 border-t border-slate-100 flex items-center justify-between gap-2">
                  <span className="text-[11px] text-slate-400">
                    {repo.commit_highlights.length} recent commits analyzed
                  </span>
                  <button
                    type="button"
                    onClick={() => handleDraftBullets(repo.repo_name)}
                    disabled={draftingRepo === repo.repo_name}
                    className="px-3 py-1.5 text-xs font-semibold rounded-lg bg-indigo-50 hover:bg-indigo-100 text-indigo-700 transition-colors inline-flex items-center gap-1.5 disabled:opacity-50"
                  >
                    <Wand2 className="w-3.5 h-3.5" />
                    <span>{draftingRepo === repo.repo_name ? 'Drafting...' : 'Draft Resume Bullets'}</span>
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
