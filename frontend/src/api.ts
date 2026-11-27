let token = '';

import type { ProjectItem } from './types';

export interface SessionBootstrap {
  token: string;
  version: string | null;
  dataDir: string;
  referenceRoot: string;
  projectRoot: string;
  activeProjectId: string;
  activeProjectPath: string;
  projects: ProjectItem[];
  configDir: string;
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
    const detail = (data as { detail?: string } | null)?.detail;
    throw new Error(detail || `${response.status} ${response.statusText}`);
  }
  return data as T;
}

export function postJson<T>(path: string, body: unknown): Promise<T> {
  return api<T>(path, { method: 'POST', body: JSON.stringify(body) });
}

export function putJson<T>(path: string, body: unknown): Promise<T> {
  return api<T>(path, { method: 'PUT', body: JSON.stringify(body) });
}