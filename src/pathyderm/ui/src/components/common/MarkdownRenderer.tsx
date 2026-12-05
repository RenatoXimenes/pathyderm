import React, { useState, useEffect, useMemo } from 'react';
import ReactMarkdown from 'react-markdown';
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter';
import { vscDarkPlus } from 'react-syntax-highlighter/dist/esm/styles/prism';
import remarkGfm from 'remark-gfm';
import mermaid from 'mermaid';
import { ChevronDown, ChevronRight, Brain } from 'lucide-react';
import CitationButton from './CitationButton';
import { getCitationRegex } from '../../utils/citationConstants';
import { resolveSourceByCitation } from '../../utils/citationUtils';

// Helper for consistent XML tag coloring
const getTagColorClass = (tagName: string) => {
    const colors = [
        'text-pink-600 dark:text-pink-400', 
        'text-blue-600 dark:text-blue-400', 
        'text-green-600 dark:text-green-400', 
        'text-purple-600 dark:text-purple-400',
        'text-amber-600 dark:text-amber-400', 
        'text-indigo-600 dark:text-indigo-400', 
        'text-violet-600 dark:text-violet-400', 
        'text-emerald-600 dark:text-emerald-400',
        'text-cyan-600 dark:text-cyan-400', 
        'text-fuchsia-600 dark:text-fuchsia-400', 
        'text-orange-600 dark:text-orange-400', 
        'text-teal-600 dark:text-teal-400'
    ];
    let hash = 0;
    for (let i = 0; i < tagName.length; i++) {
        hash = tagName.charCodeAt(i) + ((hash << 5) - hash);
    }
    return colors[Math.abs(hash) % colors.length];
};

// Initialize mermaid (safe to call multiple times)
try {
    mermaid.initialize({
        startOnLoad: false,
        theme: 'dark',
        securityLevel: 'loose',
        fontFamily: 'monospace',
        suppressErrorRendering: true
    });
    
    // Globally prevent mermaid from injecting error SVGs into the DOM
    mermaid.setParseErrorHandler((err, hash) => {
        // Silently catch the error to prevent DOM pollution
        // console.warn("Mermaid parsing caught globally:", err?.message || err);
    });
} catch (e) {
    console.warn("Mermaid initialization warning:", e);
}

const MermaidChart: React.FC<{ code: string }> = ({ code }) => {
    const [svg, setSvg] = useState<string>('');
    const [hasError, setHasError] = useState(false);
    
    const id = useMemo(() => `mermaid-${Math.random().toString(36).substr(2, 9)}`, []);

    useEffect(() => {
        let isMounted = true;
        
        const renderChart = async () => {
            try {
                // Parse silently to avoid mermaid injecting error SVGs into the document body
                const parsed = await mermaid.parse(code, { suppressErrors: true });
                
                if (parsed === false) {
                    throw new Error("Mermaid syntax error (suppressed)");
                }
                
                const result = await mermaid.render(id, code);
                if (isMounted) {
                    setSvg(result.svg);
                    setHasError(false);
                }
            } catch (e) {
                if (isMounted) {
                    setHasError(true);
                }
                // Cleanup any injected error elements by mermaid globally just in case
                const errorElement = document.getElementById(`d${id}`);
                if (errorElement) errorElement.remove();
                
                // Sometimes mermaid injects with a generic id or class when it fails early
                document.querySelectorAll('svg[id^="dmermaid-"]').forEach(el => el.remove());
            }
        };

        if (code && code.trim()) {
            renderChart();
        }

        return () => { 
            isMounted = false; 
            const el = document.getElementById(`d${id}`);
            if (el) el.remove();
        };
    }, [code, id]);

    if (hasError || !svg) {
        return (
            <div className="bg-slate-50 dark:bg-slate-900 p-3 rounded border border-slate-200 dark:border-slate-700 overflow-x-auto text-xs text-slate-500 font-mono">
                <pre>{code}</pre>
            </div>
        );
    }

    return (
        <div 
            className="mermaid-rendered bg-slate-50 dark:bg-slate-900 p-2 rounded border border-slate-200 dark:border-slate-700 flex justify-center"
            dangerouslySetInnerHTML={{ __html: svg }}
        />
    );
};

interface MarkdownRendererProps {
    content: string;
    sources?: any[];
    chatId?: string; // Optional, might be generic ID for non-chat contexts
    onCitationClick?: (filename: string, page: string | number, chatId: string, index: number | string, lines?: string, instanceId?: string) => void;
    className?: string; // Allow styling overrides (e.g. prose-invert)
    disableCitations?: boolean;
    disableThinkParsing?: boolean;
}

const customUrlTransform = (url: string) => {
    if (url.startsWith('citation:')) return url;
    if (/^(https?|mailto|tel):/.test(url)) return url;
    return url;
};

const canonicalCitationId = (id: string) => id.replace(/^doc-(\d+)$/i, '$1').replace(/::/g, '_');

const citationSpanLength = (tag: string) => {
    const match = tag.match(/\|ln:\s*(\d+)(?:-(\d+))?/i);
    if (!match) return Number.POSITIVE_INFINITY;
    const start = Number(match[1]);
    const end = Number(match[2] || match[1]);
    if (Number.isNaN(start) || Number.isNaN(end)) return Number.POSITIVE_INFINITY;
    return Math.max(1, end - start + 1);
};

const collapseEquivalentAdjacentCitations = (text: string) => {
    const citation = String.raw`\[id_doc:\s*([a-zA-Z0-9_:-]+)(?:\|[^\]]+)?\]`;
    const pairRegex = new RegExp(`(${citation})\\s*([.,;:]?)\\s+(${citation})`, 'gi');

    let previous = '';
    let current = text;
    while (current !== previous) {
        previous = current;
        current = current.replace(pairRegex, (match, leftTag, leftId, punct, rightTag, rightId) => {
            if (canonicalCitationId(leftId) !== canonicalCitationId(rightId)) {
                return match;
            }
            const chosen = citationSpanLength(leftTag) <= citationSpanLength(rightTag)
                ? leftTag
                : rightTag;
            return `${chosen}${punct || ''}`;
        });
    }

    return current;
};

interface ThinkBlockProps {
    content: string;
    isStreaming: boolean;
    components: any;
}

const ThinkBlock: React.FC<ThinkBlockProps> = ({ content, isStreaming, components }) => {
    const [expanded, setExpanded] = useState(isStreaming);
    
    useEffect(() => {
        if (!isStreaming) {
            setExpanded(false);
        } else {
            setExpanded(true);
        }
    }, [isStreaming]);

    return (
        <div className="my-3 text-sm border border-slate-200 dark:border-slate-800 rounded-lg overflow-hidden bg-white/50 dark:bg-slate-900/50">
            <div 
                className="flex items-center gap-2 px-3 py-2 cursor-pointer select-none bg-slate-50 dark:bg-slate-800/80 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                onClick={() => setExpanded(!expanded)}
            >
                {expanded ? (
                    <ChevronDown className="w-4 h-4 text-slate-500" />
                ) : (
                    <ChevronRight className="w-4 h-4 text-slate-500" />
                )}
                <Brain className="w-4 h-4 text-slate-500" />
                <span className="font-semibold text-slate-600 dark:text-slate-400 font-mono text-xs uppercase tracking-wider">
                    Thinking
                </span>
                {isStreaming && (
                    <span className="flex h-2 w-2 relative ml-1 mb-0.5">
                        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-slate-400 opacity-75"></span>
                        <span className="relative inline-flex rounded-full h-2 w-2 bg-slate-500"></span>
                    </span>
                )}
            </div>
            {expanded && (
                <div className="px-4 py-3 border-t border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400 italic bg-white/30 dark:bg-slate-900/30 prose prose-sm max-w-none dark:prose-invert">
                    <ReactMarkdown 
                        remarkPlugins={[remarkGfm]}
                        components={components}
                        urlTransform={customUrlTransform}
                    >
                        {content}
                    </ReactMarkdown>
                </div>
            )}
        </div>
    );
};

const MarkdownRenderer: React.FC<MarkdownRendererProps> = ({
    content,
    sources = [],
    chatId = 'default',
    onCitationClick,
    className = "prose prose-sm max-w-none dark:prose-invert",
    disableCitations = false,
    disableThinkParsing = false
}) => {

    const formatCitations = (text: string) => {
        if (!text) return "";

        let preprocessed = text;

        // Strip invisible Unicode characters that LLMs inject inside citations
        // (Zero-Width Space U+200B, Zero-Width No-Break Space U+FEFF, etc.)
        // Also normalize non-breaking hyphens (U+2011) and en-dashes (U+2013) to regular hyphens
        preprocessed = preprocessed.replace(/[\u200B\u200C\u200D\uFEFF]/g, '');
        preprocessed = preprocessed.replace(/[\u2011\u2013\u2014]/g, '-');

        // Remove backticks around citations
        preprocessed = preprocessed.replace(/`+([\\[【](?:id_doc\s*:\s*)?[a-zA-Z0-9_:-]+(?:[^\]】]*)?[\\]】])`+/g, '$1');

        preprocessed = collapseEquivalentAdjacentCitations(preprocessed);

        // First pass: Identify all unique citation IDs in order of appearance
        const citationMap = new Map<string, number>();
        let nextCitationIndex = 1;

        // Regex for new format: [id_doc:ID|pag:P|ln:L] OR fallback [ID:P|ln:L] OR [ID|P]
        // We make "id_doc:" and "pag:" optional to catch LLM mistakes like [0:1|ln:11-12]
        // Also supports optionally escaped pipes \| typically found in markdown tables
        const newFormatRegex = getCitationRegex();
        let match;
        while ((match = newFormatRegex.exec(preprocessed)) !== null) {
            const id = match[1];
            // Accept any alphanumeric ID (regex already filters out non-ID-like text)
            const safeId = id.replace(/::/g, '_');
            if (/^[a-zA-Z0-9_-]+$/.test(safeId)) {
                if (!citationMap.has(safeId)) {
                    citationMap.set(safeId, nextCitationIndex++);
                }
            }
        }

        // Counter to distinguish different buttons in the same message
        let instanceId = 0;

        // Pre-process to collapse list-style citations into inline citations
        // Matches: \n * [id_doc...] or \n - [id_doc...] or \n 1. [id_doc...] and removes the newline and bullet
        preprocessed = preprocessed.replace(/(?:\n\s*(?:[-*]|\d+\.)\s*)?([\\[【](?:id_doc:\s*)?[^| :\\]+\s*\\?[:|]\s*(?:pag:\s*)?[^| \\\s]+\s*(?:\\?\|\s*ln:\s*[^\]】]+)?[\\]】])/g, (match, citation) => {
            // If the match started with a newline, return a space + the citation
            if (match.includes('\n')) {
                return ' ' + citation;
            }
            return match;
        });

        // Handle new format replacement
        let formatted = preprocessed.replace(getCitationRegex(), (match, ...args) => {
            const id = args[0];
            const page = args[1] || "";
            const lines = args[2];
            
            // Only convert if the ID is alphanumeric (regex already filters most false positives)
            const safeId = id.replace(/::/g, '_');
            if (!/^[a-zA-Z0-9_-]+$/.test(safeId)) {
                return match;
            }
            const cleanPage = page
                .replace(/[\s:\\]/g, '')
                .replace(/[【】]/g, '')
                .replace(/\[/g, '')
                .replace(/\]/g, ''); // Remove colons, backslashes and brackets
            const cleanLines = lines ? lines.replace(/[L\s:\\]/g, '') : '0-0';
            const sequentialId = citationMap.get(safeId) || safeId;
            return `[${sequentialId}](citation:lookup:${safeId}:${cleanPage}:${cleanLines}:${instanceId++})`;
        });

        // Handle legacy format: [citation:ID|Source|Page|Lines]
        formatted = formatted.replace(/\[citation:([^|]+)\|([^|]+)\|([^|]+)(?:\|((?:[^\]]|\[[^\]]*\])+))?\]/g, (match, id, source, page, lines) => {
            const safeLines = lines ? lines.replace(/:/g, '') : '0-0'; // Remove colons
            const cleanPage = page.replace(/:/g, '');
            const sequentialId = citationMap.get(id) || id;
            return `[${sequentialId}](citation:${source}:${cleanPage}:${safeLines}:${instanceId++})`;
        });

        // Handle legacy format: [n] -> look up in sources
                if (sources && sources.length > 0) {
            formatted = formatted.replace(/\[(\d+)\](?!\(citation)/g, (match, id) => {
                const index = parseInt(id, 10) - 1;
                if (sources[index]) {
                    const source = sources[index];
                    const filename = source.filename || 'unknown';
                    const page = source.page_number || '1';
                    const sStart = source.start_line ?? source.meta?.start_line;
                    const sEnd = source.end_line ?? source.meta?.end_line;
                    const lines = (sStart !== undefined && sEnd !== undefined) ? `${sStart}-${sEnd}` : '0-0';
                    return `[${id}](citation:${filename}:${page}:${lines}:${instanceId++})`;
                }
                return match;
            });
        }

        // Remove punctuation (commas, semicolons, periods) between consecutive citations
        formatted = formatted.replace(/\)(?:\s*[.,;]\s*)+(?=\[\d+\]\(citation:)/g, ') ');

        // Fix escaped citations: LLMs often escape brackets e.g. \[id_doc:...\]
        // This causes our generated [1](citation:...) to become \[1](citation:...)
        // which ReactMarkdown parses as raw text instead of a link. We must remove these backslashes.
        formatted = formatted.replace(/\\+\[(\d+)\]\(citation:/g, '[$1](citation:');
        formatted = formatted.replace(/\(citation:([^)]+)\)\\+/g, '(citation:$1)');

        // Fix LLM generating the raw link structure but with spaces or escapes
        formatted = formatted.replace(/\[\s*(\d+)\s*\]\s*\(\s*citation:([^)]+)\)/g, '[$1](citation:$2)');

        return formatted;
    };

    const mdComponents = useMemo(() => ({
        table: ({ node, className, ...props }: any) => (
            <div className="overflow-x-auto w-full mb-4 rounded-lg border border-slate-200 dark:border-slate-700">
                <table className={`${className || ''} min-w-full divide-y divide-slate-300 dark:divide-slate-700 m-0`} {...props} />
            </div>
        ),
        th: ({ node, className, ...props }: any) => (
            <th className={`${className || ''} px-4 py-2 bg-slate-50 dark:bg-slate-800 font-semibold text-slate-700 dark:text-slate-300 text-left`} {...props} />
        ),
        td: ({ node, className, ...props }: any) => (
            <td className={`${className || ''} px-4 py-2 border-t border-slate-200 dark:border-slate-700 break-words min-w-[150px]`} {...props} />
        ),
        code({ node, inline, className, children, ...props }: any) {
            const match = /language-(\w+)/.exec(className || '');
            const isMermaid = match && match[1] === 'mermaid';

            if (isMermaid) {
                return <MermaidChart code={String(children).replace(/\n$/, '')} />;
            }

            if (inline) {
                const contentStr = String(children);
                if (/^<\/?[\w-]+(?:>|\s[^>]*>)?$/.test(contentStr)) {
                    const tagNameMatch = contentStr.match(/^<\/?([\w-]+)/);
                    if (tagNameMatch) {
                        const colorClass = getTagColorClass(tagNameMatch[1]);
                        return <code className={`${className || ''} before:content-none after:content-none ${colorClass} bg-slate-100/50 dark:bg-slate-800/50 px-1.5 py-0.5 rounded-md text-[0.9em] font-mono font-semibold border border-transparent`} {...props}>{children}</code>;
                    }
                }
            }

            return !inline && match ? (
                <SyntaxHighlighter
                    style={vscDarkPlus}
                    language={match[1]}
                    PreTag="div"
                    {...props}
                >
                    {String(children).replace(/\n$/, '')}
                </SyntaxHighlighter>
            ) : (
                <code className={`${className || ''} before:content-none after:content-none bg-slate-100/80 dark:bg-slate-800/60 text-slate-700 dark:text-slate-300 px-1.5 py-0.5 rounded-md text-[0.9em] font-mono font-medium border border-slate-200/60 dark:border-slate-700/50`} {...props}>
                    {children}
                </code>
            );
        },
        a: ({ node, href, children, ...props }: any) => {
            const isCitation = href?.startsWith('citation:');

            if (isCitation && href) {
                const parts = href.replace('citation:', '').split(':');

                // Structure: filename:page:lines:instanceId
                let citationInstanceId = parts.length > 3 ? parts[parts.length - 1] : undefined;
                let filename = parts[0];
                let page = parts[1];
                let lines = parts[2];

                // Handle numeric filename (legacy index case)
                if (/^\d+$/.test(filename) && sources && sources.length > 0) {
                    const indexIdx = parseInt(filename);
                    const targetSource = sources[indexIdx] || sources[Number(children) - 1];
                    if (targetSource) {
                        filename = targetSource.filename || 'Unknown';
                    }
                }

                // Handle lookup protocol
                if (filename === 'lookup') {
                    // lookup:id:page:lines:instanceId
                    const id = parts[1];
                    page = parts[2];
                    lines = parts[3];

                    const resolved = resolveSourceByCitation({
                        sources,
                        citationKey: id,
                        filename: undefined,
                        page,
                        lines,
                    });
                    const targetSource = resolved.source;

                    if (targetSource) {
                        filename = targetSource.filename || targetSource.source_filename || 'Unknown';
                    } else {
                        filename = 'Unknown';
                    }
                }

                return (
                    <CitationButton
                        index={children as string}
                        filename={filename}
                        page={page}
                        onClick={() => {
                            if (onCitationClick) {
                                // Provide the correct index depending on whether it's a lookup or legacy
                                // Avoid passing NaN if the ID is a string hash!
                                let indexToPass: string | number = children as string;
                                if (!isNaN(Number(children))) {
                                    indexToPass = Number(children);
                                }

                                const lookupId = (parts[0] === 'lookup' && parts[1]) ? parts[1] : null;
                                if (lookupId !== null) {
                                    indexToPass = lookupId;
                                }

                                onCitationClick(filename, page, chatId, indexToPass, lines, citationInstanceId);
                            }
                        }}
                    />
                );
            }

            return <a href={href} className="text-blue-500 hover:underline" target="_blank" rel="noopener noreferrer" {...props}>{children}</a>;
        }
    }), [sources, chatId, onCitationClick]);

    const formattedContent = disableCitations ? content : formatCitations(content);
    // Split by <think>...</think> accounting for case-insensitivity and possible missing closing tag
    const parts = disableThinkParsing 
        ? [formattedContent] 
        : formattedContent.split(/(<think>[\s\S]*?(?:<\/think>|$))/gi);

    return (
        <div className={className}>
            {parts.map((part, idx) => {
                const lowerPart = part.toLowerCase();
                if (lowerPart.startsWith('<think>')) {
                    const isStreaming = !lowerPart.endsWith('</think>');
                    const thoughtContent = part.replace(/^<think>/i, '').replace(/<\/think>$/i, '');
                    return (
                        <ThinkBlock 
                            key={idx} 
                            content={thoughtContent} 
                            isStreaming={isStreaming} 
                            components={mdComponents} 
                        />
                    );
                }
                
                if (!part) return null; // skip empty parts

                return (
                    <ReactMarkdown
                        key={idx}
                        remarkPlugins={[remarkGfm]}
                        urlTransform={customUrlTransform}
                        components={mdComponents}
                    >
                        {part}
                    </ReactMarkdown>
                );
            })}
        </div>
    );
};

export default MarkdownRenderer;
