import React, { useState, useRef, useEffect } from 'react';
import { createPortal } from 'react-dom';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import CitationButton from './CitationButton';
import { getCitationRegex } from '../../utils/citationConstants';
import { resolveSourceByCitation } from '../../utils/citationUtils';

interface HoverTooltipProps {
    children: React.ReactNode;
    content: string | undefined | null;
    className?: string;
    enableMarkdown?: boolean;
    sources?: any[];
    onCitationClick?: (citation: any) => void;
}

const HoverTooltip: React.FC<HoverTooltipProps> = ({
    children,
    content,
    className,
    enableMarkdown = false,
    sources,
    onCitationClick
}) => {
    const [isVisible, setIsVisible] = useState(false);
    const [position, setPosition] = useState({ top: 0, left: 0, width: 0 });
    const triggerRef = useRef<HTMLDivElement>(null);
    const timeoutRef = useRef<NodeJS.Timeout | null>(null);

    const handleMouseEnter = () => {
        if (!content) return;

        if (timeoutRef.current) {
            clearTimeout(timeoutRef.current);
            timeoutRef.current = null;
        }

        if (triggerRef.current) {
            const rect = triggerRef.current.getBoundingClientRect();
            // Calculate best position (prefer bottom, flip if needed - simple bottom for now)
            setPosition({
                top: rect.bottom + 5,
                left: rect.left,
                width: rect.width
            });
            setIsVisible(true);
        }
    };

    const handleMouseLeave = () => {
        timeoutRef.current = setTimeout(() => {
            setIsVisible(false);
        }, 300); // 300ms delay to allow moving to tooltip
    };

    const formatCitations = (text: string) => {
        if (!text) return "";

        // Use simpler parsing logic consistent with ChatMessage but adapted for this context
        // Identify all unique citation IDs
        const citationMap = new Map<string, number>();
        let nextCitationIndex = 1;
        const newFormatRegex = getCitationRegex();
        let match;
        while ((match = newFormatRegex.exec(text)) !== null) {
            const id = match[1];
            const safeId = id.replace(/::/g, '_');
            if (!citationMap.has(safeId)) {
                citationMap.set(safeId, nextCitationIndex++);
            }
        }

        let instanceId = 0;
        let formatted = text.replace(getCitationRegex(), (match, ...args) => {
            const id = args[0];
            const page = args[1] || "";
            const lines = args[2];
            const safeId = id.replace(/::/g, '_');
            const cleanPage = page.replace(/[\[\]\s:]/g, '');
            const cleanLines = lines ? lines.replace(/[L\s:]/g, '') : '0-0';
            const sequentialId = citationMap.get(safeId) || safeId;
            // We encode the citation data into the href
            return `[${sequentialId}](citation:lookup:${safeId}:${cleanPage}:${cleanLines}:${instanceId++})`;
        });

        // Handle legacy format: [citation:ID|Source|Page|Lines]
        formatted = formatted.replace(/\[citation:([^|]+)\|([^|]+)\|([^|]+)(?:\|((?:[^\]]|\[[^\]]*\])+))?\]/g, (match, id, source, page, lines) => {
            const safeLines = lines ? lines.replace(/:/g, '') : '0-0';
            const cleanPage = page.replace(/:/g, '');
            const sequentialId = citationMap.get(id) || id;
            return `[${sequentialId}](citation:${source}:${cleanPage}:${safeLines}:${instanceId++})`;
        });

        // Handle simple [n] format
        if (sources && sources.length > 0) {
            formatted = formatted.replace(/\[(\d+)\](?!\(citation)/g, (match, id) => {
                const index = parseInt(id, 10) - 1;
                if (sources[index]) {
                    const source = sources[index];
                    const filename = source.filename || source.source_filename || 'unknown';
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

        return formatted;
    };

    return (
        <div
            ref={triggerRef}
            className={className}
            onMouseEnter={handleMouseEnter}
            onMouseLeave={handleMouseLeave}
        >
            {children}
            {isVisible && content && createPortal(
                <div
                    className="fixed z-[9999] bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-xl rounded-lg p-3 text-xs max-w-xl max-h-80 overflow-y-auto animate-in fade-in zoom-in-95 duration-100 dark:text-slate-300 text-slate-700"
                    style={{
                        top: position.top,
                        left: position.left,
                        minWidth: '350px'
                    }}
                    onMouseEnter={() => {
                        if (timeoutRef.current) {
                            clearTimeout(timeoutRef.current);
                            timeoutRef.current = null;
                        }
                    }}
                    onMouseLeave={handleMouseLeave}
                >
                    {enableMarkdown ? (
                        <div className="prose prose-sm max-w-none dark:prose-invert text-xs">
                            <ReactMarkdown
                                remarkPlugins={[remarkGfm]}
                                urlTransform={(url) => url.startsWith('citation:') ? url : url}
                                components={{
                                    a: ({ node, href, children, ...props }) => {
                                        const isCitation = href?.startsWith('citation:');
                                        if (isCitation && href) {
                                            const parts = href.replace('citation:', '').split(':');
                                            // Handle lookup protocol or direct filename
                                            let filename = parts[0];
                                            let page = parts[1];
                                            let lines = parts[2];

                                            // Simplistic lookup for generic tool
                                            if (filename === 'lookup') {
                                                const id = parts[1];
                                                page = parts[2];
                                                lines = parts[3];
                                                if (sources && Array.isArray(sources)) {
                                                    const resolved = resolveSourceByCitation({
                                                        sources,
                                                        citationKey: id,
                                                        filename,
                                                        page,
                                                    });
                                                    if (resolved.source) {
                                                        filename = resolved.source.filename || resolved.source.source_filename || 'Unknown';
                                                    }
                                                }
                                            }

                                            return (
                                                <CitationButton
                                                    index={children as string}
                                                    filename={filename}
                                                    page={page}
                                                    onClick={() => {
                                                        if (onCitationClick) {
                                                            onCitationClick({
                                                                source: filename,
                                                                page,
                                                                lines,
                                                                id: parts[1] // Original ID if lookup
                                                            });
                                                        }
                                                    }}
                                                />
                                            );
                                        }
                                        return <a href={href} target="_blank" rel="noopener noreferrer" className="text-blue-500 hover:underline" {...props}>{children}</a>;
                                    },
                                    code({ node, inline, className, children, ...props }: any) {
                                        return (
                                            <code className={`${className} bg-slate-100 dark:bg-slate-900 rounded px-1`} {...props}>
                                                {children}
                                            </code>
                                        );
                                    }
                                }}
                            >
                                {formatCitations(content)}
                            </ReactMarkdown>
                        </div>
                    ) : (
                        <div className="whitespace-pre-wrap">{content}</div>
                    )}
                </div>,
                document.body
            )}
        </div>
    );
};

export default HoverTooltip;
