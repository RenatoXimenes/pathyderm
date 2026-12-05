import React, { useState, useCallback, useMemo, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { Info, X, Clock, Copy, Check, ChevronDown, ChevronRight, Layers, Zap, Brain, Database, Search, Users, FileText, Terminal } from 'lucide-react';

interface ProfilerSpan {
    label: string;
    agent: string;
    tool: string;
    input_summary: string;
    output_summary: string;
    duration_s: number;
    start_s: number;
    children: ProfilerSpan[];
    // Full I/O fields
    system_prompt?: string;
    user_prompt?: string;
    full_response?: string;
    input_full?: string;
    output_full?: string;
    raw_input_chars?: number;
}

interface ProfilerData {
    total_elapsed_s: number;
    timeline: ProfilerSpan[];
    totals_by_category: Record<string, number>;
}

interface RetrievalInfoTooltipProps {
    retrievalMeta: any;
    message?: string;
    trigger?: React.ReactNode;
    className?: string;
}

// Friendly names for category labels
const CATEGORY_LABELS: Record<string, string> = {
    llm_call: 'LLM Orchestrator',
    worker_llm_call: 'LLM Sub-Agent',
    fast_llm_call: 'Single-Call Generation',
    distill_worker: 'Context Distillation (Layer 3)',
    tool_gather: 'Tool Execution',
    scratchpad_update: 'Scratchpad Update',
    decompose: 'Multi-Hop Decomposition',
    pathrag_search: 'Semantic Search',
    exact_search: 'Exact Search',
    read_document: 'Document Reading',
    list_documents: 'Document Listing',
    locate_section: 'Section Lookup',
    distill_context: 'Context Analysis',
    sql_query: 'Database Query',
    spawn_worker: 'Worker Delegation',
    submit_answer: 'Answer Synthesis',
    manage_todos: 'Task Management',
};

// Agent badge colors
const AGENT_COLORS: Record<string, { bg: string; text: string; border: string }> = {
    'Orchestrator': { bg: 'bg-blue-50 dark:bg-blue-900/30', text: 'text-blue-700 dark:text-blue-300', border: 'border-blue-200 dark:border-blue-800' },
    'Orquestrador': { bg: 'bg-blue-50 dark:bg-blue-900/30', text: 'text-blue-700 dark:text-blue-300', border: 'border-blue-200 dark:border-blue-800' },
    'Sub-Agent': { bg: 'bg-violet-50 dark:bg-violet-900/30', text: 'text-violet-700 dark:text-violet-300', border: 'border-violet-200 dark:border-violet-800' },
    'Layer 3': { bg: 'bg-amber-50 dark:bg-amber-900/30', text: 'text-amber-700 dark:text-amber-300', border: 'border-amber-200 dark:border-amber-800' },
    'Camada 3': { bg: 'bg-amber-50 dark:bg-amber-900/30', text: 'text-amber-700 dark:text-amber-300', border: 'border-amber-200 dark:border-amber-800' },
};

function getAgentColor(agent: string) {
    for (const [key, val] of Object.entries(AGENT_COLORS)) {
        if (agent.includes(key)) return val;
    }
    return { bg: 'bg-slate-50 dark:bg-slate-800', text: 'text-slate-600 dark:text-slate-300', border: 'border-slate-200 dark:border-slate-700' };
}

// Tool icon resolver
function getToolIcon(tool: string) {
    if (tool.includes('llm') || tool.includes('LLM')) return Brain;
    if (tool.includes('search') || tool === 'pathrag_search' || tool === 'exact_search') return Search;
    if (tool.includes('document') || tool.includes('read') || tool.includes('distill')) return FileText;
    if (tool.includes('sql') || tool.includes('database')) return Database;
    if (tool.includes('worker') || tool.includes('spawn')) return Users;
    if (tool.includes('gather')) return Layers;
    if (tool.includes('scratchpad')) return Terminal;
    return Zap;
}

// Duration bar component
const DurationBar: React.FC<{ duration: number; maxDuration: number; color?: string }> = ({ duration, maxDuration, color = 'bg-blue-500' }) => {
    const width = maxDuration > 0 ? Math.max(2, (duration / maxDuration) * 100) : 0;
    return (
        <div className="w-full h-1.5 bg-slate-100 dark:bg-slate-800 rounded-full overflow-hidden">
            <div
                className={`h-full rounded-full transition-all duration-300 ${color}`}
                style={{ width: `${width}%` }}
            />
        </div>
    );
};

// Collapsible span detail component
const SpanDetail: React.FC<{ span: ProfilerSpan; index: number; maxDuration: number }> = ({ span, index, maxDuration }) => {
    const [expanded, setExpanded] = useState(false);
    const agentColor = getAgentColor(span.agent);
    const ToolIcon = getToolIcon(span.tool);
    const hasDetails = span.system_prompt || span.user_prompt || span.full_response || span.input_full || span.output_full;

    const barColor = (span.agent.includes('Orchestrator') || span.agent.includes('Orquestrador'))
        ? 'bg-blue-500'
        : span.agent.includes('Sub-Agent')
            ? 'bg-violet-500'
            : 'bg-amber-500';

    return (
        <div className="border border-slate-200 dark:border-slate-700/60 rounded-lg overflow-hidden hover:border-slate-300 dark:hover:border-slate-600 transition-colors">
            <button
                onClick={() => hasDetails && setExpanded(!expanded)}
                className="w-full text-left p-2.5 flex items-start gap-2.5 hover:bg-slate-50 dark:hover:bg-slate-800/40 transition-colors"
            >
                {/* Sequence number */}
                <span className="flex-shrink-0 w-6 h-6 rounded-full bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300 text-[10px] font-semibold flex items-center justify-center mt-0.5">
                    {index + 1}
                </span>

                <div className="flex-1 min-w-0">
                    {/* Header row */}
                    <div className="flex items-center gap-1.5 mb-1">
                        <ToolIcon className="w-3.5 h-3.5 flex-shrink-0 text-slate-400" />
                        <span className="text-xs font-semibold text-slate-700 dark:text-slate-200 truncate">{span.label}</span>
                    </div>

                    {/* Agent badge + timing */}
                    <div className="flex items-center gap-2 mb-1.5">
                        <span className={`text-[10px] font-medium px-1.5 py-0.5 rounded border ${agentColor.bg} ${agentColor.text} ${agentColor.border}`}>
                            {span.agent.length > 30 ? span.agent.substring(0, 30) + '…' : span.agent}
                        </span>
                        <span className="text-[10px] text-slate-500 font-mono">
                            @{span.start_s.toFixed(1)}s
                        </span>
                        <span className={`text-[10px] font-semibold font-mono ${span.duration_s > 5 ? 'text-red-600 dark:text-red-400' : span.duration_s > 2 ? 'text-amber-600 dark:text-amber-400' : 'text-green-600 dark:text-green-400'}`}>
                            {span.duration_s.toFixed(2)}s
                        </span>
                    </div>

                    {/* Duration bar */}
                    <DurationBar duration={span.duration_s} maxDuration={maxDuration} color={barColor} />

                    {/* Input/output summary */}
                    {span.input_summary && (
                        <div className="text-[10px] text-slate-500 dark:text-slate-400 mt-1 truncate">
                            <span className="font-semibold text-slate-600 dark:text-slate-300">In:</span> {span.input_summary}
                        </div>
                    )}
                    {span.output_summary && (
                        <div className="text-[10px] text-slate-500 dark:text-slate-400 truncate">
                            <span className="font-semibold text-slate-600 dark:text-slate-300">Out:</span> {span.output_summary}
                        </div>
                    )}
                </div>

                {/* Expand chevron */}
                {hasDetails && (
                    <div className="flex-shrink-0 mt-0.5">
                        {expanded ? <ChevronDown className="w-4 h-4 text-slate-400" /> : <ChevronRight className="w-4 h-4 text-slate-400" />}
                    </div>
                )}
            </button>

            {/* Expanded details */}
            {expanded && hasDetails && (
                <div className="border-t border-slate-200 dark:border-slate-700/60 bg-slate-50 dark:bg-slate-900/50 p-3 space-y-2.5">
                    {span.system_prompt && (
                        <DetailBlock title="System Prompt" content={span.system_prompt} color="blue" />
                    )}
                    {span.user_prompt && (
                        <DetailBlock title="User Prompt / Input" content={span.user_prompt} color="green" />
                    )}
                    {span.input_full && !span.user_prompt && (
                        <DetailBlock title="Full Input" content={span.input_full} color="green" />
                    )}
                    {span.full_response && (
                        <DetailBlock title="Response / Output" content={span.full_response} color="purple" />
                    )}
                    {span.output_full && !span.full_response && (
                        <DetailBlock title="Full Output" content={span.output_full} color="purple" />
                    )}
                    {span.raw_input_chars !== undefined && (
                        <div className="text-[10px] text-slate-500">
                            Input bruto: {span.raw_input_chars.toLocaleString()} caracteres
                        </div>
                    )}
                </div>
            )}
        </div>
    );
};

const DetailBlock: React.FC<{ title: string; content: string; color: string }> = ({ title, content, color }) => {
    const colorMap: Record<string, string> = {
        blue: 'border-blue-200 dark:border-blue-800/50 bg-blue-50/50 dark:bg-blue-900/20',
        green: 'border-green-200 dark:border-green-800/50 bg-green-50/50 dark:bg-green-900/20',
        purple: 'border-purple-200 dark:border-purple-800/50 bg-purple-50/50 dark:bg-purple-900/20',
    };
    return (
        <div>
            <div className="text-[10px] font-semibold text-slate-600 dark:text-slate-300 mb-0.5 uppercase tracking-wider">{title}</div>
            <pre className={`text-[11px] font-mono whitespace-pre-wrap break-words text-slate-700 dark:text-slate-300 p-2 rounded border max-h-48 overflow-auto ${colorMap[color] || colorMap.blue}`}>
                {content}
            </pre>
        </div>
    );
};


// Pretty labels for focused_qa_engine trace modules.
const ENGINE_TRACE_LABELS: Record<string, string> = {
    topk_telemetry: 'Top-K telemetry',
    query_cleaning: 'Query cleaning',
    api_reranker: 'Reranker (API)',
    cross_encoder_rerank: 'Cross-encoder local',
    rank_fusion: 'Rank Fusion',
    lexical_overlap_boost: 'Boost lexical',
    dynamic_topk_budget: 'Dynamic Top-K budget',
    proposition_focus: 'Proposition Focus',
    subspan_rerank: 'Sub-span rerank',
    relations_block: 'Relationship Context',
};

interface EngineTraceItem {
    module: string;
    latency_ms?: number;
    [k: string]: unknown;
}

const TempoView: React.FC<{
    stepTimings: Record<string, number> | null;
    engineTrace: EngineTraceItem[] | null;
    profiler: ProfilerData | null;
    categoryBreakdown: { category: string; time: number }[];
}> = ({ stepTimings, engineTrace, profiler, categoryBreakdown }) => {
    const stepEntries = useMemo(() => {
        if (!stepTimings) return [];
        const total = Number(stepTimings['Total Time'] || stepTimings['Tempo Total'] || 0);
        return Object.entries(stepTimings)
            .filter(([k]) => k !== 'Total Time' && k !== 'Tempo Total')
            .map(([label, secs]) => ({
                label,
                seconds: Number(secs) || 0,
                pct: total > 0 ? ((Number(secs) || 0) / total) * 100 : 0,
            }))
            .sort((a, b) => b.seconds - a.seconds);
    }, [stepTimings]);

    const engineEntries = useMemo(() => {
        if (!Array.isArray(engineTrace)) return [];
        const items = engineTrace
            .filter((e) => typeof e?.latency_ms === 'number')
            .map((e) => ({
                module: e.module,
                label: ENGINE_TRACE_LABELS[e.module] || e.module,
                ms: Number(e.latency_ms) || 0,
                detail: Object.entries(e)
                    .filter(([k]) => !['module', 'latency_ms'].includes(k))
                    .slice(0, 4)
                    .map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v).slice(0, 60) : String(v).slice(0, 60)}`)
                    .join(' · '),
            }));
        const maxMs = Math.max(...items.map((i) => i.ms), 1);
        return items
            .map((i) => ({ ...i, pct: (i.ms / maxMs) * 100 }))
            .sort((a, b) => b.ms - a.ms);
    }, [engineTrace]);

    const stepTotal = Number(stepTimings?.['Total Time'] ?? stepTimings?.['Tempo Total'] ?? 0);
    const profilerTotal = profiler?.total_elapsed_s ?? null;

    const hasAny = stepEntries.length > 0 || engineEntries.length > 0 || profiler;

    if (!hasAny) {
        return (
            <div className="p-4 h-full">
                <div className="bg-white dark:bg-slate-900 p-4 rounded-lg border border-slate-200 dark:border-slate-700 text-center">
                    <p className="text-sm text-slate-500 dark:text-slate-400 mb-1">
                        No amount of time available.
                    </p>
                    <p className="text-[11px] text-slate-400 dark:text-slate-500">
                        The backend did not issue <code className="bg-slate-100 dark:bg-slate-800 px-1 rounded">step_timings</code>, <code className="bg-slate-100 dark:bg-slate-800 px-1 rounded">focused_qa_trace</code> or <code className="bg-slate-100 dark:bg-slate-800 px-1 rounded">profiler</code> for this query.
                    </p>
                </div>
            </div>
        );
    }

    return (
        <div className="p-4 h-full overflow-auto space-y-4">
            {stepEntries.length > 0 && (
                <div className="bg-white dark:bg-slate-900 rounded-lg border border-slate-200 dark:border-slate-700 overflow-hidden">
                    <div className="px-3 py-2 border-b border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 flex items-center justify-between">
                        <span className="text-xs font-semibold text-slate-700 dark:text-slate-200 uppercase tracking-wider">Main steps</span>
                        {stepTotal > 0 && (
                            <span className="text-[11px] font-mono text-amber-700 dark:text-amber-300 bg-amber-100 dark:bg-amber-900/30 px-2 py-0.5 rounded">
                                Total Time: {stepTotal.toFixed(2)}s
                            </span>
                        )}
                    </div>
                    <table className="w-full text-xs font-mono">
                        <thead className="bg-slate-100 dark:bg-slate-800/50 text-slate-600 dark:text-slate-400">
                            <tr>
                                <th className="text-left px-3 py-1.5">Step</th>
                                <th className="text-right px-3 py-1.5 w-24">Time</th>
                                <th className="text-left px-3 py-1.5 w-1/3">%</th>
                            </tr>
                        </thead>
                        <tbody className="text-slate-700 dark:text-slate-300">
                            {stepEntries.map((s) => (
                                <tr key={s.label} className="border-t border-slate-100 dark:border-slate-800">
                                    <td className="px-3 py-1.5 font-semibold text-slate-800 dark:text-slate-100">{s.label}</td>
                                    <td className="px-3 py-1.5 text-right text-amber-700 dark:text-amber-300">{s.seconds.toFixed(2)}s</td>
                                    <td className="px-3 py-1.5">
                                        <div className="flex items-center gap-2">
                                            <div className="flex-1 h-1.5 bg-slate-100 dark:bg-slate-800 rounded overflow-hidden">
                                                <div className="h-full bg-amber-400 dark:bg-amber-500" style={{ width: `${s.pct}%` }} />
                                            </div>
                                            <span className="text-[10px] text-slate-500 w-10 text-right">{s.pct.toFixed(0)}%</span>
                                        </div>
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}

            {engineEntries.length > 0 && (
                <div className="bg-white dark:bg-slate-900 rounded-lg border border-slate-200 dark:border-slate-700 overflow-hidden">
                    <div className="px-3 py-2 border-b border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800">
                        <span className="text-xs font-semibold text-slate-700 dark:text-slate-200 uppercase tracking-wider">Engine focused_qa</span>
                        <span className="ml-2 text-[10px] text-slate-500">latency by internal step of the reranker / extractor</span>
                    </div>
                    <table className="w-full text-xs font-mono">
                        <thead className="bg-slate-100 dark:bg-slate-800/50 text-slate-600 dark:text-slate-400">
                            <tr>
                                <th className="text-left px-3 py-1.5">Step</th>
                                <th className="text-right px-3 py-1.5 w-20">Latency</th>
                                <th className="text-left px-3 py-1.5 w-1/3">Relative</th>
                                <th className="text-left px-3 py-1.5 w-1/3">Detail</th>
                            </tr>
                        </thead>
                        <tbody className="text-slate-700 dark:text-slate-300">
                            {engineEntries.map((e, idx) => (
                                <tr key={`${e.module}-${idx}`} className="border-t border-slate-100 dark:border-slate-800">
                                    <td className="px-3 py-1.5 font-semibold text-slate-800 dark:text-slate-100">{e.label}</td>
                                    <td className="px-3 py-1.5 text-right text-blue-700 dark:text-blue-300">{e.ms}ms</td>
                                    <td className="px-3 py-1.5">
                                        <div className="h-1.5 bg-slate-100 dark:bg-slate-800 rounded overflow-hidden">
                                            <div className="h-full bg-blue-400 dark:bg-blue-500" style={{ width: `${e.pct}%` }} />
                                        </div>
                                    </td>
                                    <td className="px-3 py-1.5 text-[10px] text-slate-500 truncate" title={e.detail}>{e.detail || '—'}</td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}

            {profiler && categoryBreakdown.length > 0 && (
                <div className="bg-white dark:bg-slate-900 rounded-lg border border-slate-200 dark:border-slate-700 overflow-hidden">
                    <div className="px-3 py-2 border-b border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 flex items-center justify-between">
                        <span className="text-xs font-semibold text-slate-700 dark:text-slate-200 uppercase tracking-wider">Agent profiler</span>
                        {profilerTotal !== null && (
                            <span className="text-[11px] font-mono text-violet-700 dark:text-violet-300 bg-violet-100 dark:bg-violet-900/30 px-2 py-0.5 rounded">
                                {profilerTotal.toFixed(2)}s · {profiler.timeline.length} ops
                            </span>
                        )}
                    </div>
                    <table className="w-full text-xs font-mono">
                        <thead className="bg-slate-100 dark:bg-slate-800/50 text-slate-600 dark:text-slate-400">
                            <tr>
                                <th className="text-left px-3 py-1.5">Category</th>
                                <th className="text-right px-3 py-1.5 w-24">Time</th>
                                <th className="text-left px-3 py-1.5 w-1/3">%</th>
                            </tr>
                        </thead>
                        <tbody className="text-slate-700 dark:text-slate-300">
                            {categoryBreakdown.map(({ category, time }) => {
                                const pct = profilerTotal ? (time / profilerTotal) * 100 : 0;
                                return (
                                    <tr key={category} className="border-t border-slate-100 dark:border-slate-800">
                                        <td className="px-3 py-1.5 font-semibold text-slate-800 dark:text-slate-100">{category}</td>
                                        <td className="px-3 py-1.5 text-right text-violet-700 dark:text-violet-300">{time.toFixed(2)}s</td>
                                        <td className="px-3 py-1.5">
                                            <div className="flex items-center gap-2">
                                                <div className="flex-1 h-1.5 bg-slate-100 dark:bg-slate-800 rounded overflow-hidden">
                                                    <div className="h-full bg-violet-400 dark:bg-violet-500" style={{ width: `${pct}%` }} />
                                                </div>
                                                <span className="text-[10px] text-slate-500 w-10 text-right">{pct.toFixed(0)}%</span>
                                            </div>
                                        </td>
                                    </tr>
                                );
                            })}
                        </tbody>
                    </table>
                </div>
            )}
        </div>
    );
};


// ------ MAIN COMPONENT ------

export const ContextViewer: React.FC<{ contextStr: string }> = ({ contextStr }) => {
    const [subTab, setSubTab] = useState<'global' | 'sources'>('global');
    const [activeChunkId, setActiveChunkId] = useState<string | null>(null);

    const parsed = useMemo(() => {
        if (!contextStr) return { global: "", sources: [] };
        const sourcesIndex = contextStr.indexOf('-----Sources-----');
        let globalStr = contextStr;
        let sourcesStr = "";
        if (sourcesIndex !== -1) {
            globalStr = contextStr.substring(0, sourcesIndex).trim();
            sourcesStr = contextStr.substring(sourcesIndex + '-----Sources-----'.length).trim();
        }
        const chunks: { id: string; content: string; tokens: number }[] = [];
        const docRegex = /<document\s+id="([^"]+)">([\s\S]*?)<\/document>/g;
        let match;
        while ((match = docRegex.exec(sourcesStr)) !== null) {
            const content = match[2].trim();
            chunks.push({
                id: match[1],
                content,
                tokens: Math.ceil(content.length / 4),
            });
        }
        if (chunks.length === 0 && sourcesStr) {
            chunks.push({ id: 'raw', content: sourcesStr, tokens: Math.ceil(sourcesStr.length / 4) });
        }
        return { global: globalStr, sources: chunks };
    }, [contextStr]);

    useEffect(() => {
        if (subTab === 'sources' && parsed.sources.length > 0 && !activeChunkId) {
            setActiveChunkId(parsed.sources[0].id);
        }
    }, [subTab, parsed.sources, activeChunkId]);

    return (
        <div className="flex flex-col h-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg overflow-hidden m-4">
            {/* Context Sub-tabs */}
            <div className="flex items-center gap-2 px-3 border-b border-slate-200 dark:border-slate-700 bg-slate-100 dark:bg-slate-800 pt-2">
                <button
                    onClick={() => setSubTab('global')}
                    className={`px-3 py-1.5 text-[11px] uppercase tracking-wider font-semibold rounded-t border-b-2 transition-colors ${
                        subTab === 'global'
                            ? 'border-violet-500 text-violet-700 dark:text-violet-400 bg-white dark:bg-slate-900'
                            : 'border-transparent text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'
                    }`}
                >
                    -----global-information-----
                </button>
                <button
                    onClick={() => setSubTab('sources')}
                    className={`px-3 py-1.5 text-[11px] uppercase tracking-wider font-semibold rounded-t border-b-2 transition-colors ${
                        subTab === 'sources'
                            ? 'border-violet-500 text-violet-700 dark:text-violet-400 bg-white dark:bg-slate-900'
                            : 'border-transparent text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'
                    }`}
                >
                    -----Sources-----
                </button>
            </div>

            <div className="flex-1 overflow-auto p-3">
                {subTab === 'global' && (
                    <pre className="text-xs font-mono whitespace-pre-wrap break-words text-slate-700 dark:text-slate-300">
                        {parsed.global || "No global information."}
                    </pre>
                )}

                {subTab === 'sources' && (
                    <div className="flex flex-col h-full border border-slate-200 dark:border-slate-700 rounded overflow-hidden">
                        {/* Horizontal scrolling tabs for chunks */}
                        <div className="flex items-center gap-1 overflow-x-auto bg-slate-100 dark:bg-slate-800 p-1.5 border-b border-slate-200 dark:border-slate-700 scrollbar-thin">
                            {parsed.sources.map(chunk => (
                                <button
                                    key={chunk.id}
                                    onClick={() => setActiveChunkId(chunk.id)}
                                    className={`px-2.5 py-1 min-w-max text-[11px] font-mono rounded transition-colors ${
                                        activeChunkId === chunk.id
                                            ? 'bg-blue-100 text-blue-700 dark:bg-blue-900/50 dark:text-blue-300 shadow-sm'
                                            : 'text-slate-600 dark:text-slate-400 hover:bg-slate-200 dark:hover:bg-slate-700'
                                    }`}
                                >
                                    Chunk {chunk.id}
                                </button>
                            ))}
                            {parsed.sources.length === 0 && (
                                <span className="text-[11px] text-slate-400 italic px-2">No source chunks</span>
                            )}
                            {parsed.sources.length > 0 && (
                                <span className="ml-auto text-[10px] text-slate-400 font-mono px-2 shrink-0">
                                    Total: ~{parsed.sources.reduce((s, c) => s + c.tokens, 0).toLocaleString()} tokens
                                </span>
                            )}
                        </div>

                        {/* Selected chunk content */}
                        <div className="flex-1 overflow-auto bg-white dark:bg-slate-950">
                            {parsed.sources.map(chunk => (
                                <div key={chunk.id} className={activeChunkId === chunk.id ? 'block h-full flex flex-col' : 'hidden'}>
                                    {/* Token info bar */}
                                    <div className="flex items-center gap-3 px-3 py-1.5 bg-slate-50 dark:bg-slate-900 border-b border-slate-200 dark:border-slate-700 text-[10px] font-mono text-slate-500 dark:text-slate-400">
                                        <span>📏 ~<strong className="text-slate-700 dark:text-slate-200">{chunk.tokens.toLocaleString()}</strong> tokens</span>
                                        <span>·</span>
                                        <span>{chunk.content.length.toLocaleString()} chars</span>
                                    </div>
                                    <pre className="text-xs font-mono whitespace-pre-wrap break-words text-slate-700 dark:text-slate-300 p-3 flex-1 overflow-auto">
                                        {chunk.content}
                                    </pre>
                                </div>
                            ))}
                        </div>
                    </div>
                )}
            </div>
        </div>
    );
};

const RetrievalInfoTooltip: React.FC<RetrievalInfoTooltipProps> = ({ retrievalMeta, message, trigger, className }) => {
    const [showDebug, setShowDebug] = useState(false);
    const [copied, setCopied] = useState(false);
    const [activeMainTab, setActiveMainTab] = useState<'History' | 'Context' | 'System Prompt' | 'Triples' | 'Timing'>('History');

    const profiler: ProfilerData | null = retrievalMeta?.profiler || null;

    const maxDuration = useMemo(() => {
        if (!profiler) return 1;
        return Math.max(...profiler.timeline.map(s => s.duration_s), 0.01);
    }, [profiler]);

    const sortedTimeline = useMemo(() => {
        if (!profiler) return [];
        return [...profiler.timeline].sort((a, b) => a.start_s - b.start_s);
    }, [profiler]);

    const categoryBreakdown = useMemo(() => {
        if (!profiler) return [];
        return Object.entries(profiler.totals_by_category)
            .map(([cat, t]) => ({ category: CATEGORY_LABELS[cat] || cat, time: t as number }))
            .sort((a, b) => b.time - a.time);
    }, [profiler]);

    const handleCopyAll = useCallback(() => {
        const sections: string[] = [];

        sections.push('═══════════════════════════════════════');
        sections.push('          DEBUG: PROMPT SENT');
        sections.push('═══════════════════════════════════════');

        // Context
        sections.push('\n── Context ──────────────────────────');
        sections.push(retrievalMeta?.context || 'No context retrieved.');

        // History
        sections.push('\n── History ──────────────────────────');
        if (retrievalMeta?.history_messages && retrievalMeta.history_messages.length > 0) {
            sections.push(JSON.stringify(retrievalMeta.history_messages, null, 2));
        } else {
            sections.push('No history.');
        }

        // System Prompt
        if (retrievalMeta?.system_prompt) {
            sections.push('\n── System Prompt ────────────────────');
            sections.push(retrievalMeta.system_prompt);
        }

        // Prompt (user query)
        sections.push('\n── Prompt ───────────────────────────');
        sections.push(retrievalMeta?.user_query || retrievalMeta?.userQuery || 'Prompt unavailable.');

        // Extracted Keywords
        if (retrievalMeta?.extracted_keywords) {
            sections.push('\n── Extracted Keywords ─────────');
            sections.push(JSON.stringify(retrievalMeta.extracted_keywords, null, 2));
        }

        // Fact Triples
        const triples = retrievalMeta?.debug?.fact_triples;
        if (Array.isArray(triples) && triples.length > 0) {
            sections.push('\n── Retrieved Fact Triples ─────');
            triples.forEach((t: any, i: number) => {
                const ce = t._ce_score !== undefined ? ` ce=${t._ce_score}` : '';
                const src = t.doc_id ? ` [${t.doc_id}]` : '';
                sections.push(`[${i + 1}] ${t.subject} → ${t.predicate} → ${t.object}  (score=${t.score}${ce})${src}`);
            });
        }

        // LLM Response
        if (message) {
            sections.push('\n── LLM Response' + (retrievalMeta?.model ? ` (${retrievalMeta.model})` : '') + ' ──');
            sections.push(message);
        }

        // Profiler Timeline
        if (profiler) {
            sections.push('\n═══════════════════════════════════════');
            sections.push('          PROFILER TIMELINE');
            sections.push('═══════════════════════════════════════');
            sections.push(`Total Time: ${profiler.total_elapsed_s.toFixed(2)}s`);
            sections.push(`Operations: ${profiler.timeline.length}`);
            sections.push('');
            sortedTimeline.forEach((span, i) => {
                sections.push(`[${i + 1}] @${span.start_s.toFixed(1)}s  ${span.duration_s.toFixed(2)}s  ${span.agent} → ${span.label}`);
                if (span.input_summary) sections.push(`     In: ${span.input_summary}`);
                if (span.output_summary) sections.push(`     Out: ${span.output_summary}`);
                if (span.system_prompt) sections.push(`     SysPrompt: ${span.system_prompt.substring(0, 200)}...`);
                if (span.user_prompt) sections.push(`     UserPrompt: ${span.user_prompt.substring(0, 200)}...`);
                if (span.full_response) sections.push(`     Response: ${span.full_response.substring(0, 200)}...`);
            });
            sections.push('');
            sections.push('── Totals by Category ──');
            categoryBreakdown.forEach(({ category, time }) => {
                sections.push(`  ${category}: ${time.toFixed(2)}s`);
            });
        }

        sections.push('\n═══════════════════════════════════════');

        navigator.clipboard.writeText(sections.join('\n')).then(() => {
            setCopied(true);
            setTimeout(() => setCopied(false), 2000);
        });
    }, [retrievalMeta, message, profiler, sortedTimeline, categoryBreakdown]);

    if (!retrievalMeta) return null;

    return (
        <>
            <div className={className}>
                {trigger ? (
                    <div onClick={() => setShowDebug(true)}>{trigger}</div>
                ) : (
                    <button
                        onClick={() => setShowDebug(true)}
                        className="text-slate-300 hover:text-slate-500 transition-colors flex items-center justify-center p-0.5"
                        title="View Context and Prompt"
                    >
                        <Info className="w-[14px] h-[14px]" />
                    </button>
                )}
            </div>

            {/* Debug Modal */}
            {showDebug && typeof document !== 'undefined' ? (
                createPortal(
                    <div className="fixed inset-0 z-[99999] flex items-center justify-center bg-slate-900/30 p-4" onClick={(e) => e.stopPropagation()}>
                        <div className="bg-white dark:bg-slate-900 rounded-xl shadow-2xl w-full max-w-5xl max-h-[92vh] flex flex-col overflow-hidden border border-slate-200 dark:border-slate-700 animate-in zoom-in-95 duration-200" onClick={(e) => e.stopPropagation()}>
                            {/* Header */}
                            <div className="flex justify-between items-center p-3 border-b border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800">
                                <div className="flex items-center gap-2">
                                    <h3 className="font-semibold text-slate-700 dark:text-slate-200 text-sm">
                                        Debug: Prompt Sent
                                    </h3>
                                    {profiler && (
                                        <span className="text-[10px] font-mono text-slate-500 bg-slate-200 dark:bg-slate-700 px-1.5 py-0.5 rounded">
                                            {profiler.total_elapsed_s.toFixed(2)}s total · {profiler.timeline.length} ops
                                        </span>
                                    )}
                                </div>
                                <div className="flex items-center gap-1.5">
                                    <button
                                        onClick={handleCopyAll}
                                        className={`flex items-center gap-1 px-2 py-1 rounded text-xs font-semibold transition-colors ${
                                            copied
                                                ? 'bg-green-100 dark:bg-green-900/40 text-green-700 dark:text-green-400'
                                                : 'bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-300 dark:hover:bg-slate-600'
                                        }`}
                                        title="Copy all debug content (includes timeline)"
                                    >
                                        {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                                        {copied ? 'Copied!' : 'Copy All'}
                                    </button>
                                    <button onClick={() => setShowDebug(false)} className="p-1 hover:bg-slate-200 dark:hover:bg-slate-700 rounded text-slate-500">
                                        <X className="w-5 h-5" />
                                    </button>
                                </div>
                            </div>

                            {/* Content */}
                            <div className="flex-1 flex flex-col min-h-0 bg-slate-100 dark:bg-slate-950">
                                <div className="flex items-center gap-2 px-4 border-b border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 pt-2">
                                    {(['History', 'Context', 'System Prompt', 'Triples', 'Timing'] as const).map(tab => {
                                        const triplesCount = Array.isArray(retrievalMeta?.debug?.fact_triples)
                                            ? retrievalMeta.debug.fact_triples.length
                                            : 0;
                                        const tempoTotal = (retrievalMeta?.step_timings?.['Total Time'] ?? retrievalMeta?.step_timings?.['Tempo Total'])
                                            ?? retrievalMeta?.profiler?.total_elapsed_s
                                            ?? null;
                                        return (
                                            <button
                                                key={tab}
                                                onClick={() => setActiveMainTab(tab)}
                                                className={`px-4 py-2 text-xs uppercase tracking-wider font-semibold rounded-t-lg border-b-2 transition-colors ${
                                                    activeMainTab === tab
                                                        ? 'border-blue-500 text-blue-600 dark:text-blue-400 bg-slate-100 dark:bg-slate-950'
                                                        : 'border-transparent text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'
                                                }`}
                                            >
                                                {tab}
                                                {tab === 'Triples' && triplesCount > 0 && (
                                                    <span className="ml-1.5 px-1.5 py-0.5 rounded-full bg-blue-100 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300 text-[10px] font-mono">
                                                        {triplesCount}
                                                    </span>
                                                )}
                                                {tab === 'Timing' && tempoTotal !== null && (
                                                    <span className="ml-1.5 px-1.5 py-0.5 rounded-full bg-amber-100 dark:bg-amber-900/40 text-amber-700 dark:text-amber-300 text-[10px] font-mono">
                                                        {Number(tempoTotal).toFixed(1)}s
                                                    </span>
                                                )}
                                            </button>
                                        );
                                    })}
                                </div>
                                <div className="flex-1 overflow-auto">
                                    {activeMainTab === 'History' && (
                                        <div className="p-4 h-full">
                                            <pre className="h-full text-xs font-mono whitespace-pre-wrap break-words text-slate-700 dark:text-slate-300 bg-white dark:bg-slate-900 p-3 rounded-lg border border-slate-200 dark:border-slate-700 overflow-auto">
                                                {(retrievalMeta?.history_messages && retrievalMeta.history_messages.length > 0)
                                                    ? JSON.stringify(retrievalMeta.history_messages, null, 2)
                                                    : "No history."
                                                }
                                            </pre>
                                        </div>
                                    )}

                                    {activeMainTab === 'Context' && (
                                        <ContextViewer contextStr={retrievalMeta?.context || ""} />
                                    )}

                                    {activeMainTab === 'System Prompt' && (
                                        <div className="p-4 h-full">
                                            <pre className="h-full text-xs font-mono whitespace-pre-wrap break-words text-slate-700 dark:text-slate-300 bg-white dark:bg-slate-900 p-3 rounded-lg border border-slate-200 dark:border-slate-700 overflow-auto">
                                                {retrievalMeta?.system_prompt
                                                    ? (retrievalMeta.context ? retrievalMeta.system_prompt.replace(retrievalMeta.context, '\n\n[...CONTEXT INJECTED HERE...]\n\n') : retrievalMeta.system_prompt)
                                                    : "No System Prompt provided."}
                                            </pre>
                                        </div>
                                    )}

                                    {activeMainTab === 'Triples' && (
                                        <div className="p-4 h-full overflow-auto">
                                            {Array.isArray(retrievalMeta?.debug?.fact_triples) && retrievalMeta.debug.fact_triples.length > 0 ? (
                                                <div className="bg-white dark:bg-slate-900 rounded-lg border border-slate-200 dark:border-slate-700 overflow-hidden">
                                                    <div className="px-3 py-2 border-b border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800">
                                                        <span className="text-xs font-semibold text-slate-700 dark:text-slate-200">
                                                            Atomic triples used in context
                                                        </span>
                                                        <span className="ml-2 text-[10px] text-slate-500">
                                                            ({retrievalMeta.debug.fact_triples.length} fact {retrievalMeta.debug.fact_triples.length === 1 ? 'triple' : 'triples'} added to the context)
                                                        </span>
                                                    </div>
                                                    <table className="w-full text-xs font-mono">
                                                        <thead className="bg-slate-100 dark:bg-slate-800/50 text-slate-600 dark:text-slate-400">
                                                            <tr>
                                                                <th className="text-left px-2 py-1.5 w-8">#</th>
                                                                <th className="text-left px-2 py-1.5">Subject</th>
                                                                <th className="text-left px-2 py-1.5">Predicate</th>
                                                                <th className="text-left px-2 py-1.5">Object</th>
                                                                <th className="text-left px-2 py-1.5 w-24">Score</th>
                                                                <th className="text-left px-2 py-1.5 w-32">Source</th>
                                                            </tr>
                                                        </thead>
                                                        <tbody className="text-slate-700 dark:text-slate-300">
                                                            {retrievalMeta.debug.fact_triples.map((t: any, i: number) => (
                                                                <tr key={i} className="border-t border-slate-100 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/30">
                                                                    <td className="px-2 py-1.5 text-slate-400">{i + 1}</td>
                                                                    <td className="px-2 py-1.5 font-semibold text-slate-800 dark:text-slate-100">{t.subject}</td>
                                                                    <td className="px-2 py-1.5 text-blue-600 dark:text-blue-400">{t.predicate}</td>
                                                                    <td className="px-2 py-1.5">{t.object}</td>
                                                                    <td className="px-2 py-1.5 text-slate-500">
                                                                        {t._ce_score !== undefined ? (
                                                                            <span title={`cosine: ${t.score}`}>
                                                                                <span className="text-emerald-600 dark:text-emerald-400">ce={t._ce_score}</span>
                                                                                <span className="ml-1 text-[10px] text-slate-400">cos={t.score}</span>
                                                                            </span>
                                                                        ) : (
                                                                            <span title={t.match_type === 'exact_subject' ? 'fast-path per subject' : 'cosine similarity'}>
                                                                                {t.score}
                                                                            </span>
                                                                        )}
                                                                    </td>
                                                                    <td className="px-2 py-1.5 text-[10px] text-slate-500 truncate" title={`source: ${t.source_id}${t.doc_id ? ` | doc: ${t.doc_id}` : ''}`}>
                                                                        {t.doc_id || t.source_id || '—'}
                                                                    </td>
                                                                </tr>
                                                            ))}
                                                        </tbody>
                                                    </table>
                                                </div>
                                            ) : (
                                                <div className="bg-white dark:bg-slate-900 p-4 rounded-lg border border-slate-200 dark:border-slate-700 text-center">
                                                    <p className="text-sm text-slate-500 dark:text-slate-400 mb-1">
                                                        No atomic triple recovered in this query.
                                                    </p>
                                                    <p className="text-[11px] text-slate-400 dark:text-slate-500">
                                                        Verifique se <code className="bg-slate-100 dark:bg-slate-800 px-1 rounded">fact_triples_enabled</code> is connected to Settings → Engine Limits or folder, and if there was ingestion with active feature.
                                                    </p>
                                                </div>
                                            )}
                                        </div>
                                    )}

                                    {activeMainTab === 'Timing' && (
                                        <TempoView
                                            stepTimings={retrievalMeta?.step_timings || null}
                                            engineTrace={retrievalMeta?.focused_qa_trace || null}
                                            profiler={profiler}
                                            categoryBreakdown={categoryBreakdown}
                                        />
                                    )}
                                </div>
                            </div>

                            {/* Footer with Fixed Prompt and Response */}
                            <div className="border-t border-slate-200 dark:border-slate-700 flex flex-col sm:flex-row bg-slate-50 dark:bg-slate-800 divide-y sm:divide-y-0 sm:divide-x divide-slate-100 dark:divide-slate-700">
                                {/* Prompt Enviado */}
                                <div className="flex-1 p-3">
                                    <h4 className="font-semibold text-slate-700 dark:text-slate-200 text-[11px] uppercase tracking-wider mb-2">
                                        ✨ Prompt Enviado (User):
                                    </h4>
                                    <div className="max-h-64 overflow-y-auto p-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded text-xs font-mono text-slate-700 dark:text-slate-300 mb-2">
                                        {retrievalMeta?.user_query || retrievalMeta?.userQuery || "Prompt not available."}
                                    </div>

                                    {retrievalMeta?.extracted_keywords && (
                                        <>
                                            <h4 className="font-semibold text-slate-700 dark:text-slate-200 text-[11px] uppercase tracking-wider mb-2 mt-4">
                                                的 Extracted keywords:
                                            </h4>
                                            <div className="max-h-40 overflow-y-auto p-2 bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded text-xs font-mono text-slate-700 dark:text-slate-300">
                                                {JSON.stringify(retrievalMeta.extracted_keywords, null, 2)}
                                            </div>
                                        </>
                                    )}
                                </div>
                                
                                {/* LLM response */}
                                {message && (
                                    <div className="flex-1 p-3">
                                        <h4 className="font-semibold text-slate-700 dark:text-slate-200 text-[11px] uppercase tracking-wider mb-2">
                                            LLM response {retrievalMeta?.model && <span className="text-blue-500 font-normal normal-case">({retrievalMeta.model})</span>}:
                                        </h4>
                                        <div className="max-h-64 overflow-y-auto p-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded text-xs font-mono text-slate-700 dark:text-slate-300">
                                            {message}
                                        </div>
                                    </div>
                                )}
                            </div>
                        </div>
                    </div>,
                    document.body
                )
            ) : null}
        </>
    );
};

export default RetrievalInfoTooltip;
