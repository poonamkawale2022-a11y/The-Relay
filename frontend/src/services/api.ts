import {
  AskResponse,
  AskStreamHandlers,
  HealthResponse,
  HomeResponse,
  OpsSummaryResponse,
  PapersResponse,
  RetrieveRequest,
  RetrieveResponse,
  StructuredExtractionResponse,
  UploadPaperResponse,
} from '../types/api';

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '/api').replace(/\/$/, '');
const QUICK_TIMEOUT_MS = 10000;
const EXTRACT_TIMEOUT_MS = 180000;

function quickSignal(): AbortSignal {
  const controller = new AbortController();
  window.setTimeout(() => controller.abort(), QUICK_TIMEOUT_MS);
  return controller.signal;
}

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

function extractErrorMessage(data: unknown, fallback: string): string {
  if (typeof data === 'object' && data !== null) {
    if ('detail' in data) {
      const detail = (data as { detail: unknown }).detail;

      if (typeof detail === 'string') {
        return detail;
      }

      if (Array.isArray(detail)) {
        return detail
          .map((item: { msg?: string }) => item.msg || JSON.stringify(item))
          .join(', ');
      }

      if (typeof detail === 'object' && detail !== null) {
        const detailObj = detail as Record<string, unknown>;
        if (typeof detailObj.message === 'string') {
          const connection = detailObj.connection as Record<string, unknown> | undefined;
          const connectionError =
            connection && typeof connection.error === 'string' ? connection.error : null;
          return connectionError
            ? `${detailObj.message} ${connectionError}`
            : detailObj.message;
        }
        if (typeof detailObj.error === 'string') {
          return detailObj.error;
        }
        return JSON.stringify(detail);
      }
    }

    if ('message' in data && typeof (data as { message: unknown }).message === 'string') {
      return (data as { message: string }).message;
    }
  }

  if (typeof data === 'string' && data.length > 0) {
    return data;
  }

  return fallback;
}

async function handleResponse<T>(response: Response): Promise<T> {
  const contentType = response.headers.get('content-type');
  const isJson = contentType && contentType.includes('application/json');
  const data = isJson ? await response.json() : await response.text();

  if (!response.ok) {
    const fallback = `HTTP ${response.status}: ${response.statusText}`;
    throw new ApiError(extractErrorMessage(data, fallback), response.status, data);
  }

  return data as T;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;

  try {
    response = await fetch(`${API_BASE}${path}`, init);
  } catch (err: unknown) {
    throw new ApiError(
      'Failed to reach The Relay backend service (http://127.0.0.1:8000). Ensure uvicorn is running.',
      0,
      err
    );
  }

  return handleResponse<T>(response);
}

export const apiService = {
  /**
   * Check backend health and chunk corpus statistics
   */
  async getHealth(): Promise<HealthResponse> {
    try {
      const response = await fetch(`${API_BASE}/health`, {
        headers: { Accept: 'application/json' },
        signal: quickSignal(),
      });
      return await handleResponse<HealthResponse>(response);
    } catch (err: unknown) {
      if (err instanceof ApiError) throw err;
      // Fallback try direct /health in case /api rewrite differs
      try {
        const directResp = await fetch('/health', {
          headers: { Accept: 'application/json' },
          signal: quickSignal(),
        });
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
      signal: quickSignal(),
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

  /**
   * Ask with server-sent streaming status and token events.
   */
  async askStream(
    payload: RetrieveRequest,
    handlers: AskStreamHandlers,
    signal?: AbortSignal
  ): Promise<void> {
    let response: Response;

    try {
      response = await fetch(`${API_BASE}/ask/stream`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'text/event-stream',
        },
        body: JSON.stringify({
          question: payload.question,
          top_k: payload.top_k ?? 5,
        }),
        signal,
      });
    } catch (err: unknown) {
      if (err instanceof DOMException && err.name === 'AbortError') throw err;
      throw new ApiError(
        'Failed to reach The Relay backend service (http://127.0.0.1:8000). Ensure uvicorn is running.',
        0,
        err
      );
    }

    if (!response.ok) {
      const contentType = response.headers.get('content-type');
      const data =
        contentType && contentType.includes('application/json')
          ? await response.json()
          : await response.text();
      throw new ApiError(
        extractErrorMessage(data, `HTTP ${response.status}: ${response.statusText}`),
        response.status,
        data
      );
    }

    if (!response.body) {
      throw new ApiError('This browser does not support streaming responses.', 0);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let completed = false;

    const dispatch = (block: string) => {
      let eventName = 'message';
      const dataLines: string[] = [];

      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) {
          eventName = line.slice('event:'.length).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice('data:'.length).trimStart());
        }
      }

      if (dataLines.length === 0) return;

      let data: unknown;
      try {
        data = JSON.parse(dataLines.join('\n'));
      } catch {
        return;
      }

      if (eventName === 'status') {
        handlers.onStatus?.(data as Parameters<NonNullable<AskStreamHandlers['onStatus']>>[0]);
      } else if (eventName === 'token') {
        const text =
          typeof data === 'object' && data !== null && 'text' in data
            ? String((data as { text: unknown }).text ?? '')
            : '';
        handlers.onToken?.(text);
      } else if (eventName === 'complete') {
        completed = true;
        handlers.onComplete?.(data as AskResponse);
      } else if (eventName === 'error') {
        const errorData =
          typeof data === 'object' && data !== null
            ? (data as Record<string, unknown>)
            : {};
        throw new ApiError(
          typeof errorData.message === 'string'
            ? errorData.message
            : 'The provider could not complete this request.',
          typeof errorData.status_code === 'number'
            ? errorData.status_code
            : 503,
          data
        );
      }
    };

    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer = (buffer + decoder.decode(value, { stream: true })).replace(
          /\r\n/g,
          '\n'
        );

        let boundary = buffer.indexOf('\n\n');
        while (boundary !== -1) {
          const block = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          dispatch(block);
          boundary = buffer.indexOf('\n\n');
        }
      }

      buffer = (buffer + decoder.decode()).replace(/\r\n/g, '\n');
      if (buffer.trim()) dispatch(buffer);
    } finally {
      reader.releaseLock();
    }

    if (!completed) {
      throw new ApiError(
        'The response stream ended before a complete answer was received.',
        0
      );
    }
  },

  /**
   * Generate a validated structured research extraction for one approved paper.
   */
  async extractStructured(payload: {
    paper_id: string;
    top_k?: number;
  }): Promise<StructuredExtractionResponse> {
    const controller = new AbortController();
    const timeout = window.setTimeout(
      () => controller.abort(),
      EXTRACT_TIMEOUT_MS
    );

    try {
      const response = await fetch(`${API_BASE}/extract/structured`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
        },
        body: JSON.stringify({
          paper_id: payload.paper_id,
          top_k: payload.top_k ?? 6,
        }),
        signal: controller.signal,
      });
      return await handleResponse<StructuredExtractionResponse>(response);
    } catch (err: unknown) {
      if (err instanceof ApiError) throw err;
      if (
        (err instanceof DOMException && err.name === 'AbortError') ||
        (err instanceof Error && err.name === 'AbortError')
      ) {
        throw new ApiError(
          'The structured extraction timed out. The provider did not respond in time.',
          504,
          err
        );
      }
      throw new ApiError(
        'Failed to reach The Relay backend service. Ensure the API is running.',
        0,
        err
      );
    } finally {
      window.clearTimeout(timeout);
    }
  },

  /**
   * Upload and index a research PDF. The backend multipart field is `file`.
   * Never set Content-Type manually so the browser supplies the boundary.
   */
  async uploadPaper(file: File): Promise<UploadPaperResponse> {
    const formData = new FormData();
    formData.append('file', file);

    return request<UploadPaperResponse>('/upload', {
      method: 'POST',
      headers: { Accept: 'application/json' },
      body: formData,
    });
  },

  /**
   * Load indexed papers from the backend corpus library.
   */
  async getPapers(): Promise<PapersResponse> {
    return request<PapersResponse>('/papers', {
      headers: { Accept: 'application/json' },
      signal: quickSignal(),
    });
  },

  /**
   * Load bounded runtime, provider, and request metrics.
   */
  async getOpsSummary(): Promise<OpsSummaryResponse> {
    return request<OpsSummaryResponse>('/ops/summary', {
      headers: { Accept: 'application/json' },
      signal: quickSignal(),
    });
  },
};
