import axios, { AxiosError } from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 90000, // 90s for LLM pipelines and embedding operations
  headers: {
    'Accept': 'application/json',
  },
});

export function extractErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const err = error as AxiosError<{ detail?: string | Array<{ msg: string }> }>;
    if (err.response?.data) {
      const detail = err.response.data.detail;
      if (typeof detail === 'string') {
        return detail;
      }
      if (Array.isArray(detail)) {
        return detail.map((d) => (typeof d === 'string' ? d : d.msg || JSON.stringify(d))).join(', ');
      }
    }
    if (err.code === 'ECONNABORTED') {
      return 'Request timed out. Please try again.';
    }
    if (err.message === 'Network Error') {
      return `Unable to connect to backend at ${API_BASE_URL}. Ensure the FastAPI server is running on port 8000.`;
    }
    return err.message || 'An unexpected API error occurred.';
  }
  if (error instanceof Error) {
    return error.message;
  }
  return String(error) || 'An unknown error occurred.';
}
