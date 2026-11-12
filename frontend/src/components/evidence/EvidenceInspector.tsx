import React, { useState } from 'react';
import {
  X,
  FileText,
  ExternalLink,
  Copy,
  Check,
  Bookmark,
  Sparkles,
  Info,
} from 'lucide-react';

export interface InspectorItem {
  id: string; // e.g. "E1" or chunk_id
  evidenceId?: string;
  chunkId: string;
  paperTitle: string;
  arxivId: string;
  version: number;
  filename: string;
  pageNumber: number;
  chunkIndex?: number;
  score?: number;
  text?: string;
}

interface EvidenceInspectorProps {
  isOpen: boolean;
  onClose: () => void;
  selectedItem: InspectorItem | null;
  allItems?: InspectorItem[];
  onSelectItem?: (item: InspectorItem) => void;
}

export const EvidenceInspector: React.FC<EvidenceInspectorProps> = ({
  isOpen,
  onClose,
  selectedItem,
  allItems = [],
  onSelectItem,
}) => {
  const [copied, setCopied] = useState(false);

  if (!isOpen) return null;

  const handleCopy = () => {
    if (selectedItem?.text) {
      navigator.clipboard.writeText(selectedItem.text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const arxivId = selectedItem?.arxivId ?? '';
  const arxivUrl = /^\d{4}\.\d{4,5}(v\d+)?$/i.test(arxivId)
    ? `https://arxiv.org/abs/${arxivId}`
    : null;

  return (
    <aside className="w-96 border-l border-obsidian-750 bg-obsidian-900/95 flex flex-col h-full shadow-2xl shrink-0 z-20">
      {/* Header */}
      <div className="p-4 border-b border-obsidian-750 flex items-center justify-between bg-obsidian-950/40">
        <div className="flex items-center space-x-2">
          <Bookmark className="w-4 h-4 text-gold-400" />
          <h2 className="text-sm font-semibold font-serif text-vellum-100 tracking-wide">
            EVIDENCE INSPECTOR
          </h2>
        </div>
        <button
          onClick={onClose}
          className="p-1 rounded text-vellum-400 hover:text-vellum-100 hover:bg-obsidian-800 transition-colors"
          title="Close Inspector"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Item Selector Chips (if multiple evidence items) */}
      {allItems.length > 1 && (
        <div className="px-4 py-2 border-b border-obsidian-800 bg-obsidian-950/20 flex items-center space-x-1.5 overflow-x-auto">
          <span className="text-[10px] font-mono text-vellum-500 uppercase mr-1">Citations:</span>
          {allItems.map((item) => {
            const isSelected = selectedItem?.chunkId === item.chunkId;
            return (
              <button
                key={item.chunkId}
                onClick={() => onSelectItem?.(item)}
                className={`px-2 py-0.5 rounded text-xs font-mono font-bold transition-all ${
                  isSelected
                    ? 'bg-gold-500 text-obsidian-950 shadow-gold-glow'
                    : 'bg-obsidian-800 text-gold-400 hover:bg-obsidian-750 border border-gold-500/20'
                }`}
              >
                {item.evidenceId ? `[${item.evidenceId}]` : item.chunkId.slice(0, 10)}
              </button>
            );
          })}
        </div>
      )}

      {/* Content Area */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {selectedItem ? (
          <div className="space-y-4">
            {/* Citation & Paper Badge */}
            <div className="academic-card p-4 rounded-lg space-y-3">
              <div className="flex items-center justify-between">
                {selectedItem.evidenceId && (
                  <span className="px-2 py-0.5 rounded bg-gold-600/20 border border-gold-500/50 text-gold-300 font-mono font-bold text-xs">
                    [{selectedItem.evidenceId}] Evidence Unit
                  </span>
                )}
                {selectedItem.score !== undefined && (
                  <span className="px-2 py-0.5 rounded bg-emerald-950/60 border border-emerald-500/30 text-emerald-300 font-mono text-[11px]">
                    BM25: {selectedItem.score.toFixed(2)}
                  </span>
                )}
              </div>

              <div>
                <h3 className="text-sm font-semibold text-vellum-50 font-serif leading-snug">
                  {selectedItem.paperTitle}
                </h3>
                <div className="text-xs text-vellum-400 mt-1 flex flex-wrap gap-x-2 gap-y-1">
                  <span>Page {selectedItem.pageNumber}</span>
                  <span>&bull;</span>
                  <span>v{selectedItem.version}</span>
                  <span>&bull;</span>
                  <span className="font-mono text-[11px] text-vellum-500 truncate max-w-[150px]">
                    {selectedItem.filename}
                  </span>
                </div>
              </div>

              {/* arXiv Link & Chunk ID */}
              <div className="pt-2 border-t border-obsidian-800 flex items-center justify-between text-xs">
                {arxivUrl && (
                  <a
                    href={arxivUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center space-x-1 text-gold-400 hover:text-gold-300 hover:underline"
                  >
                    <span>arXiv:{arxivId}</span>
                    <ExternalLink className="w-3 h-3" />
                  </a>
                )}
                <span className="font-mono text-[10px] text-vellum-500" title={selectedItem.chunkId}>
                  {selectedItem.chunkId}
                </span>
              </div>
            </div>

            {/* Chunk Verbatim Text */}
            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs text-vellum-400">
                <span className="font-mono uppercase tracking-wider text-[11px] flex items-center space-x-1">
                  <FileText className="w-3.5 h-3.5 text-gold-400" />
                  <span>Verbatim Chunk Text</span>
                </span>
                <button
                  onClick={handleCopy}
                  className="flex items-center space-x-1 px-2 py-1 rounded bg-obsidian-800 hover:bg-obsidian-750 text-vellum-300 hover:text-gold-300 transition-colors border border-obsidian-700"
                >
                  {copied ? (
                    <>
                      <Check className="w-3 h-3 text-emerald-400" />
                      <span className="text-[10px]">Copied</span>
                    </>
                  ) : (
                    <>
                      <Copy className="w-3 h-3" />
                      <span className="text-[10px]">Copy Text</span>
                    </>
                  )}
                </button>
              </div>

              <div className="p-3.5 rounded-lg bg-obsidian-950/80 border border-obsidian-800 text-xs text-vellum-200 leading-relaxed font-sans whitespace-pre-wrap select-text selection:bg-gold-600/40 selection:text-white max-h-[420px] overflow-y-auto shadow-inner">
                {selectedItem.text || (
                  <div className="text-vellum-500 italic py-4 text-center">
                    Citation text was not returned by the backend. Use the chunk
                    ID or BM25 search view to inspect the source passage.
                  </div>
                )}
              </div>
            </div>

            {/* Grounding guarantee notice */}
            <div className="p-3 rounded bg-obsidian-850/60 border border-gold-500/20 text-[11px] text-vellum-400 flex items-start space-x-2">
              <Info className="w-3.5 h-3.5 text-gold-400 shrink-0 mt-0.5" />
              <span>
                This passage was retrieved directly from an indexed PDF via deterministic BM25
                and supplied to the Groq LLM as cited context.
              </span>
            </div>
          </div>
        ) : (
          <div className="text-center py-16 text-vellum-500 space-y-3">
            <Sparkles className="w-8 h-8 text-gold-500/40 mx-auto" />
            <p className="text-xs">
              Click any golden citation badge like <span className="text-gold-400 font-mono font-bold">[E1]</span> in the answer to inspect its original research evidence passage here.
            </p>
          </div>
        )}
      </div>
    </aside>
  );
};
