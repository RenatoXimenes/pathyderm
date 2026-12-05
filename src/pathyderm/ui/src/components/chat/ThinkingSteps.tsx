import React, { useState, useEffect, useRef } from 'react';
import {
    Brain,
    Search,
    FileText,
    CheckCircle2,
    ChevronDown,
    ChevronRight,
    Database,
    Users,
    Zap,
    BookOpen,
    Send,
    Layers,
    Eye,
    Terminal,
} from 'lucide-react';

// ----------------------------------------------------------------------
// TYPES
// ----------------------------------------------------------------------

export interface ThinkingStep {
    id: string;
    type: 'reasoning' | 'tool' | 'llm_call' | 'tool_use' | 'tool_finish';
    status: 'in_progress' | 'completed' | 'error';
    title?: string;

    tool?: string;
    input?: any;
    output?: any;
    text?: string;
    metadata?: any;
    items?: string[];

    agent?: string;
    depth?: number;
}

interface ThinkingStepsProps {
    steps: ThinkingStep[];
    isThinking: boolean;
}

// ----------------------------------------------------------------------
// TOOL CONFIG — icon + color + compact label + target extractor
// ----------------------------------------------------------------------

interface ToolConfig {
    icon: React.ElementType;
    color: string;         // text color for icon
    dotColor: string;      // timeline dot color
    label: string;
    getTarget: (step: ThinkingStep) => string;
}

const TOOL_CONFIG: Record<string, ToolConfig> = {
    pathrag_search: {
        icon: Search, color: 'text-blue-500', dotColor: 'bg-blue-500',
        label: 'Vector Search',
        getTarget: (s) => s.input?.query ? `"${s.input.query.slice(0, 60)}"` : '',
    },
    keyword_search: {
        icon: Search, color: 'text-amber-500', dotColor: 'bg-amber-500',
        label: 'Text Search',
        getTarget: (s) => s.input?.term || s.input?.query ? `"${(s.input.term || s.input.query || '').slice(0, 60)}"` : '',
    },
    exact_search: {
        icon: Search, color: 'text-orange-500', dotColor: 'bg-orange-500',
        label: 'Exact Search',
        getTarget: (s) => s.input?.query ? `"${s.input.query.slice(0, 60)}"` : '',
    },
    grep_search_db: {
        icon: Search, color: 'text-yellow-600', dotColor: 'bg-yellow-500',
        label: 'Regex Search',
        getTarget: (s) => s.input?.regex_pattern ? `/${s.input.regex_pattern.slice(0, 50)}/` : '',
    },
    read_document: {
        icon: FileText, color: 'text-sky-500', dotColor: 'bg-sky-500',
        label: 'Document Reading',
        getTarget: (s) => s.input?.document_id ? `Doc #${s.input.document_id}` : '',
    },
    read_chunk_detail: {
        icon: BookOpen, color: 'text-cyan-500', dotColor: 'bg-cyan-500',
        label: 'Snippet Reading',
        getTarget: (s) => s.input?.chunk_id || s.input?.document_id || '',
    },
    locate_section: {
        icon: Eye, color: 'text-teal-500', dotColor: 'bg-teal-500',
        label: 'Document Inspection',
        getTarget: (s) => s.input?.document_id ? `Doc #${s.input.document_id}` : '',
    },
    inspect_document: {
        icon: Eye, color: 'text-teal-500', dotColor: 'bg-teal-500',
        label: 'Document Inspection',
        getTarget: (s) => s.input?.document_id ? `Doc #${s.input.document_id}` : '',
    },
    list_documents: {
        icon: Layers, color: 'text-slate-500', dotColor: 'bg-slate-400',
        label: 'Document Listing',
        getTarget: () => '',
    },
    distill_context: {
        icon: Brain, color: 'text-violet-500', dotColor: 'bg-violet-500',
        label: 'Context Destillation',
        getTarget: () => '',
    },
    sql_query: {
        icon: Database, color: 'text-emerald-500', dotColor: 'bg-emerald-500',
        label: 'SQL Query',
        getTarget: (s) => s.input?.query ? s.input.query.slice(0, 50) : '',
    },
    spawn_worker: {
        icon: Users, color: 'text-indigo-500', dotColor: 'bg-indigo-500',
        label: 'Sub-Agent',
        getTarget: (s) => {
            const t = s.input?.prompt || s.input?.task || '';
            return t.length > 50 ? t.slice(0, 50) + '…' : t;
        },
    },
    submit_answer: {
        icon: Send, color: 'text-green-500', dotColor: 'bg-green-500',
        label: 'Final Answer',
        getTarget: (s) => s.input?.confidence ? `Confidence: ${s.input.confidence}` : '',
    },
    submit_worker: {
        icon: CheckCircle2, color: 'text-green-500', dotColor: 'bg-green-500',
        label: 'Return of the Sub-Agent',
        getTarget: () => '',
    },
    manage_todos: {
        icon: CheckCircle2, color: 'text-slate-400', dotColor: 'bg-slate-400',
        label: 'Task Management',
        getTarget: () => '',
    },
    run_python: {
        icon: Terminal, color: 'text-yellow-600', dotColor: 'bg-yellow-500',
        label: 'Code Execution',
        getTarget: (s) => s.input?.rationale ? s.input.rationale.slice(0, 60) + '...' : 'Script Python',
    },
    bash: {
        icon: Terminal, color: 'text-pink-500', dotColor: 'bg-pink-500',
        label: 'Terminal Command',
        getTarget: (s) => s.input?.command ? s.input.command.slice(0, 60) : '',
    },
    run_shell_command: {
        icon: Terminal, color: 'text-pink-500', dotColor: 'bg-pink-500',
        label: 'Terminal Command',
        getTarget: (s) => s.input?.command ? s.input.command.slice(0, 60) : '',
    },
};

const DEFAULT_CONFIG: ToolConfig = {
    icon: Zap, color: 'text-slate-400', dotColor: 'bg-slate-400',
    label: 'Processing',
    getTarget: (s) => {
        if (!s.input) return '';
        const vals = Object.values(s.input).filter(v => typeof v === 'string') as string[];
        const joined = vals.join(' ').slice(0, 50);
        return joined.length >= 50 ? joined + '…' : joined;
    },
};

function getConfig(tool?: string): ToolConfig {
    if (!tool) return DEFAULT_CONFIG;
    return TOOL_CONFIG[tool] || DEFAULT_CONFIG;
}

// Extract a compact result count/summary from output
function compactResult(step: ThinkingStep): string {
    const out = step.output;
    if (!out) return '';
    if (typeof out === 'string') {
        // Try to extract a count pattern like "15 resultados" or "X matches"
        const countMatch = out.match(/(\d+)\s*(resultado|result|match|document|trecho|chunk)/i);
        if (countMatch) return `${countMatch[1]} ${countMatch[2]}s`;
        // Short output — show as-is
        if (out.length <= 40) return out;
        return '';
    }
    if (typeof out === 'object' && out.count !== undefined) {
        return `${out.count} results`;
    }
    return '';
}

// ----------------------------------------------------------------------
// TIMELINE STEP — single compact line
// ----------------------------------------------------------------------

const TimelineStep: React.FC<{ step: ThinkingStep, isLast: boolean }> = ({ step, isLast }) => {
    const [showDetail, setShowDetail] = useState(false);
    const config = getConfig(step.tool);
    const Icon = config.icon;
    const target = config.getTarget(step);
    const label = step.title || config.label;
    const result = compactResult(step);

    const isRunning = step.status === 'in_progress' && isLast;
    const isError = step.status === 'error';

    // Has expandable detail?
    const hasDetail = (step.output && (typeof step.output === 'string'
        ? step.output.trim().length > 40
        : Object.keys(step.output).length > 0)) || step.input?.code || step.input?.command;

    return (
        <div className="group">
            <div
                className={`flex items-center gap-2.5 py-1.5 px-1 rounded-md transition-colors duration-150 ${
                    hasDetail ? 'cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/40' : ''
                }`}
                onClick={() => hasDetail && setShowDetail(!showDetail)}
            >
                {/* Timeline dot */}
                <div className="flex-shrink-0 relative">
                    <div className={`w-2 h-2 rounded-full transition-all duration-300 ${
                        isRunning ? 'bg-blue-500 animate-pulse' :
                        isError ? 'bg-red-500' :
                        config.dotColor
                    }`} />
                </div>

                {/* Icon */}
                <div className="flex-shrink-0">
                    <Icon className={`w-3.5 h-3.5 ${isError ? 'text-red-500' : isRunning ? 'text-blue-500' : config.color}`} />
                </div>

                {/* Label + target */}
                <div className="flex-1 min-w-0 flex items-baseline gap-1.5">
                    <span className={`text-[12px] font-medium whitespace-nowrap ${
                        isError ? 'text-red-600 dark:text-red-400' :
                        isRunning ? 'text-slate-700 dark:text-slate-200' :
                        'text-slate-600 dark:text-slate-400'
                    }`}>
                        {label}
                    </span>
                    {target && (
                        <span className="text-[11px] text-slate-400 dark:text-slate-500 truncate font-mono">
                            · {target}
                        </span>
                    )}
                    {result && !isRunning && (
                        <span className="text-[10px] text-slate-400 dark:text-slate-500 whitespace-nowrap">
                            · {result}
                        </span>
                    )}
                </div>

                {/* Status indicator */}
                <div className="flex-shrink-0">
                    {isRunning ? (
                        <span className="text-[9px] font-medium text-blue-500 bg-blue-50 dark:bg-blue-900/20 px-1.5 py-0.5 rounded-full">
                            ...
                        </span>
                    ) : isError ? (
                        <span className="text-[9px] text-red-500">✕</span>
                    ) : (
                        <CheckCircle2 className="w-3 h-3 text-green-400 dark:text-green-500 opacity-60" />
                    )}
                </div>

                {/* Expand indicator */}
                {hasDetail && (
                    <div className="flex-shrink-0 opacity-0 group-hover:opacity-60 transition-opacity">
                        {showDetail ? (
                            <ChevronDown className="w-3 h-3 text-slate-400" />
                        ) : (
                            <ChevronRight className="w-3 h-3 text-slate-400" />
                        )}
                    </div>
                )}
            </div>

            {/* Expandable detail panel */}
            {showDetail && hasDetail && (
                <div className="ml-[22px] mt-0.5 mb-1.5 flex flex-col gap-2">
                    {step.input?.code && (
                        <div className="text-[11px] font-mono text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-900 rounded-md px-3 py-2 border border-slate-200 dark:border-slate-800 max-h-[200px] overflow-y-auto whitespace-pre-wrap break-all">
                            <div className="text-[9px] font-semibold text-slate-500 mb-1 uppercase tracking-wider">Python code</div>
                            {step.input.code}
                        </div>
                    )}
                    {step.input?.command && (
                        <div className="text-[11px] font-mono text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-900 rounded-md px-3 py-2 border border-slate-200 dark:border-slate-800 max-h-[200px] overflow-y-auto whitespace-pre-wrap break-all">
                            <div className="text-[9px] font-semibold text-slate-500 mb-1 uppercase tracking-wider">Shell Command</div>
                            {step.input.command}
                        </div>
                    )}
                    {step.output && (
                        <div className="text-[11px] font-mono text-slate-500 dark:text-slate-400 bg-slate-50 dark:bg-slate-800/50 rounded-md px-3 py-2 border border-slate-100 dark:border-slate-700/50 max-h-[200px] overflow-y-auto whitespace-pre-wrap break-all">
                            <div className="text-[9px] font-semibold text-slate-400 mb-1 uppercase tracking-wider">Output</div>
                            {typeof step.output === 'string'
                                ? step.output.slice(0, 2000)
                                : JSON.stringify(step.output, null, 2).slice(0, 2000)}
                        </div>
                    )}
                </div>
            )}
        </div>
    );
};

// ----------------------------------------------------------------------
// MAIN COMPONENT
// ----------------------------------------------------------------------

const ThinkingSteps: React.FC<ThinkingStepsProps> = ({ steps, isThinking }) => {
    const [isExpanded, setIsExpanded] = useState(true);
    const scrollRef = useRef<HTMLDivElement>(null);

    // isThinking represents the active SSE stream connection. If it's false, the backend has finished emitting steps
    // completely. Even if some steps got stuck as 'in_progress', we must force isRunning to false to end the visualization.
    const isRunning = isThinking && steps.some(step => step.status === 'in_progress');

    // Filter to only user-visible actions — hide internal orchestration
    const actionSteps = steps.filter(step => {
        if (step.id === 'agent_done') return false;
        // Hide pure reasoning text — goes to Agent Trace only
        if (step.type === 'reasoning') return false;
        // Hide LLM calls — internal decision-making, not user-facing
        if (step.type === 'llm_call' || step.tool === 'llm_call') return false;
        // Hide tool_finish duplicates — tool_use already covers it after merge
        if (step.type === 'tool_finish') return false;
        // Hide internal merge/system steps
        if (step.tool === 'merge_worker_summaries') return false;
        if (step.id?.startsWith('l2_merge_')) return false;
        return true;
    });

    // Compute stats
    const toolCount = actionSteps.filter(s =>
        s.tool && s.tool !== 'submit_answer'
    ).length;

    // Auto-collapse when thinking finishes
    useEffect(() => {
        if (!isRunning) {
            setIsExpanded(false);
        }
    }, [isRunning]);

    // Auto-scroll when steps change
    useEffect(() => {
        if (isExpanded && scrollRef.current) {
            scrollRef.current.scrollTo({
                top: scrollRef.current.scrollHeight,
                behavior: 'smooth'
            });
        }
    }, [actionSteps.length, isExpanded]);

    if (actionSteps.length === 0 && !isThinking) return null;

    // Duration from metadata if available
    const lastStep = [...actionSteps].reverse().find(s => s.metadata?.duration_s);
    const totalDuration = lastStep?.metadata?.duration_s;

    return (
        <div className="flex flex-col max-w-3xl mb-2 pt-3.5">
            {/* Minimalist Accordion Header */}
            <button
                className={`group flex w-fit items-center gap-2 text-left transition-colors duration-200 rounded-md py-0.5 ${
                    isRunning
                        ? 'text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200'
                        : 'text-slate-400 hover:text-slate-600 dark:text-slate-500 dark:hover:text-slate-300'
                }`}
                onClick={() => setIsExpanded(!isExpanded)}
            >
                {isRunning ? (
                    <div className="flex items-center gap-2">
                        <span className="relative flex h-2 w-2">
                          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-slate-400 opacity-75"></span>
                          <span className="relative inline-flex rounded-full h-2 w-2 bg-slate-500"></span>
                        </span>
                        <span className="text-[13px] font-medium leading-none">Thinking and searching...</span>
                    </div>
                ) : (
                    <div className="flex items-center gap-1.5">
                        <Brain className="h-3.5 w-3.5 opacity-70" />
                        <span className="text-[13px] font-medium leading-none mt-[1px]">
                            Thought{totalDuration ? ` for ${Number(totalDuration).toFixed(1)}s` : ' and researched the context'}
                        </span>
                    </div>
                )}
            </button>

            {/* Collapsible timeline */}
            <div
                ref={scrollRef}
                className={`transition-all duration-300 ease-out overflow-y-auto ${
                    isExpanded ? 'max-h-[400px] opacity-100' : 'max-h-0 opacity-0'
                }`}
            >
                <div className="pl-2 border-l border-slate-200 dark:border-slate-700/50 ml-[7px] space-y-0.5 py-1">
                    {actionSteps.map((step, idx) => (
                        <TimelineStep key={step.id} step={step} isLast={idx === actionSteps.length - 1} />
                    ))}
                </div>
            </div>
        </div>
    );
};

export default ThinkingSteps;
