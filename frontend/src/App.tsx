import React, { useEffect, useRef, useState } from 'react';
import {
  cancelResearchSession,
  fetchMonitorOverview,
  fetchSessionDetail,
  fetchSessionList,
  fetchTraceDetail,
  getReportExportUrl,
  removeSession,
  startResearchSSE,
} from './api';
import { DrawerPayload, InspectorDrawer } from './components/InspectorDrawer';
import { PriceChart } from './components/PriceChart';
import {
  AnalysisFocusType,
  DebateTurnItem,
  EvidenceSnapshot,
  FinalVerdict,
  HorizonType,
  QualityReview,
  SessionSummary,
  SubAgentRun,
} from './types';

type TabKey = 'report' | 'analyses' | 'debate' | 'evidence';

const QUICK_EXAMPLES = [
  { label: '北方华创 · 1周走势', query: '分析北方华创未来一周的涨跌走势', horizon: '1w' as HorizonType },
  { label: '贵州茅台 · 1月趋势', query: '研判贵州茅台未来一个月的走势与估值支撑', horizon: '1m' as HorizonType },
  { label: '宁德时代 · 1周波段', query: '分析宁德时代 300750 未来一周的涨跌方向', horizon: '1w' as HorizonType },
  { label: '招商银行 · 1月表现', query: '评估招商银行未来一个月的涨跌空间', horizon: '1m' as HorizonType },
];

export const App: React.FC = () => {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);

  // Input form state
  const [query, setQuery] = useState('分析北方华创未来一周的涨跌走势');
  const [horizon, setHorizon] = useState<HorizonType>('1w');
  const [focus, setFocus] = useState<AnalysisFocusType>('comprehensive');
  const [debateRounds, setDebateRounds] = useState<number>(2);

  // Live workspace state
  const [tab, setTab] = useState<TabKey>('report');
  const [running, setRunning] = useState(false);
  const [stage, setStage] = useState(0);
  const [stageNotes, setStageNotes] = useState<Record<number, string>>({});
  const [elapsedSec, setElapsedSec] = useState(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [stockMeta, setStockMeta] = useState<{ symbol: string; name: string; market: string }>({
    symbol: '',
    name: '',
    market: '',
  });
  const [snapshot, setSnapshot] = useState<EvidenceSnapshot | null>(null);
  const [supervisorNote, setSupervisorNote] = useState('');
  const [subRuns, setSubRuns] = useState<SubAgentRun[]>([]);
  const [qualityLogs, setQualityLogs] = useState<QualityReview[]>([]);
  const [debateTurns, setDebateTurns] = useState<DebateTurnItem[]>([]);
  const [verdict, setVerdict] = useState<FinalVerdict | null>(null);
  const [traceId, setTraceId] = useState<string | null>(null);

  const [drawer, setDrawer] = useState<DrawerPayload>(null);
  const abortRef = useRef<AbortController | null>(null);
  const timerRef = useRef<number | null>(null);

  const refreshHistory = async () => {
    const list = await fetchSessionList();
    setSessions(list);
    return list;
  };

  useEffect(() => {
    refreshHistory().then((list) => {
      if (list.length > 0) {
        loadExistingSession(list[0].id);
      }
    });
  }, []);

  useEffect(() => {
    if (running) {
      const start = Date.now();
      timerRef.current = window.setInterval(() => {
        setElapsedSec(Math.round(((Date.now() - start) / 1000) * 10) / 10);
      }, 200);
    } else if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, [running]);

  const resetWorkspaceForNew = () => {
    if (running) return;
    setActiveId(null);
    setStage(0);
    setStageNotes({});
    setElapsedSec(0);
    setErrorMsg(null);
    setStockMeta({ symbol: '', name: '', market: '' });
    setSnapshot(null);
    setSupervisorNote('');
    setSubRuns([]);
    setQualityLogs([]);
    setDebateTurns([]);
    setVerdict(null);
    setTraceId(null);
    setTab('report');
  };

  const loadExistingSession = async (sessionId: string) => {
    if (running) return;
    const detail = await fetchSessionDetail(sessionId);
    if (!detail) return;
    const s = detail.session;
    setActiveId(s.id);
    setQuery(s.query);
    setHorizon((s.horizon as HorizonType) || '1w');
    setFocus((s.analysis_focus as AnalysisFocusType) || 'comprehensive');
    setDebateRounds(s.debate_rounds || 2);
    setStockMeta({ symbol: s.symbol, name: s.stock_name, market: s.market });
    setSnapshot(detail.snapshot);
    setSubRuns(detail.subagent_runs.map((r) => ({ ...r, status: 'done' })));
    setQualityLogs(detail.quality_reviews);
    setDebateTurns(detail.debate_rounds);
    setVerdict(detail.verdict);
    setTraceId(s.trace_id || null);
    setElapsedSec(Math.round((s.duration_ms || 0) / 100) / 10);
    setErrorMsg(s.error_message || null);
    setStage(s.status === 'completed' ? 7 : s.current_stage || 0);
    setStageNotes({});
    setTab('report');
  };

  const handleStart = () => {
    const trimmed = query.trim();
    if (!trimmed || running) return;

    setRunning(true);
    setErrorMsg(null);
    setStage(1);
    setStageNotes({ 1: '正在解析标的与周期…' });
    setElapsedSec(0);
    setSnapshot(null);
    setSupervisorNote('');
    setSubRuns([]);
    setQualityLogs([]);
    setDebateTurns([]);
    setVerdict(null);
    setTraceId(null);
    setTab('report');

    let currentSessionId = '';

    abortRef.current = startResearchSSE(
      { query: trimmed, horizon, analysis_focus: focus, debate_rounds: debateRounds },
      {
        onEvent: (evt, data, sid) => {
          if (sid) {
            currentSessionId = sid;
            setActiveId(sid);
          }

          if (evt === 'session_created') {
            refreshHistory();
          } else if (evt === 'stage_update') {
            const stg = Number(data.stage || 1);
            setStage((prev) => Math.max(prev, data.status === 'done' ? stg : stg - 0.5));
            if (data.detail) {
              setStageNotes((prev) => ({ ...prev, [stg]: String(data.detail) }));
            }
            if (data.stock_name || data.symbol) {
              setStockMeta({
                symbol: String(data.symbol || ''),
                name: String(data.stock_name || ''),
                market: String(data.market || 'A股'),
              });
            }
            if (data.horizon === '1w' || data.horizon === '1m') {
              setHorizon(data.horizon);
            }
          } else if (evt === 'snapshot_ready') {
            const snap = data.snapshot as EvidenceSnapshot;
            setSnapshot(snap);
            setStage(2);
            setStageNotes((prev) => ({ ...prev, 2: String(data.detail || '已生成统一只读快照') }));
          } else if (evt === 'supervisor_assigned') {
            setStage(3);
            setSupervisorNote(String(data.rationale || ''));
            const assigns = (data.assignments as Array<Record<string, unknown>>) || [];
            setSubRuns((prev) => {
              const map = new Map(prev.map((p) => [p.agent_id, p]));
              assigns.forEach((a) => {
                const aid = String(a.agent_id);
                map.set(aid, {
                  attempt_round: Number(data.reanalysis_count || 0),
                  agent_id: aid,
                  agent_name: String(a.agent_name || aid),
                  assigned_task: String(a.task_instruction || ''),
                  assigned_evidence_ids: (a.assigned_evidence_ids as string[]) || [],
                  local_context_preview: {
                    agent_id: aid,
                    task: a.task_instruction,
                    assigned_evidence_ids: a.assigned_evidence_ids,
                    tools_mounted: [],
                    peer_context_isolated: true,
                  },
                  report: map.get(aid)?.report as SubAgentRun['report'],
                  duration_ms: 0,
                  status: 'pending',
                });
              });
              return Array.from(map.values());
            });
            setStageNotes((prev) => ({ ...prev, 3: String(data.detail || '') }));
          } else if (evt === 'subagent_started') {
            const aid = String(data.agent_id);
            setSubRuns((prev) =>
              prev.map((r) => (r.agent_id === aid ? { ...r, status: 'running' } : r))
            );
          } else if (evt === 'subagent_completed') {
            const aid = String(data.agent_id);
            setSubRuns((prev) =>
              prev.map((r) =>
                r.agent_id === aid
                  ? {
                      ...r,
                      report: data.report as SubAgentRun['report'],
                      local_context_preview: (data.local_context_preview as Record<string, unknown>) || r.local_context_preview,
                      duration_ms: Number(data.duration_ms || 0),
                      status: 'done',
                    }
                  : r
              )
            );
          } else if (evt === 'quality_gate_rejected') {
            setQualityLogs((prev) => [
              ...prev,
              {
                attempt_round: Number(data.attempt_round || 1),
                passed: false,
                review_summary: String(data.review_summary || ''),
                issues: (data.issues as string[]) || [],
                retry_agents: (data.retry_agents as string[]) || [],
              },
            ]);
            setStage(3);
            setStageNotes((prev) => ({ ...prev, 5: String(data.detail || '审核未通过，打回重析') }));
          } else if (evt === 'debate_turn') {
            const turn = data.turn as DebateTurnItem;
            setDebateTurns((prev) => [...prev, turn]);
            setStage(5.5);
            setStageNotes((prev) => ({ ...prev, 6: String(data.detail || '') }));
          } else if (evt === 'research_completed') {
            setVerdict(data.verdict as FinalVerdict);
            setTraceId(String(data.trace_id || ''));
            setStage(7);
            setRunning(false);
            refreshHistory();
            if (currentSessionId) {
              fetchSessionDetail(currentSessionId).then((det) => {
                if (det) {
                  setSubRuns(det.subagent_runs.map((r) => ({ ...r, status: 'done' })));
                  setQualityLogs(det.quality_reviews);
                }
              });
            }
          } else if (evt === 'research_error') {
            setErrorMsg(String(data.error || '研究流程异常中止'));
            setRunning(false);
            refreshHistory();
          } else if (evt === 'research_cancelled') {
            setErrorMsg('已手动停止本次研究任务');
            setRunning(false);
            refreshHistory();
          }
        },
        onError: (err) => {
          setErrorMsg(err);
          setRunning(false);
        },
        onClose: () => {
          setRunning(false);
          refreshHistory();
        },
      }
    );
  };

  const handleStop = async () => {
    if (activeId) {
      await cancelResearchSession(activeId).catch(() => {});
    }
    abortRef.current?.abort();
    setRunning(false);
  };

  const openEvidenceDrawer = (eid: string) => {
    const found = snapshot?.evidences.find((e) => e.evidence_id === eid);
    if (found) setDrawer({ kind: 'evidence', item: found });
  };

  const openTraceMonitorDrawer = async () => {
    const [mon, tr] = await Promise.all([
      fetchMonitorOverview(),
      traceId ? fetchTraceDetail(traceId) : Promise.resolve(null),
    ]);
    setDrawer({ kind: 'trace', traceData: tr, monitorData: mon });
  };

  const renderCitations = (ids?: string[]) =>
    (ids || []).map((id) => (
      <button key={id} className="cite" onClick={() => openEvidenceDrawer(id)}>
        {id}
      </button>
    ));

  // Deduplicate latest run per sub-agent for display
  const latestSubRunsMap = new Map<string, SubAgentRun>();
  subRuns.forEach((r) => latestSubRunsMap.set(r.agent_id, r));
  const displaySubRuns = Array.from(latestSubRunsMap.values());

  const horizonLabel = horizon === '1w' ? '未来一周 (1W)' : '未来一个月 (1M)';
  const focusLabel =
    focus === 'technical' ? '偏技术与资金' : focus === 'fundamental' ? '偏基本面与催化' : '综合分析';

  const isBearishVerdict =
    verdict?.direction_rating === '看跌' || verdict?.direction_rating === '震荡偏弱';
  const verdictGlyph =
    verdict?.direction_rating === '看涨' || verdict?.direction_rating === '震荡偏强'
      ? '↗'
      : isBearishVerdict
      ? '↘'
      : '→';

  const completedStages = Math.floor(stage);
  const timelineDefs = [
    { idx: 1, title: '需求识别', desc: stageNotes[1] || '确定标的、周期与分析范围' },
    { idx: 2, title: '集中数据采集', desc: stageNotes[2] || 'ReAct 工具执行 · 生成统一只读快照' },
    { idx: 3, title: '主管任务分配', desc: stageNotes[3] || '动态挑选预定义子 Agent 与局部证据' },
    { idx: 4, title: '专业 Agent 并行分析', desc: '独立局部上下文 · 共享 State 归约' },
    { idx: 5, title: '汇总与质量审核', desc: stageNotes[5] || '核对核心事实底表与证据溯源关联' },
    { idx: 6, title: '多空辩论', desc: stageNotes[6] || `共享初审证据 · ${debateRounds} 轮双向交互` },
    { idx: 7, title: '最终判断', desc: '裁决判断 Agent 输出可溯源报告' },
  ];

  return (
    <div className="app">
      {/* Left Sidebar */}
      <aside className="sidebar">
        <div className="brand">
          <div className="logo">
            <svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" strokeWidth="1.8">
              <path d="M3 17L8 11L12 14L19 6M15 6H19V10" strokeLinecap="round" strokeLinejoin="round" />
              <path d="M3 21H21" opacity="0.45" />
            </svg>
          </div>
          <div>
            <strong>Signal.</strong>
            <small>RESEARCH LAB</small>
          </div>
        </div>

        <button className="primary new-btn" onClick={resetWorkspaceForNew} disabled={running}>
          <span>＋ 新建研究</span>
          <span>→</span>
        </button>

        <div className="section-label">研究记录</div>
        <div className="history-list">
          {sessions.length === 0 ? (
            <div style={{ padding: '12px 10px', fontSize: 12, color: 'var(--muted)' }}>暂无历史研究记录</div>
          ) : (
            sessions.map((s) => (
              <div
                key={s.id}
                className={`history-item ${s.id === activeId ? 'active' : ''}`}
                onClick={() => loadExistingSession(s.id)}
              >
                <span
                  className={`dot ${
                    s.status === 'completed'
                      ? 'green'
                      : s.status === 'running'
                      ? 'pulse'
                      : s.status === 'failed'
                      ? 'red'
                      : ''
                  }`}
                  style={{ marginTop: 6 }}
                />
                <div style={{ minWidth: 0, flex: 1 }}>
                  <b>{s.stock_name ? `${s.stock_name} · ${s.symbol}` : s.query}</b>
                  <small>
                    {s.horizon === '1w' ? '未来一周' : '未来一月'} ·{' '}
                    {s.direction_rating || (s.status === 'running' ? '研究中' : s.status)}
                  </small>
                </div>
                <button
                  className="del-btn"
                  title="删除记录"
                  onClick={async (e) => {
                    e.stopPropagation();
                    if (running) return;
                    await removeSession(s.id);
                    if (s.id === activeId) resetWorkspaceForNew();
                    refreshHistory();
                  }}
                >
                  ×
                </button>
              </div>
            ))
          )}
        </div>

        <div className="sidebottom">
          <div>
            <span className="dot green" style={{ marginRight: 6 }} />
            前复权实盘数据引擎
          </div>
          <button onClick={openTraceMonitorDrawer}>模型网关与链路监控 ↗</button>
        </div>
      </aside>

      {/* Center Main Workspace */}
      <main>
        <header className="topbar">
          <span>
            工作台 / <b style={{ color: 'var(--ink)' }}>股票趋势研究</b>
          </span>
          <div className="row">
            <span className="tag subtle">前复权 (qfq) 真实数据 · 非投资建议</span>
          </div>
        </header>

        <div className="content">
          <div className="eyebrow">RESEARCH WORKSPACE</div>
          <div className="hero">
            <div>
              <h1>
                {stockMeta.name
                  ? `${stockMeta.name} (${stockMeta.symbol}) · 趋势研究`
                  : '股票短中期涨跌趋势研究'}
              </h1>
              <p className="sub">
                {stockMeta.market || 'A股市场'} / {horizonLabel} / {focusLabel}
                {snapshot ? ` / 快照 ${snapshot.snapshot_id}` : ''}
              </p>
            </div>

            {activeId && verdict && (
              <div className="row">
                <a
                  className="outline"
                  href={getReportExportUrl(activeId, 'md')}
                  style={{ textDecoration: 'none' }}
                >
                  ↓ 导出 Markdown
                </a>
                <a
                  className="outline"
                  href={getReportExportUrl(activeId, 'html')}
                  style={{ textDecoration: 'none' }}
                >
                  ↓ 导出 HTML
                </a>
              </div>
            )}
          </div>

          {errorMsg && <div className="error-banner">{errorMsg}</div>}

          {/* Clean Research Input Card */}
          <div className="form-card">
            <input
              value={query}
              disabled={running}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleStart()}
              placeholder="输入股票名称、6位代码或研究问题（如：分析北方华创未来一周的走势）…"
              aria-label="研究需求"
            />

            {!running && !verdict && (
              <div className="quick-picks">
                {QUICK_EXAMPLES.map((ex) => (
                  <button
                    key={ex.label}
                    type="button"
                    className="pick-chip"
                    onClick={() => {
                      setQuery(ex.query);
                      setHorizon(ex.horizon);
                    }}
                  >
                    {ex.label}
                  </button>
                ))}
              </div>
            )}

            <div className="form-bottom">
              <select
                value={horizon}
                disabled={running}
                onChange={(e) => setHorizon(e.target.value as HorizonType)}
                aria-label="研究周期"
              >
                <option value="1w">未来一周 (1W)</option>
                <option value="1m">未来一个月 (1M)</option>
              </select>

              <select
                value={focus}
                disabled={running}
                onChange={(e) => setFocus(e.target.value as AnalysisFocusType)}
                aria-label="分析深度"
              >
                <option value="comprehensive">综合分析</option>
                <option value="technical">偏技术与资金</option>
                <option value="fundamental">偏基本面与催化</option>
              </select>

              <select
                value={debateRounds}
                disabled={running}
                onChange={(e) => setDebateRounds(Number(e.target.value))}
                aria-label="多空辩论轮次"
              >
                <option value={1}>多空辩论 1 轮</option>
                <option value={2}>多空辩论 2 轮</option>
                <option value={3}>多空辩论 3 轮</option>
              </select>

              <div className="form-actions">
                {running ? (
                  <button className="outline" onClick={handleStop}>
                    停止
                  </button>
                ) : (
                  <button className="primary" onClick={handleStart}>
                    开始研究　→
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* 4 Minimalist Editorial Tabs */}
          <nav className="tabs">
            <button className={tab === 'report' ? 'active' : ''} onClick={() => setTab('report')}>
              研究报告
            </button>
            <button className={tab === 'analyses' ? 'active' : ''} onClick={() => setTab('analyses')}>
              专业分析 {displaySubRuns.length > 0 ? `(${displaySubRuns.length})` : ''}
            </button>
            <button className={tab === 'debate' ? 'active' : ''} onClick={() => setTab('debate')}>
              多空辩论 {debateTurns.length > 0 ? `(${debateTurns.length})` : ''}
            </button>
            <button className={tab === 'evidence' ? 'active' : ''} onClick={() => setTab('evidence')}>
              数据证据 {snapshot ? `(${snapshot.evidences.length})` : ''}
            </button>
          </nav>

          {/* Tab 1: Final Research Report */}
          {tab === 'report' && (
            <div>
              {!verdict ? (
                <div className="card empty-state">
                  <div style={{ fontSize: 24, color: 'var(--accent)', marginBottom: 8 }}>
                    {running ? '◌' : '＋'}
                  </div>
                  <h2 style={{ marginBottom: 6 }}>
                    {running ? '多智能体团队正在协作研判…' : '输入股票名称或代码开始研究'}
                  </h2>
                  <p style={{ fontSize: 13, margin: 0 }}>
                    {running
                      ? '可随时切换到「专业分析」「多空辩论」「数据证据」标签实时查看中间产出。'
                      : '集中采集前复权行情与法定财报公告 → 主管动态启用专业 Agent → 质量门控 → 多空辩论 → 终审裁决。'}
                  </p>
                </div>
              ) : (
                <>
                  <section className="card">
                    <div className="row">
                      <h2>综合裁决判断</h2>
                      <span className="tag">置信度：{verdict.confidence}</span>
                    </div>

                    <div className="decision">
                      <div className={`mark ${isBearishVerdict ? 'bear' : ''}`}>{verdictGlyph}</div>
                      <div>
                        <strong>{verdict.direction_rating}</strong>
                        <small>
                          {horizonLabel} · 基于 {snapshot?.evidences.length || 0} 项统一快照证据与 {debateRounds} 轮多空交互
                        </small>
                      </div>
                    </div>

                    <p className="bodytext">{verdict.executive_summary}</p>

                    <div className="metrics">
                      <div className="metric">
                        <small>当前现价</small>
                        <b>{snapshot?.fact_sheet.latest_price.toFixed(2) ?? '--'}</b>
                        <span>
                          当日{' '}
                          {snapshot
                            ? `${snapshot.fact_sheet.change_pct >= 0 ? '+' : ''}${snapshot.fact_sheet.change_pct.toFixed(2)}%`
                            : '--'}
                        </span>
                      </div>
                      <div className="metric">
                        <small>前复权观察区间</small>
                        <b>
                          {verdict.support_level ? verdict.support_level.toFixed(1) : '--'} ~{' '}
                          {verdict.resistance_level ? verdict.resistance_level.toFixed(1) : '--'}
                        </b>
                        <span>支撑位 / 阻力位 (元)</span>
                      </div>
                      <div className="metric">
                        <small>官方估值 (PE-TTM)</small>
                        <b>{snapshot?.fact_sheet.pe_ttm ? snapshot.fact_sheet.pe_ttm.toFixed(1) : 'N/A'}</b>
                        <span>PB {snapshot?.fact_sheet.pb ? snapshot.fact_sheet.pb.toFixed(2) : 'N/A'}</span>
                      </div>
                      <div className="metric">
                        <small>协作深度</small>
                        <b>{displaySubRuns.length} 专员</b>
                        <span>
                          {debateRounds} 轮辩论
                          {qualityLogs.some((q) => !q.passed) ? ' · 含重析修正' : ''}
                        </span>
                      </div>
                    </div>

                    {verdict.invalidation_conditions && verdict.invalidation_conditions.length > 0 && (
                      <div className="invalidation-strip">
                        <strong style={{ color: 'var(--ink)' }}>逻辑证伪边界：</strong>
                        {verdict.invalidation_conditions.join('；')}
                      </div>
                    )}
                  </section>

                  {snapshot && snapshot.kline_series && snapshot.kline_series.length > 0 && (
                    <section className="card">
                      <div className="row">
                        <h2>前复权价格走势（近 60 交易日）</h2>
                        <span className="tag subtle">adjust = qfq</span>
                      </div>
                      <PriceChart
                        bars={snapshot.kline_series}
                        supportLevel={verdict.support_level}
                        resistanceLevel={verdict.resistance_level}
                      />
                    </section>
                  )}

                  <section className="card">
                    <h2>核心依据与风险对照</h2>
                    <div className="findings">
                      <div>
                        <h3 style={{ color: 'var(--accent)' }}>支持看涨因素</h3>
                        {verdict.bull_factors.map((f, i) => (
                          <div key={i} className="finding-row">
                            • {f.point} {renderCitations(f.evidence_ids)}
                          </div>
                        ))}
                      </div>
                      <div>
                        <h3 style={{ color: 'var(--red)' }}>限制与下行风险</h3>
                        {verdict.bear_factors.map((f, i) => (
                          <div key={i} className="finding-row">
                            • {f.point} {renderCitations(f.evidence_ids)}
                          </div>
                        ))}
                      </div>
                    </div>
                  </section>
                </>
              )}
            </div>
          )}

          {/* Tab 2: Specialist Sub-Agents */}
          {tab === 'analyses' && (
            <div>
              {displaySubRuns.length === 0 ? (
                <div className="card empty-state">等待主管 Agent 动态分配专业子 Agent 任务…</div>
              ) : (
                <>
                  {supervisorNote && (
                    <div className="card" style={{ padding: '14px 20px', background: '#fbfcfc' }}>
                      <div style={{ fontSize: 12, color: 'var(--muted)' }}>
                        <strong style={{ color: 'var(--ink)' }}>主管动态调度说明：</strong>
                        {supervisorNote}
                      </div>
                    </div>
                  )}
                  {displaySubRuns.map((run) => (
                    <section key={run.agent_id} className="card">
                      <div className="row">
                        <h2>{run.agent_name}</h2>
                        <span className="tag">
                          {run.report ? `${run.report.stance} · ${(run.duration_ms / 1000).toFixed(1)}s` : '独立上下文分析中…'}
                        </span>
                      </div>
                      {run.report ? (
                        <>
                          <p className="bodytext" style={{ fontWeight: 600, color: 'var(--ink)' }}>
                            {run.report.core_finding} {renderCitations(run.report.cited_evidence_ids)}
                          </p>
                          <p className="bodytext">{run.report.detailed_analysis}</p>
                          <button
                            className="outline"
                            style={{ marginTop: 6 }}
                            onClick={() => setDrawer({ kind: 'subagent', run })}
                          >
                            查看独立局部上下文与输出 →
                          </button>
                        </>
                      ) : (
                        <p className="bodytext">分配任务：{run.assigned_task}</p>
                      )}
                    </section>
                  ))}
                </>
              )}
            </div>
          )}

          {/* Tab 3: Bull vs Bear Interactive Debate */}
          {tab === 'debate' && (
            <div>
              {debateTurns.length === 0 ? (
                <div className="card empty-state">等待专业分析通过汇总质量审核后启动多空辩论…</div>
              ) : (
                <section className="card">
                  <div className="row">
                    <h2>看涨 ⇄ 看跌交互辩论</h2>
                    <span className="tag">
                      共享初审证据包 · 已进行 {Math.ceil(debateTurns.length / 2)} / {debateRounds} 轮
                    </span>
                  </div>
                  <p className="bodytext" style={{ fontSize: 12.5, color: 'var(--muted)' }}>
                    双方共用同一份经质量门控核验的初始信息，按轮次直接回应与反驳对方论点。
                  </p>

                  {debateTurns.map((t, idx) => (
                    <div key={idx} className={`message ${t.speaker}`}>
                      <div className="row">
                        <h3>
                          第 {t.round_no} 轮 · {t.speaker === 'bull' ? '看涨 Agent' : '看跌 Agent'}：{t.stance_title}
                        </h3>
                        <div>{renderCitations(t.cited_evidence_ids)}</div>
                      </div>
                      <p className="bodytext" style={{ margin: '4px 0' }}>
                        {t.argument_text}
                      </p>
                      {t.rebuttal_points && t.rebuttal_points.length > 0 && (
                        <ul className="rebuttal-list">
                          {t.rebuttal_points.map((rp, j) => (
                            <li key={j}>{rp}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                  ))}
                </section>
              )}
            </div>
          )}

          {/* Tab 4: Unified Read-Only Evidence Snapshot */}
          {tab === 'evidence' && (
            <div>
              {!snapshot ? (
                <div className="card empty-state">等待 STEP 01 ReAct 集中数据采集生成统一快照…</div>
              ) : (
                <section className="card">
                  <div className="row">
                    <h2>统一数据快照 {snapshot.snapshot_id}</h2>
                    <span className="tag">只读冻结 · 子 Agent 按需切片读取</span>
                  </div>
                  <div className="fact-box" style={{ marginTop: 12 }}>
                    <strong>不可篡改核心事实底表（FactSheet）</strong>
                    {'\n'}
                    标的：{snapshot.fact_sheet.stock_name} ({snapshot.fact_sheet.symbol}) ｜ 采集时间：
                    {snapshot.fact_sheet.fetched_at} ｜ 口径：{snapshot.fact_sheet.adjustment_mode}
                    {'\n'}
                    现价：{snapshot.fact_sheet.latest_price.toFixed(2)} 元 ({snapshot.fact_sheet.change_pct >= 0 ? '+' : ''}
                    {snapshot.fact_sheet.change_pct.toFixed(2)}%) ｜ MA20：{snapshot.fact_sheet.ma20 ?? 'N/A'} ｜ MA60：
                    {snapshot.fact_sheet.ma60 ?? 'N/A'} ｜ ATR14：{snapshot.fact_sheet.atr14 ?? 'N/A'}
                    {'\n'}
                    PE-TTM：{snapshot.fact_sheet.pe_ttm ?? 'MISSING'} ｜ PB：{snapshot.fact_sheet.pb ?? 'MISSING'} ｜ 总市值：
                    {snapshot.fact_sheet.total_market_cap_yi ? `${snapshot.fact_sheet.total_market_cap_yi}亿` : 'MISSING'}
                  </div>

                  {snapshot.evidences.map((ev) => (
                    <div key={ev.evidence_id} className="evidence-item">
                      <div className="row">
                        <b>
                          {ev.evidence_id} · {ev.title}
                        </b>
                        <button className="outline" style={{ padding: '4px 10px' }} onClick={() => openEvidenceDrawer(ev.evidence_id)}>
                          明细 →
                        </button>
                      </div>
                      <small>
                        {ev.source} · {ev.captured_at}
                      </small>
                      <div className="bodytext" style={{ margin: 0 }}>
                        {ev.summary}
                      </div>
                    </div>
                  ))}
                </section>
              )}
            </div>
          )}

          <p className="footer-note">
            Signal 多智能体投研系统基于公开前复权行情与法定披露数据自动推理，所有结论仅供技术研究参考，不构成任何投资建议。
          </p>
        </div>
      </main>

      {/* Right Collaboration Timeline */}
      <aside className="right-pane">
        <div className="rhead">
          <div className="row">
            <h2>Agent 协作</h2>
            <span className="tag">
              <span className={`dot ${running ? 'pulse' : stage === 7 ? 'green' : ''}`} />
              {running ? '运行中' : stage === 7 ? '已完成' : '就绪'}
            </span>
          </div>
          <p>集中取数 · 动态分工 · 质量回环 · 多空辩论</p>
        </div>

        <div className="progress-track">
          <div className="progress-fill" style={{ width: `${Math.min(100, (stage / 7) * 100)}%` }} />
        </div>
        <div className="statusline">
          <span>{completedStages} / 7 阶段</span>
          <span>{elapsedSec > 0 ? `${elapsedSec.toFixed(1)}s` : '等待启动'}</span>
        </div>

        <div className="timeline">
          {timelineDefs.map((s) => {
            const isDone = stage >= s.idx;
            const isRunning = running && !isDone && stage >= s.idx - 1;
            const cls = isDone ? 'done' : isRunning ? 'running' : '';

            return (
              <div key={s.idx} className={`stage ${cls}`}>
                <span className="stage-icon">{isDone ? '✓' : isRunning ? '•' : s.idx}</span>
                <div className="row">
                  <h3>{s.title}</h3>
                  <span className="state-lbl">{isDone ? '完成' : isRunning ? '进行中' : '等待'}</span>
                </div>
                <p>{s.desc}</p>

                {s.idx === 4 && displaySubRuns.length > 0 && (
                  <div className="agents-mini">
                    {displaySubRuns.map((r) => (
                      <button
                        key={r.agent_id}
                        className="agent-pill"
                        onClick={() => setDrawer({ kind: 'subagent', run: r })}
                      >
                        <strong>{r.agent_name}</strong>
                        <span>
                          {r.status === 'done'
                            ? `${r.report?.stance || '完成'} ›`
                            : r.status === 'running'
                            ? '分析中…'
                            : '待执行'}
                        </span>
                      </button>
                    ))}
                  </div>
                )}

                {s.idx === 5 && qualityLogs.some((q) => !q.passed) && (
                  <div style={{ marginTop: 4 }}>
                    <span className="tag warn">
                      已触发打回重新分析 ×{qualityLogs.filter((q) => !q.passed).length}
                    </span>
                  </div>
                )}

                {s.idx === 6 && (stage >= 5.5 || debateTurns.length > 0) && (
                  <div className="debate-mini">
                    <button className="agent-pill" onClick={() => setTab('debate')}>
                      看涨 Agent
                    </button>
                    <span style={{ color: 'var(--muted)', fontSize: 12 }}>⇄</span>
                    <button className="agent-pill" onClick={() => setTab('debate')}>
                      看跌 Agent
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>

        <button className="outline" style={{ width: '100%', marginTop: 6 }} onClick={openTraceMonitorDrawer}>
          查看全链路 Trace 瀑布流
        </button>
      </aside>

      <InspectorDrawer payload={drawer} onClose={() => setDrawer(null)} />
    </div>
  );
};

export default App;
