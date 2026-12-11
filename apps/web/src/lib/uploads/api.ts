/**
 * The browser's side of the upload flow (ADR 0014). The API is on the same origin (D26) and is
 * called with the visitor's own access token; the file itself goes straight to Storage.
 */
import { PDF_TYPE } from "./limits";
import { isUploadErrorCode, type UploadErrorCode } from "./messages";

export class UploadError extends Error {
  constructor(readonly code: UploadErrorCode) {
    super(code);
    this.name = "UploadError";
  }
}

/** The error code in an API refusal body: `{"detail": {"code": ...}}`. */
export function errorCodeFrom(status: number, body: unknown): UploadErrorCode {
  const detail = (body as { detail?: { code?: unknown } } | null)?.detail;
  if (isUploadErrorCode(detail?.code)) return detail.code;
  if (status === 401) return "not_signed_in";
  return "supabase_unavailable";
}

export function toUploadError(error: unknown): UploadError {
  return error instanceof UploadError ? error : new UploadError("network");
}

export interface Api {
  /** `topicId`: the topic to put it in; without one, the student's first. */
  intent(file: { name: string; size: number; type: string; topicId?: string }): Promise<Intent>;
  /** `paused` is true if the worker's host refused to start, so the paper will wait. */
  complete(paperId: string): Promise<{ paused: boolean }>;
  remove(paperId: string): Promise<void>;
  /** Tidies the library; true if any paper was removed by doing so. */
  cleanup(): Promise<boolean>;
}

export interface Intent {
  paperId: string;
  uploadUrl: string;
}

export function uploadApi(accessToken: () => Promise<string | null>): Api {
  async function call(method: string, path: string, body?: unknown): Promise<unknown> {
    const token = await accessToken();
    if (!token) throw new UploadError("not_signed_in");
    const response = await fetch(`/api/v1${path}`, {
      method,
      headers: {
        Authorization: `Bearer ${token}`,
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const answer: unknown = await response.json().catch(() => null);
    if (!response.ok) throw new UploadError(errorCodeFrom(response.status, answer));
    return answer;
  }
  return {
    async intent(file) {
      const answer = (await call("POST", "/uploads/intent", {
        file_name: file.name,
        size: file.size,
        content_type: file.type,
        ...(file.topicId ? { topic_id: file.topicId } : {}),
      })) as { paper_id: string; upload_url: string };
      return { paperId: answer.paper_id, uploadUrl: answer.upload_url };
    },
    async complete(paperId) {
      const answer = (await call("POST", `/uploads/${encodeURIComponent(paperId)}/complete`)) as {
        worker_paused?: boolean;
      } | null;
      return { paused: answer?.worker_paused === true };
    },
    async remove(paperId) {
      await call("DELETE", `/papers/${encodeURIComponent(paperId)}`);
    },
    async cleanup() {
      const answer = (await call("POST", "/uploads/cleanup")) as { expired?: number } | null;
      return (answer?.expired ?? 0) > 0;
    },
  };
}

/**
 * PUT the file to its signed URL. XMLHttpRequest, not fetch, because only it reports how many
 * bytes have been sent.
 */
export function putFile(
  url: string,
  file: Blob,
  anonKey: string,
  onProgress: (percent: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("PUT", url);
    request.setRequestHeader("apikey", anonKey); // the public key; the URL carries the grant
    request.setRequestHeader("Content-Type", PDF_TYPE);
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    };
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) resolve();
      else reject(new UploadError(request.status === 413 ? "file_too_large" : "upload_failed"));
    };
    request.onerror = () => reject(new UploadError("upload_failed"));
    request.send(file);
  });
}
