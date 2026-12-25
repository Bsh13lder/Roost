import { errorFrom } from "./client";

// A file on a chat message (owner, 2026-12-17: files to bots): one you sent, or one a bot saved or fetched for you.
export interface FileMeta {
  id: string;
  name: string;
  kind: string; // pdf, text, markdown, csv, docx, xlsx, or "other" (a fetched file Roost cannot read)
  size: number;
  source: string; // you, mail, drive or bot
  created_at: string;
}

export const FILES_MAX = 10; // the server's cap per message
export const FILE_ACCEPT = ".pdf,.txt,.md,.csv,.docx,.xlsx";

export function fileUrl(id: string): string {
  return `/api/files/${encodeURIComponent(id)}`;
}

const KB = 1024;
const MB = KB * 1024;

// "900 B", "12 KB", "2.1 MB".
export function fileSize(bytes: number): string {
  if (bytes < KB) return `${bytes} B`;
  if (bytes < MB) return `${Math.round(bytes / KB)} KB`;
  return `${(bytes / MB).toFixed(1)} MB`;
}

// One file into the chat's thread; the server's plain `detail` comes back on a refusal (415, 413).
export async function uploadFile(threadId: string, file: File): Promise<FileMeta> {
  const form = new FormData();
  form.append("file", file, file.name);
  const response = await fetch(`/api/threads/${encodeURIComponent(threadId)}/files`, {
    method: "POST", credentials: "include", body: form,
  });
  if (!response.ok) throw await errorFrom(response);
  return (await response.json()) as FileMeta;
}
