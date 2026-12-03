export interface AdmissionSnapshot {
  active: number;
  waiting: number;
  max_concurrent: number;
  max_queue: number;
  queue_timeout_seconds: number;
}

export interface CircuitBreakerSnapshot {
  state: 'closed' | 'open' | 'half_open' | string;
  failures: number;
  failure_threshold: number;
  cooldown_seconds: number;
  cooldown_remaining_seconds: number;
  half_open_in_flight: boolean;
}

export interface ProviderHealth {
  primary_provider: 'groq' | 'standin' | string;
  standin_enabled: boolean;
  allow_standin_fallback: boolean;
  standin_mode: string;
  standin_model: string;
  circuit_breaker: CircuitBreakerSnapshot;
  retry_policy: {
    max_attempts: number;
    backoff_base_seconds: number;
    backoff_max_seconds: number;
    backoff_jitter: number;
  };
}

export interface HealthResponse {
  status: 'healthy' | string;
  app_version?: string;
  model?: string;
  total_chunks: number;
  papers_loaded: number;
  approved_papers?: string[];
  concurrency?: AdmissionSnapshot;
  provider?: ProviderHealth;
}

export interface HomeResponse {
  message: string;
  status: string;
  documentation: string;
}

export interface ChunkResult {
  chunk_id: string;
  score: number;
  paper_id: string;
  title: string;
  arxiv_id: string;
  version: number;
  filename: string;
  page_number: number;
  chunk_index: number;
  text: string;
}

export interface RetrieveRequest {
  question: string;
  top_k?: number;
}

export interface RetrieveResponse {
  question: string;
  results_found: number;
  results: ChunkResult[];
  message: string;
}

export interface Citation {
  evidence_id: string;
  chunk_id: string;
  paper: string;
  arxiv_id: string;
  version: number;
  page: number;
  filename: string;
  text?: string;
  score?: number;
}

export interface CitationValidation {
  valid_evidence_ids: string[];
  invalid_evidence_ids: string[];
  all_references_valid: boolean;
  verification_level?: string;
  claim_count?: number;
  cited_claim_count?: number;
  uncited_claim_count?: number;
  uncited_sentences?: string[];
  all_claims_cited?: boolean;
}

export interface TokenUsage {
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
}

export interface AskResponse {
  status: 'success' | 'refused' | 'incomplete';
  question: string;
  answer: string;
  citations: Citation[];
  citation_count: number;
  citation_validation?: CitationValidation;
  usage?: TokenUsage;
  request_id?: string;
  provider?: string | null;
  fallback_used?: boolean;
  retry_count?: number;
  queue_wait_ms?: number | null;
  ttft_ms?: number | null;
  total_ms?: number | null;
  error_category?: string | null;
}

export type StreamState =
  | 'queued'
  | 'processing'
  | 'provider_retry'
  | 'provider_rate_limited'
  | 'switching_to_standin'
  | 'unavailable'
  | 'timeout'
  | 'queue_full'
  | 'queue_timeout'
  | string;

export interface StreamStatus {
  state: StreamState;
  message?: string;
  provider?: string;
  queue_wait_ms?: number;
  retry_in?: number;
  attempt?: number;
  reason?: string;
  active?: number;
  waiting?: number;
  max_concurrent?: number;
  max_queue?: number;
}

export interface AskStreamHandlers {
  onStatus?: (status: StreamStatus) => void;
  onToken?: (text: string) => void;
  onComplete?: (response: AskResponse) => void;
}

export interface OpsSummaryResponse {
  status: string;
  corpus: {
    approved_paper_ids: string[];
    approved_arxiv_ids: string[];
    total_chunks: number;
  };
  concurrency: {
    requests: AdmissionSnapshot;
    uploads: AdmissionSnapshot;
  };
  provider: ProviderHealth;
  metrics: {
    total_requests: number;
    outcomes: Record<string, number>;
    providers: Record<string, number>;
    fallback_count: number;
    retry_total: number;
    queue_wait_ms: {
      average: number | null;
      p50: number | null;
      p95: number | null;
      p99: number | null;
    };
    ttft_ms: {
      average: number | null;
      p50: number | null;
      p95: number | null;
      p99: number | null;
    };
    total_ms: {
      average: number | null;
      p50: number | null;
      p95: number | null;
      p99: number | null;
    };
    recent_errors: Array<Record<string, unknown>>;
  };
}

export interface StructuredSupportingEvidence {
  claim: string;
  evidence_id: string;
  source: string;
}

export interface StructuredResearch {
  paper_title: string;
  research_problem: string;
  methodology: string;
  key_contributions: string[];
  limitations: string[];
  supporting_evidence: StructuredSupportingEvidence[];
}

export interface StructuredEvidenceRecord {
  evidence_id: string;
  chunk_id: string;
  paper_id?: string;
  source: string;
  page: number;
  score?: number;
  excerpt: string;
}

export interface StructuredExtractionMetadata {
  paper_id: string;
  paper_title: string;
  retrieved_chunks: number;
  top_k: number;
  queries: string[];
  model: string;
  provider: string | null;
  evidence_count: number;
  evidence_ids: string[];
  validated_evidence_ids?: string[];
  source_corrections?: number;
  title_normalized?: boolean;
  request_id: string;
  fallback_used?: boolean;
  retry_count?: number;
  queue_wait_ms?: number;
  ttft_ms?: number | null;
  total_ms?: number;
  usage?: TokenUsage | null;
}

export interface StructuredExtractionResponse {
  status: 'success' | 'insufficient_evidence';
  paper_id: string;
  paper_title: string;
  extraction: StructuredResearch | null;
  message?: string;
  metadata: StructuredExtractionMetadata;
  evidence: StructuredEvidenceRecord[];
}

export type QueryMode = 'ask' | 'retrieve';

export type NavigationTab =
  | 'chat'
  | 'extract'
  | 'library'
  | 'upload'
  | 'search'
  | 'settings';

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  timestamp: string;
  mode: QueryMode;
  question: string;
  askResponse?: AskResponse;
  retrieveResponse?: RetrieveResponse;
  error?: string;
  isLoading?: boolean;
  streamStatus?: StreamStatus;
  streamAnswer?: string;
  streamProvider?: string | null;
  streamFallbackUsed?: boolean;
  streamRetryCount?: number;
  streamQueueWaitMs?: number | null;
}

export interface PaperLibraryItem {
  paper_id: string;
  title: string;
  arxiv_id: string;
  version: number;
  filename: string;
  page_count: number;
  non_empty_page_count: number;
  chunk_count: number;
  total_characters: number;
  status: string;
}

export interface PapersResponse {
  papers: PaperLibraryItem[];
  total_papers: number;
  total_chunks: number;
}

export interface UploadPaperResponse {
  status: string;
  paper_id: string;
  title: string;
  filename: string;
  arxiv_id: string;
  version: number;
  page_count: number;
  non_empty_page_count: number;
  chunk_count: number;
  is_duplicate: boolean;
  message: string;
  total_chunks?: number;
  indexed?: boolean;
}
