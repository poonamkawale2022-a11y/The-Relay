import React from 'react';
import { BookOpen, ExternalLink, FileText, ArrowRight, Sparkles } from 'lucide-react';

interface LibraryViewProps {
  onAskAboutPaper: (question: string) => void;
}

const PAPERS = [
  {
    paperId: 'attention_is_all_you_need_v7',
    title: 'Attention Is All You Need',
    authors: 'Ashish Vaswani, Noam Shazeer, Niki Parmar, Jakob Uszkoreit, Llion Jones, Aidan N. Gomez, Łukasz Kaiser, Illia Polosukhin',
    arxivId: '1706.03762',
    version: 7,
    filename: 'attention_is_all_you_need_v7.pdf',
    year: '2017 (v7: 2023)',
    institution: 'Google Brain / Google Research / Univ. of Toronto',
    description:
      'The foundational paper introducing the Transformer architecture. Dispenses with recurrence and convolutions entirely, relying solely on multi-head self-attention to draw global dependencies between input and output sequences.',
    keyTopics: ['Multi-Head Self-Attention', 'Positional Encoding', 'Scaled Dot-Product', 'Encoder-Decoder', 'WMT 2014 Translation'],
    sampleQuery: 'What is the mathematical formulation of Scaled Dot-Product Attention in the Transformer?',
  },
  {
    paperId: 'moshi_v1',
    title: 'Moshi: a speech-text foundation model for real-time dialogue',
    authors: 'Alexandre Défossez, Laurent Mazaré, Manu Orsini, Amélie Royer, Patrick Pérez, Hervé Jégou, Neil Zeghidour',
    arxivId: '2410.00037',
    version: 1,
    filename: 'moshi_v1.pdf',
    year: '2024',
    institution: 'Kyutai',
    description:
      'A speech-text foundation model enabling full-duplex real-time spoken dialogue with an end-to-end theoretical latency of 160ms. Models conversational audio streams alongside text tokens using dual multi-stream hierarchical codecs (Mimi).',
    keyTopics: ['Full-Duplex Dialogue', 'Mimi Audio Codec', 'Multi-Stream Modeling', 'Spoken Language Modeling', 'Low-Latency Inference'],
    sampleQuery: 'How does Moshi model multi-stream audio and what is its theoretical latency?',
  },
  {
    paperId: 'dynamic_chunking_v2',
    title: 'Dynamic Chunking for End-to-End Hierarchical Sequence Modeling',
    authors: 'Research Consortium',
    arxivId: '2507.07955',
    version: 2,
    filename: 'dynamic_chunking_v2.pdf',
    year: '2025',
    institution: 'ArXiv Pre-Print',
    description:
      'Presents an end-to-end differentiable sequence modeling framework that learns variable-length boundary chunking dynamically, bridging long-context processing with token-level representations.',
    keyTopics: ['Hierarchical Sequences', 'Differentiable Chunking', 'Learned Boundaries', 'Sequence Transduction', 'Context Compression'],
    sampleQuery: 'Explain the mechanism of dynamic chunking and how boundary prediction works.',
  },
];

export const LibraryView: React.FC<LibraryViewProps> = ({ onAskAboutPaper }) => {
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
            Complete indexed peer-reviewed corpus for The Relay. Chunks are strictly page-bounded and non-synthetic.
          </p>
        </div>

        <div className="flex items-center space-x-3 text-xs font-mono">
          <span className="px-3 py-1 rounded bg-obsidian-900 border border-gold-500/30 text-gold-300">
            3 Papers &bull; 210 Chunks
          </span>
        </div>
      </div>

      {/* Paper Cards */}
      <div className="grid grid-cols-1 gap-6">
        {PAPERS.map((paper) => (
          <div
            key={paper.paperId}
            className="academic-card rounded-xl p-6 space-y-4 border-gold-subtle hover:border-gold-500/40 transition-all shadow-academic-md"
          >
            {/* Header info */}
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="space-y-1">
                <div className="flex items-center space-x-2 text-xs font-mono text-gold-400">
                  <span>arXiv:{paper.arxivId}</span>
                  <span>&bull;</span>
                  <span>v{paper.version}</span>
                  <span>&bull;</span>
                  <span>{paper.year}</span>
                </div>
                <h3 className="text-base font-bold font-serif text-vellum-50 leading-snug">
                  {paper.title}
                </h3>
                <p className="text-xs text-vellum-400">{paper.authors}</p>
                <p className="text-[11px] text-vellum-500 italic">{paper.institution}</p>
              </div>

              <div className="flex items-center space-x-2">
                <a
                  href={`https://arxiv.org/abs/${paper.arxivId}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center space-x-1 px-2.5 py-1.5 rounded-lg bg-obsidian-850 hover:bg-obsidian-800 text-gold-300 text-xs border border-gold-500/30 transition-colors"
                >
                  <span>arXiv Abstract</span>
                  <ExternalLink className="w-3.5 h-3.5" />
                </a>
              </div>
            </div>

            {/* Description */}
            <p className="text-xs text-vellum-200 leading-relaxed font-sans">
              {paper.description}
            </p>

            {/* Topics Tags */}
            <div className="flex flex-wrap gap-1.5 pt-1">
              {paper.keyTopics.map((topic) => (
                <span
                  key={topic}
                  className="text-[11px] font-mono px-2 py-0.5 rounded bg-obsidian-950 text-vellum-300 border border-obsidian-750"
                >
                  {topic}
                </span>
              ))}
            </div>

            {/* Quick Ask Action */}
            <div className="pt-3 border-t border-obsidian-800 flex items-center justify-between">
              <div className="flex items-center space-x-2 text-xs text-vellum-400">
                <FileText className="w-3.5 h-3.5 text-gold-500" />
                <span className="font-mono text-[11px]">{paper.filename}</span>
              </div>

              <button
                type="button"
                onClick={() => onAskAboutPaper(paper.sampleQuery)}
                className="inline-flex items-center space-x-1.5 text-xs text-gold-400 hover:text-gold-200 hover:underline"
              >
                <Sparkles className="w-3.5 h-3.5" />
                <span>Ask: &ldquo;{paper.sampleQuery.slice(0, 45)}...&rdquo;</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
