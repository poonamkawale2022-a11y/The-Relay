import React, { useState, useRef, useEffect } from 'react';
import {
  Send,
  Sparkles,
  Sliders,
  Search,
  BookOpen,
  Trash2,
} from 'lucide-react';
import { QueryMode } from '../../types/api';

interface QueryConsoleProps {
  onSend: (question: string, mode: QueryMode, topK: number) => void;
  isLoading: boolean;
  onClearHistory?: () => void;
  hasMessages?: boolean;
}

const EXAMPLE_QUERIES = [
  'What is the core architectural innovation of Attention Is All You Need?',
  'How does Moshi model multi-stream audio for real-time speech dialogue?',
  'Explain dynamic chunking and hierarchical sequence modeling.',
  'What BLEU score did the Transformer achieve on WMT 2014 English-to-German?',
];

export const QueryConsole: React.FC<QueryConsoleProps> = ({
  onSend,
  isLoading,
  onClearHistory,
  hasMessages = false,
}) => {
  const [question, setQuestion] = useState('');
  const [mode, setMode] = useState<QueryMode>('ask');
  const [topK, setTopK] = useState(5);
  const [showConfig, setShowConfig] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 140)}px`;
    }
  }, [question]);

  const handleSubmit = (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || isLoading) return;
    onSend(trimmed, mode, topK);
    setQuestion('');
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  return (
    <div className="border-t border-obsidian-750 bg-obsidian-900/90 backdrop-blur-md p-4 space-y-3">
      {/* Top Bar: Mode Switcher & Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        {/* Dual Mode Switch */}
        <div className="inline-flex rounded-lg p-0.5 bg-obsidian-950 border border-obsidian-800">
          <button
            type="button"
            onClick={() => setMode('ask')}
            className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-all ${
              mode === 'ask'
                ? 'bg-gold-600/20 text-gold-300 border border-gold-500/40 shadow-academic-sm'
                : 'text-vellum-400 hover:text-vellum-200'
            }`}
          >
            <Sparkles className="w-3.5 h-3.5 text-gold-400" />
            <span>Grounded Synthesis (/ask)</span>
          </button>

          <button
            type="button"
            onClick={() => setMode('retrieve')}
            className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-all ${
              mode === 'retrieve'
                ? 'bg-emerald-950/60 text-emerald-300 border border-emerald-500/40 shadow-academic-sm'
                : 'text-vellum-400 hover:text-vellum-200'
            }`}
          >
            <Search className="w-3.5 h-3.5 text-emerald-400" />
            <span>BM25 Retrieval (/retrieve)</span>
          </button>
        </div>

        {/* Top-K Tuning Toggle & Clear */}
        <div className="flex items-center space-x-2">
          <button
            type="button"
            onClick={() => setShowConfig(!showConfig)}
            className={`flex items-center space-x-1 px-2.5 py-1 rounded text-xs transition-colors border ${
              showConfig
                ? 'bg-obsidian-800 text-gold-300 border-gold-500/40'
                : 'bg-obsidian-850/60 text-vellum-400 border-obsidian-750 hover:text-vellum-200'
            }`}
          >
            <Sliders className="w-3 h-3 text-gold-400" />
            <span>Top-K: {topK}</span>
          </button>

          {hasMessages && (
            <button
              type="button"
              onClick={onClearHistory}
              className="p-1 rounded text-vellum-500 hover:text-red-400 hover:bg-obsidian-800 transition-colors"
              title="Clear Inquiry History"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Top-K Slider Panel (Collapsible) */}
      {showConfig && (
        <div className="p-3 rounded-lg bg-obsidian-950 border border-obsidian-800 flex items-center justify-between text-xs space-x-4">
          <div className="space-y-0.5">
            <div className="font-medium text-vellum-200">BM25 Retrieval Window (Top-K)</div>
            <div className="text-[11px] text-vellum-500">
              Select how many high-ranking chunks to extract from the corpus (1–20).
            </div>
          </div>
          <div className="flex items-center space-x-3 shrink-0">
            <input
              type="range"
              min="1"
              max="20"
              value={topK}
              onChange={(e) => setTopK(parseInt(e.target.value, 10))}
              className="w-28 accent-gold-500 cursor-pointer"
            />
            <span className="font-mono text-gold-300 font-bold w-6 text-center">{topK}</span>
          </div>
        </div>
      )}

      {/* Question Input Form */}
      <form onSubmit={handleSubmit} className="relative flex items-end rounded-xl bg-obsidian-950 border border-obsidian-750 border-gold-focus shadow-inner">
        <textarea
          ref={textareaRef}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={
            mode === 'ask'
              ? 'Inquire against the three research papers (e.g. How does self-attention compute query-key dot products?)...'
              : 'Search BM25 keyword index for verbatim chunks (e.g. multi-head attention projection weights)...'
          }
          rows={1}
          disabled={isLoading}
          className="w-full bg-transparent px-4 py-3 text-sm text-vellum-100 placeholder-vellum-600 focus:outline-none resize-none min-h-[46px] max-h-[140px]"
        />

        <div className="p-2 shrink-0">
          <button
            type="submit"
            disabled={!question.trim() || isLoading}
            className={`p-2 rounded-lg font-medium transition-all duration-150 flex items-center justify-center ${
              question.trim() && !isLoading
                ? 'bg-gold-600 text-obsidian-950 hover:bg-gold-500 shadow-gold-glow cursor-pointer'
                : 'bg-obsidian-800 text-vellum-600 cursor-not-allowed border border-obsidian-750'
            }`}
            title="Send Query (Enter)"
          >
            {isLoading ? (
              <span className="w-4 h-4 border-2 border-obsidian-900 border-t-gold-400 rounded-full animate-spin" />
            ) : (
              <Send className="w-4 h-4" />
            )}
          </button>
        </div>
      </form>

      {/* Example Prompts Shelf */}
      {!hasMessages && (
        <div className="pt-1">
          <div className="text-[10px] font-mono uppercase tracking-wider text-vellum-500 mb-1.5 flex items-center space-x-1">
            <BookOpen className="w-3 h-3 text-gold-400" />
            <span>Suggested Research Inquiries:</span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {EXAMPLE_QUERIES.map((q, i) => (
              <button
                key={i}
                type="button"
                onClick={() => setQuestion(q)}
                className="text-xs text-vellum-400 hover:text-gold-300 bg-obsidian-950/70 hover:bg-obsidian-800 px-2.5 py-1 rounded border border-obsidian-800 hover:border-gold-500/30 transition-colors text-left"
              >
                &ldquo;{q}&rdquo;
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
