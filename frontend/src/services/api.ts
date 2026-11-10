import { AskResponse, HealthResponse, HomeResponse, RetrieveRequest, RetrieveResponse } from '../types/api';

const API_BASE = '/api';

export class ApiError extends Error {
  status: number;
  data: unknown;

  constructor(message: string, status: number, data?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
  }
}

async function handleResponse<T>(response: Response): Promise<T> {
  const contentType = response.headers.get('content-type');
  const isJson = contentType && contentType.includes('application/json');
  const data = isJson ? await response.json() : await response.text();

  if (!response.ok) {
    let errorMessage = `HTTP ${response.status}: ${response.statusText}`;
    if (typeof data === 'object' && data !== null && 'detail' in data) {
      const detail = (data as { detail: unknown }).detail;
      if (typeof detail === 'string') {
        errorMessage = detail;
      } else if (Array.isArray(detail)) {
        errorMessage = detail.map((d: { msg?: string }) => d.msg || JSON.stringify(d)).join(', ');
      }
    } else if (typeof data === 'string' && data.length > 0) {
      errorMessage = data;
    }
    throw new ApiError(errorMessage, response.status, data);
  }

  return data as T;
}

export const apiService = {
  /**
   * Check backend health and chunk corpus statistics
   */
  async getHealth(): Promise<HealthResponse> {
    try {
      const response = await fetch(`${API_BASE}/health`, {
        headers: { Accept: 'application/json' },
      });
      return await handleResponse<HealthResponse>(response);
    } catch (err: unknown) {
      if (err instanceof ApiError) throw err;
      // Fallback try direct /health in case /api rewrite differs
      try {
        const directResp = await fetch('/health', { headers: { Accept: 'application/json' } });
        return await handleResponse<HealthResponse>(directResp);
      } catch {
        throw new Error('Failed to reach The Relay backend service (http://127.0.0.1:8000). Ensure uvicorn is running.');
      }
    }
  },

  /**
   * Home endpoint
   */
  async getHome(): Promise<HomeResponse> {
    const response = await fetch(`${API_BASE}/`, {
      headers: { Accept: 'application/json' },
    });
    return await handleResponse<HomeResponse>(response);
  },

  /**
   * Retrieve chunks via BM25 keyword matching
   */
  async retrieve(payload: RetrieveRequest): Promise<RetrieveResponse> {
    const response = await fetch(`${API_BASE}/retrieve`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
      },
      body: JSON.stringify({
        question: payload.question,
        top_k: payload.top_k ?? 5,
      }),
    });
    return await handleResponse<RetrieveResponse>(response);
  },

  /**
   * Ask question with grounded RAG and citation verification
   */
  async ask(payload: RetrieveRequest): Promise<AskResponse> {
    const response = await fetch(`${API_BASE}/ask`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
      },
      body: JSON.stringify({
        question: payload.question,
        top_k: payload.top_k ?? 5,
      }),
    });
    return await handleResponse<AskResponse>(response);
  },
};
