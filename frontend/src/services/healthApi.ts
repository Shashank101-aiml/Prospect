import { apiClient } from '../lib/api';
import { HealthStatus, LLMConnectionTestResponse, LLMSettings } from '../types';

export const healthApi = {
  async getHealth(): Promise<HealthStatus> {
    const res = await apiClient.get<HealthStatus>('/health');
    return res.data;
  },

  async getLLMSettings(): Promise<LLMSettings> {
    const res = await apiClient.get<LLMSettings>('/api/v1/settings/llm');
    return res.data;
  },

  async updateLLMSettings(payload: {
    provider: string;
    model?: string;
    base_url?: string;
    api_key?: string;
  }): Promise<LLMSettings> {
    const res = await apiClient.post<LLMSettings>('/api/v1/settings/llm', payload);
    return res.data;
  },

  async testLLMConnection(payload: {
    provider?: string;
    model?: string;
    base_url?: string;
  }): Promise<LLMConnectionTestResponse> {
    const res = await apiClient.post<LLMConnectionTestResponse>('/api/v1/settings/llm/test', payload);
    return res.data;
  },
};
