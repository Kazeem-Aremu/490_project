import type { Assignment } from "./assignments";
import type { ChatHandoff } from "../pages/ChatBox";

// The latest upload per assignment. The server keeps the file; the browser remembers which
// submission is the latest so the dashboard and the chat can reopen its AI tutor conversation.
export type Upload = { submissionId: number; name: string; code: string; size: number; at: number };
export type Uploads = Record<number, Upload>;

const storeKey = (userId: number) => `dashboard_uploads_${userId}`;
export function readUploads(userId: number): Uploads {
  try { return JSON.parse(localStorage.getItem(storeKey(userId)) || "{}"); } catch { return {}; }
}
export function writeUploads(userId: number, uploads: Uploads) {
  try { localStorage.setItem(storeKey(userId), JSON.stringify(uploads)); } catch { /* storage full or blocked */ }
}

// Uploads for assignments the student can still open, newest first. Until the assignments
// have loaded (null) every saved upload is listed.
export function uploadedWork(uploads: Uploads, assignments: Assignment[] | null) {
  return Object.entries(uploads)
    .map(([id, up]) => ({ assignmentId: Number(id), up }))
    .filter((w) => !assignments || assignments.some((a) => a.id === w.assignmentId))
    .sort((a, b) => b.up.at - a.up.at);
}

// What the chat page needs to show an upload and reopen its conversation
export function handoffFor(assignmentId: number, up: Upload): ChatHandoff {
  return {
    submission: { name: up.name, code: up.code, size: up.size, sentAt: up.submissionId },
    assignmentId,
    submissionId: up.submissionId,
  };
}
