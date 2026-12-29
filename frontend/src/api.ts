let token = '';

import type { GenerationLog, GlobalTarget, ProjectItem } from './types';

export class ApiError extends Error {
  log?: GenerationLog;

  constructor(message: string, log?: GenerationLog) {
    super(message);
    this.name = 'ApiError';
    this.log = log;
  }
}

export interface SessionBootstrap {
  token: string;
  version: string | null;
  appVersion: string;
  backendPort: number;
  dataDir: string;
  referenceRoot: string;
  projectRoot: string;
  activeProjectId: string;
  activeProjectPath: string;
  projects: ProjectItem[];
  configDir: string;
  globalTargets: GlobalTarget[];
  browserPort: number;
}

export async function bootstrap(): Promise<SessionBootstrap> {
  const response = await fetch('/api/session');
  if (!response.ok) {
    throw new Error(`无法连接 AgentBoard 后端（${response.status}）`);
  }
  const data = (await response.json()) as SessionBootstrap;
  token = data.token;
  return data;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) {
    headers.set('x-agentboard-token', token);
  }
  if (init.body && !headers.has('content-type')) {
    headers.set('content-type', 'application/json');
  }
  const response = await fetch(`/api${path}`, { ...init, headers });
  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }
  if (!response.ok) {
    const body = data as { detail?: string; log?: GenerationLog } | null;
    throw new ApiError(
      body?.detail || `${response.status} ${response.statusText}`,
      body?.log,
    );
  }
  return data as T;
}

export async function downloadFile(path: string, fallbackName: string): Promise<void> {
  const headers = new Headers();
  if (token) {
    headers.set('x-agentboard-token', token);
  }
  const response = await fetch(`/api${path}`, { headers });
  if (!response.ok) {
    const text = await response.text();
    let detail = text;
    try {
      detail = (JSON.parse(text) as { detail?: string }).detail || text;
    } catch {
      // keep raw text
    }
    throw new ApiError(detail || `${response.status} ${response.statusText}`);
  }
  const disposition = response.headers.get('content-disposition') || '';
  const filename =
    disposition.match(/filename="?([^";]+)"?/)?.[1] || fallbackName;
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  // 延迟释放，避免 WebView2 尚未开始读取 blob 就被回收导致下载失败
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function postJson<T>(path: string, body: unknown): Promise<T> {
  return api<T>(path, { method: 'POST', body: JSON.stringify(body) });
}

export function putJson<T>(path: string, body: unknown): Promise<T> {
  return api<T>(path, { method: 'PUT', body: JSON.stringify(body) });
}
