import React from 'react';
import { ChevronRight } from 'lucide-react';
import { ChunkResult } from '../../types/api';

interface RawChunkListProps {
  results: ChunkResult[];
  resultsFound: number;
  question: string;
  onSelectChunk: (chunk: ChunkResult) => void;
  selectedChunkId?: string | null;
}

export const RawChunkList: React.FC<RawChunkListProps> = ({
  results,
  resultsFound,
  question,
  onSelectChunk,
  selectedChunkId,
}) => {
  return (
    <div className="academic-card rounded-xl p-5 space-y-4 border-gold-subtle shadow-academic-md">
      {/* Header */}
      <div className="flex items-center justify-between pb-3 border-b border-obsidian-800">
        <div>
          <h3 className="text-sm font-semibold font-serif text-vellum-100">
            BM25 RETRIEVAL RESULTS
          </h3>
          <p className="text-xs text-vellum-400 mt-0.5">
            Retrieved {results.length} of {resultsFound} matching chunks for: &ldquo;{question}&rdquo;
          </p>
        </div>
        <span className="text-xs font-mono px-2 py-0.5 rounded bg-emerald-950/60 border border-emerald-500/30 text-emerald-300">
          Ranked by Relevance
        </span>
      </div>

      {/* Results List */}
      <div className="space-y-3">
        {results.map((chunk, index) => {
          const isSelected = selectedChunkId === chunk.chunk_id;
          return (
            <div
              key={chunk.chunk_id}
              onClick={() => onSelectChunk(chunk)}
              className={`p-4 rounded-lg border cursor-pointer transition-all space-y-2 group ${
                isSelected
                  ? 'bg-obsidian-800/90 border-gold-500 shadow-gold-glow'
                  : 'bg-obsidian-900/50 border-obsidian-800 hover:border-gold-500/40 hover:bg-obsidian-850'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center space-x-2">
                  <span className="w-5 h-5 rounded-full bg-obsidian-950 border border-gold-600/30 text-gold-400 font-mono text-[11px] flex items-center justify-center font-bold">
                    #{index + 1}
                  </span>
                  <span className="font-semibold text-xs text-vellum-100 group-hover:text-gold-200">
                    {chunk.title}
                  </span>
                </div>
                <div className="flex items-center space-x-2 shrink-0">
                  <span className="font-mono text-xs px-2 py-0.5 rounded bg-obsidian-950 text-gold-300 border border-gold-500/20">
                    Score: {chunk.score.toFixed(2)}
                  </span>
                  <ChevronRight className="w-4 h-4 text-vellum-500 group-hover:text-gold-400" />
                </div>
              </div>

              {/* Text Excerpt */}
              <p className="text-xs text-vellum-300 line-clamp-3 leading-relaxed font-sans pl-7">
                {chunk.text}
              </p>

              {/* Metadata pill */}
              <div className="flex items-center space-x-3 text-[11px] font-mono text-vellum-500 pl-7 pt-1">
                <span>Page {chunk.page_number}</span>
                <span>&bull;</span>
                <span>arXiv:{chunk.arxiv_id}</span>
                <span>&bull;</span>
                <span className="truncate max-w-[200px]" title={chunk.chunk_id}>
                  {chunk.chunk_id}
                </span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
