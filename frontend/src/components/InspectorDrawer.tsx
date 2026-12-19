import React from 'react';
import { EvidenceItem, SubAgentRun } from '../types';

export type DrawerPayload =
  | { kind: 'evidence'; item: EvidenceItem }
  | { kind: 'subagent'; run: SubAgentRun }
  | { kind: 'trace'; traceData: Record<string, unknown> | null; monitorData: Record<string, unknown> | null }
  | null;

interface Props {
  payload: DrawerPayload;
  onClose: () => void;
}

export const InspectorDrawer: React.FC<Props> = ({ payload, onClose }) => {
  if (!payload) return null;

  return (
    <div className="drawer open" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="drawer-panel">
        <div className="row">
          <span className="eyebrow">
            {payload.kind === 'evidence'
              ? 'EVIDENCE SNAPSHOT'
              : payload.kind === 'subagent'
              ? 'ISOLATED AGENT INSPECTOR'
              : 'TRACE & GATEWAY MONITOR'}
          </span>
          <button className="close" onClick={onClose} aria-label="关闭">
            ×
          </button>
        </div>

        {payload.kind === 'evidence' && (
          <div>
            <h2>
              {payload.item.evidence_id} · {payload.item.title}
            </h2>
            <p className="sub">
              信源：{payload.item.source} · 采集于 {payload.item.captured_at}
            </p>
            <p className="bodytext" style={{ marginTop: 14 }}>
              {payload.item.summary}
            </p>
            <h3 className="drawer-sec">结构化核心指标</h3>
            <pre>{JSON.stringify(payload.item.metrics, null, 2)}</pre>
            {payload.item.raw_items && payload.item.raw_items.length > 0 && (
              <>
                <h3 className="drawer-sec">原始明细样本（前 8 条）</h3>
                <pre>{JSON.stringify(payload.item.raw_items.slice(0, 8), null, 2)}</pre>
              </>
            )}
          </div>
        )}

        {payload.kind === 'subagent' && (
          <div>
            <h2>{payload.run.agent_name}</h2>
            <p className="sub">
              立场：{payload.run.report?.stance || '待输出'} · 耗时 {(payload.run.duration_ms / 1000).toFixed(1)}s
              {payload.run.model_used ? ` · 模型 ${payload.run.model_used}` : ''}
            </p>

            <h3 className="drawer-sec">输入 · 严格隔离的局部上下文</h3>
            <pre>{JSON.stringify(payload.run.local_context_preview, null, 2)}</pre>

            <h3 className="drawer-sec">输出 · 归约写回共享 State</h3>
            {payload.run.report ? (
              <>
                <p className="bodytext">
                  <strong>{payload.run.report.core_finding}</strong>
                </p>
                <p className="bodytext">{payload.run.report.detailed_analysis}</p>
                {payload.run.report.risk_notes && (
                  <p className="bodytext" style={{ color: 'var(--red)' }}>
                    风险提示：{payload.run.report.risk_notes}
                  </p>
                )}
              </>
            ) : (
              <p className="bodytext">正在独立上下文中推理…</p>
            )}
          </div>
        )}

        {payload.kind === 'trace' && (
          <div>
            <h2>全链路执行与模型网关状态</h2>
            {payload.monitorData && (
              <>
                <h3 className="drawer-sec">统一模型网关（三级熔断降级）</h3>
                <pre>{JSON.stringify(payload.monitorData.gateway || payload.monitorData, null, 2)}</pre>
              </>
            )}

            {payload.traceData ? (
              <>
                <h3 className="drawer-sec">本次会话 Span 瀑布流</h3>
                <div className="span-list">
                  {((payload.traceData.spans as Array<Record<string, unknown>>) || []).map((sp, i) => (
                    <div key={i} className="span-item">
                      <div className="row">
                        <b>
                          #{String(sp.step_order)} {String(sp.node_name)}
                        </b>
                        <span className="tag">{Number(sp.duration_ms || 0).toFixed(0)} ms</span>
                      </div>
                      <small>
                        {String(sp.stage_name)} · 模型 {String(sp.model_used)}
                        {sp.fallback_from ? ` (降级自 ${String(sp.fallback_from)})` : ''} · Tokens {String(sp.tokens || 0)}
                      </small>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <p className="bodytext" style={{ marginTop: 14 }}>
                当前会话尚未落库完整 Trace（任务完成后自动生成节点级瀑布流记录）。
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
