import React, { useRef, useState } from 'react';
import {
  UploadCloud,
  FileText,
  AlertCircle,
  CheckCircle2,
  Info,
  Loader2,
  X,
} from 'lucide-react';
import { apiService, ApiError } from '../../services/api';
import { UploadPaperResponse } from '../../types/api';

const MAX_FILE_SIZE = 50 * 1024 * 1024;

interface UploadPapersViewProps {
  onUploadComplete?: () => void;
}

function formatFileSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${bytes} bytes`;
}

function validateFile(file: File): string | null {
  if (!file.name.toLowerCase().endsWith('.pdf')) {
    return 'Only PDF files are accepted.';
  }
  if (file.size === 0) {
    return 'The selected file is empty (0 bytes).';
  }
  if (file.size > MAX_FILE_SIZE) {
    return `File is too large (${formatFileSize(file.size)}). The maximum is 50 MB.`;
  }
  return null;
}

function uploadErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 0) return err.message;
    if (err.status === 400) return `Upload rejected: ${err.message}`;
    if (err.status === 413) return `File too large: ${err.message}`;
    if (err.status === 422) return `Invalid upload request: ${err.message}`;
    if (err.status === 429) return `Upload queue is full. Please retry shortly. ${err.message}`;
    if (err.status === 503) return `Upload service is busy. Please retry shortly. ${err.message}`;
    if (err.status === 500) return `Server processing error: ${err.message}`;
    return err.message;
  }
  return err instanceof Error ? err.message : 'Upload failed.';
}

export const UploadPapersView: React.FC<UploadPapersViewProps> = ({ onUploadComplete }) => {
  const [dragActive, setDragActive] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [result, setResult] = useState<UploadPaperResponse | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const chooseFile = (file: File | null | undefined) => {
    setResult(null);
    setUploadError(null);

    if (!file) return;

    const error = validateFile(file);
    if (error) {
      setSelectedFile(null);
      setValidationError(error);
      return;
    }

    setValidationError(null);
    setSelectedFile(file);
  };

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
    if (uploading) return;
    chooseFile(e.dataTransfer.files && e.dataTransfer.files[0]);
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    chooseFile(e.target.files && e.target.files[0]);
    e.target.value = '';
  };

  const handleUpload = async () => {
    if (!selectedFile || uploading) return;

    setUploading(true);
    setUploadError(null);
    setResult(null);

    try {
      const response = await apiService.uploadPaper(selectedFile);
      setResult(response);
      setSelectedFile(null);
      onUploadComplete?.();
    } catch (err: unknown) {
      setUploadError(uploadErrorMessage(err));
    } finally {
      setUploading(false);
    }
  };

  const handleReset = () => {
    setSelectedFile(null);
    setValidationError(null);
    setUploadError(null);
    setResult(null);
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const resultIsDuplicate = result?.is_duplicate === true;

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
            Index an approved paper into The Relay corpus and BM25 index.
          </p>
        </div>

        <span className="px-2.5 py-1 rounded bg-emerald-950/60 border border-emerald-500/40 text-emerald-300 font-mono text-xs flex items-center space-x-1.5">
          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
          <span>Live &bull; POST /upload</span>
        </span>
      </div>

      {/* Ingestion Pipeline Notice */}
      <div className="p-4 rounded-xl bg-obsidian-900 border border-gold-500/30 space-y-2">
        <div className="flex items-center space-x-2 text-xs font-semibold text-gold-300 font-serif">
          <Info className="w-4 h-4 text-gold-400" />
          <span>CORPUS INGESTION PIPELINE</span>
        </div>
        <p className="text-xs text-vellum-300 leading-relaxed font-sans">
          Answers may only use the three approved papers: attention_is_all_you_need_v7,
          moshi_v1, and dynamic_chunking_v2. Uploads are validated by file type, size, PDF
          header, and approved-paper identity before extraction and indexing. Success is only
          reported after the backend confirms indexing.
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
            Supports scientific research papers in PDF format (up to 50 MB)
          </p>
        </div>

        <label className={`cursor-pointer ${uploading ? 'pointer-events-none opacity-60' : ''}`}>
          <span className="px-4 py-2 rounded-xl bg-gold-600 hover:bg-gold-500 text-obsidian-950 font-semibold text-xs transition-colors shadow-gold-glow inline-block">
            Browse File
          </span>
          <input
            ref={fileInputRef}
            type="file"
            accept="application/pdf,.pdf"
            onChange={handleFileChange}
            disabled={uploading}
            className="hidden"
          />
        </label>

        {validationError && (
          <div className="p-3 rounded-lg bg-red-950/40 border border-red-500/30 text-xs text-red-300 flex items-center space-x-2 max-w-xl">
            <AlertCircle className="w-4 h-4 text-red-400 shrink-0" />
            <span>{validationError}</span>
          </div>
        )}

        {selectedFile && (
          <div className="p-3 rounded-lg bg-obsidian-950 border border-gold-500/40 text-xs text-gold-300 flex items-center space-x-3">
            <FileText className="w-4 h-4 text-gold-400 shrink-0" />
            <div className="text-left">
              <div className="font-mono text-vellum-100 break-all">{selectedFile.name}</div>
              <div className="text-[11px] text-vellum-400">{formatFileSize(selectedFile.size)}</div>
            </div>
            <button
              type="button"
              onClick={handleReset}
              disabled={uploading}
              className="p-1 rounded text-vellum-500 hover:text-red-300 hover:bg-obsidian-850 transition-colors disabled:opacity-50"
              title="Remove selected file"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {selectedFile && !uploading && (
          <button
            type="button"
            onClick={handleUpload}
            className="px-5 py-2.5 rounded-xl bg-gold-600 hover:bg-gold-500 text-obsidian-950 font-semibold text-xs transition-colors shadow-gold-glow flex items-center space-x-2"
          >
            <UploadCloud className="w-4 h-4" />
            <span>Upload &amp; Index Paper</span>
          </button>
        )}

        {uploading && (
          <div className="w-full max-w-md p-4 rounded-xl bg-obsidian-950 border border-gold-500/30 space-y-3">
            <div className="flex items-center justify-center space-x-2 text-xs text-gold-300">
              <Loader2 className="w-4 h-4 animate-spin" />
              <span>Uploading and processing PDF...</span>
            </div>
            <div className="h-1.5 w-full rounded-full bg-obsidian-800 overflow-hidden">
              <div className="h-full w-1/2 rounded-full bg-gold-500 animate-pulse" />
            </div>
            <p className="text-[11px] text-vellum-500 text-center">
              The backend is extracting pages, chunking, persisting, and re-indexing BM25.
              Large papers may take a few seconds.
            </p>
          </div>
        )}
      </div>

      {/* Upload Error */}
      {uploadError && (
        <div className="p-4 rounded-xl bg-red-950/40 border border-red-500/30 text-xs text-red-300 flex items-start space-x-2">
          <AlertCircle className="w-4 h-4 text-red-400 mt-0.5 shrink-0" />
          <div className="space-y-1">
            <div className="font-semibold">Upload failed</div>
            <p className="leading-relaxed">{uploadError}</p>
          </div>
        </div>
      )}

      {/* Actual Backend Result */}
      {result && (
        <div
          className={`p-5 rounded-xl border space-y-4 ${
            resultIsDuplicate
              ? 'bg-amber-950/30 border-amber-500/40'
              : 'bg-emerald-950/30 border-emerald-500/40'
          }`}
        >
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-start space-x-2">
              {resultIsDuplicate ? (
                <Info className="w-5 h-5 text-amber-400 mt-0.5" />
              ) : (
                <CheckCircle2 className="w-5 h-5 text-emerald-400 mt-0.5" />
              )}
              <div>
                <h3 className="font-serif font-bold text-sm text-vellum-50">
                  {resultIsDuplicate ? 'Already indexed' : 'Paper indexed successfully'}
                </h3>
                <p className="text-xs text-vellum-300 mt-1 leading-relaxed">{result.message}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={handleReset}
              className="text-[11px] font-mono text-vellum-400 hover:text-gold-300"
            >
              Upload another
            </button>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
            <div className="p-3 rounded bg-obsidian-950/70 border border-obsidian-800">
              <div className="text-[10px] font-mono uppercase text-vellum-500">Paper ID</div>
              <div className="font-mono text-gold-300 break-all mt-1">{result.paper_id}</div>
            </div>
            <div className="p-3 rounded bg-obsidian-950/70 border border-obsidian-800">
              <div className="text-[10px] font-mono uppercase text-vellum-500">Pages</div>
              <div className="font-mono text-vellum-100 mt-1">
                {result.page_count} ({result.non_empty_page_count} non-empty)
              </div>
            </div>
            <div className="p-3 rounded bg-obsidian-950/70 border border-obsidian-800">
              <div className="text-[10px] font-mono uppercase text-vellum-500">Chunks</div>
              <div className="font-mono text-vellum-100 mt-1">{result.chunk_count}</div>
            </div>
            <div className="p-3 rounded bg-obsidian-950/70 border border-obsidian-800">
              <div className="text-[10px] font-mono uppercase text-vellum-500">Indexed</div>
              <div className="font-mono text-vellum-100 mt-1 break-all">
                {result.indexed ? 'yes' : 'duplicate'}
              </div>
            </div>
          </div>

          <div className="text-[11px] text-vellum-400 font-mono break-all">
            {result.title}
            {result.arxiv_id && result.arxiv_id !== 'custom' ? ` \u2022 arXiv:${result.arxiv_id}` : ''}
            {' \u2022 '}
            {result.filename}
            {result.total_chunks !== undefined ? ` \u2022 corpus total: ${result.total_chunks} chunks` : ''}
          </div>
        </div>
      )}

      {/* Ingestion Pipeline Checks */}
      <div className="p-5 rounded-xl bg-obsidian-950 border border-obsidian-800 space-y-3">
        <h4 className="text-xs font-mono uppercase tracking-wider text-vellum-400">
          Ingestion Checks Performed by the Backend:
        </h4>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div className="p-3 rounded bg-obsidian-900 border border-obsidian-800 space-y-1">
            <div className="text-gold-400 font-semibold">1. Validation &amp; PyMuPDF Extraction</div>
            <p className="text-vellum-400 text-[11px]">
              PDF extension, size, magic bytes, encryption, and page-level text extraction.
            </p>
          </div>
          <div className="p-3 rounded bg-obsidian-900 border border-obsidian-800 space-y-1">
            <div className="text-gold-400 font-semibold">2. Page-Bounded Chunking</div>
            <p className="text-vellum-400 text-[11px]">
              400 token windows with 60 token overlaps without crossing page boundaries.
            </p>
          </div>
          <div className="p-3 rounded bg-obsidian-900 border border-obsidian-800 space-y-1">
            <div className="text-gold-400 font-semibold">3. Persistence &amp; BM25 Re-indexing</div>
            <p className="text-vellum-400 text-[11px]">
              Atomic JSON persistence followed by an immediate in-memory BM25 rebuild.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
