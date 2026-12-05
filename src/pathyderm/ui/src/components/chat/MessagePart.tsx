import React, { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter';
import { vscDarkPlus } from 'react-syntax-highlighter/dist/esm/styles/prism';
import {
    ChevronDown,
    ChevronRight,
    TerminalSquare,
    Loader2,
    Search,
    FileText,
    Database,
    Globe,
    Code,
    CheckCircle2,
    AlertTriangle,
    Brain
} from 'lucide-react';
import MarkdownRenderer from '../common/MarkdownRenderer';

// Types adapted from tool-call stream events
export type PartType = 'text' | 'reasoning' | 'tool' | 'file';

export interface PartData {
    id: string;
    type: PartType;
    content?: string;
    // Tool specific
    toolName?: string;
    toolArgs?: Record<string, any>;
    toolOutput?: string;
    toolStatus?: 'running' | 'completed' | 'error';
    // Logic
    isThinking?: boolean;
}

// ----------------------------------------------------------------------
// Tool Info Helper (Ported Logic)
// ----------------------------------------------------------------------
const getToolDisplayInfo = (name: string, args: any) => {
    const lowerName = name.toLowerCase();

    if (lowerName.includes('ls') || lowerName.includes('list')) {
        return { title: 'List Files', icon: TerminalSquare, color: 'text-slate-500' };
    }
    if (lowerName.includes('read') || lowerName.includes('cat')) {
        return { title: 'Read File', icon: FileText, color: 'text-blue-500', subtitle: args?.path || args?.filename };
    }
    if (lowerName.includes('grep') || lowerName.includes('search')) {
        return { title: 'Search', icon: Search, color: 'text-amber-500', subtitle: args?.pattern || args?.query };
    }
    if (lowerName.includes('edit') || lowerName.includes('write')) {
        return { title: 'Edit File', icon: Code, color: 'text-purple-500', subtitle: args?.path || args?.filename };
    }
    if (lowerName.includes('sql') || lowerName.includes('db')) {
        return { title: 'Database Query', icon: Database, color: 'text-emerald-500' };
    }
    if (lowerName.includes('web') || lowerName.includes('fetch')) {
        return { title: 'Web Fetch', icon: Globe, color: 'text-cyan-500', subtitle: args?.url };
    }

    return { title: name, icon: TerminalSquare, color: 'text-slate-500' };
};

// ----------------------------------------------------------------------
// Sub-Components
// ----------------------------------------------------------------------

const ToolPart: React.FC<{ part: PartData }> = ({ part }) => {
    const [expanded, setExpanded] = useState(part.toolStatus === 'running');
    const info = getToolDisplayInfo(part.toolName || 'Tool', part.toolArgs);
    const Icon = info.icon;
    const isRunning = part.toolStatus === 'running';
    const isError = part.toolStatus === 'error';

    return (
        <div className="message-part-tool mb-2 border border-slate-200 dark:border-slate-700 rounded-md overflow-hidden bg-white dark:bg-slate-900 w-fit max-w-full">
            {/* Header */}
            <div
                className="flex items-center gap-2 p-2 bg-slate-50 dark:bg-slate-800 cursor-pointer select-none hover:bg-slate-100 dark:hover:bg-slate-700/50 transition-colors"
                onClick={() => setExpanded(!expanded)}
            >
                <div className={`p-1 rounded ${isRunning ? 'animate-pulse bg-blue-100 dark:bg-blue-900' : ''}`}>
                    {isRunning ? <Loader2 className="w-4 h-4 animate-spin text-blue-500" /> :
                        isError ? <AlertTriangle className="w-4 h-4 text-red-500" /> :
                            <Icon className={`w-4 h-4 ${info.color}`} />}
                </div>

                <div className="flex-1 min-w-0 flex items-center gap-2">
                    <span className="font-mono text-sm font-medium text-slate-700 dark:text-slate-200 truncate">
                        {info.title}
                    </span>
                    {info.subtitle && (
                        <span className="font-mono text-xs text-slate-500 dark:text-slate-400 truncate opacity-70">
                            {info.subtitle}
                        </span>
                    )}
                </div>

                <div className="text-slate-400">
                    {expanded ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
                </div>
            </div>

            {/* Content */}
            {expanded && (
                <div className="p-3 border-t border-slate-200 dark:border-slate-700 text-xs font-mono overflow-x-auto bg-slate-50 dark:bg-black/20">
                    {/* Args */}
                    {part.toolArgs && Object.keys(part.toolArgs).length > 0 && (
                        <div className="mb-2 text-slate-500 dark:text-slate-400">
                            <span className="font-semibold text-slate-400">Input:</span>
                            <pre className="mt-1 whitespace-pre-wrap break-all opacity-80">
                                {JSON.stringify(part.toolArgs, null, 2)}
                            </pre>
                        </div>
                    )}

                    {/* Output */}
                    {part.toolOutput && (
                        <div>
                            <span className="font-semibold text-slate-400">Output:</span>
                            <pre className={`mt-1 whitespace-pre-wrap break-all ${isError ? 'text-red-500' : 'text-slate-600 dark:text-slate-300'}`}>
                                {part.toolOutput}
                            </pre>
                        </div>
                    )}
                </div>
            )}
        </div>
    );
};

const ReasoningPart: React.FC<{ part: PartData }> = ({ part }) => {
    return (
        <div className="message-part-reasoning pl-4 border-l-2 border-slate-200 dark:border-slate-700 my-2 py-1">
            <div className="flex items-center gap-2 text-slate-400 text-xs font-medium uppercase tracking-wider mb-1 select-none">
                <Brain className="w-3 h-3" />
                <span>Thinking</span>
            </div>
            <div className="prose prose-sm dark:prose-invert max-w-none text-slate-500/80 dark:text-slate-400/80 italic">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>
                    {part.content || ''}
                </ReactMarkdown>
            </div>
        </div>
    );
};

// ----------------------------------------------------------------------
// Main Component
// ----------------------------------------------------------------------

export const MessagePart: React.FC<{
    part: PartData;
    onCitationClick?: (filename: string, page: string | number, chatId: string, index: number | string, lines?: string, instanceId?: string) => void;
    sources?: any[];
    chatId?: string;
}> = ({ part, onCitationClick, sources, chatId }) => {
    switch (part.type) {
        case 'tool':
            return <ToolPart part={part} />;
        case 'reasoning':
            return <ReasoningPart part={part} />;
        case 'text':
        default:
            return (
                <div className="message-part-text mb-2 last:mb-0">
                    <MarkdownRenderer
                        content={part.content || ''}
                        className="prose dark:prose-invert max-w-none text-slate-800 dark:text-slate-100 leading-relaxed break-words"
                        onCitationClick={onCitationClick}
                        sources={sources}
                        chatId={chatId}
                    />
                </div>
            );
    }
};

export default MessagePart;
