export type Role = "admin" | "user";

export interface User {
  id: string;
  username: string;
  role: Role;
  is_active: boolean;
  must_change_password: boolean;
  created_at: string;
}

export interface KnowledgeBase {
  id: string;
  name: string;
  description: string;
  category: string;
  revision: number;
  created_at: string;
  updated_at: string;
  document_count: number;
  chunk_count: number;
}

export interface Citation {
  index: number;
  chunk_id: string;
  document_id: string;
  knowledge_base_id: string;
  document_title: string;
  excerpt: string;
  score: number;
  page_number?: number | null;
  sheet_name?: string;
  row_number?: number | null;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  status: string;
  created_at: string;
  feedback?: "up" | "down";
}

export interface Conversation {
  id: string;
  title: string;
  knowledge_base_id: string | null;
  summary: string;
  created_at: string;
  updated_at: string;
  message_count: number;
  last_message: string;
}

export interface DocumentItem {
  id: string;
  knowledge_base_id: string;
  title: string;
  original_filename: string;
  status: string;
  is_active: boolean;
  version: number;
  error_message: string;
  chunk_count: number;
  embedding_model: string;
  created_at: string;
  updated_at: string;
}

export interface ProviderStatus {
  mode: string;
  configured: boolean;
  chat_model: string;
  embedding_model: string;
  rerank_model: string;
  message: string;
}

export interface AdminStats {
  users: number;
  active_users: number;
  knowledge_bases: number;
  active_documents: number;
  processing_documents: number;
  conversations: number;
  messages: number;
  questions_today: number;
  tokens_today: number;
  positive_feedback: number;
  negative_feedback: number;
  provider: ProviderStatus;
}

export interface AuditLog {
  id: string;
  user_id?: string;
  action: string;
  entity_type: string;
  entity_id: string;
  detail: Record<string, unknown>;
  ip_address: string;
  created_at: string;
}
