import React, { useState, useEffect, useRef } from 'react';
import {
    X, Clock, Loader2, Database, Search, FileText, CheckCircle2,
    ChevronRight, ChevronDown, Terminal, Brain, Zap, ArrowRight,
    ArrowDown, Copy, Check, AlertTriangle, BookOpen, Eye, Send,
    Layers, Users, Hash, ListChecks, Globe, Sparkles
} from 'lucide-react';
import { StreamMessage } from '../../services/streamManager';
import { ThinkingStep } from './ThinkingSteps';

/* ================================================================
   AgentTraceSidebar — Redesign Minimalista
   ================================================================
   Principles:
   1. One line per step: Icon + Label + Duration (FIXA position on the right)
   2. Agent identified by color of the left border (no text badges)
   3. Input as truncated subtitle, output when expanding
   4. "Tool Execution (parallel, 1 tools)" eliminado
   5. LLM Simplified Call on a Line
   ================================================================ */

interface AgentTraceSidebarProps {
    open: boolean;
    onClose: () => void;
    message: StreamMessage | null;
}

// ─── Tool Config ─────────────────────────────────────────────────

interface ToolSpec {
    icon: React.ElementType;
    label: string;
    color: string;        // icon color
    borderColor: string;  // left border for agent level
}

const TOOL_SPECS: Record<string, ToolSpec> = {
    llm_call:           { icon: Brain,        label: 'LLM',                    color: 'text-indigo-500',  borderColor: 'border-l-indigo-400 dark:border-l-indigo-600' },
    worker_llm_call:    { icon: Brain,        label: 'LLM (Sub-Agent)',       color: 'text-violet-500',  borderColor: 'border-l-violet-400 dark:border-l-violet-600' },
    fast_llm_call:      { icon: Sparkles,     label: 'LLM Quick',            color: 'text-sky-500',     borderColor: 'border-l-sky-400 dark:border-l-sky-600' },
    citation_inject_llm:{ icon: FileText,     label: 'Validation of Quotes',  color: 'text-emerald-500', borderColor: 'border-l-emerald-400 dark:border-l-emerald-600' },
    pathrag_search:     { icon: Search,       label: 'Vector Search',         color: 'text-blue-500',    borderColor: 'border-l-blue-400 dark:border-l-blue-500' },
    keyword_search:     { icon: Search,       label: 'Text Search',          color: 'text-amber-500',   borderColor: 'border-l-amber-400 dark:border-l-amber-500' },
    exact_search:       { icon: Search,       label: 'Exact Search',            color: 'text-orange-500',  borderColor: 'border-l-orange-400 dark:border-l-orange-500' },
    bash:               { icon: Terminal,     label: 'Terminal',               color: 'text-pink-500',    borderColor: 'border-l-pink-400 dark:border-l-pink-600' },
    run_shell_command:  { icon: Terminal,     label: 'Terminal',               color: 'text-pink-500',    borderColor: 'border-l-pink-400 dark:border-l-pink-600' },
    read_chunk_detail:  { icon: FileText,     label: 'Chunk Reading',       color: 'text-blue-500',    borderColor: 'border-l-blue-400 dark:border-l-blue-600' },
    reasoning:          { icon: Brain,        label: 'Reason',             color: 'text-indigo-500',  borderColor: 'border-l-indigo-400 dark:border-l-indigo-600' },
    grep_search_db:     { icon: Search,       label: 'Regex Search',            color: 'text-yellow-600',  borderColor: 'border-l-yellow-400 dark:border-l-yellow-500' },
    read_document:      { icon: FileText,     label: 'Document Reading',   color: 'text-sky-500',     borderColor: 'border-l-sky-400 dark:border-l-sky-500' },
    list_documents:     { icon: Layers,       label: 'Document Listing', color: 'text-slate-500',   borderColor: 'border-l-slate-300 dark:border-l-slate-600' },
    locate_section:     { icon: Eye,          label: 'Document Inspection',  color: 'text-teal-500',    borderColor: 'border-l-teal-400 dark:border-l-teal-500' },
    inspect_document:   { icon: Eye,          label: 'Document Inspection',  color: 'text-teal-500',    borderColor: 'border-l-teal-400 dark:border-l-teal-500' },
    distill_context:    { icon: Brain,        label: 'Context Destillation', color: 'text-violet-500',  borderColor: 'border-l-violet-400 dark:border-l-violet-500' },
    distill_worker:     { icon: Brain,        label: 'Distillation (Worker)',    color: 'text-violet-500',  borderColor: 'border-l-violet-400 dark:border-l-violet-500' },
    sql_query:          { icon: Database,     label: 'SQL Query',           color: 'text-emerald-500', borderColor: 'border-l-emerald-400 dark:border-l-emerald-500' },
    spawn_worker:       { icon: Users,        label: 'Delegated Sub-Agent',    color: 'text-violet-500',  borderColor: 'border-l-violet-400 dark:border-l-violet-500' },
    submit_answer:      { icon: Send,         label: 'Final Answer',         color: 'text-green-500',   borderColor: 'border-l-green-400 dark:border-l-green-500' },
    submit_worker:      { icon: CheckCircle2, label: 'Return of the Sub-Agent',  color: 'text-green-500',   borderColor: 'border-l-green-400 dark:border-l-green-500' },
    manage_todos:       { icon: ListChecks,   label: 'Tarefas',                color: 'text-slate-400',   borderColor: 'border-l-slate-300 dark:border-l-slate-600' },
    search_worker:      { icon: Search,       label: 'Search with Extraction',     color: 'text-blue-500',    borderColor: 'border-l-blue-400 dark:border-l-blue-500' },
    tool_gather:        { icon: Zap,          label: 'Parallel Execution',      color: 'text-purple-500',  borderColor: 'border-l-purple-400 dark:border-l-purple-500' },
    web_fetch:          { icon: Globe,        label: 'Web Search',              color: 'text-sky-500',     borderColor: 'border-l-sky-400 dark:border-l-sky-500' },
    run_python:         { icon: Terminal,     label: 'Python Run',     color: 'text-yellow-600',  borderColor: 'border-l-yellow-400 dark:border-l-yellow-500' },
};

const DEFAULT_SPEC: ToolSpec = {
    icon: Zap, label: 'Processing', color: 'text-slate-400',
    borderColor: 'border-l-slate-300 dark:border-l-slate-600',
};

function getSpec(tool: string): ToolSpec {
    if (!tool) return DEFAULT_SPEC;
    return TOOL_SPECS[tool] || DEFAULT_SPEC;
}

// ─── Depth / Hierarchy ───────────────────────────────────────────

function computeDepth(step?: ThinkingStep, span?: any): number {
    if (step?.depth !== undefined && step.depth !== null) return step.depth;
    if (span?.depth !== undefined && span.depth !== null) return span.depth;

    const agent = step?.agent || span?.agent || step?.metadata?.agent || '';
    if (agent.includes('Sub-Agent')) {
        const id = step?.id || '';
        if (id.startsWith('subagent_tool_')) return 2;
        if (id.startsWith('worker_spawn_')) return 1;
        return 2;
    }

    const id = step?.id || '';
    if (id.startsWith('subagent_tool_')) return 2;
    if (id.startsWith('worker_spawn_')) return 1;
    if (id.startsWith('tool_exec_')) return 1;
    if (id.startsWith('llm_call_')) return 0;
    if (id.startsWith('agent_thought_')) return 0;
    if (id.startsWith('l2_merge_')) return 1;

    const label = (span?.label || '').toLowerCase();
    if (label.includes('worker')) return 2;

    if (step?.type === 'llm_call' || step?.tool === 'llm_call') return 0;
    if (step?.tool || span?.tool) return 1;

    return 0;
}

const INDENT: Record<number, string> = { 0: 'pl-0', 1: 'pl-5', 2: 'pl-10', 3: 'pl-14', 4: 'pl-[72px]' };
function getIndent(d: number): string { return INDENT[Math.min(Math.max(0, d), 4)] || INDENT[4]; }

// ““Agent border color by depth ““ – “ – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – –

function getAgentBorder(depth: number, tool: string): string {
    if (depth >= 2) return 'border-l-violet-400 dark:border-l-violet-600';
    const spec = getSpec(tool);
    if (tool === 'llm_call' || tool === 'worker_llm_call' || tool === 'fast_llm_call' || tool === 'citation_inject_llm') {
        return spec.borderColor;
    }
    // Tools called by orchestrator: subtle blue
    if (depth === 1) return 'border-l-blue-300 dark:border-l-blue-700';
    return 'border-l-slate-200 dark:border-l-slate-700';
}

// ─── Helpers ─────────────────────────────────────────────────────

function isLlmCall(step?: ThinkingStep, span?: any): boolean {
    if (step?.type === 'llm_call' || step?.tool === 'llm_call') return true;
    const tool = span?.tool || '';
    return ['llm_call', 'worker_llm_call', 'fast_llm_call', 'citation_inject_llm'].includes(tool);
}

function isToolGather(span?: any): boolean {
    return span?.tool === 'tool_gather';
}

function formatDuration(sec?: number): string {
    if (sec === undefined || sec === null) return '';
    if (sec < 0.01) return '<0.01s';
    if (sec < 10) return `${sec.toFixed(2)}s`;
    if (sec < 60) return `${sec.toFixed(1)}s`;
    const m = Math.floor(sec / 60);
    const s = Math.round(sec % 60);
    return `${m}m${s}s`;
}

function extractInputPreview(step?: ThinkingStep, span?: any): string {
    // Priority: span.input_summary > step.input > step.items[0]
    if (span?.input_summary) return span.input_summary;
    if (step?.input) {
        if (step.tool === 'run_python' && step.input.rationale) return step.input.rationale.slice(0, 120);
        if ((step.tool === 'bash' || step.tool === 'run_shell_command') && step.input.command) return `> ${step.input.command}`.slice(0, 120);
        if (typeof step.input === 'string') return step.input.slice(0, 120);
        if (typeof step.input === 'object') return summarizeObject(step.input);
    }
    if (step?.items && step.items.length > 0) return step.items[0].slice(0, 120);
    return '';
}

function extractOutputPreview(step?: ThinkingStep, span?: any): string {
    if (span?.output_summary) return span.output_summary;
    if (step?.output) {
        if (typeof step.output === 'string') return step.output.slice(0, 120);
        return JSON.stringify(step.output).slice(0, 120);
    }
    return '';
}

function summarizeObject(obj: any): string {
    if (!obj || typeof obj !== 'object') return String(obj || '');
    const parts: string[] = [];
    for (const [k, v] of Object.entries(obj)) {
        if (k.startsWith('_')) continue;
        const valStr = typeof v === 'string' ? v : JSON.stringify(v);
        const truncVal = valStr.length > 60 ? valStr.substring(0, 60) + '…' : valStr;
        parts.push(`${k}: ${truncVal}`);
        if (parts.length >= 3) break;
    }
    return parts.join(' · ');
}

function buildLabel(step?: ThinkingStep, span?: any): string {
    const tool = step?.tool || span?.tool || '';
    const spec = getSpec(tool);

    if (isLlmCall(step, span)) {
        const meta = step?.metadata || {};
        const iteration = meta.iteration;
        const modelName = meta.model || span?.agent || '';
        const modelShort = modelName.split('/').pop() || modelName;

        // Build concise label
        let label = spec.label;
        if (iteration !== undefined && iteration !== null) {
            label += ` · Iteration ${Number(iteration) + 1}`;
        }
        if (modelShort) {
            label += ` · ${modelShort.length > 20 ? modelShort.slice(0, 20) + '…' : modelShort}`;
        }
        return label;
    }

    // For tool_gather: show as transparent or "N ferramentas"
    if (tool === 'tool_gather') {
        const childCount = span?.children?.length || 0;
        if (childCount > 1) return `${childCount} tools in parallel`;
        return 'Tool Execution';
    }

    // Use step title if it's a meaningful (renamed) title, otherwise use spec label
    const title = step?.title || span?.label || '';
    if (title && title !== spec.label && !title.startsWith('Tool Execution')) {
        if (title === 'Thinking' || title === 'AI Reasoning' || title === 'Pensamento da IA') return 'Reasoning';
        return title.replace('↳ ', '');
    }
    return spec.label;
}

function buildSubtitle(step?: ThinkingStep, span?: any): string {
    const tool = step?.tool || span?.tool || '';

    if (isLlmCall(step, span)) {
        const meta = step?.metadata || {};
        const toolCalls: string[] = meta.tool_calls || [];
        const toolCount = meta.tool_calls_count ?? toolCalls.length;
        if (step?.status === 'completed' && toolCount > 0) {
            if (toolCalls.length > 0) {
                const names = toolCalls.slice(0, 3).map(t => getSpec(t).label);
                const extra = toolCalls.length > 3 ? ` +${toolCalls.length - 3}` : '';
                return `→ ${names.join(', ')}${extra}`;
            }
            return `→ ${toolCount} tool${toolCount > 1 ? 's' : ''} chosen`;
        }
        if (step?.status === 'in_progress') {
            const msgs = meta.messages_count;
            return msgs ? `${msgs} messages in context` : 'Processing...';
        }
        // Completed with content (direct response)
        if (step?.status === 'completed' && step?.output) {
            const preview = typeof step.output === 'string' ? step.output : JSON.stringify(step.output);
            return preview.slice(0, 80);
        }
        return '';
    }

    // For regular tools: show input preview
    return extractInputPreview(step, span);
}

// ─── Copy Button ─────────────────────────────────────────────────

const CopyBtn: React.FC<{ text: string }> = ({ text }) => {
    const [copied, setCopied] = useState(false);
    const handleCopy = (e: React.MouseEvent) => {
        e.stopPropagation();
        navigator.clipboard.writeText(text);
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
    };
    return (
        <button onClick={handleCopy} className="p-0.5 rounded text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 transition-colors" title="Copy">
            {copied ? <Check className="w-3 h-3 text-green-500" /> : <Copy className="w-3 h-3" />}
        </button>
    );
};

// “...” – “Detail Panel” – “Expanded content” – “Further!” – “Further!” – “Further!” – “Fine!” – “Fine!

const DetailSection: React.FC<{ title: string; content: string; accent?: string; icon?: React.ReactNode; tokens?: number }> = ({ title, content, accent = 'slate', icon, tokens }) => {
    const [expandedChars, setExpandedChars] = useState(500);
    if (!content || !content.trim()) return null;

    const CHUNK_SIZE = 5000;
    const isLong = content.length > expandedChars;
    const displayContent = isLong ? content.substring(0, expandedChars) + '…' : content;

    const accentMap: Record<string, string> = {
        blue: 'border-blue-200/60 dark:border-blue-800/40 bg-blue-50/40 dark:bg-blue-950/20',
        green: 'border-green-200/60 dark:border-green-800/40 bg-green-50/40 dark:bg-green-950/20',
        indigo: 'border-indigo-200/60 dark:border-indigo-800/40 bg-indigo-50/40 dark:bg-indigo-950/20',
        red: 'border-red-200/60 dark:border-red-800/40 bg-red-50/40 dark:bg-red-950/20',
        slate: 'border-slate-200/60 dark:border-slate-700/40 bg-slate-50/40 dark:bg-slate-800/20',
    };

    return (
        <div className="mt-2">
            <div className="flex items-center justify-between mb-1">
                <div className="flex items-center gap-1.5">
                    {icon}
                    <span className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">{title}</span>
                    <span className="text-[9px] text-slate-400 font-mono">
                        ({content.length.toLocaleString()} chars{tokens ? ` | ${tokens.toLocaleString()} tokens` : ''})
                    </span>
                </div>
                <CopyBtn text={content} />
            </div>
            <pre className={`text-[11px] font-mono whitespace-pre-wrap break-words p-2 rounded border transition-all duration-200 ${accentMap[accent] || accentMap.slate} text-slate-700 dark:text-slate-200`}>
                {displayContent}
            </pre>
            {isLong ? (
                <button
                    onClick={() => setExpandedChars(max => max + CHUNK_SIZE)}
                    className="mt-1 flex items-center gap-1 text-[10px] font-medium text-blue-500 hover:text-blue-600 dark:text-blue-400 dark:hover:text-blue-300 transition-colors"
                >
                    <ChevronDown className="w-3 h-3" />
                    Show more
                </button>
            ) : expandedChars > 500 ? (
                <button
                    onClick={() => setExpandedChars(500)}
                    className="mt-1 flex items-center gap-1 text-[10px] font-medium text-blue-500 hover:text-blue-600 dark:text-blue-400 dark:hover:text-blue-300 transition-colors"
                >
                    <ChevronRight className="w-3 h-3" />
                    Collapse
                </button>
            ) : null}
        </div>
    );
};

// ─── ExpandedDetails ─────────────────────────────────────────────

const ExpandedDetails: React.FC<{ step?: ThinkingStep; span?: any }> = ({ step, span }) => {
    const isLlm = isLlmCall(step, span);

    return (
        <div className="px-3 pb-3 pt-1 space-y-1 border-t border-slate-100 dark:border-slate-800 bg-white/50 dark:bg-slate-900/30">
            {/* LLM-specific: System Prompt */}
            {span?.system_prompt && (
                <DetailSection title="System Prompt" content={span.system_prompt} accent="slate" icon={<Brain className="w-3 h-3 text-slate-400" />} />
            )}

            {/* LLM-specific: User Prompt */}
            {span?.user_prompt && (
                <DetailSection title="User Prompt" content={span.user_prompt} accent="blue" icon={<ArrowRight className="w-3 h-3 text-blue-400" />} />
            )}

            {/* Specific handling for code execution */}
            {step?.tool === 'run_python' && step?.input && typeof step.input === 'object' && step.input.code && (
                <>
                    {step.input.rationale && (
                        <DetailSection title="Rationale" content={step.input.rationale} accent="slate" icon={<Brain className="w-3 h-3 text-slate-400" />} />
                    )}
                    <DetailSection title="Python code" content={step.input.code} accent="indigo" icon={<Terminal className="w-3 h-3 text-indigo-400" />} />
                    {step.input.document_ids && (
                        <DetailSection title="Target documents" content={JSON.stringify(step.input.document_ids)} accent="blue" icon={<FileText className="w-3 h-3 text-blue-400" />} />
                    )}
                </>
            )}

            {/* Specific handling for bash commands */}
            {(step?.tool === 'bash' || step?.tool === 'run_shell_command') && step?.input && typeof step.input === 'object' && step.input.command && (
                <DetailSection title="Shell Command" content={step.input.command} accent="indigo" icon={<Terminal className="w-3 h-3 text-indigo-400" />} />
            )}

            {/* Tool Input (structured) */}
            {step?.input && typeof step.input === 'object' && Object.keys(step.input).length > 0 && !span?.user_prompt && step?.tool !== 'run_python' && step?.tool !== 'bash' && step?.tool !== 'run_shell_command' && (
                <DetailSection title="Input" content={JSON.stringify(step.input, null, 2)} accent="blue" icon={<ArrowRight className="w-3 h-3 text-blue-400" />} tokens={isLlm ? step?.metadata?.tokens_prompt : undefined} />
            )}

            {/* Tool Input (string) */}
            {step?.input && typeof step.input === 'string' && step.input.trim() && !span?.user_prompt && (
                <DetailSection title="Input" content={step.input} accent="blue" icon={<ArrowRight className="w-3 h-3 text-blue-400" />} tokens={isLlm ? step?.metadata?.tokens_prompt : undefined} />
            )}

            {/* Profiler input_full */}
            {span?.input_full && !span?.user_prompt && !step?.input && (
                (() => {
                    let textContent = span.input_full;
                    try {
                        const parsed = JSON.parse(span.input_full);
                        if (typeof parsed === 'object' && parsed !== null) {
                            textContent = JSON.stringify(parsed, null, 2);
                        }
                    } catch {}
                    return <DetailSection title="Full Input" content={textContent} accent="blue" icon={<ArrowRight className="w-3 h-3 text-blue-400" />} tokens={isLlm ? span?.tokens_prompt : undefined} />;
                })()
            )}

            {/* LLM Response */}
            {span?.full_response && (
                <DetailSection title="LLM response" content={span.full_response} accent="green" icon={<ArrowDown className="w-3 h-3 text-green-400" />} />
            )}

            {/* Tool Output */}
            {step?.output && !span?.full_response && (
                <DetailSection
                    title="Output"
                    content={typeof step.output === 'string' ? step.output : JSON.stringify(step.output, null, 2)}
                    accent={step?.status === 'error' ? 'red' : 'green'}
                    icon={<ArrowDown className="w-3 h-3 text-green-400" />}
                />
            )}

            {/* Profiler output_full */}
            {span?.output_full && !span?.full_response && !step?.output && (
                <DetailSection title="Full Output" content={span.output_full} accent="green" icon={<ArrowDown className="w-3 h-3 text-green-400" />} />
            )}

            {/* Raw input chars */}
            {span?.raw_input_chars && (
                <div className="flex items-center gap-2 text-[10px] text-slate-500 dark:text-slate-400 mt-1">
                    <Hash className="w-3 h-3" />
                    <span>Raw input: <span className="font-mono font-semibold">{span.raw_input_chars.toLocaleString()} chars</span>{span.tokens_prompt ? <span className="font-mono font-semibold ml-1">| {span.tokens_prompt.toLocaleString()} tokens</span> : ''}</span>
                </div>
            )}

            {/* Items (reasoning bullets) */}
            {step?.items && step.items.length > 0 && !span && (
                <div className="mt-2 text-[12px] text-slate-600 dark:text-slate-300 bg-slate-50/50 dark:bg-slate-800/30 rounded p-3 border border-slate-100 dark:border-slate-700/50 whitespace-pre-wrap break-words leading-relaxed font-sans">
                    {step.items.map((item, i) => (
                        <div key={i}>{item}</div>
                    ))}
                </div>
            )}

            {/* LLM token info */}
            {isLlm && step?.metadata && (
                <div className="flex flex-wrap items-center gap-3 mt-2 text-[10px] text-slate-500 dark:text-slate-400">
                    {step.metadata.tokens_prompt && (
                        <span className="font-mono">Tokens: {step.metadata.tokens_prompt} → {step.metadata.tokens_completion || '?'}</span>
                    )}
                    {step.metadata.top_k_chunks !== undefined && (
                        <span className="font-mono text-blue-500 dark:text-blue-400 font-semibold flex items-center gap-1" title="Chunk Top-K in Context">
                            <Layers className="w-3 h-3" />
                            Chunks: {step.metadata.top_k_chunks}
                        </span>
                    )}
                    {step.metadata.duration_s && step.metadata.tokens_completion ? (
                        <span className="font-mono text-amber-500 dark:text-amber-400 font-semibold flex items-center gap-1" title="Speed (Tokens per second)">
                            <Zap className="w-3 h-3 fill-amber-500/20" />
                            {(step.metadata.tokens_completion / step.metadata.duration_s).toFixed(1)} tk/s
                        </span>
                    ) : null}
                    {step.metadata.messages_count && (
                        <span className="font-mono">{step.metadata.messages_count} msgs</span>
                    )}
                </div>
            )}
        </div>
    );
};

// ─── TraceRow — The single unified component ─────────────────────

interface TraceRowProps {
    step?: ThinkingStep;
    span?: any;
    isSelected?: boolean;
    onSelect?: (step?: ThinkingStep, span?: any) => void;
    isLast: boolean;
}

const TraceRow: React.FC<TraceRowProps> = ({ step, span, isSelected, onSelect, isLast }) => {
    const tool = step?.tool || span?.tool || '';
    const spec = getSpec(tool);
    const Icon = spec.icon;
    const depth = computeDepth(step, span);
    const indent = getIndent(depth);
    const borderColor = getAgentBorder(depth, tool);

    const isRunning = step?.status === 'in_progress' && isLast;
    const isError = step?.status === 'error';

    // Duration
    const duration = step?.metadata?.duration_s || span?.duration_s;

    // Label & subtitle
    const label = buildLabel(step, span);
    const subtitle = buildSubtitle(step, span);
    const outputPreview = extractOutputPreview(step, span);

    // Determine if expandable
    const hasInput = !!(step?.input || span?.input_full || span?.user_prompt || span?.system_prompt);
    const hasOutput = !!(step?.output || span?.full_response || span?.output_full);
    const hasItems = !!(step?.items && step.items.length > 0);
    const hasDetails = hasInput || hasOutput || hasItems;

    // Skip tool_gather wrappers with only 1 child (transparent)
    if (isToolGather(span) && (span?.children?.length || 0) <= 1 && !step) {
        return null;
    }

    return (
        <div className={`${indent} transition-all duration-150`}>
            <div className={`border-l-[3px] ${borderColor} rounded-r transition-colors duration-150 ${
                isSelected ? 'bg-indigo-50/70 dark:bg-indigo-950/30 ring-1 ring-indigo-200 dark:ring-indigo-800' :
                isRunning ? 'bg-blue-50/50 dark:bg-blue-950/20' :
                isError ? 'bg-red-50/30 dark:bg-red-950/15' :
                'hover:bg-slate-50/60 dark:hover:bg-slate-800/20'
            }`}>
                <button
                    onClick={() => hasDetails && onSelect?.(step, span)}
                    className={`w-full text-left px-3 py-2 flex items-start gap-2.5 ${hasDetails ? 'cursor-pointer' : 'cursor-default'}`}
                >
                    {/* Status Icon */}
                    <div className="flex-shrink-0 mt-0.5">
                        {isRunning ? (
                            <Loader2 className="w-4 h-4 text-blue-500 animate-spin" />
                        ) : isError ? (
                            <AlertTriangle className="w-4 h-4 text-red-500" />
                        ) : (
                            <Icon className={`w-4 h-4 ${spec.color}`} />
                        )}
                    </div>

                    {/* Content */}
                    <div className="flex-1 min-w-0">
                        {/* Top line: Label + Duration */}
                        <div className="flex items-center gap-2">
                            <span className={`text-[12px] font-medium truncate flex-1 ${
                                isError ? 'text-red-600 dark:text-red-400' :
                                isRunning ? 'text-slate-800 dark:text-slate-100' :
                                'text-slate-700 dark:text-slate-200'
                            }`}>
                                {label}
                            </span>

                            {/* Duration — FIXED position right */}
                            {isRunning ? (
                                <span className="flex-shrink-0 text-[10px] font-semibold text-blue-500 bg-blue-50 dark:bg-blue-900/30 px-1.5 py-0.5 rounded animate-pulse">
                                    ···
                                </span>
                            ) : duration ? (
                                <div className="flex items-center gap-1.5 flex-shrink-0 text-right">
                                    {isLlmCall(step, span) && step?.metadata?.tokens_completion && step?.metadata?.duration_s ? (
                                        <span className="text-[10px] font-mono text-amber-500 dark:text-amber-400 font-semibold flex items-center" title="Tokens per second (tk/s)">
                                            <Zap className="w-2.5 h-2.5 mr-0.5 fill-amber-500/20" />
                                            {(step.metadata.tokens_completion / step.metadata.duration_s).toFixed(1)}
                                        </span>
                                    ) : null}
                                    <span className="text-[11px] font-mono tabular-nums text-slate-500 dark:text-slate-400 min-w-[3.5rem]">
                                        {formatDuration(duration)}
                                    </span>
                                </div>
                            ) : null}

                            {/* Detail indicator */}
                            {hasDetails && (
                                <div className="flex-shrink-0">
                                    <ChevronRight className={`w-3.5 h-3.5 transition-transform duration-150 ${
                                        isSelected ? 'text-indigo-500 rotate-180' : 'text-slate-400'
                                    }`} />
                                </div>
                            )}
                        </div>

                        {/* Subtitle: input preview or tool decision */}
                        {subtitle && (
                            <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate mt-0.5 leading-tight">
                                {subtitle}
                            </p>
                        )}

                        {/* Output preview */}
                        {outputPreview && !isRunning && (
                            <p className="text-[10px] text-slate-400 dark:text-slate-500 truncate mt-0.5 leading-tight">
                                <span className="text-green-500 dark:text-green-400">→</span> {outputPreview}
                            </p>
                        )}
                    </div>
                </button>
            </div>
        </div>
    );
};

// ““Detail Panel” – “Slides over timeline” – “Slides over timeline” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” – “S” –

const DetailPanel: React.FC<{ step?: ThinkingStep; span?: any; onClose: () => void }> = ({ step, span, onClose }) => {
    const tool = step?.tool || span?.tool || '';
    const spec = getSpec(tool);
    const Icon = spec.icon;
    const label = buildLabel(step, span);
    const duration = step?.metadata?.duration_s || span?.duration_s;

    return (
        <div className="absolute inset-0 z-10 bg-white dark:bg-slate-950 flex flex-col animate-in slide-in-from-right duration-200">
            {/* Panel Header */}
            <div className="flex-shrink-0 flex items-center gap-2.5 px-4 py-3 border-b border-slate-100 dark:border-slate-800">
                <button
                    onClick={onClose}
                    className="p-1 rounded-md hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                >
                    <ChevronDown className="w-4 h-4 text-slate-500 -rotate-90" />
                </button>
                <Icon className={`w-4 h-4 ${spec.color} flex-shrink-0`} />
                <span className="text-[12px] font-semibold text-slate-700 dark:text-slate-200 truncate flex-1">
                    {label}
                </span>
                {duration && (
                    <span className="flex-shrink-0 text-[11px] font-mono tabular-nums text-slate-500 dark:text-slate-400">
                        {formatDuration(duration)}
                    </span>
                )}
            </div>

            {/* Panel Content */}
            <div className="flex-1 overflow-y-auto px-4 py-3">
                <ExpandedDetails step={step} span={span} />
            </div>
        </div>
    );
};

// ─── Main Sidebar ────────────────────────────────────────────────

const AgentTraceSidebar: React.FC<AgentTraceSidebarProps> = ({ open, onClose, message }) => {
    const scrollRef = useRef<HTMLDivElement>(null);
    const [selectedDetail, setSelectedDetail] = useState<{ step?: ThinkingStep; span?: any } | null>(null);
    const [liveElapsed, setLiveElapsed] = useState<number | null>(null);

    // Close detail panel when sidebar closes
    useEffect(() => {
        if (!open) setSelectedDetail(null);
    }, [open]);

    // Live elapsed clock — ticks every 100ms while the message is in
    // thinking (isThinking=true). For when the stream closes; totalTime
    // The profiler takes over from there.
    const startMs = message?.timestamp ? new Date(message.timestamp).getTime() : null;
    const isRunning = !!message?.isThinking && startMs !== null;
    useEffect(() => {
        if (!open || !isRunning || startMs === null) {
            setLiveElapsed(null);
            return;
        }
        setLiveElapsed((Date.now() - startMs) / 1000);
        const interval = setInterval(() => {
            setLiveElapsed((Date.now() - startMs) / 1000);
        }, 100);
        return () => clearInterval(interval);
    }, [open, isRunning, startMs]);

    const handleSelect = (step?: ThinkingStep, span?: any) => {
        // Toggle: click same step again to close
        const isSame = selectedDetail &&
            ((step && selectedDetail.step?.id === step.id) ||
             (span && selectedDetail.span === span));
        setSelectedDetail(isSame ? null : { step, span });
    };

    // Auto-scroll to bottom
    useEffect(() => {
        if (scrollRef.current && open) {
            scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
        }
    }, [message?.thinkingSteps?.length, open]);

    const thinkingSteps = message?.thinkingSteps || [];
    const profiler = message?.retrievalMeta?.profiler;
    const profilerTimeline = profiler?.timeline
        ? [...profiler.timeline].sort((a: any, b: any) => a.start_s - b.start_s)
        : [];

    const hasRichTimeline = profilerTimeline.length > 0;

    // Stats
    const stepTimings = message?.retrievalMeta?.step_timings;
    const totalSteps = hasRichTimeline ? profilerTimeline.length : thinkingSteps.length;
    const finalTotalTime = profiler?.total_elapsed_s || (stepTimings?.['Total Time'] ?? stepTimings?.['Tempo Total']);
    // Running: live clock; when finished: final value of the profiler.
    const totalTime = isRunning ? (liveElapsed ?? finalTotalTime) : finalTotalTime;
    const llmCount = hasRichTimeline
        ? profilerTimeline.filter((s: any) => ['llm_call', 'worker_llm_call', 'fast_llm_call', 'citation_inject_llm'].includes(s.tool)).length
        : thinkingSteps.filter(s => s.type === 'llm_call' || s.tool === 'llm_call').length;
    const toolCount = hasRichTimeline
        ? profilerTimeline.filter((s: any) => s.tool && !['llm_call', 'worker_llm_call', 'fast_llm_call', 'citation_inject_llm'].includes(s.tool)).length
        : thinkingSteps.filter(s => s.tool && s.tool !== 'llm_call').length;

    return (
        <div className={`fixed inset-y-0 right-0 z-50 w-full sm:w-[400px] border-l border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 shadow-2xl flex flex-col transform transition-transform duration-300 ${open ? 'translate-x-0' : 'translate-x-full'}`}>
            {/* Header */}
            <div className="flex-shrink-0 flex items-center justify-between px-4 py-3 border-b border-slate-100 dark:border-slate-800">
                <div className="flex items-center gap-2.5">
                    <Terminal className="w-4 h-4 text-indigo-500" />
                    <div>
                        <h3 className="font-semibold text-slate-800 dark:text-slate-200 text-sm leading-tight">Agent Trace</h3>
                        <p className="text-[10px] text-slate-400 dark:text-slate-500 mt-0.5 flex items-center gap-1">
                            {totalSteps > 0 ? (
                                <span>{totalSteps} passo{totalSteps !== 1 ? 's' : ''}</span>
                            ) : isRunning ? (
                                <span>Running…</span>
                            ) : (
                                <span>Waiting for activity...</span>
                            )}
                            {totalTime !== undefined && totalTime !== null && (
                                <span className={`inline-flex items-center gap-0.5 font-mono ${isRunning ? 'text-indigo-500 dark:text-indigo-400' : ''}`}>
                                    · <Clock className={`w-2.5 h-2.5`} />
                                    {formatDuration(totalTime)}
                                </span>
                            )}
                        </p>
                    </div>
                </div>
                <button
                    onClick={onClose}
                    className="p-1.5 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                >
                    <X className="w-4 h-4" />
                </button>
            </div>

            {/* Stats Bar */}
            {(llmCount > 0 || toolCount > 0) && (
                <div className="flex-shrink-0 flex items-center gap-4 px-4 py-1.5 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-900/50">
                    {llmCount > 0 && (
                        <div className="flex items-center gap-1 text-[10px] text-indigo-600 dark:text-indigo-400">
                            <Brain className="w-3 h-3" />
                            <span className="font-mono font-medium">{llmCount} LLM</span>
                        </div>
                    )}
                    {toolCount > 0 && (
                        <div className="flex items-center gap-1 text-[10px] text-amber-600 dark:text-amber-400">
                            <Zap className="w-3 h-3" />
                            <span className="font-mono font-medium">{toolCount} tools</span>
                        </div>
                    )}
                    {totalTime && (
                        <div className="ml-auto flex items-center gap-1 text-[10px] text-slate-600 dark:text-slate-400">
                            <Clock className="w-3 h-3" />
                            <span className="font-mono font-semibold">{formatDuration(totalTime)}</span>
                        </div>
                    )}
                </div>
            )}

            {/* Scrollable Timeline + Detail Overlay */}
            <div className="flex-1 relative overflow-hidden">
                {/* Timeline (always rendered, stays in place) */}
                <div ref={scrollRef} className="absolute inset-0 overflow-y-auto px-3 py-3 scroll-smooth">
                    {thinkingSteps.length === 0 && !hasRichTimeline ? (
                        <div className="h-full flex flex-col items-center justify-center text-center opacity-50">
                            <Terminal className="w-7 h-7 text-slate-400 mb-2" />
                            <p className="text-xs font-medium text-slate-500 dark:text-slate-400">No trace available</p>
                            <p className="text-[10px] text-slate-400 mt-1 max-w-[180px]">Awaiting agentic activities.</p>
                        </div>
                    ) : (
                        <div className="space-y-1">
                            {thinkingSteps.length > 0 ? (
                                thinkingSteps.map((step, idx) => (
                                    <TraceRow
                                        key={step.id || idx}
                                        step={step}
                                        isSelected={selectedDetail?.step?.id === step.id}
                                        onSelect={handleSelect}
                                        isLast={idx === thinkingSteps.length - 1}
                                    />
                                ))
                            ) : (
                                profilerTimeline.map((span: any, idx: number) => (
                                    <TraceRow
                                        key={`p-${idx}`}
                                        span={span}
                                        isSelected={selectedDetail?.span === span}
                                        onSelect={handleSelect}
                                        isLast={idx === profilerTimeline.length - 1}
                                    />
                                ))
                            )}
                        </div>
                    )}
                </div>

                {/* Detail Panel Overlay (slides over timeline, no displacement) */}
                {selectedDetail && (
                    <DetailPanel
                        step={selectedDetail.step}
                        span={selectedDetail.span}
                        onClose={() => setSelectedDetail(null)}
                    />
                )}
            </div>

            {/* Footer */}
            {(profiler || stepTimings) && (
                <div className="flex-shrink-0 px-4 py-2 bg-slate-50 dark:bg-slate-900 border-t border-slate-100 dark:border-slate-800">
                    <div className="flex justify-between items-center text-[10px] font-mono text-slate-500 dark:text-slate-400">
                        <span>Total: <span className="font-semibold text-slate-700 dark:text-slate-200">{formatDuration(totalTime)}</span></span>
                        <span>Steps: <span className="font-semibold text-slate-700 dark:text-slate-200">{totalSteps}</span></span>
                    </div>
                    {profiler?.totals_by_category ? (
                        <div className="mt-1.5 flex flex-wrap gap-1">
                            {Object.entries(profiler.totals_by_category)
                                .sort(([, a]: any, [, b]: any) => b - a)
                                .slice(0, 6)
                                .map(([cat, secs]: any) => (
                                    <span key={cat} className="text-[9px] font-mono bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 px-1.5 py-0.5 rounded">
                                        {getSpec(cat).label}: {secs.toFixed(1)}s
                                    </span>
                                ))}
                        </div>
                    ) : stepTimings && (
                        <div className="mt-1.5 flex flex-wrap gap-1">
                            {Object.entries(stepTimings)
                                .filter(([cat]: any) => cat !== 'Total Time' && cat !== 'Tempo Total')
                                .map(([cat, secs]: any) => (
                                    <span key={cat} className="text-[9px] font-mono bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 px-1.5 py-0.5 rounded">
                                        {cat}: {Number(secs).toFixed(1)}s
                                    </span>
                                ))}
                        </div>
                    )}
                </div>
            )}
        </div>
    );
};

export default AgentTraceSidebar;
