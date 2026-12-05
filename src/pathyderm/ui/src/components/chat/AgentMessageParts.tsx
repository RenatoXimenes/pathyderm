import React, { useState, useMemo } from 'react';
import ReactMarkdown from 'react-markdown';
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter';
import { vscDarkPlus } from 'react-syntax-highlighter/dist/esm/styles/prism';
import {
    Sparkles,
    Globe,
    FileText,
    Paperclip,
    List,
    User,
    Terminal,
    CheckCircle,
    ChevronDown,
    ChevronRight,
    FilePlus,
    Edit,
    Layers,
    Search,
    FileSearch,
    Brain,
    AlertCircle,
    Clock,
    BookOpen,
    Send,
    Zap,
    Database,
    Eye,
    PenTool,
    ListChecks,
    MapPin,
    Filter,
    GitBranch,
    Users,
    Loader2
} from 'lucide-react';
import remarkGfm from 'remark-gfm';
import remarkBreaks from 'remark-breaks';

// --- Types ---

export interface ToolState {
    status: 'pending' | 'running' | 'completed' | 'error';
    input?: any;
    output?: any;
    error?: string;
    time?: {
        start: number;
        end?: number;
    };
    metadata?: any;
}

export interface PartData {
    id: string;
    type: 'text' | 'tool' | 'reasoning' | 'file';
    text?: string;
    tool?: string;
    state?: ToolState;
    filename?: string;
    mime?: string;
    url?: string;
}

interface PartProps {
    part: PartData;
    cwd?: string;
    isLast?: boolean;
    isSessionThinking?: boolean;
}

// --- Friendly Tool Names & Icons ---

interface ToolMeta {
    label: string;
    icon: React.ElementType;
    accentColor: string;   // for icon + subtle accents (tailwind text color)
    dotColor: string;      // small pill/dot color
}

const TOOL_META: Record<string, ToolMeta> = {
    pathrag_search: {
        label: 'Semantic Search',
        icon: Zap,
        accentColor: 'text-blue-600 dark:text-blue-400',
        dotColor: 'bg-blue-500',
    },
    exact_search: {
        label: 'Exact Search',
        icon: Zap,
        accentColor: 'text-amber-600 dark:text-amber-400',
        dotColor: 'bg-amber-500',
    },
    read_document: {
        label: 'Document Reading',
        icon: Zap,
        accentColor: 'text-blue-600 dark:text-blue-400',
        dotColor: 'bg-blue-500',
    },
    submit_answer: {
        label: 'Formulated Response',
        icon: CheckCircle,
        accentColor: 'text-emerald-600 dark:text-emerald-400',
        dotColor: 'bg-emerald-500',
    },
    list_documents: {
        label: 'Listing Documents',
        icon: Zap,
        accentColor: 'text-slate-600 dark:text-slate-400',
        dotColor: 'bg-slate-500',
    },
    manage_todos: {
        label: 'Planning',
        icon: ListChecks,
        accentColor: 'text-orange-600 dark:text-orange-400',
        dotColor: 'bg-orange-500',
    },
    grep: {
        label: 'Grep',
        icon: FileSearch,
        accentColor: 'text-amber-600 dark:text-amber-400',
        dotColor: 'bg-amber-500',
    },
    list: {
        label: 'Listing',
        icon: Layers,
        accentColor: 'text-slate-600 dark:text-slate-400',
        dotColor: 'bg-slate-400',
    },
    ls: {
        label: 'Listing',
        icon: Layers,
        accentColor: 'text-slate-600 dark:text-slate-400',
        dotColor: 'bg-slate-400',
    },
    read: {
        label: 'Reading',
        icon: Eye,
        accentColor: 'text-blue-600 dark:text-blue-400',
        dotColor: 'bg-blue-500',
    },
    read_file: {
        label: 'Reading',
        icon: Eye,
        accentColor: 'text-blue-600 dark:text-blue-400',
        dotColor: 'bg-blue-500',
    },
    bash: {
        label: 'Terminal',
        icon: Terminal,
        accentColor: 'text-pink-600 dark:text-pink-400',
        dotColor: 'bg-pink-500',
    },
    run_shell_command: {
        label: 'Terminal',
        icon: Zap,
        accentColor: 'text-pink-600 dark:text-pink-400',
        dotColor: 'bg-pink-500',
    },
    run_python: {
        label: 'Code Execution',
        icon: Zap,
        accentColor: 'text-yellow-600 dark:text-yellow-400',
        dotColor: 'bg-yellow-500',
    },
    edit: {
        label: 'Editing',
        icon: Zap,
        accentColor: 'text-purple-600 dark:text-purple-400',
        dotColor: 'bg-purple-500',
    },
    write: {
        label: 'Writing',
        icon: Zap,
        accentColor: 'text-green-600 dark:text-green-400',
        dotColor: 'bg-green-500',
    },
    task: {
        label: 'Task',
        icon: Zap,
        accentColor: 'text-yellow-600 dark:text-yellow-400',
        dotColor: 'bg-yellow-500',
    },
    locate_section: {
        label: 'Locating Section',
        icon: Zap,
        accentColor: 'text-teal-600 dark:text-teal-400',
        dotColor: 'bg-teal-500',
    },
    distill_context: {
        label: 'Analyzing Context',
        icon: Zap,
        accentColor: 'text-indigo-600 dark:text-indigo-400',
        dotColor: 'bg-indigo-500',
    },
    sql_query: {
        label: 'Database Query',
        icon: Zap,
        accentColor: 'text-cyan-600 dark:text-cyan-400',
        dotColor: 'bg-cyan-500',
    },
    spawn_worker: {
        label: 'Delegating Sub-Agent',
        icon: Zap,
        accentColor: 'text-violet-600 dark:text-violet-400',
        dotColor: 'bg-violet-500',
    },
    read_chunk_detail: {
        label: 'Detailed Reading',
        icon: Zap,
        accentColor: 'text-blue-600 dark:text-blue-400',
        dotColor: 'bg-blue-500',
    },
};

const DEFAULT_TOOL_META: ToolMeta = {
    label: 'Tool',
    icon: Zap,
    accentColor: 'text-slate-500 dark:text-slate-400',
    dotColor: 'bg-slate-400',
};

function getToolMeta(toolName?: string): ToolMeta {
    if (!toolName) return DEFAULT_TOOL_META;
    return TOOL_META[toolName] || { ...DEFAULT_TOOL_META, label: toolName };
}

// --- Helpers ---

function formatDuration(ms: number) {
    if (ms < 1000) return `${ms}ms`;
    return `${(ms / 1000).toFixed(2)}s`;
}

function stripWorkingDirectory(filePath?: string, workingDir?: string) {
    if (!filePath || !workingDir) return filePath;
    const prefix = workingDir.endsWith('/') ? workingDir : workingDir + '/';
    if (filePath === workingDir) return '';
    if (filePath.startsWith(prefix)) return filePath.slice(prefix.length);
    return filePath;
}

function flattenToolArgs(obj: any, prefix = ''): [string, any][] {
    const entries: [string, any][] = [];
    if (typeof obj !== 'object' || obj === null) return entries;
    for (const [key, value] of Object.entries(obj)) {
        const path = prefix ? `${prefix}.${key}` : key;
        if (value !== null && typeof value === 'object' && !Array.isArray(value)) {
            entries.push(...flattenToolArgs(value, path));
        } else {
            entries.push([path, value]);
        }
    }
    return entries;
}

function cleanBashCommand(cmd: string | undefined): string | undefined {
    if (!cmd) return cmd;
    let cleaned = cmd;
    cleaned = cleaned.replace(/^([a-zA-Z_][a-zA-Z0-9_]*=(?:'[^\\']*'|"[^\\\"]*"|\S+)\s*)+/, '');
    const pyMatch = cleaned.match(/(?:^|\s)(?:\S*\/)?([^\s]+\.py)(?:\s+|$)(.*)/);
    if (pyMatch) return pyMatch[1] + (pyMatch[2] ? ' ' + pyMatch[2] : '');
    return cleaned;
}

// Target display string from tool input
function getToolTarget(toolName?: string, input?: any): string | undefined {
    if (!input) return undefined;
    switch (toolName) {
        case 'pathrag_search':
        case 'exact_search':
            return input.query || input.pattern || undefined;
        case 'read_document':
            return input.document_id ? `Document #${input.document_id}` : undefined;
        case 'list_documents':
        case 'submit_answer':
        case 'manage_todos':
            return undefined;
        case 'grep':
            return input.pattern ? `"${input.pattern}"` : undefined;
        case 'run_shell_command':
            return cleanBashCommand(input.command);
        case 'run_python':
            return input.rationale ? input.rationale.slice(0, 60) + '...' : undefined;
        case 'read':
        case 'read_file':
            return input.filePath || input.path || undefined;
        case 'list':
        case 'ls':
            return input.path || '.';
        case 'edit':
            return input.target_file || input.file || undefined;
        default: {
            const vals = Object.values(input || {}).filter(v => typeof v === 'string');
            const combined = vals.join(' ');
            return combined.length > 60 ? combined.substring(0, 57) + '...' : (combined || undefined);
        }
    }
}

// --- Subcomponents ---

const ResultsButton: React.FC<{
    children: React.ReactNode;
    showCopy?: string;
    hideCopy?: string;
    defaultOpen?: boolean;
}> = ({ children, showCopy = 'Show result', hideCopy = 'Hide', defaultOpen = false }) => {
    const [isOpen, setIsOpen] = useState(defaultOpen);

    return (
        <div className="mt-1.5">
            <button
                onClick={() => setIsOpen(!isOpen)}
                className="flex items-center gap-1 text-[11px] font-medium text-slate-400 dark:text-slate-500 hover:text-blue-500 dark:hover:text-blue-400 transition-colors duration-150"
            >
                <ChevronRight size={10} className={`transition-transform duration-200 ${isOpen ? 'rotate-90' : ''}`} />
                <span>{isOpen ? hideCopy : showCopy}</span>
            </button>
            <div className={`transition-all duration-300 ease-out overflow-hidden ${isOpen ? 'max-h-[500px] opacity-100 mt-1.5' : 'max-h-0 opacity-0'}`}>
                {isOpen && <div className="rounded-lg overflow-hidden">{children}</div>}
            </div>
        </div>
    );
};

const ContentCode: React.FC<{ code: string; lang?: string }> = ({ code, lang = 'text' }) => (
    <div className="rounded-lg overflow-hidden text-sm border border-slate-200 dark:border-slate-700/40 max-h-64 overflow-y-auto overflow-x-auto w-full">
        <SyntaxHighlighter
            language={lang}
            style={vscDarkPlus}
            customStyle={{
                margin: 0,
                padding: '0.75rem 1rem',
                borderRadius: '0',
                fontSize: '0.8rem',
                lineHeight: '1.5',
                background: '#1a1a2e'
            }}
            wrapLongLines={true}
        >
            {code}
        </SyntaxHighlighter>
    </div>
);

const ContentText: React.FC<{ text: string; className?: string }> = ({ text, className = '' }) => {
    const isJson = useMemo(() => {
        try {
            const trimmed = text.trim();
            if ((trimmed.startsWith('{') && trimmed.endsWith('}')) || (trimmed.startsWith('[') && trimmed.endsWith(']'))) {
                JSON.parse(trimmed);
                return true;
            }
            return false;
        } catch { return false; }
    }, [text]);

    if (isJson) {
        try {
            const formatted = JSON.stringify(JSON.parse(text), null, 2);
            return <ContentCode code={formatted} lang="json" />;
        } catch { }
    }

    return (
        <div className={`whitespace-pre-wrap font-mono text-[11px] text-slate-500 dark:text-slate-400 w-full overflow-x-auto leading-relaxed ${className}`}>
            {text}
        </div>
    );
};


// --- Unified Tool Card (Google-minimal style) ---

const ToolCard: React.FC<PartProps> = ({ part }) => {
    const { state } = part;
    if (!state) return null;

    const meta = getToolMeta(part.tool);
    const Icon = meta.icon;
    const target = getToolTarget(part.tool, state.input);
    const isRunning = state.status === 'running';
    const isError = state.status === 'error';
    const isCompleted = state.status === 'completed';

    // submit_answer — clean compact badge
    if (part.tool === 'submit_answer') {
        return (
            <div className="animate-reason-in flex items-center gap-2 py-1.5 my-0.5">
                <CheckCircle size={14} className="text-emerald-500" />
                <span className="text-[12px] font-medium text-emerald-600 dark:text-emerald-400">Answer formulated</span>
            </div>
        );
    }

    const outputText = typeof state.output === 'string' ? state.output :
        (state.output ? JSON.stringify(state.output, null, 2) : '');

    // manage_todos — auto-expand output
    const shouldAutoExpand = part.tool === 'manage_todos';

    return (
        <div className={`animate-reason-in my-1 ${isRunning ? 'reasoning-tool-running' : ''}`}>
            {/* Header — clean inline layout */}
            <div className="flex items-center gap-2 py-1.5">
                {isRunning ? (
                    <Clock size={14} className="text-blue-500 animate-spin" style={{ animationDuration: '2s' }} />
                ) : isError ? (
                    <AlertCircle size={14} className="text-red-500" />
                ) : (
                    <Icon size={14} className={meta.accentColor} />
                )}

                <span className={`text-[12.5px] font-medium ${isError ? 'text-red-600 dark:text-red-400' : 'text-slate-700 dark:text-slate-300'}`}>
                    {meta.label}
                </span>

                {target && (
                    <span className="text-[11px] font-mono text-slate-400 dark:text-slate-500 truncate max-w-[300px]" title={target}>
                        {target}
                    </span>
                )}

                {isRunning && (
                    <span className="text-[9px] font-semibold text-blue-500 uppercase tracking-wider ml-auto">
                        running...
                    </span>
                )}
            </div>

            {/* Input / Code Details */}
            {state.input?.code && (
                <div className="pl-6 mb-2 mt-1">
                    <div className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider mb-1">Python</div>
                    <ContentCode code={state.input.code} lang="python" />
                </div>
            )}
            {state.input?.command && (
                <div className="pl-6 mb-2 mt-1">
                    <div className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider mb-1">Command</div>
                    <ContentCode code={state.input.command} lang="bash" />
                </div>
            )}

            {/* Output */}
            {outputText && !isRunning && (
                <div className="pl-6">
                    <ResultsButton defaultOpen={shouldAutoExpand}>
                        <ContentText text={outputText} />
                    </ResultsButton>
                </div>
            )}

            {/* Error */}
            {isError && state.error && (
                <div className="ml-5 mt-1 text-[11px] text-red-500 font-mono bg-red-50 dark:bg-red-900/10 border border-red-200 dark:border-red-800/30 p-2 rounded-lg">
                    {state.error}
                </div>
            )}
        </div>
    );
};


// --- Reasoning / Thinking Block ---

// --- Reasoning Text Sanitizer ---
// Replaces technical tool names in reasoning prose so users see friendly labels
const TOOL_NAME_REPLACEMENTS: [RegExp, string][] = [
    [/\bpathrag_search\b/gi, 'Semantic Search'],
    [/\bexact_search\b/gi, 'Exact Search'],
    [/\bread_document\b/gi, 'Document Reading'],
    [/\blist_documents\b/gi, 'Document Listing'],
    [/\blocate_section\b/gi, 'Section Lookup'],
    [/\bdistill_context\b/gi, 'Context Analysis'],
    [/\bsql_query\b/gi, 'Database Query'],
    [/\bspawn_worker\b/gi, 'Worker Delegation'],
    [/\bsubmit_answer\b/gi, 'Final Answer'],
    [/\bsubmit_worker\b/gi, 'Worker Completion'],
    [/\bmanage_todos\b/gi, 'Task Management'],
    [/\bread_chunk_detail\b/gi, 'Detailed Reading'],
    // Clean up meta-phrases the LLM often generates
    [/(?:Primeiramente, )?[Vv]ou usar a ferramenta\s*/gi, 'Vou usar '],
    [/(?:a )?ferramenta\s+/gi, ''],
    [/\btool\s+/gi, ''],
];

function sanitizeReasoningText(text: string | undefined): string {
    if (!text) return '';
    let result = text;
    
    // Converts python script hallucinations from LLM (e.g. [run_python(code="...")])
    // in real markdown code blocks for ReactMarkdown to render the black prompt.
    result = result.replace(/\[\s*run_python\s*\(\s*code=["']([\s\S]*?)["']\s*\)\s*\]/g, (match, code) => {
        // LLM often spits out escaped newlines like "\\n" when trying
        // make a false function call in text. Converting to actual \n:
        const unescaped = code.replace(/\\n/g, '\n').replace(/\\"/g, '"').replace(/\\'/g, "'");
        return `\n\n\`\`\`python\n${unescaped}\n\`\`\`\n\n`;
    });

    for (const [pattern, replacement] of TOOL_NAME_REPLACEMENTS) {
        result = result.replace(pattern, replacement);
    }
    return result;
}

export const ThinkingBlock: React.FC<{ text?: string; isStreaming?: boolean; isLast?: boolean; title?: string; isSessionThinking?: boolean }> = ({ text, isStreaming, isLast, title, isSessionThinking }) => {
    const sanitized = sanitizeReasoningText(text);

    // Progressive text reveal: stream characters smoothly when new text arrives
    // All hooks MUST be above any early return (React Rules of Hooks)
    const [visibleText, setVisibleText] = useState('');
    const cursorRef = React.useRef(0);
    const rafRef = React.useRef<number | null>(null);
    const containerRef = React.useRef<HTMLDivElement>(null);
    // Track if this is the initial mount — historical messages skip animation
    const mountedRef = React.useRef(false);

    React.useEffect(() => {
        const fullText = sanitized || '';

        // First mount: if text already exists (historical message from DB),
        // show it instantly — no typewriter for old messages
        if (!mountedRef.current) {
            mountedRef.current = true;
            // If the chat session is NOT currently thinking, this is a historical load 
            // or an old block. We can show it instantly.
            if (!isSessionThinking && fullText) {
                cursorRef.current = fullText.length;
                setVisibleText(fullText);
                return;
            }
        }

        // NOT the last block anymore → a new block appeared below us.
        // Show all text instantly to avoid two typewriters running in parallel (vertigo).
        if (!isLast && fullText) {
            if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
            cursorRef.current = fullText.length;
            setVisibleText(fullText);
            return;
        }

        // Nothing to reveal
        if (!fullText) {
            cursorRef.current = 0;
            setVisibleText('');
            return;
        }

        // Already fully revealed
        if (cursorRef.current >= fullText.length) {
            setVisibleText(fullText);
            return;
        }

        // ── Progressive reveal animation ──
        // ~180 chars/sec at 60fps. Each rAF advances a few characters.
        const CHARS_PER_FRAME = 3;
        let cancelled = false;

        const tick = () => {
            if (cancelled) return;
            cursorRef.current = Math.min(cursorRef.current + CHARS_PER_FRAME, fullText.length);

            // Avoid splitting on markdown-sensitive characters
            let end = cursorRef.current;
            if (end < fullText.length) {
                const ch = fullText[end - 1];
                if (ch === '[' || ch === '(' || ch === '*' || ch === '_') {
                    end = Math.max(end - 1, 0);
                    cursorRef.current = end;
                }
            }

            setVisibleText(fullText.slice(0, end));

            // Auto-scroll the parent reasoning panel
            if (containerRef.current) {
                const panel = containerRef.current.closest('.reasoning-scroll-panel');
                if (panel) panel.scrollTop = panel.scrollHeight;
            }

            if (cursorRef.current < fullText.length) {
                rafRef.current = requestAnimationFrame(tick);
            }
        };

        rafRef.current = requestAnimationFrame(tick);

        return () => {
            cancelled = true;
            if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
        };
    }, [sanitized, isLast]);

    const isRevealing = visibleText.length < (sanitized || '').length;

    // Early return AFTER all hooks
    if (!visibleText && !isStreaming) return null;

    return (
        <div className="reasoning-text-block group/thinking my-2 mb-4" ref={containerRef}>
            <div className="flex items-center gap-2 text-indigo-500 dark:text-indigo-400 text-[11px] font-semibold uppercase tracking-wider mb-2 ml-1 select-none opacity-90">
                <Brain className="w-3.5 h-3.5" />
                <span>{title || 'Reason for the AI'}</span>
                {(isStreaming || isRevealing) && <span className="animate-pulse">...</span>}
            </div>
            <div className="px-3 border-l-[2px] border-indigo-200/50 dark:border-indigo-500/30 animate-reason-in ml-[5px]">
                <div className={`reasoning-text-content text-slate-600 dark:text-slate-300 text-[13px] leading-[1.6]`}>
                <ReactMarkdown
                    remarkPlugins={[remarkGfm, remarkBreaks]}
                    components={{
                        p: ({ node, ...props }) => <p {...props} className="mb-2 last:mb-0" />,
                        ul: ({ node, ...props }) => <ul {...props} className="list-disc pl-5 mb-2 space-y-0.5" />,
                        ol: ({ node, ...props }) => <ol {...props} className="list-decimal pl-5 mb-2 space-y-0.5" />,
                        li: ({ node, ...props }) => <li {...props} className="text-[12.5px]" />,
                        strong: ({ node, ...props }) => <strong {...props} className="font-semibold text-slate-700 dark:text-slate-300 font-sans" />,
                        code: ({ node, inline, className, children, ...props }: any) => {
                            return inline ? (
                                <code className="bg-slate-100 dark:bg-slate-800 rounded px-1.5 py-0.5 text-[11.5px] text-indigo-600 dark:text-indigo-300 font-mono" {...props}>{children}</code>
                            ) : (
                                <code className="block bg-slate-50 dark:bg-slate-900/40 rounded-lg p-3 text-[11.5px] text-slate-600 dark:text-slate-300 font-mono my-2 border border-slate-200 dark:border-slate-800/60 overflow-x-auto" {...props}>{children}</code>
                            )
                        }
                    }}
                >
                    {visibleText}
                </ReactMarkdown>
                {isRevealing && (
                    <span className="inline-block w-[2px] h-[14px] bg-indigo-400 dark:bg-indigo-300 animate-pulse ml-0.5 align-text-bottom" />
                )}
                {!isRevealing && isLast && isSessionThinking && (
                    <div className="mt-3 flex items-center text-indigo-400/80 dark:text-indigo-500/80 text-[11.5px] font-semibold italic animate-in fade-in duration-500">
                        <Loader2 className="w-3 h-3 mr-1.5 animate-spin" />
                        Trabalhando<span className="animate-pulse tracking-widest ml-0.5">...</span>
                    </div>
                )}
            </div>
        </div>
        </div>
    );
};


// --- Main Export ---

export const AgentMessagePart: React.FC<PartProps> = (props) => {
    const { part, isSessionThinking, isLast } = props;

    if (part.type === 'reasoning') {
        const isLLMThought = part.id?.startsWith('agent_thought_') || (part.tool === 'AI Reasoning' || part.tool === 'Pensamento da IA');

        if (isLLMThought) {
            return <ThinkingBlock text={part.text} isStreaming={isLast} isLast={isLast} title="Reason for the AI" isSessionThinking={isSessionThinking} />;
        }

        // System Orchestration Step (e.g. citefix, routing, validation)
        return (
            <div className="flex items-start gap-2 py-1.5 my-1 ml-1 opacity-80 animate-reason-in">
                <Sparkles className="w-3.5 h-3.5 mt-[2px] text-violet-500 dark:text-violet-400 shrink-0" />
                <div className="flex flex-col min-w-0">
                    <span className="text-[11px] font-semibold text-violet-600 dark:text-violet-400 uppercase tracking-wider">
                        {part.tool || 'System'}
                    </span>
                    {part.text && (
                        <span className="text-[12px] text-slate-500 dark:text-slate-400 leading-snug mt-0.5">
                            {sanitizeReasoningText(part.text)}
                        </span>
                    )}
                </div>
            </div>
        );
    }

    if (part.type === 'tool') {
        return <ToolCard {...props} />;
    }

    return null;
};

export default AgentMessagePart;
