import type {
  AdminStats,
  AuditLog,
  ChatMessage,
  Conversation,
  DocumentItem,
  KnowledgeBase,
  User,
} from "./types";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function readCookie(name: string): string {
  const prefix = `${encodeURIComponent(name)}=`;
  const value = document.cookie
    .split(";")
    .map((item) => item.trim())
    .find((item) => item.startsWith(prefix));
  return value ? decodeURIComponent(value.slice(prefix.length)) : "";
}

async function parseError(response: Response): Promise<string> {
  try {
    const data = await response.json();
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) {
      return data.detail.map((item: { msg?: string }) => item.msg || "参数错误").join("；");
    }
  } catch {
    // The fallback below still provides a useful error.
  }
  return `请求失败（HTTP ${response.status}）`;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (options.method && !["GET", "HEAD"].includes(options.method.toUpperCase())) {
    const csrf = readCookie("rag_csrf");
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  const response = await fetch(`/api${path}`, {
    ...options,
    headers,
    credentials: "include",
  });
  if (!response.ok) {
    throw new ApiError(await parseError(response), response.status);
  }
  if (response.status === 204) return undefined as T;
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) {
    return (await response.text()) as T;
  }
  return (await response.json()) as T;
}

export const api = {
  me: () => apiFetch<User>("/auth/me"),
  login: (username: string, password: string) =>
    apiFetch<User>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  register: (username: string, password: string) =>
    apiFetch<User>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  logout: () => apiFetch<void>("/auth/logout", { method: "POST" }),
  changePassword: (current_password: string, new_password: string) =>
    apiFetch<void>("/auth/password", {
      method: "PATCH",
      body: JSON.stringify({ current_password, new_password }),
    }),
  knowledgeBases: () => apiFetch<KnowledgeBase[]>("/knowledge-bases"),
  adminKnowledgeBases: () => apiFetch<KnowledgeBase[]>("/admin/knowledge-bases"),
  createKnowledgeBase: (payload: {
    name: string;
    description: string;
    category: string;
  }) =>
    apiFetch<KnowledgeBase>("/admin/knowledge-bases", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateKnowledgeBase: (
    id: string,
    payload: { name?: string; description?: string; category?: string },
  ) =>
    apiFetch<KnowledgeBase>(`/admin/knowledge-bases/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteKnowledgeBase: (id: string) =>
    apiFetch<void>(`/admin/knowledge-bases/${id}`, { method: "DELETE" }),
  documents: (kbId: string) =>
    apiFetch<DocumentItem[]>(`/admin/knowledge-bases/${kbId}/documents`),
  uploadDocument: (kbId: string, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return apiFetch<DocumentItem>(`/admin/knowledge-bases/${kbId}/documents`, {
      method: "POST",
      body,
    });
  },
  deleteDocument: (documentId: string) =>
    apiFetch<void>(`/admin/documents/${documentId}`, { method: "DELETE" }),
  reindexDocument: (documentId: string) =>
    apiFetch(`/admin/documents/${documentId}/reindex`, { method: "POST" }),
  conversations: () => apiFetch<Conversation[]>("/conversations"),
  createConversation: (knowledge_base_id: string | null, title = "新会话") =>
    apiFetch<Conversation>("/conversations", {
      method: "POST",
      body: JSON.stringify({ title, knowledge_base_id }),
    }),
  updateConversation: (
    id: string,
    payload: { title: string; knowledge_base_id: string | null },
  ) =>
    apiFetch<Conversation>(`/conversations/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteConversation: (id: string) =>
    apiFetch<void>(`/conversations/${id}`, { method: "DELETE" }),
  messages: (id: string) =>
    apiFetch<ChatMessage[]>(`/conversations/${id}/messages`),
  stats: () => apiFetch<AdminStats>("/admin/stats"),
  auditLogs: () => apiFetch<AuditLog[]>("/admin/audit-logs"),
  users: () => apiFetch<User[]>("/admin/users"),
  setUserStatus: (id: string, is_active: boolean) =>
    apiFetch<User>(`/admin/users/${id}/status`, {
      method: "PATCH",
      body: JSON.stringify({ is_active }),
    }),
  feedback: (message_id: string, rating: "up" | "down", comment = "") =>
    apiFetch("/feedback", {
      method: "POST",
      body: JSON.stringify({ message_id, rating, comment }),
    }),
};

export interface StreamCallbacks {
  onStatus: (message: string) => void;
  onCitations: (items: import("./types").Citation[]) => void;
  onToken: (content: string) => void;
  onDone: (payload: {
    message_id: string;
    conversation_id: string;
    usage: { input_tokens: number; output_tokens: number };
  }) => void;
  onError: (message: string) => void;
}

export async function streamChat(
  payload: {
    conversation_id?: string;
    question: string;
    knowledge_base_id: string | null;
  },
  callbacks: StreamCallbacks,
): Promise<void> {
  const response = await fetch("/api/chat/stream", {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": readCookie("rag_csrf"),
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new ApiError(await parseError(response), response.status);
  }
  if (!response.body) throw new ApiError("浏览器不支持流式响应", 500);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() || "";
    for (const block of blocks) {
      if (!block.trim()) continue;
      let event = "message";
      let data = "{}";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        if (line.startsWith("data:")) data = line.slice(5).trim();
      }
      const parsed = JSON.parse(data);
      if (event === "status") callbacks.onStatus(parsed.message);
      if (event === "citations") callbacks.onCitations(parsed.items || []);
      if (event === "token") callbacks.onToken(parsed.content || "");
      if (event === "done") callbacks.onDone(parsed);
      if (event === "error") callbacks.onError(parsed.message || "生成失败");
    }
    if (done) break;
  }
}
