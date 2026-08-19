/**
 * 书籍管理 API 客户端
 */
import { request } from "./http-client";

// ---------- 类型 ----------

export interface Book {
  book_id: string;
  title: string;
  description: string;
  cover: string;
  tags: string[];
  main_session_id: string;
  pipeline_stage: string;
  pipeline_status: string;
  pipeline_error: string;
  created_at: string;
  updated_at: string;
  counts: { worldview: number; characters: number; outline: number; chapters: number };
}

export interface WorldviewItem {
  id: string;
  category: string;
  title: string;
  summary: string;
  content: string;
  file_path: string;
  sections: ContentSection[];
}

export interface DeletedBook {
  id: string;
  book_id: string;
  title: string;
  deleted_at: string;
}

export interface ContentSection {
  title: string;
  content: string;
  fields?: { label: string; value: string }[];
  children?: ContentSection[];
}

export interface Character {
  id: string;
  name: string;
  identity: string;
  summary: string;
  content: string;
  file_path: string;
  sections: ContentSection[];
}

export interface BookDocument {
  id: string;
  title: string;
  category: string;
  content: string;
  source: string;
  sections: ContentSection[];
}

export interface OutlineNode {
  id: string;
  title: string;
  level: "volume" | "arc" | "chapter";
  summary: string;
  fields: Record<string, string>;
  children: OutlineNode[];
}

export interface OutlineData {
  kind: string;
  tree: OutlineNode[];
  raw: string;
  source?: string;
}

export interface ChapterMeta {
  id: string;
  title: string;
  number: number;
  status: string;
  outline: string;
  file_path: string;
}

export interface ChapterDetail extends ChapterMeta {
  body: string;
  foreshadowing: string;
}

// ---------- 书 ----------

export async function listBooks() {
  return request<Book[]>("/books");
}

export async function createBook(data: {
  title: string;
  description?: string;
  tags?: string[];
  create_session?: boolean;
}) {
  return request<Book>("/books", { method: "POST", body: JSON.stringify(data) });
}

export async function fetchBook(bookId: string) {
  return request<Book>(`/books/${encodeURIComponent(bookId)}`);
}

export async function updateBook(bookId: string, updates: Record<string, unknown>) {
  return request<Book>(`/books/${encodeURIComponent(bookId)}`, {
    method: "PUT",
    body: JSON.stringify(updates),
  });
}

export async function deleteBook(bookId: string) {
  return request<{ success: boolean }>(`/books/${encodeURIComponent(bookId)}`, {
    method: "DELETE",
  });
}

export interface RevisionTarget {
  source_id?: string;
  source_path?: string;
  logical_role?: string;
  section_path?: string[];
  title: string;
  content: string;
  field?: string;
}

export interface RevisionRequest {
  mode: "card" | "batch";
  stage: string;
  user_request: string;
  target?: RevisionTarget;
}

export async function listDeletedBooks() {
  return request<DeletedBook[]>("/books/trash");
}

export async function restoreDeletedBook(trashId: string) {
  return request<Book>(`/books/trash/${encodeURIComponent(trashId)}/restore`, { method: "POST", body: "{}" });
}

export async function permanentlyDeleteBook(trashId: string) {
  return request<{ success: boolean }>(`/books/trash/${encodeURIComponent(trashId)}`, { method: "DELETE" });
}

export async function listBookDocuments(bookId: string) {
  const data = await request<{ documents: BookDocument[] }>(`/books/${encodeURIComponent(bookId)}/documents`);
  return data.documents;
}

export async function updateBookDocument(bookId: string, itemId: string, content: string) {
  return request<BookDocument>(`/books/${encodeURIComponent(bookId)}/documents/${encodeURIComponent(itemId)}`, {
    method: "PUT", body: JSON.stringify({ content }),
  });
}

// ---------- 工作区扫描 / 导入 ----------

export async function scanWorkspaces() {
  return request<{ source: string; title: string; has_outline: boolean; has_chapters: boolean }[]>("/books/scan");
}

export async function importFromWorkspace(source: string, title: string) {
  return request<{ success: boolean; book?: Book }>("/books/import-from-workspace", {
    method: "POST",
    body: JSON.stringify({ source, title }),
  });
}

// ---------- 管线 ----------

export async function runPipelineStage(bookId: string, stage: string, userInput: string) {
  return request<{ started: boolean; stage: string }>(
    `/books/${encodeURIComponent(bookId)}/pipeline/${stage}`,
    { method: "POST", body: JSON.stringify({ user_input: userInput }) },
  );
}

export async function runCreatePipeline(bookId: string, inputs: Record<string, string>) {
  return request<{ started: boolean }>(
    `/books/${encodeURIComponent(bookId)}/pipeline/run-create`,
    { method: "POST", body: JSON.stringify({ inputs }) },
  );
}

export async function fetchPipelineStatus(bookId: string) {
  return request<{ running: boolean; stage: string; status: string; error: string }>(
    `/books/${encodeURIComponent(bookId)}/pipeline/status`,
  );
}

export async function runBookRevision(bookId: string, payload: RevisionRequest) {
  return request<{ started: boolean; mode: string; stage: string }>(
    `/books/${encodeURIComponent(bookId)}/revision`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export async function bindBookSession(bookId: string) {
  return request<{ success: boolean; session_id: string; already?: boolean }>(
    `/books/${encodeURIComponent(bookId)}/bind-session`,
    { method: "POST", body: "{}" },
  );
}

// ---------- 世界观 ----------

export async function listWorldview(bookId: string) {
  return request<WorldviewItem[]>(`/books/${encodeURIComponent(bookId)}/worldview`);
}

export async function createWorldview(bookId: string, data: { category: string; title: string; content: string }) {
  return request<WorldviewItem>(`/books/${encodeURIComponent(bookId)}/worldview`, {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function updateWorldview(
  bookId: string, itemId: string,
  updates: Record<string, unknown> & { section_index?: number; section_content?: string },
) {
  return request<WorldviewItem>(
    `/books/${encodeURIComponent(bookId)}/worldview/${encodeURIComponent(itemId)}`,
    { method: "PUT", body: JSON.stringify(updates) },
  );
}

export async function deleteWorldview(bookId: string, itemId: string) {
  return request<{ success: boolean }>(
    `/books/${encodeURIComponent(bookId)}/worldview/${encodeURIComponent(itemId)}`,
    { method: "DELETE" },
  );
}

// ---------- 角色 ----------

export async function listCharacters(bookId: string) {
  return request<Character[]>(`/books/${encodeURIComponent(bookId)}/characters`);
}

export async function createCharacter(bookId: string, data: { name: string; identity: string; content: string }) {
  return request<Character>(`/books/${encodeURIComponent(bookId)}/characters`, {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function updateCharacter(bookId: string, charId: string, updates: Record<string, unknown>) {
  return request<Character>(
    `/books/${encodeURIComponent(bookId)}/characters/${encodeURIComponent(charId)}`,
    { method: "PUT", body: JSON.stringify(updates) },
  );
}

export async function deleteCharacter(bookId: string, charId: string) {
  return request<{ success: boolean }>(
    `/books/${encodeURIComponent(bookId)}/characters/${encodeURIComponent(charId)}`,
    { method: "DELETE" },
  );
}

// ---------- 大纲 ----------

export async function fetchOutline(bookId: string, kind: "near" | "volume") {
  return request<OutlineData>(
    `/books/${encodeURIComponent(bookId)}/outline?kind=${kind}`,
  );
}

export async function updateOutline(bookId: string, kind: "near" | "volume", content: string) {
  return request<{ success: boolean }>(`/books/${encodeURIComponent(bookId)}/outline`, {
    method: "PUT",
    body: JSON.stringify({ kind, content }),
  });
}

// ---------- 章节 ----------

export async function listChapters(bookId: string) {
  return request<ChapterMeta[]>(`/books/${encodeURIComponent(bookId)}/chapters`);
}

export async function createChapter(bookId: string, data: { title: string; number?: number }) {
  return request<ChapterMeta>(`/books/${encodeURIComponent(bookId)}/chapters`, {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function fetchChapter(bookId: string, chapterId: string) {
  return request<ChapterDetail>(
    `/books/${encodeURIComponent(bookId)}/chapters/${encodeURIComponent(chapterId)}`,
  );
}

export async function updateChapter(bookId: string, chapterId: string, updates: Record<string, unknown>) {
  return request<ChapterDetail>(
    `/books/${encodeURIComponent(bookId)}/chapters/${encodeURIComponent(chapterId)}`,
    { method: "PUT", body: JSON.stringify(updates) },
  );
}

export async function deleteChapter(bookId: string, chapterId: string) {
  return request<{ success: boolean }>(
    `/books/${encodeURIComponent(bookId)}/chapters/${encodeURIComponent(chapterId)}`,
    { method: "DELETE" },
  );
}

export async function exportChapter(bookId: string, chapterId: string) {
  return request<{ content: string }>(
    `/books/${encodeURIComponent(bookId)}/chapters/${encodeURIComponent(chapterId)}/export`,
  );
}
