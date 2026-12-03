import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  Check,
  Copy,
  FileText,
  Loader2,
  RefreshCw,
  Sparkles,
} from 'lucide-react';
import { ApiError, apiService } from '../../services/api';
import {
  PaperLibraryItem,
  StructuredExtractionResponse,
} from '../../types/api';

interface ExtractorViewProps {
  initialPaperId?: string | null;
}

interface ExtractErrorState {
  message: string;
  category?: string;
}

function describeError(err: unknown): ExtractErrorState {
  if (err instanceof ApiError) {
    const data = err.data as
      | {
          error?: {
            category?: unknown;
            limit_scope?: unknown;
            retry_after?: unknown;
          };
        }
      | null
      | undefined;
    const category =
      typeof data?.error?.category === 'string'
        ? data.error.category
        : undefined;
    const limitScope =
      typeof data?.error?.limit_scope === 'string'
        ? data.error.limit_scope
        : undefined;
    const retryAfter =
      typeof data?.error?.retry_after === 'number'
        ? data.error.retry_after
        : undefined;
    const retrySuffix =
      retryAfter && retryAfter > 0
        ? ` Try again in about ${Math.ceil(retryAfter)} seconds.`
        : '';

    if (category === 'quota_exhausted') {
      if (limitScope === 'tpd') {
        return {
          message:
            'The provider daily token quota is exhausted. Wait for the daily quota window to reset before retrying.',
          category,
        };
      }
      if (limitScope === 'rpd') {
        return {
          message:
            'The provider daily request quota is exhausted. Wait for the daily quota window to reset before retrying.',
          category,
        };
      }
      return {
        message:
          'The provider quota is exhausted. Wait for the quota window to reset before retrying.',
        category,
      };
    }
    if (category === 'request_too_large' || err.status === 413) {
      return {
        message:
          'The extraction request is too large for the provider token-per-minute limit. Reduce the evidence scope and retry.',
        category,
      };
    }
    if (err.status === 429 || category === 'rate_limit') {
      const limitLabel =
        limitScope === 'tpm'
          ? 'tokens-per-minute limit'
          : limitScope === 'rpm'
            ? 'requests-per-minute limit'
            : 'rate limit';
      return {
        message: `The provider ${limitLabel} was reached. Wait briefly, then retry the extraction.${retrySuffix}`,
        category,
      };
    }
    if (category === 'truncated_model_response') {
      return {
        message:
          'The model response hit the completion token limit before the JSON was complete. The partial output was rejected.',
        category,
      };
    }
    if (err.status === 504 || category === 'timeout') {
      return {
        message:
          'The extraction timed out while waiting for the provider. No partial or fabricated result was returned.',
        category,
      };
    }
    if (category === 'auth') {
      return {
        message:
          'The backend provider credentials were missing or rejected. Check the server provider configuration.',
        category,
      };
    }
    if (err.status === 503) {
      return {
        message:
          'The AI provider is currently unavailable. Check provider configuration and retry.',
        category,
      };
    }
    if (category === 'invalid_model_response') {
      return {
        message:
          'The model returned malformed or schema-invalid JSON. The unsafe output was rejected instead of being displayed.',
        category,
      };
    }
    if (category === 'invalid_evidence') {
      return {
        message:
          'The model cited evidence IDs that were not retrieved. The unsupported extraction was rejected.',
        category,
      };
    }
    if (err.status === 404) {
      return {
        message: 'That paper identifier is not part of the approved corpus.',
        category,
      };
    }
    return { message: err.message, category };
  }

  return {
    message:
      err instanceof Error
        ? err.message
        : 'The structured extraction failed for an unknown reason.',
  };
}

function formatMs(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'available';
  return `${Math.round(value)} ms`;
}

export const ExtractorView: React.FC<ExtractorViewProps> = ({
  initialPaperId,
}) => {
  const [papers, setPapers] = useState<PaperLibraryItem[]>([]);
  const [papersLoading, setPapersLoading] = useState(true);
  const [papersError, setPapersError] = useState<string | null>(null);
  const [selectedPaperId, setSelectedPaperId] = useState(initialPaperId ?? '');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<StructuredExtractionResponse | null>(
    null
  );
  const [error, setError] = useState<ExtractErrorState | null>(null);
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState<string | null>(null);

  const loadPapers = useCallback(async () => {
    setPapersLoading(true);
    setPapersError(null);
    try {
      const data = await apiService.getPapers();
      setPapers(data.papers);
    } catch (err: unknown) {
      setPapers([]);
      setPapersError(
        err instanceof Error
          ? err.message
          : 'Failed to load the approved corpus.'
      );
    } finally {
      setPapersLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPapers();
  }, [loadPapers]);

  useEffect(() => {
    if (papers.length === 0) return;
    const hasInitial =
      initialPaperId &&
      papers.some((paper) => paper.paper_id === initialPaperId);
    if (hasInitial) {
      setSelectedPaperId(initialPaperId);
      return;
    }
    setSelectedPaperId((current) =>
      current && papers.some((paper) => paper.paper_id === current)
        ? current
        : papers[0].paper_id
    );
  }, [initialPaperId, papers]);

  const selectedPaper = useMemo(
    () => papers.find((paper) => paper.paper_id === selectedPaperId) ?? null,
    [papers, selectedPaperId]
  );

  const rawJson = useMemo(
    () => (result?.extraction ? JSON.stringify(result.extraction, null, 2) : ''),
    [result]
  );

  const handleExtract = async () => {
    if (!selectedPaperId || loading) return;

    setLoading(true);
    setError(null);
    setResult(null);
    setCopied(false);
    setCopyError(null);

    try {
      const data = await apiService.extractStructured({
        paper_id: selectedPaperId,
        top_k: 6,
      });
      setResult(data);
    } catch (err: unknown) {
      setError(describeError(err));
    } finally {
      setLoading(false);
    }
  };

  const copyJson = async () => {
    if (!rawJson) return;
    setCopyError(null);
    try {
      await navigator.clipboard.writeText(rawJson);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopyError('Clipboard access was denied by the browser.');
    }
  };

  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-obsidian-800">
        <div>
          <h2 className="text-xl font-bold font-serif text-vellum-50 tracking-wide flex items-center space-x-2">
            <FileText className="w-5 h-5 text-gold-400" />
            <span>STRUCTURED RESEARCH EXTRACTOR</span>
          </h2>
          <p className="text-xs text-vellum-400 mt-1">
            Generate schema-validated research analysis from retrieved evidence
            in one approved paper.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadPapers()}
          disabled={papersLoading}
          className="p-1.5 rounded text-vellum-400 hover:text-gold-300 hover:bg-obsidian-800 border border-transparent hover:border-gold-500/20 transition-all disabled:opacity-50"
          title="Refresh paper list"
        >
          <RefreshCw
            className={`w-4 h-4 ${papersLoading ? 'animate-spin' : ''}`}
          />
        </button>
      </div>

      <div className="academic-card rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-end gap-4">
          <div className="flex-1 min-w-[240px] space-y-2">
            <label
              htmlFor="extractor-paper"
              className="block text-[10px] font-mono uppercase tracking-wider text-vellum-500"
            >
              Select an approved research paper
            </label>
            <select
              id="extractor-paper"
              value={selectedPaperId}
              onChange={(event) => setSelectedPaperId(event.target.value)}
              disabled={papersLoading || papers.length === 0 || loading}
              className="w-full bg-obsidian-950 border border-obsidian-750 border-gold-focus rounded-xl px-4 py-3 text-sm text-vellum-100 focus:outline-none disabled:opacity-60"
            >
              {papersLoading && <option value="">Loading corpus...</option>}
              {!papersLoading && papers.length === 0 && (
                <option value="">No approved papers available</option>
              )}
              {papers.map((paper) => (
                <option key={paper.paper_id} value={paper.paper_id}>
                  {paper.title} ({paper.chunk_count} chunks)
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            onClick={() => void handleExtract()}
            disabled={!selectedPaperId || loading || papers.length === 0}
            className="px-5 py-3 rounded-xl bg-gold-600 text-obsidian-950 font-semibold text-xs hover:bg-gold-500 disabled:bg-obsidian-800 disabled:text-vellum-600 shadow-gold-glow flex items-center space-x-2 transition-all"
          >
            {loading ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>Extracting...</span>
              </>
            ) : (
              <>
                <Sparkles className="w-4 h-4" />
                <span>Extract Research</span>
              </>
            )}
          </button>
        </div>

        {selectedPaper && (
          <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono text-vellum-500">
            <span className="px-2 py-0.5 rounded bg-obsidian-950 border border-obsidian-800 text-gold-300">
              {selectedPaper.paper_id}
            </span>
            <span>{selectedPaper.chunk_count} indexed chunks</span>
            <span>&bull;</span>
            <span>{selectedPaper.page_count} pages</span>
            {selectedPaper.arxiv_id && (
              <>
                <span>&bull;</span>
                <span>arXiv:{selectedPaper.arxiv_id}</span>
              </>
            )}
          </div>
        )}

        {papersError && (
          <div className="flex items-start space-x-2 text-xs text-red-300">
            <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
            <span>{papersError}</span>
          </div>
        )}
      </div>

      {loading && (
        <div className="academic-card rounded-xl p-10 flex flex-col items-center justify-center space-y-3 text-center">
          <Loader2 className="w-6 h-6 text-gold-400 animate-spin" />
          <div className="text-sm text-vellum-200">
            Retrieving evidence and validating the structured response...
          </div>
          <div className="text-xs text-vellum-500 font-mono max-w-lg">
            The backend retrieves paper-scoped chunks, requests strict JSON from
            the configured model, validates it with Pydantic, and checks every
            evidence ID against the retrieved chunks.
          </div>
        </div>
      )}

      {error && (
        <div className="p-5 rounded-xl bg-red-950/40 border border-red-500/30 space-y-3">
          <div className="flex items-center space-x-2 text-sm text-red-300">
            <AlertTriangle className="w-4 h-4 text-red-400" />
            <span className="font-semibold">Extraction failed</span>
          </div>
          <p className="text-xs text-red-300/90 leading-relaxed">
            {error.message}
          </p>
          {error.category && (
            <p className="text-[11px] font-mono text-red-400/80">
              category: {error.category}
            </p>
          )}
          <button
            type="button"
            onClick={() => void handleExtract()}
            className="px-3 py-1.5 rounded-lg bg-obsidian-900 border border-red-500/30 text-red-200 text-xs font-mono hover:bg-obsidian-850 transition-colors"
          >
            Retry extraction
          </button>
        </div>
      )}

      {result && result.status === 'insufficient_evidence' && (
        <div className="academic-card rounded-xl p-8 flex flex-col items-center justify-center space-y-3 text-center">
          <div className="w-12 h-12 rounded-2xl bg-obsidian-900 border border-gold-500/30 flex items-center justify-center text-gold-400">
            <BookOpen className="w-6 h-6" />
          </div>
          <div className="text-sm text-vellum-200">
            Insufficient retrieved evidence
          </div>
          <p className="text-xs text-vellum-500 max-w-xl leading-relaxed">
            {result.message ??
              'No paper-scoped evidence was retrieved, so no structured extraction was generated.'}
          </p>
        </div>
      )}

      {result?.status === 'success' && result.extraction && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
            <span className="px-2 py-1 rounded bg-emerald-950/40 border border-emerald-500/30 text-emerald-300">
              validated
            </span>
            <span className="px-2 py-1 rounded bg-obsidian-900 border border-gold-500/30 text-gold-300">
              {result.metadata.provider ?? 'provider'} · {result.metadata.model}
            </span>
            <span className="px-2 py-1 rounded bg-obsidian-900 border border-obsidian-700 text-vellum-300">
              {result.metadata.evidence_count} evidence chunks
            </span>
            <span className="px-2 py-1 rounded bg-obsidian-900 border border-obsidian-700 text-vellum-300">
              {formatMs(result.metadata.total_ms)}
            </span>
            {result.metadata.retry_count ? (
              <span className="px-2 py-1 rounded bg-obsidian-900 border border-obsidian-700 text-vellum-300">
                retries: {result.metadata.retry_count}
              </span>
            ) : null}
          </div>

          <div className="academic-card rounded-xl p-6 space-y-2">
            <div className="flex items-center space-x-2 text-gold-400 text-xs font-semibold font-mono uppercase">
              <BookOpen className="w-4 h-4" />
              <span>Paper</span>
            </div>
            <h3 className="text-lg font-bold font-serif text-vellum-50">
              {result.extraction.paper_title}
            </h3>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="academic-card rounded-xl p-5 space-y-2">
              <div className="text-[10px] font-mono uppercase tracking-wider text-gold-400">
                Research Problem
              </div>
              <p className="text-sm text-vellum-200 leading-relaxed">
                {result.extraction.research_problem}
              </p>
            </div>
            <div className="academic-card rounded-xl p-5 space-y-2">
              <div className="text-[10px] font-mono uppercase tracking-wider text-gold-400">
                Methodology
              </div>
              <p className="text-sm text-vellum-200 leading-relaxed">
                {result.extraction.methodology}
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="academic-card rounded-xl p-5 space-y-3">
              <div className="text-[10px] font-mono uppercase tracking-wider text-gold-400">
                Key Contributions
              </div>
              <ul className="space-y-2">
                {result.extraction.key_contributions.map((item, index) => (
                  <li
                    key={`contribution-${index}`}
                    className="flex items-start space-x-2 text-sm text-vellum-200 leading-relaxed"
                  >
                    <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-gold-500 shrink-0" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="academic-card rounded-xl p-5 space-y-3">
              <div className="text-[10px] font-mono uppercase tracking-wider text-gold-400">
                Limitations
              </div>
              <ul className="space-y-2">
                {result.extraction.limitations.map((item, index) => (
                  <li
                    key={`limitation-${index}`}
                    className="flex items-start space-x-2 text-sm text-vellum-200 leading-relaxed"
                  >
                    <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-academic-amber shrink-0" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <div className="academic-card rounded-xl p-5 space-y-3">
            <div className="flex items-center justify-between">
              <div className="text-[10px] font-mono uppercase tracking-wider text-gold-400">
                Supporting Evidence
              </div>
              <span className="text-[10px] font-mono text-vellum-500">
                evidence IDs validated against retrieved chunks
              </span>
            </div>
            <div className="space-y-3">
              {result.extraction.supporting_evidence.map((item, index) => {
                const record = result.evidence.find(
                  (evidence) => evidence.evidence_id === item.evidence_id
                );
                return (
                  <div
                    key={`evidence-${item.evidence_id}-${index}`}
                    className="rounded-lg bg-obsidian-950 border border-obsidian-800 p-4 space-y-2"
                  >
                    <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
                      <span className="px-2 py-0.5 rounded bg-gold-900/30 border border-gold-600/40 text-gold-300 font-bold">
                        {item.evidence_id}
                      </span>
                      <span className="text-vellum-400">{item.source}</span>
                      {record && (
                        <>
                          <span className="text-vellum-600">&bull;</span>
                          <span className="text-vellum-500">
                            page {record.page}
                          </span>
                          <span className="text-vellum-600">&bull;</span>
                          <span className="text-vellum-500 truncate max-w-[220px]">
                            {record.chunk_id}
                          </span>
                        </>
                      )}
                    </div>
                    <p className="text-sm text-vellum-200 leading-relaxed">
                      {item.claim}
                    </p>
                    {record && (
                      <p className="text-[11px] text-vellum-500 leading-relaxed border-l-2 border-gold-600/30 pl-3">
                        {record.excerpt}
                        {record.excerpt.length >= 500 ? '...' : ''}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          <div className="academic-card rounded-xl p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-[10px] font-mono uppercase tracking-wider text-gold-400">
                Validated Structured JSON
              </div>
              <button
                type="button"
                onClick={() => void copyJson()}
                className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-obsidian-900 border border-gold-500/30 text-gold-300 text-xs font-mono hover:bg-obsidian-850 transition-colors"
              >
                {copied ? (
                  <Check className="w-3.5 h-3.5 text-emerald-400" />
                ) : (
                  <Copy className="w-3.5 h-3.5" />
                )}
                <span>{copied ? 'Copied' : 'Copy JSON'}</span>
              </button>
            </div>
            {copyError && (
              <p className="text-xs text-red-300">{copyError}</p>
            )}
            <pre className="p-4 rounded-xl bg-obsidian-950 border border-obsidian-800 text-[11px] font-mono text-vellum-200 overflow-x-auto max-h-[420px] overflow-y-auto shadow-inner">
              {rawJson}
            </pre>
            <p className="text-[11px] text-vellum-500 leading-relaxed">
              Evidence IDs are checked against the retrieved chunks. This
              verifies citation identity, not full semantic entailment of every
              claim.
            </p>
          </div>
        </div>
      )}

      {!loading && !error && !result && (
        <div className="academic-card rounded-xl p-10 flex flex-col items-center justify-center space-y-3 text-center">
          <div className="w-14 h-14 rounded-2xl bg-obsidian-900 border border-gold-500/30 flex items-center justify-center text-gold-400">
            <FileText className="w-7 h-7" />
          </div>
          <div className="text-sm text-vellum-200">
            Select a paper and extract its research structure.
          </div>
          <p className="text-xs text-vellum-500 max-w-xl leading-relaxed">
            The extractor retrieves paper-scoped evidence, requests strict JSON
            from the model, validates the schema, and rejects unsupported
            evidence IDs. Results shown here come from the live backend.
          </p>
        </div>
      )}
    </div>
  );
};
