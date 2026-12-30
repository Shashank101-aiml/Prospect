import { test, expect } from '@playwright/test';

test.describe('Workflow 8: GitHub Repository Scanner & Role-Fit Evaluation', () => {
  test('should scan a GitHub portfolio, draft grounded bullets, and analyze role fit', async ({ page }) => {
    const mockScan = {
      id: 42,
      github_username: 'synthetic-dev',
      overall_portfolio_score: 91.5,
      repos_scanned: 1,
      aggregated_skills: ['Python', 'FastAPI', 'Docker', 'Playwright', 'GitHub Actions'],
      summary: {
        repos_with_tests: 1,
        repos_with_ci: 1,
        repos_with_docker: 1,
        total_stars: 8,
      },
      rate_limit_remaining: 4980,
      scanned_at: new Date().toISOString(),
      repositories: [
        {
          id: 101,
          repo_name: 'prospect',
          full_name: 'synthetic-dev/prospect',
          repo_url: 'https://github.com/synthetic-dev/prospect',
          description: 'AI career workspace with FastAPI, React, and Playwright E2E suite',
          is_fork: false,
          primary_language: 'Python',
          stars: 8,
          forks_count: 1,
          last_pushed_at: '2026-12-29T12:00:00Z',
          detected_stack: ['Python', 'FastAPI', 'Docker', 'Playwright', 'GitHub Actions'],
          engineering_signals: {
            has_readme: true,
            readme_length: 2400,
            has_tests: true,
            has_ci: true,
            has_docker: true,
            has_lint_or_types: true,
            has_license: true,
            has_env_example: true,
            dependency_count: 18,
            recent_commit_count: 5,
          },
          quality_score: 91.5,
          quality_breakdown: {
            documentation: 100,
            testing_qa: 100,
            devops_reproducibility: 100,
            engineering_hygiene: 100,
            originality_activity: 85,
          },
          commit_highlights: [
            'feat: add GitHub repository scanner and role-fit analyzer',
            'test: add Playwright browser E2E automation suite',
          ],
          readme_summary: 'AI career workspace with FastAPI, React, and Playwright E2E suite',
          improvements: [],
        },
      ],
    };

    const mockRoleEval = {
      scan_id: 42,
      github_username: 'synthetic-dev',
      job_title: 'Senior QA & Backend Engineer',
      company: 'Orbit Systems',
      base_ats_score: 64.0,
      repo_backed_potential_score: 92.0,
      score_uplift: 28.0,
      portfolio_quality_score: 91.5,
      matched_in_resume_and_code: ['Python', 'FastAPI'],
      undocumented_strengths: ['Playwright', 'Docker', 'GitHub Actions'],
      missing_everywhere: [],
      repo_matches: [
        {
          repo_name: 'prospect',
          repo_url: 'https://github.com/synthetic-dev/prospect',
          quality_score: 91.5,
          role_relevance_score: 100.0,
          matched_jd_skills: ['Python', 'FastAPI', 'Playwright', 'Docker', 'GitHub Actions'],
          improvements: [],
        },
      ],
      resume_recommendations: [
        'Highlight undocumented code strengths on your resume: Playwright, Docker, GitHub Actions.',
      ],
      repo_recommendations: [
        'Top matched repositories already exhibit strong testing, CI/CD, and documentation signals.',
      ],
    };

    const mockBullets = {
      repo_name: 'prospect',
      repo_url: 'https://github.com/synthetic-dev/prospect',
      mode: 'deterministic_grounded',
      verified_stack: ['Python', 'FastAPI', 'Docker', 'Playwright'],
      source_commits: ['feat: add GitHub repository scanner and role-fit analyzer'],
      bullets: [
        'Engineered prospect enhancement: Add GitHub repository scanner and role-fit analyzer using Python, FastAPI, Docker.',
      ],
      grounding_note: 'All drafted bullets are grounded exclusively in manifest-verified dependencies and commit history.',
    };

    await page.route('**/api/v1/github/scans/latest', (route) =>
      route.fulfill({ status: 404, contentType: 'application/json', body: JSON.stringify({ detail: 'No scans yet' }) })
    );
    await page.route('**/api/v1/github/scan', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(mockScan) })
    );
    await page.route('**/api/v1/github/evaluate-role', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(mockRoleEval) })
    );
    await page.route('**/api/v1/github/commits-to-bullets', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(mockBullets) })
    );

    await page.goto('/portfolio');
    await expect(page.locator('h1:has-text("GitHub Repository & Portfolio Scanner")')).toBeVisible();

    // 1. Trigger portfolio scan
    await page.locator('input[placeholder*="octocat"]').fill('synthetic-dev');
    await page.locator('button:has-text("Scan GitHub Portfolio")').click();

    await expect(page.locator('div.rounded-xl.bg-emerald-50')).toBeVisible();
    await expect(page.getByText('91.5/100', { exact: true })).toBeVisible();
    await expect(page.locator('a:has-text("prospect")')).toBeVisible();

    // 2. Draft grounded resume bullets from commits
    await page.locator('button:has-text("Draft Resume Bullets")').click();
    await expect(page.locator('text=Grounded Commit-to-Bullet Synthesis')).toBeVisible();
    await expect(page.locator('text=Engineered prospect enhancement')).toBeVisible();

    // 3. Evaluate portfolio + resume against custom JD
    await page.locator('button:has-text("+ Paste Custom JD")').click();
    await page.locator('textarea').fill(
      'Title: Senior QA & Backend Engineer\nCompany: Orbit Systems\nRequirements: Python, FastAPI, Docker, Playwright, GitHub Actions'
    );
    await page.locator('button:has-text("Analyze Code + Resume Fit")').click();

    await expect(page.locator('text=Hidden Strengths Found in Your Repositories')).toBeVisible();
    await expect(page.locator('text=+28 pts')).toBeVisible();
  });
});
