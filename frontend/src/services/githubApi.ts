import { apiClient } from '../lib/api';
import {
  CommitToBulletsResponse,
  GitHubScanResponse,
  RepoRoleEvaluationResponse,
} from '../types';

export const githubApi = {
  async scanProfile(payload: {
    github_username?: string;
    repo_urls?: string[];
    resume_id?: number;
    max_repos?: number;
    include_forks?: boolean;
  }): Promise<GitHubScanResponse> {
    const res = await apiClient.post<GitHubScanResponse>('/api/v1/github/scan', payload);
    return res.data;
  },

  async getLatestScan(): Promise<GitHubScanResponse> {
    const res = await apiClient.get<GitHubScanResponse>('/api/v1/github/scans/latest');
    return res.data;
  },

  async evaluateRole(payload: {
    scan_id?: number;
    resume_id?: number;
    job_id?: number;
    job_text?: string;
  }): Promise<RepoRoleEvaluationResponse> {
    const res = await apiClient.post<RepoRoleEvaluationResponse>('/api/v1/github/evaluate-role', payload);
    return res.data;
  },

  async commitsToBullets(payload: {
    scan_id?: number;
    repo_name: string;
    target_role?: string;
    max_bullets?: number;
  }): Promise<CommitToBulletsResponse> {
    const res = await apiClient.post<CommitToBulletsResponse>('/api/v1/github/commits-to-bullets', payload);
    return res.data;
  },
};
