import React from 'react';
import {
  AlertCircle,
  Coins,
  Bookmark,
  ChevronRight,
  ShieldCheck,
  ShieldAlert,
} from 'lucide-react';
import { AskResponse, Citation } from '../../types/api';
import { parseAnswerWithCitations } from '../../utils/citationParser';

interface AnswerCardProps {
  response: AskResponse;
  onSelectCitation: (citation: Citation) => void;
  selectedEvidenceId?: string | null;
}

export const AnswerCard: React.FC<AnswerCardProps> = ({
  response,
  onSelectCitation,
  selectedEvidenceId,
}) => {
  const {
    status,
    answer,
    citations,
    citation_validation,
    usage,
    provider,
    fallback_used,
    retry_count,
    queue_wait_ms,
  } = response;

  // Build a lookup map from evidence ID (e.g. "E1") to Citation object
  const citationMap = React.useMemo(() => {
    const map = new Map<string, Citation>();
    citations.forEach((c) => {
      map.set(c.evidence_id.toUpperCase(), c);
    });
    return map;
  }, [citations]);

  // Parse text into sequential segments of text and citation pills
  const parsedSegments = React.useMemo(() => {
    return parseAnswerWithCitations(answer);
  }, [answer]);

  // Status Badge Rendering
  const renderStatusBadge = () => {
    switch (status) {
      case 'success':
        return (
          <div
            className="inline-flex items-center space-x-1.5 px-2.5 py-1 rounded-full bg-emerald-950/60 border border-emerald-500/40 text-emerald-300 text-xs font-medium"
            title="Evidence IDs were checked against retrieved chunks. Claim-level entailment is not independently verified."
          >
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
            <span>Citations Found — IDs Validated</span>
          </div>
        );
      case 'refused':
        return (
          <div className="inline-flex items-center space-x-1.5 px-2.5 py-1 rounded-full bg-academic-crimson/30 border border-red-500/40 text-red-300 text-xs font-medium">
            <AlertCircle className="w-3.5 h-3.5 text-red-400" />
            <span>Corpus Refusal — Insufficient Matching Evidence</span>
          </div>
        );
      case 'incomplete':
        return (
          <div className="inline-flex items-center space-x-1.5 px-2.5 py-1 rounded-full bg-amber-950/50 border border-amber-500/40 text-amber-300 text-xs font-medium">
            <ShieldAlert className="w-3.5 h-3.5 text-amber-400" />
            <span>Incomplete Grounding — Missing or Invalid Citation</span>
          </div>
        );
      default:
        return null;
    }
  };

  return (
    <div className="academic-card rounded-xl p-5 space-y-4 border-gold-subtle shadow-academic-md transition-all">
      {/* Card Header: Status & Token Usage */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-obsidian-800">
        <div className="flex items-center space-x-2">
          {renderStatusBadge()}
          {citations.length > 0 && (
            <span className="text-xs font-mono text-gold-400 bg-obsidian-850 px-2 py-0.5 rounded border border-gold-500/20">
              {citations.length} cited {citations.length === 1 ? 'passage' : 'passages'}
            </span>
          )}
          {provider && (
            <span
              className={`text-xs font-mono px-2 py-0.5 rounded border ${
                fallback_used
                  ? 'text-amber-300 bg-amber-950/40 border-amber-500/30'
                  : 'text-vellum-300 bg-obsidian-900 border-obsidian-700'
              }`}
              title={
                fallback_used
                  ? 'The primary provider failed and the request was completed by the configured stand-in.'
                  : 'Provider that generated this answer.'
              }
            >
              {provider}
              {fallback_used ? ' · fallback' : ''}
              {retry_count ? ` · ${retry_count} retries` : ''}
              {queue_wait_ms ? ` · ${Math.round(queue_wait_ms)}ms queue` : ''}
            </span>
          )}
        </div>

        {/* Token Usage Metrics */}
        {usage && usage.total_tokens !== null && (
          <div className="flex items-center space-x-2 text-xs font-mono text-vellum-400 bg-obsidian-900 px-2.5 py-1 rounded border border-obsidian-800">
            <Coins className="w-3 h-3 text-gold-400" />
            <span>
              Tokens: <strong className="text-vellum-200">{usage.total_tokens}</strong>
            </span>
            <span className="text-vellum-600">
              ({usage.prompt_tokens} in / {usage.completion_tokens} out)
            </span>
          </div>
        )}
      </div>

      {/* Main Answer Content with Interactive Citations */}
      <div className="text-sm text-vellum-100 leading-relaxed font-sans space-y-3">
        <p className="whitespace-pre-wrap">
          {parsedSegments.map((segment, idx) => {
            if (segment.type === 'text') {
              return <span key={idx}>{segment.content}</span>;
            }

            // Citation segment
            return (
              <span key={idx} className="inline-flex items-center mx-1 space-x-1 align-baseline">
                {segment.evidenceIds.map((eid) => {
                  const citationObj = citationMap.get(eid);
                  const isSelected = selectedEvidenceId === eid;
                  const isValid = citationObj !== undefined;

                  return (
                    <button
                      key={eid}
                      type="button"
                      onClick={() => citationObj && onSelectCitation(citationObj)}
                      disabled={!isValid}
                      className={`inline-flex items-center px-1.5 py-0.2 rounded text-[11px] font-mono font-bold tracking-tight transition-all duration-150 ${
                        isValid
                          ? isSelected
                            ? 'bg-gold-500 text-obsidian-950 shadow-gold-glow scale-105'
                            : 'bg-gold-950/70 text-gold-300 border border-gold-500/40 hover:bg-gold-600/30 hover:text-gold-200 hover:border-gold-400'
                          : 'bg-red-950/60 text-red-300 border border-red-500/40 cursor-not-allowed opacity-80'
                      }`}
                      title={
                        citationObj
                          ? `Inspect [${eid}]: ${citationObj.paper} (Page ${citationObj.page})`
                          : `Invalid or ungrounded citation [${eid}]`
                      }
                    >
                      <span>[{eid}]</span>
                    </button>
                  );
                })}
              </span>
            );
          })}
        </p>
      </div>

      {/* Citation Validation Notice (if invalid citations detected) */}
      {citation_validation && !citation_validation.all_references_valid && (
        <div className="p-3 rounded-lg bg-red-950/30 border border-red-500/30 text-xs text-red-300 flex items-start space-x-2">
          <AlertCircle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
          <div>
            <span className="font-semibold">Citation Verification Alert: </span>
            The model generated references that were not present in the retrieved evidence:{' '}
            <code className="font-mono bg-red-900/50 px-1 py-0.5 rounded">
              {citation_validation.invalid_evidence_ids.join(', ')}
            </code>
            . These have been flagged as incomplete grounding.
          </div>
        </div>
      )}

      {/* Citation coverage notice (uncited claim-like sentences) */}
      {citation_validation &&
        (citation_validation.uncited_claim_count ?? 0) > 0 && (
          <div className="p-3 rounded-lg bg-amber-950/30 border border-amber-500/30 text-xs text-amber-200 flex items-start space-x-2">
            <ShieldAlert className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
            <div>
              <span className="font-semibold">Citation Coverage Notice: </span>
              {citation_validation.uncited_claim_count} claim-like sentence
              {citation_validation.uncited_claim_count === 1 ? '' : 's'} did not
              include an evidence ID. Evidence IDs are valid, but claim-level
              support is not independently verified.
            </div>
          </div>
        )}

      {/* Citations Shelf / Bibliography */}
      {citations.length > 0 && (
        <div className="pt-3 border-t border-obsidian-800 space-y-2">
          <div className="flex items-center justify-between text-xs text-vellum-400 font-mono uppercase tracking-wider">
            <span className="flex items-center space-x-1.5">
              <Bookmark className="w-3.5 h-3.5 text-gold-400" />
              <span>Cited Evidence</span>
            </span>
            <span className="text-[10px] text-vellum-500">Click to inspect original chunk</span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {citations.map((c) => {
              const isSelected = selectedEvidenceId === c.evidence_id;
              return (
                <div
                  key={c.chunk_id}
                  onClick={() => onSelectCitation(c)}
                  className={`p-2.5 rounded-lg border text-xs cursor-pointer transition-all flex items-center justify-between group ${
                    isSelected
                      ? 'bg-obsidian-800 border-gold-500 text-gold-200 shadow-academic-sm'
                      : 'bg-obsidian-900/60 border-obsidian-800 hover:border-gold-500/30 hover:bg-obsidian-850 text-vellum-300'
                  }`}
                >
                  <div className="flex items-center space-x-2.5 min-w-0">
                    <span className="font-mono font-bold text-gold-400 px-1.5 py-0.5 rounded bg-obsidian-950 border border-gold-600/30 shrink-0">
                      [{c.evidence_id}]
                    </span>
                    <div className="truncate">
                      <div className="font-medium truncate text-vellum-100 group-hover:text-gold-200">
                        {c.paper}
                      </div>
                      <div className="text-[10px] text-vellum-500 font-mono">
                        Page {c.page} &bull; arXiv:{c.arxiv_id}
                      </div>
                    </div>
                  </div>
                  <ChevronRight className="w-4 h-4 text-vellum-500 group-hover:text-gold-400 shrink-0 ml-1" />
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};
