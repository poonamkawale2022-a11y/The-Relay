import React, { useState } from 'react';
import { UploadCloud, FileText, AlertCircle, Info } from 'lucide-react';

export const UploadPapersView: React.FC = () => {
  const [dragActive, setDragActive] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);

  const handleDrag = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === 'dragenter' || e.type === 'dragover') {
      setDragActive(true);
    } else if (e.type === 'dragleave') {
      setDragActive(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      setSelectedFile(e.dataTransfer.files[0]);
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      setSelectedFile(e.target.files[0]);
    }
  };

  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-6">
      {/* Title Header */}
      <div className="flex items-center justify-between pb-4 border-b border-obsidian-800">
        <div>
          <h2 className="text-xl font-bold font-serif text-vellum-50 tracking-wide flex items-center space-x-2">
            <UploadCloud className="w-5 h-5 text-gold-400" />
            <span>PAPER INGESTION SUITE</span>
          </h2>
          <p className="text-xs text-vellum-400 mt-1">
            Upload new peer-reviewed research papers into The Relay corpus.
          </p>
        </div>

        {/* Pending Badge */}
        <span className="px-2.5 py-1 rounded bg-amber-950/60 border border-amber-500/40 text-amber-300 font-mono text-xs flex items-center space-x-1.5">
          <AlertCircle className="w-3.5 h-3.5 text-amber-400" />
          <span>Pending Backend Integration</span>
        </span>
      </div>

      {/* Backend Architecture Constraint Notice */}
      <div className="p-4 rounded-xl bg-obsidian-900 border border-gold-500/30 space-y-2">
        <div className="flex items-center space-x-2 text-xs font-semibold text-gold-300 font-serif">
          <Info className="w-4 h-4 text-gold-400" />
          <span>CORPUS IMMUTABILITY & PRESERVATION POLICY</span>
        </div>
        <p className="text-xs text-vellum-300 leading-relaxed font-sans">
          The current backend architecture enforces strict provenance: chunks are generated strictly
          via <code className="text-gold-300 font-mono">backend/app/extract_papers.py</code> and{' '}
          <code className="text-gold-300 font-mono">backend/app/chunk_papers.py</code> from the 3 designated
          papers in <code className="text-gold-300 font-mono">papers/</code>. Dynamic runtime uploading and
          in-memory BM25 index re-indexing are pending future backend endpoint implementation.
        </p>
      </div>

      {/* Drag & Drop Card */}
      <div
        onDragEnter={handleDrag}
        onDragLeave={handleDrag}
        onDragOver={handleDrag}
        onDrop={handleDrop}
        className={`academic-card rounded-2xl p-10 border-2 border-dashed flex flex-col items-center justify-center text-center space-y-4 transition-all ${
          dragActive
            ? 'border-gold-400 bg-obsidian-850 shadow-gold-glow'
            : 'border-obsidian-700 hover:border-gold-500/40'
        }`}
      >
        <div className="w-16 h-16 rounded-2xl bg-obsidian-900 border border-gold-500/30 flex items-center justify-center text-gold-400 shadow-academic-sm">
          <UploadCloud className="w-8 h-8" />
        </div>

        <div className="space-y-1">
          <h3 className="font-serif font-bold text-base text-vellum-100">
            Drag and drop research PDF files here
          </h3>
          <p className="text-xs text-vellum-400">
            Supports scientific research papers in PDF format (up to 50MB)
          </p>
        </div>

        <label className="cursor-pointer">
          <span className="px-4 py-2 rounded-xl bg-gold-600 hover:bg-gold-500 text-obsidian-950 font-semibold text-xs transition-colors shadow-gold-glow inline-block">
            Browse File
          </span>
          <input
            type="file"
            accept=".pdf"
            onChange={handleFileChange}
            className="hidden"
          />
        </label>

        {selectedFile && (
          <div className="p-3 rounded-lg bg-obsidian-950 border border-gold-500/40 text-xs text-gold-300 flex items-center space-x-2">
            <FileText className="w-4 h-4 text-gold-400" />
            <span>Selected: {selectedFile.name} ({(selectedFile.size / 1024 / 1024).toFixed(2)} MB)</span>
          </div>
        )}
      </div>

      {/* Ingestion Pipeline Requirements */}
      <div className="p-5 rounded-xl bg-obsidian-950 border border-obsidian-800 space-y-3">
        <h4 className="text-xs font-mono uppercase tracking-wider text-vellum-400">
          Required Ingestion Checks When Enabled:
        </h4>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div className="p-3 rounded bg-obsidian-900 border border-obsidian-800 space-y-1">
            <div className="text-gold-400 font-semibold">1. PyMuPDF Extraction</div>
            <p className="text-vellum-400 text-[11px]">Exact page-level text extraction with 1-based page indexing.</p>
          </div>
          <div className="p-3 rounded bg-obsidian-900 border border-obsidian-800 space-y-1">
            <div className="text-gold-400 font-semibold">2. Page-Bounded Chunking</div>
            <p className="text-vellum-400 text-[11px]">400 token windows with 60 token overlaps without crossing pages.</p>
          </div>
          <div className="p-3 rounded bg-obsidian-900 border border-obsidian-800 space-y-1">
            <div className="text-gold-400 font-semibold">3. BM25 Re-indexing</div>
            <p className="text-vellum-400 text-[11px]">Deterministic title token matching and document frequency updates.</p>
          </div>
        </div>
      </div>
    </div>
  );
};
