import React, { useState } from 'react';
import {
  Sparkles,
  Search,
  User,
  Bot,
  AlertTriangle,
  RotateCcw,
  BookOpen,
} from 'lucide-react';
import {
  ChatMessage,
  Citation,
  ChunkResult,
  QueryMode,
  StreamStatus,
} from '../../types/api';
import { AnswerCard } from '../chat/AnswerCard';
import { RawChunkList } from '../chat/RawChunkList';
import { QueryConsole } from '../chat/QueryConsole';
import { EvidenceInspector, InspectorItem } from '../evidence/EvidenceInspector';

interface ChatViewProps {
  messages: ChatMessage[];
  onSendMessage: (question: string, mode: QueryMode, topK: number) => void;
  isLoading: boolean;
  onClearHistory: () => void;
}

function streamStatusLabel(status?: StreamStatus): string {
  if (!status) return 'Preparing your request...';

  switch (status.state) {
    case 'queued':
      return status.waiting
        ? `Queued behind ${status.waiting} request${status.waiting === 1 ? '' : 's'}...`
        : 'Queued — waiting for an available worker...';
    case 'processing':
      return status.provider === 'stand-in'
        ? 'Processing with the configured stand-in provider...'
        : 'Provider is synthesizing a cited answer...';
    case 'provider_rate_limited':
      return `Provider rate limit reached — retrying in ${status.retry_in ?? 1}s...`;
    case 'provider_retry':
      return `Temporary provider error — retrying in ${status.retry_in ?? 1}s...`;
    case 'switching_to_standin':
      return 'Primary provider is unavailable — switching to the configured stand-in...';
    case 'queue_full':
      return 'Server is at capacity — this request was not admitted.';
    case 'queue_timeout':
      return 'This request waited too long for a worker. Please retry.';
    case 'timeout':
      return 'The provider did not finish in time. Please retry.';
    case 'unavailable':
      return 'The provider is currently unavailable.';
    default:
      return 'Working on your request...';
  }
}

export const ChatView: React.FC<ChatViewProps> = ({
  messages,
  onSendMessage,
  isLoading,
  onClearHistory,
}) => {
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [selectedItem, setSelectedItem] = useState<InspectorItem | null>(null);
  const [activeItems, setActiveItems] = useState<InspectorItem[]>([]);

  // When user clicks a citation in an AnswerCard
  const handleSelectCitation = (citation: Citation, messageCitations?: Citation[]) => {
    const item: InspectorItem = {
      id: citation.evidence_id,
      evidenceId: citation.evidence_id,
      chunkId: citation.chunk_id,
      paperTitle: citation.paper,
      arxivId: citation.arxiv_id,
      version: citation.version,
      filename: citation.filename,
      pageNumber: citation.page,
      text: citation.text,
      score: citation.score,
    };

    setSelectedItem(item);

    if (messageCitations) {
      const all: InspectorItem[] = messageCitations.map((c) => ({
        id: c.evidence_id,
        evidenceId: c.evidence_id,
        chunkId: c.chunk_id,
        paperTitle: c.paper,
        arxivId: c.arxiv_id,
        version: c.version,
        filename: c.filename,
        pageNumber: c.page,
        text: c.text,
        score: c.score,
      }));
      setActiveItems(all);
    } else {
      setActiveItems([item]);
    }

    setInspectorOpen(true);
  };

  // When user clicks a raw chunk from BM25 list
  const handleSelectChunk = (chunk: ChunkResult, allChunks?: ChunkResult[]) => {
    const item: InspectorItem = {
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
    };

    setSelectedItem(item);

    if (allChunks) {
      setActiveItems(
        allChunks.map((c) => ({
          id: c.chunk_id,
          chunkId: c.chunk_id,
          paperTitle: c.title,
          arxivId: c.arxiv_id,
          version: c.version,
          filename: c.filename,
          pageNumber: c.page_number,
          chunkIndex: c.chunk_index,
          score: c.score,
          text: c.text,
        }))
      );
    }

    setInspectorOpen(true);
  };

  return (
    <div className="flex-1 flex overflow-hidden relative">
      {/* Central Chat & Messages Scroll Container */}
      <div className="flex-1 flex flex-col justify-between overflow-hidden">
        {/* Message Thread */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {messages.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center max-w-lg mx-auto py-12 space-y-4">
              <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-gold-600/20 to-obsidian-850 border border-gold-500/30 flex items-center justify-center shadow-gold-glow">
                <BookOpen className="w-7 h-7 text-gold-400" />
              </div>
              <div className="space-y-1.5">
                <h2 className="text-xl font-bold font-serif text-vellum-50 tracking-wide">
                  RESEARCH ASSISTANT WORKBENCH
                </h2>
                <p className="text-xs text-vellum-400 leading-relaxed">
                  Inquire against the live indexed corpus of rigorously parsed, page-bounded
                  chunks. Answers are prompted to cite retrieved evidence; citation IDs are
                  validated, while claim-level entailment is not independently verified.
                </p>
              </div>

              <div className="grid grid-cols-2 gap-3 w-full pt-4 text-left">
                <div className="p-3 rounded-lg bg-obsidian-900/60 border border-obsidian-800 space-y-1">
                  <div className="flex items-center space-x-1.5 text-gold-400 text-xs font-semibold">
                    <Sparkles className="w-3.5 h-3.5" />
                    <span>Grounded Synthesis</span>
                  </div>
                  <p className="text-[11px] text-vellum-400">
                    Queries Groq with strict citation rules and validates cited evidence IDs against retrieved chunks.
                  </p>
                </div>

                <div className="p-3 rounded-lg bg-obsidian-900/60 border border-obsidian-800 space-y-1">
                  <div className="flex items-center space-x-1.5 text-emerald-400 text-xs font-semibold">
                    <Search className="w-3.5 h-3.5" />
                    <span>BM25 Retrieval</span>
                  </div>
                  <p className="text-[11px] text-vellum-400">
                    Extracts raw verbatim chunks with title-boosted BM25 similarity scoring.
                  </p>
                </div>
              </div>
            </div>
          ) : (
            messages.map((msg) => (
              <div key={msg.id} className="space-y-3 max-w-4xl mx-auto">
                {/* User Message */}
                <div className="flex items-start space-x-3 justify-end">
                  <div className="max-w-2xl bg-obsidian-800/90 border border-gold-500/20 rounded-2xl rounded-tr-sm px-4 py-3 text-sm text-vellum-100 shadow-academic-sm">
                    <div className="flex items-center justify-between space-x-3 mb-1 text-[10px] font-mono text-gold-400/80">
                      <span>{msg.mode === 'ask' ? 'Synthesis Request' : 'BM25 Search'}</span>
                      <span>{msg.timestamp}</span>
                    </div>
                    <p className="font-medium whitespace-pre-wrap">{msg.question}</p>
                  </div>
                  <div className="w-8 h-8 rounded-full bg-obsidian-800 border border-gold-500/30 flex items-center justify-center shrink-0 text-gold-400">
                    <User className="w-4 h-4" />
                  </div>
                </div>

                {/* Assistant Grounded Response */}
                <div className="flex items-start space-x-3 justify-start">
                  <div className="w-8 h-8 rounded-full bg-gold-950 border border-gold-500/50 flex items-center justify-center shrink-0 text-gold-400 shadow-gold-glow">
                    <Bot className="w-4 h-4" />
                  </div>

                  <div className="flex-1 max-w-3xl space-y-2">
                    {msg.isLoading ? (
                      <div className="academic-card rounded-xl p-6 space-y-3 border-gold-subtle">
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono text-gold-400">
                          <div className="flex items-center space-x-2">
                            <span className="w-2 h-2 rounded-full bg-gold-400 animate-ping" />
                            <span>
                              {msg.mode === 'ask'
                                ? streamStatusLabel(msg.streamStatus)
                                : 'Scanning indexed chunks via BM25...'}
                            </span>
                          </div>
                          {msg.mode === 'ask' && msg.streamProvider && (
                            <span className="px-2 py-0.5 rounded border border-obsidian-700 bg-obsidian-900 text-[10px] text-vellum-300">
                              {msg.streamProvider}
                              {msg.streamFallbackUsed ? ' · fallback' : ''}
                              {msg.streamRetryCount
                                ? ` · ${msg.streamRetryCount} retries`
                                : ''}
                            </span>
                          )}
                        </div>
                        {msg.streamAnswer ? (
                          <p className="text-sm text-vellum-100 leading-relaxed whitespace-pre-wrap pt-1">
                            {msg.streamAnswer}
                            <span className="inline-block w-1.5 h-4 ml-0.5 align-text-bottom bg-gold-400 animate-pulse" />
                          </p>
                        ) : (
                          <div className="space-y-2 pt-1 animate-pulse">
                            <div className="h-3 bg-obsidian-800 rounded w-5/6" />
                            <div className="h-3 bg-obsidian-800 rounded w-full" />
                            <div className="h-3 bg-obsidian-800 rounded w-3/4" />
                          </div>
                        )}
                      </div>
                    ) : msg.error ? (
                      <div className="p-4 rounded-xl bg-academic-crimson/20 border border-red-500/40 text-red-300 text-xs space-y-2">
                        <div className="flex items-center space-x-2 font-semibold">
                          <AlertTriangle className="w-4 h-4 text-red-400" />
                          <span>Backend Error</span>
                        </div>
                        <p className="text-red-200">
                          {/quota|daily.*(limit|budget|exhaust)/i.test(msg.error)
                            ? 'The daily provider quota is exhausted. Retrying now will not help; wait for the provider quota to reset.'
                            : msg.error}
                        </p>
                        {/quota|daily.*(limit|budget|exhaust)/i.test(msg.error) ? (
                          <span className="inline-flex items-center px-2.5 py-1 rounded bg-red-950/60 border border-red-500/20 text-red-300/70">
                            Retry disabled until the quota resets
                          </span>
                        ) : (
                          <button
                            onClick={() => onSendMessage(msg.question, msg.mode, 5)}
                            className="inline-flex items-center space-x-1 px-2.5 py-1 rounded bg-red-950/80 border border-red-500/30 text-red-300 hover:bg-red-900 transition-colors"
                          >
                            <RotateCcw className="w-3 h-3" />
                            <span>Retry Query</span>
                          </button>
                        )}
                      </div>
                    ) : msg.askResponse ? (
                      <AnswerCard
                        response={msg.askResponse}
                        onSelectCitation={(citation) =>
                          handleSelectCitation(citation, msg.askResponse?.citations)
                        }
                        selectedEvidenceId={selectedItem?.evidenceId}
                      />
                    ) : msg.retrieveResponse ? (
                      <RawChunkList
                        results={msg.retrieveResponse.results}
                        resultsFound={msg.retrieveResponse.results_found}
                        question={msg.question}
                        onSelectChunk={(chunk) =>
                          handleSelectChunk(chunk, msg.retrieveResponse?.results)
                        }
                        selectedChunkId={selectedItem?.chunkId}
                      />
                    ) : null}
                  </div>
                </div>
              </div>
            ))
          )}
        </div>

        {/* Input Console */}
        <QueryConsole
          onSend={onSendMessage}
          isLoading={isLoading}
          onClearHistory={onClearHistory}
          hasMessages={messages.length > 0}
        />
      </div>

      {/* Slide-out Evidence Inspector */}
      <EvidenceInspector
        isOpen={inspectorOpen}
        onClose={() => setInspectorOpen(false)}
        selectedItem={selectedItem}
        allItems={activeItems}
        onSelectItem={(item) => setSelectedItem(item)}
      />
    </div>
  );
};
