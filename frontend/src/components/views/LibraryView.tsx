import React, { useCallback, useEffect, useState } from 'react';
import {
  BookOpen,
  ExternalLink,
  FileText,
  ArrowRight,
  Sparkles,
  RefreshCw,
  AlertTriangle,
  Loader2,
  Inbox,
} from 'lucide-react';
import { apiService } from '../../services/api';
import { PaperLibraryItem } from '../../types/api';

interface LibraryViewProps {
  onAskAboutPaper: (question: string) => void;
  onExtractPaper?: (paperId: string) => void;
  refreshKey?: number;
}

const ARXIV_ID_PATTERN = /^\d{4}\.\d{4,5}$/;

function isRealArxivId(arxivId: string): boolean {
  return ARXIV_ID_PATTERN.test(arxivId.trim());
}

function formatCharacters(count: number): string {
  if (count >= 1_000_000) return `${(count / 1_000_000).toFixed(2)}M`;
  if (count >= 1_000) return `${(count / 1_000).toFixed(1)}k`;
  return String(count);
}

export const LibraryView: React.FC<LibraryViewProps> = ({
  onAskAboutPaper,
  onExtractPaper,
  refreshKey = 0,
}) => {
  const [papers, setPapers] = useState<PaperLibraryItem[]>([]);
  const [totalChunks, setTotalChunks] = useState<number>(0);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const loadPapers = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const data = await apiService.getPapers();
      setPapers(data.papers);
      setTotalChunks(data.total_chunks);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to load the corpus library.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPapers();
  }, [loadPapers, refreshKey]);

  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-6">
      {/* Title */}
      <div className="flex items-center justify-between pb-4 border-b border-obsidian-800">
        <div>
          <h2 className="text-xl font-bold font-serif text-vellum-50 tracking-wide flex items-center space-x-2">
            <BookOpen className="w-5 h-5 text-gold-400" />
            <span>CORPUS LIBRARY</span>
          </h2>
          <p className="text-xs text-vellum-400 mt-1">
            Indexed research corpus loaded live from the backend. Chunks are page-bounded and non-synthetic.
          </p>
        </div>

        <div className="flex items-center space-x-3 text-xs font-mono">
          <span className="px-3 py-1 rounded bg-obsidian-900 border border-gold-500/30 text-gold-300">
            {papers.length} Papers &bull; {totalChunks} Chunks
          </span>
          <button
            type="button"
            onClick={() => void loadPapers()}
            disabled={loading}
            className="p-1.5 rounded text-vellum-400 hover:text-gold-300 hover:bg-obsidian-800 border border-transparent hover:border-gold-500/20 transition-all disabled:opacity-50"
            title="Refresh corpus library"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Loading State */}
      {loading && (
        <div className="academic-card rounded-xl p-10 flex flex-col items-center justify-center space-y-3 text-center">
          <Loader2 className="w-6 h-6 text-gold-400 animate-spin" />
          <div className="text-sm text-vellum-200">Loading indexed corpus...</div>
          <div className="text-xs text-vellum-500 font-mono">GET /papers</div>
        </div>
      )}

      {/* Error State */}
      {!loading && error && (
        <div className="p-5 rounded-xl bg-red-950/40 border border-red-500/30 space-y-3">
          <div className="flex items-center space-x-2 text-sm text-red-300">
            <AlertTriangle className="w-4 h-4 text-red-400" />
            <span className="font-semibold">Unable to load the corpus library</span>
          </div>
          <p className="text-xs text-red-300/90 leading-relaxed">{error}</p>
          <button
            type="button"
            onClick={() => void loadPapers()}
            className="px-3 py-1.5 rounded-lg bg-obsidian-900 border border-red-500/30 text-red-200 text-xs font-mono hover:bg-obsidian-850 transition-colors"
          >
            Retry
          </button>
        </div>
      )}

      {/* Empty State */}
      {!loading && !error && papers.length === 0 && (
        <div className="academic-card rounded-xl p-10 flex flex-col items-center justify-center space-y-3 text-center">
          <div className="w-14 h-14 rounded-2xl bg-obsidian-900 border border-gold-500/30 flex items-center justify-center text-gold-400">
            <Inbox className="w-7 h-7" />
          </div>
          <div className="text-sm text-vellum-200">No papers are indexed yet.</div>
          <p className="text-xs text-vellum-500 max-w-md leading-relaxed">
            Upload a research PDF from the Paper Ingestion Suite. Successfully processed papers
            will appear here with their real page and chunk counts.
          </p>
        </div>
      )}

      {/* Paper Cards */}
      {!loading && !error && papers.length > 0 && (
        <div className="grid grid-cols-1 gap-6">
          {papers.map((paper) => {
            const hasArxiv = isRealArxivId(paper.arxiv_id);
            const sampleQuery = `What are the main contributions of "${paper.title}"?`;

            return (
              <div
                key={paper.paper_id}
                className="academic-card rounded-xl p-6 space-y-4 border-gold-subtle hover:border-gold-500/40 transition-all shadow-academic-md"
              >
                {/* Header info */}
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2 text-xs font-mono text-gold-400">
                      {hasArxiv ? (
                        <span>arXiv:{paper.arxiv_id}</span>
                      ) : (
                        <span className="text-vellum-400">Custom upload</span>
                      )}
                      <span>&bull;</span>
                      <span>v{paper.version}</span>
                      <span>&bull;</span>
                      <span className="px-2 py-0.5 rounded bg-emerald-950/40 border border-emerald-500/30 text-emerald-300">
                        {paper.status}
                      </span>
                    </div>
                    <h3 className="text-base font-bold font-serif text-vellum-50 leading-snug">
                      {paper.title}
                    </h3>
                  </div>

                  {hasArxiv && (
                    <a
                      href={`https://arxiv.org/abs/${paper.arxiv_id}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center space-x-1 px-2.5 py-1.5 rounded-lg bg-obsidian-850 hover:bg-obsidian-800 text-gold-300 text-xs border border-gold-500/30 transition-colors"
                    >
                      <span>arXiv Abstract</span>
                      <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                  )}
                </div>

                {/* Real document statistics */}
                <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
                  <div className="p-3 rounded bg-obsidian-950 border border-obsidian-800">
                    <div className="text-[10px] font-mono uppercase text-vellum-500">Pages</div>
                    <div className="font-mono text-vellum-100 mt-1">{paper.page_count}</div>
                  </div>
                  <div className="p-3 rounded bg-obsidian-950 border border-obsidian-800">
                    <div className="text-[10px] font-mono uppercase text-vellum-500">Non-Empty</div>
                    <div className="font-mono text-vellum-100 mt-1">{paper.non_empty_page_count}</div>
                  </div>
                  <div className="p-3 rounded bg-obsidian-950 border border-obsidian-800">
                    <div className="text-[10px] font-mono uppercase text-vellum-500">Chunks</div>
                    <div className="font-mono text-gold-300 mt-1">{paper.chunk_count}</div>
                  </div>
                  <div className="p-3 rounded bg-obsidian-950 border border-obsidian-800">
                    <div className="text-[10px] font-mono uppercase text-vellum-500">Characters</div>
                    <div className="font-mono text-vellum-100 mt-1">
                      {formatCharacters(paper.total_characters)}
                    </div>
                  </div>
                </div>

                {/* File + Quick Ask */}
                <div className="pt-3 border-t border-obsidian-800 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center space-x-2 text-xs text-vellum-400 min-w-0">
                    <FileText className="w-3.5 h-3.5 text-gold-500 shrink-0" />
                    <span className="font-mono text-[11px] truncate">{paper.filename}</span>
                  </div>

                  <div className="flex flex-wrap items-center gap-4">
                    {onExtractPaper && (
                      <button
                        type="button"
                        onClick={() => onExtractPaper(paper.paper_id)}
                        className="inline-flex items-center space-x-1.5 text-xs text-gold-300 hover:text-gold-100 hover:underline"
                      >
                        <BookOpen className="w-3.5 h-3.5" />
                        <span>Structured extract</span>
                        <ArrowRight className="w-3.5 h-3.5" />
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => onAskAboutPaper(sampleQuery)}
                      className="inline-flex items-center space-x-1.5 text-xs text-gold-400 hover:text-gold-200 hover:underline"
                    >
                      <Sparkles className="w-3.5 h-3.5" />
                      <span>Ask about this paper</span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
