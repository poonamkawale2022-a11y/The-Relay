import React, { useState } from 'react';
import { Search, Sliders, ArrowRight } from 'lucide-react';
import { apiService } from '../../services/api';
import { ChunkResult } from '../../types/api';
import { EvidenceInspector, InspectorItem } from '../evidence/EvidenceInspector';

export const SearchView: React.FC = () => {
  const [query, setQuery] = useState('');
  const [topK, setTopK] = useState(10);
  const [isLoading, setIsLoading] = useState(false);
  const [results, setResults] = useState<ChunkResult[]>([]);
  const [resultsFound, setResultsFound] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Evidence Inspector State
  const [selectedItem, setSelectedItem] = useState<InspectorItem | null>(null);
  const [inspectorOpen, setInspectorOpen] = useState(false);

  const handleSearch = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const trimmed = query.trim();
    if (!trimmed || isLoading) return;

    setIsLoading(true);
    setError(null);

    try {
      const resp = await apiService.retrieve({ question: trimmed, top_k: topK });
      setResults(resp.results);
      setResultsFound(resp.results_found);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Search request failed.');
    } finally {
      setIsLoading(false);
    }
  };

  const handleSelectChunk = (chunk: ChunkResult) => {
    setSelectedItem({
      id: chunk.chunk_id,
      chunkId: chunk.chunk_id,
      paperTitle: chunk.title,
      arxivId: chunk.arxiv_id,
      version: chunk.version,
      filename: chunk.filename,
      pageNumber: chunk.page_number,
      chunkIndex: chunk.chunk_index,
      score: chunk.score,
      text: chunk.text,
    });
    setInspectorOpen(true);
  };

  return (
    <div className="flex-1 flex overflow-hidden">
      <div className="flex-1 flex flex-col overflow-y-auto p-6 space-y-6">
        {/* Title Header */}
        <div>
          <h2 className="text-xl font-bold font-serif text-vellum-50 tracking-wide flex items-center space-x-2">
            <Search className="w-5 h-5 text-gold-400" />
            <span>BM25 RETRIEVAL WORKBENCH</span>
          </h2>
          <p className="text-xs text-vellum-400 mt-1">
            Directly probe the deterministic BM25 index with paper-title boosting across all indexed chunks.
          </p>
        </div>

        {/* Search Bar Form */}
        <form onSubmit={handleSearch} className="space-y-3">
          <div className="flex items-center space-x-2">
            <div className="relative flex-1">
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search terms, concepts, equation names (e.g. Scaled Dot-Product, Moshi acoustic tokenizer)..."
                className="w-full bg-obsidian-950 border border-obsidian-750 border-gold-focus rounded-xl px-4 py-3 text-sm text-vellum-100 placeholder-vellum-600 focus:outline-none shadow-inner"
              />
            </div>

            <button
              type="submit"
              disabled={!query.trim() || isLoading}
              className="px-5 py-3 rounded-xl bg-gold-600 text-obsidian-950 font-semibold text-xs hover:bg-gold-500 disabled:bg-obsidian-800 disabled:text-vellum-600 shadow-gold-glow flex items-center space-x-1.5 transition-all"
            >
              {isLoading ? (
                <span className="w-4 h-4 border-2 border-obsidian-900 border-t-gold-400 rounded-full animate-spin" />
              ) : (
                <>
                  <Search className="w-4 h-4" />
                  <span>Search</span>
                </>
              )}
            </button>
          </div>

          {/* Top-K Selector & Quick Prompts */}
          <div className="flex flex-wrap items-center justify-between text-xs text-vellum-400 gap-2">
            <div className="flex items-center space-x-3">
              <span className="flex items-center space-x-1 text-gold-400 font-mono">
                <Sliders className="w-3.5 h-3.5" />
                <span>Top-K:</span>
              </span>
              <input
                type="range"
                min="1"
                max="20"
                value={topK}
                onChange={(e) => setTopK(parseInt(e.target.value, 10))}
                className="w-24 accent-gold-500"
              />
              <span className="font-mono text-gold-300 font-bold">{topK}</span>
            </div>

            <div className="flex items-center space-x-2">
              <span className="text-[11px] text-vellum-500">Try:</span>
              {['multi-head attention', 'Moshi latency', 'dynamic chunking'].map((term) => (
                <button
                  key={term}
                  type="button"
                  onClick={() => {
                    setQuery(term);
                    apiService
                      .retrieve({ question: term, top_k: topK })
                      .then((r) => {
                        setResults(r.results);
                        setResultsFound(r.results_found);
                      });
                  }}
                  className="px-2 py-0.5 rounded bg-obsidian-900 border border-obsidian-800 hover:border-gold-500/40 text-vellum-300 text-[11px]"
                >
                  {term}
                </button>
              ))}
            </div>
          </div>
        </form>

        {/* Error message */}
        {error && (
          <div className="p-3.5 rounded-lg bg-red-950/40 border border-red-500/30 text-xs text-red-300">
            {error}
          </div>
        )}

        {/* Results Stream */}
        {resultsFound !== null && (
          <div className="space-y-3">
            <div className="flex items-center justify-between text-xs font-mono text-vellum-400 pb-2 border-b border-obsidian-800">
              <span>
                Found <strong className="text-gold-400">{resultsFound}</strong> matching chunks (showing top {results.length})
              </span>
              <span>Sorted by BM25 + Title Weight</span>
            </div>

            {results.length === 0 ? (
              <div className="py-12 text-center text-vellum-500 text-xs italic">
                No matching chunks found in the indexed corpus for this query.
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-3">
                {results.map((chunk, idx) => (
                  <div
                    key={chunk.chunk_id}
                    onClick={() => handleSelectChunk(chunk)}
                    className="p-4 rounded-xl academic-card hover:academic-card-active cursor-pointer transition-all space-y-2 group"
                  >
                    <div className="flex items-start justify-between">
                      <div className="flex items-center space-x-2">
                        <span className="w-5 h-5 rounded-full bg-obsidian-950 border border-gold-600/30 text-gold-400 font-mono text-[11px] flex items-center justify-center font-bold">
                          #{idx + 1}
                        </span>
                        <h3 className="font-semibold text-xs text-vellum-100 group-hover:text-gold-200">
                          {chunk.title}
                        </h3>
                      </div>
                      <span className="font-mono text-xs px-2 py-0.5 rounded bg-obsidian-950 text-gold-300 border border-gold-500/20">
                        BM25 Score: {chunk.score.toFixed(2)}
                      </span>
                    </div>

                    <p className="text-xs text-vellum-300 font-sans line-clamp-3 leading-relaxed pl-7">
                      {chunk.text}
                    </p>

                    <div className="flex items-center justify-between text-[11px] font-mono text-vellum-500 pl-7 pt-1">
                      <span>
                        Page {chunk.page_number} &bull; arXiv:{chunk.arxiv_id}
                      </span>
                      <span className="text-gold-400 flex items-center space-x-1 opacity-0 group-hover:opacity-100 transition-opacity">
                        <span>Inspect Full Chunk</span>
                        <ArrowRight className="w-3 h-3" />
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Side Evidence Inspector */}
      <EvidenceInspector
        isOpen={inspectorOpen}
        onClose={() => setInspectorOpen(false)}
        selectedItem={selectedItem}
      />
    </div>
  );
};
