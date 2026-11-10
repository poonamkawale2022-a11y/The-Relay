export interface HealthResponse {
  status: 'healthy' | string;
  total_chunks: number;
  papers_loaded: number;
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
}

export type QueryMode = 'ask' | 'retrieve';

export type NavigationTab = 'chat' | 'graph' | 'library' | 'upload' | 'search' | 'settings';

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
}

export interface PaperCorpusItem {
  paper_id: string;
  title: string;
  arxiv_id: string;
  version: number;
  filename: string;
  authors?: string;
  year?: string;
  description: string;
}
