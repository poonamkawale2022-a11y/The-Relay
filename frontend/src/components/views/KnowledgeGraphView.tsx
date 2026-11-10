import React from 'react';
import { Network, AlertCircle, Sparkles, Share2 } from 'lucide-react';

export const KnowledgeGraphView: React.FC = () => {
  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-6">
      {/* Title */}
      <div className="flex items-center justify-between pb-4 border-b border-obsidian-800">
        <div>
          <h2 className="text-xl font-bold font-serif text-vellum-50 tracking-wide flex items-center space-x-2">
            <Network className="w-5 h-5 text-gold-400" />
            <span>KNOWLEDGE GRAPH EXPLORER</span>
          </h2>
          <p className="text-xs text-vellum-400 mt-1">
            Visual concept topology and cross-paper relational network.
          </p>
        </div>

        {/* Pending Badge */}
        <span className="px-2.5 py-1 rounded bg-amber-950/60 border border-amber-500/40 text-amber-300 font-mono text-xs flex items-center space-x-1.5">
          <AlertCircle className="w-3.5 h-3.5 text-amber-400" />
          <span>Pending Backend Integration</span>
        </span>
      </div>

      {/* Integration Notice Card */}
      <div className="p-4 rounded-xl bg-obsidian-900 border border-gold-500/30 space-y-2">
        <div className="flex items-center space-x-2 text-xs font-semibold text-gold-300 font-serif">
          <Sparkles className="w-4 h-4 text-gold-400" />
          <span>CONCEPT GRAPH PIPELINE SPECIFICATION</span>
        </div>
        <p className="text-xs text-vellum-300 leading-relaxed font-sans">
          The Relay backend currently executes deterministic BM25 keyword retrieval over 210 chunks.
          Cross-paper entity graph extraction (e.g. connecting Transformer attention heads to Moshi
          audio attention layers and dynamic chunk boundary predictors) is scheduled for the next backend iteration.
        </p>
      </div>

      {/* Interactive Graph Mock Preview */}
      <div className="academic-card rounded-2xl p-8 border-gold-subtle min-h-[460px] flex flex-col items-center justify-center relative overflow-hidden">
        {/* Decorative Grid Lines */}
        <div className="absolute inset-0 bg-[radial-gradient(#c5a059_1px,transparent_1px)] [background-size:24px_24px] opacity-10 pointer-events-none" />

        {/* Central Hubs & Connected Nodes */}
        <div className="relative z-10 w-full max-w-xl mx-auto flex flex-col items-center space-y-8">
          {/* Top Node */}
          <div className="px-4 py-2 rounded-xl bg-obsidian-850 border border-gold-500/40 text-xs font-mono text-gold-300 shadow-academic-sm">
            Attention Is All You Need (Vaswani et al.)
          </div>

          {/* Connections */}
          <div className="w-0.5 h-6 bg-gradient-to-b from-gold-500/50 to-gold-400/20" />

          {/* Center Hub */}
          <div className="p-5 rounded-2xl bg-gradient-to-br from-gold-950 to-obsidian-900 border border-gold-500 shadow-gold-glow text-center space-y-1">
            <div className="w-10 h-10 rounded-full bg-gold-600/20 border border-gold-400 mx-auto flex items-center justify-center text-gold-400">
              <Share2 className="w-5 h-5" />
            </div>
            <div className="font-serif font-bold text-sm text-vellum-50">Cross-Paper Synthesis Core</div>
            <div className="text-[11px] font-mono text-gold-400">Shared Sequence Transduction Principles</div>
          </div>

          {/* Bottom Split */}
          <div className="w-full flex justify-around pt-2">
            <div className="px-4 py-2 rounded-xl bg-obsidian-850 border border-emerald-500/40 text-xs font-mono text-emerald-300 shadow-academic-sm text-center">
              <div>Moshi Speech-Text (Kyutai)</div>
              <div className="text-[10px] text-vellum-500">Mimi Multi-Stream Attention</div>
            </div>

            <div className="px-4 py-2 rounded-xl bg-obsidian-850 border border-cyan-500/40 text-xs font-mono text-cyan-300 shadow-academic-sm text-center">
              <div>Dynamic Chunking (2025)</div>
              <div className="text-[10px] text-vellum-500">Hierarchical Sequence Modeling</div>
            </div>
          </div>
        </div>

        <div className="mt-8 text-center text-xs text-vellum-500 font-mono">
          Graph nodes and entity co-occurrence edges will populate when the extraction endpoint is connected.
        </div>
      </div>
    </div>
  );
};
