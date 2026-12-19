import { AnalysisFocusType, HorizonType, SessionDetail, SessionSummary } from './types';

export interface StreamCallbacks {
  onEvent: (eventType: string, data: Record<string, unknown>, sessionId: string) => void;
  onError: (err: string) => void;
  onClose: () => void;
}

export function startResearchSSE(
  params: {
    query: string;
    horizon: HorizonType;
    analysis_focus: AnalysisFocusType;
    debate_rounds: number;
  },
  callbacks: StreamCallbacks
): AbortController {
  const controller = new AbortController();

  (async () => {
    try {
      const resp = await fetch('/api/research/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(params),
        signal: controller.signal,
      });

      if (!resp.ok || !resp.body) {
        const errBody = await resp.json().catch(() => ({}));
        callbacks.onError(errBody.error || errBody.detail || `请求失败 (${resp.status})`);
        return;
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const parts = buffer.split('\n\n');
        buffer = parts.pop() || '';

        for (const chunk of parts) {
          const line = chunk
            .split('\n')
            .find((l) => l.startsWith('data: '));
          if (!line) continue;
          try {
            const parsed = JSON.parse(line.slice(6));
            callbacks.onEvent(parsed.event, parsed.data || {}, parsed.session_id || '');
          } catch {
            // ignore malformed frame
          }
        }
      }
      callbacks.onClose();
    } catch (err: unknown) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        callbacks.onClose();
        return;
      }
      callbacks.onError(err instanceof Error ? err.message : '网络连接中断');
    }
  })();

  return controller;
}

export async function cancelResearchSession(sessionId: string): Promise<void> {
  await fetch(`/api/research/${sessionId}/cancel`, { method: 'POST' });
}

export async function fetchSessionList(): Promise<SessionSummary[]> {
  const res = await fetch('/api/sessions');
  if (!res.ok) return [];
  const data = await res.json();
  return data.sessions || [];
}

export async function fetchSessionDetail(sessionId: string): Promise<SessionDetail | null> {
  const res = await fetch(`/api/sessions/${sessionId}`);
  if (!res.ok) return null;
  return res.json();
}

export async function removeSession(sessionId: string): Promise<boolean> {
  const res = await fetch(`/api/sessions/${sessionId}`, { method: 'DELETE' });
  return res.ok;
}

export async function fetchMonitorOverview(): Promise<Record<string, unknown> | null> {
  const res = await fetch('/api/monitor/overview');
  if (!res.ok) return null;
  return res.json();
}

export async function fetchTraceDetail(traceId: string): Promise<Record<string, unknown> | null> {
  const res = await fetch(`/api/monitor/traces/${traceId}`);
  if (!res.ok) return null;
  return res.json();
}

export function getReportExportUrl(sessionId: string, format: 'md' | 'html' | 'json'): string {
  return `/api/reports/${sessionId}/export?format=${format}`;
}
