import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
    Search, X, FileText, Loader2, ChevronDown, ChevronRight,
    CaseSensitive, WholeWord, Regex, Sparkles, BookOpen, Send
} from 'lucide-react';
import { documentAPI, promptAPI } from '../../services/api';
import ReactMarkdown from 'react-markdown';
import rehypeRaw from 'rehype-raw';
import remarkGfm from 'remark-gfm';

interface SearchMatch {
    line_number: number;
    line_content: string;
    match_start: number;
    match_end: number;
}

interface SearchResult {
    document_id: number;
    filename: string;
    match_count: number;
    matches: SearchMatch[];
}

interface DocumentInfo {
    id: number;
    filename: string;
}

interface ManualSearchTabProps {
    folderId?: string | null;
    documentId?: string | null;
    allSources?: any[];
}

const ManualSearchTab: React.FC<ManualSearchTabProps> = ({
    folderId,
    documentId,
    allSources,
}) => {
    // ── Mode ──
    const [mode, setMode] = useState<'manual' | 'ai'>('manual');

    // ── Manual Search State ──
    const [query, setQuery] = useState('');
    const [caseSensitive, setCaseSensitive] = useState(false);
    const [wholeWord, setWholeWord] = useState(false);
    const [useRegex, setUseRegex] = useState(false);
    const [searching, setSearching] = useState(false);
    const [results, setResults] = useState<SearchResult[]>([]);
    const [expandedDocs, setExpandedDocs] = useState<Set<number>>(new Set());
    const [selectedMatch, setSelectedMatch] = useState<{
        docId: number;
        lineNumber: number;
    } | null>(null);

    // ── Document Content Viewer ──
    const [viewingDocId, setViewingDocId] = useState<number | null>(null);
    const [viewingContent, setViewingContent] = useState<string | null>(null);
    const [loadingContent, setLoadingContent] = useState(false);
    const contentRef = useRef<HTMLDivElement>(null);

    // ── AI Mode State ──
    const [aiQuery, setAiQuery] = useState('');
    const [aiResponse, setAiResponse] = useState('');
    const [aiStreaming, setAiStreaming] = useState(false);
    const [documents, setDocuments] = useState<DocumentInfo[]>([]);
    const [selectedDocIds, setSelectedDocIds] = useState<Set<number>>(new Set());
    const [docsLoaded, setDocsLoaded] = useState(false);

    const inputRef = useRef<HTMLInputElement>(null);
    const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

    // ── Load documents list for checkboxes ──
    useEffect(() => {
        const loadDocs = async () => {
            try {
                const res = await documentAPI.getDocuments(folderId || null);
                const docs = (res.data.documents || [])
                    .filter((d: any) => d.status === 'completed')
                    .map((d: any) => ({ id: d.id, filename: d.filename }));
                setDocuments(docs);
                // Default: all selected
                setSelectedDocIds(new Set(docs.map((d: DocumentInfo) => d.id)));
                setDocsLoaded(true);
            } catch {
                setDocuments([]);
                setDocsLoaded(true);
            }
        };
        loadDocs();
    }, [folderId]);

    // ── Debounced Search ──
    const performSearch = useCallback(async (searchQuery: string) => {
        if (!searchQuery || searchQuery.length < 2) {
            setResults([]);
            setSearching(false);
            return;
        }
        setSearching(true);
        try {
            const res = await documentAPI.searchDocuments(searchQuery, {
                case_sensitive: caseSensitive,
                whole_word: wholeWord,
                regex: useRegex,
                folder_id: folderId || null,
            });
            const searchResults = res.data.results || [];
            setResults(searchResults);
            // Auto-expand all files (VS Code behavior)
            setExpandedDocs(new Set(searchResults.map((r: SearchResult) => r.document_id)));
        } catch (err) {
            console.error('Search failed:', err);
            setResults([]);
        } finally {
            setSearching(false);
        }
    }, [caseSensitive, wholeWord, useRegex, folderId]);

    useEffect(() => {
        if (mode !== 'manual') return;
        if (debounceRef.current) clearTimeout(debounceRef.current);
        debounceRef.current = setTimeout(() => {
            performSearch(query);
        }, 400);
        return () => {
            if (debounceRef.current) clearTimeout(debounceRef.current);
        };
    }, [query, caseSensitive, wholeWord, useRegex, mode, performSearch]);

    // ── Toggle expanded document ──
    const toggleDoc = (docId: number) => {
        setExpandedDocs(prev => {
            const next = new Set(prev);
            if (next.has(docId)) next.delete(docId);
            else next.add(docId);
            return next;
        });
    };

    // ── View document content with highlights ──
    const viewDocumentContent = async (docId: number, lineNumber?: number) => {
        if (viewingDocId === docId && !lineNumber) {
            setViewingDocId(null);
            setViewingContent(null);
            return;
        }
        setViewingDocId(docId);
        setLoadingContent(true);
        try {
            const res = await documentAPI.getDocumentExtractedText(String(docId));
            let content = res.data.content || '';
            setViewingContent(content);
            if (lineNumber) {
                setSelectedMatch({ docId, lineNumber });
            }
        } catch {
            setViewingContent('Error loading content');
        } finally {
            setLoadingContent(false);
        }
    };

    // ── Scroll to match when content loads or selected match changes ──
    useEffect(() => {
        if (!selectedMatch || !contentRef.current || !viewingContent) return;
        setTimeout(() => {
            const marks = contentRef.current?.querySelectorAll('.manual-search-highlight');
            if (marks && marks.length > 0) {
                marks[0].scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
        }, 200);
    }, [selectedMatch, viewingContent]);

    // ── Highlight content with matches ──
    const getHighlightedContent = (): string => {
        if (!viewingContent || !query) return viewingContent || '';

        try {
            // First escape regular expression characters in query
            const escaped = query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

            let flexiblePatternStr = escaped;

            // If case-insensitive, we can optionally make accents flexible 
            // to match DB unaccent behavior
            if (!caseSensitive) {
                const accentMap: Record<string, string> = {
                    'a': '[aáàãâäAÁÀÃÂÄ]', 'e': '[eéèêëEÉÈÊË]', 'i': '[iíìîïIÍÌÎÏ]',
                    'o': '[oóòõôöOÓÒÕÔÖ]', 'u': '[uúùûüUÚÙÛÜ]', 'c': '[cçCÇ]', 'n': '[nñNÑ]'
                };
                flexiblePatternStr = escaped.toLowerCase().split('').map(char => {
                    return accentMap[char] || char;
                }).join('');
            }

            const patternStr = wholeWord ? `\\b${flexiblePatternStr}\\b` : flexiblePatternStr;
            const flags = caseSensitive ? 'g' : 'gi';
            const pattern = new RegExp(patternStr, flags);

            return viewingContent.replace(pattern, (match) =>
                `<mark class="manual-search-highlight bg-amber-300 dark:bg-amber-500/60 text-slate-900 dark:text-white rounded px-0.5 font-semibold">${match}</mark>`
            );
        } catch {
            return viewingContent;
        }
    };

    // ── AI Mode: Send Query ──
    const sendAiQuery = async () => {
        if (!aiQuery.trim() || aiStreaming) return;
        setAiStreaming(true);
        setAiResponse('');

        const docIds = Array.from(selectedDocIds).map(String);

        try {
            await promptAPI.generateValueStream(
                {
                    prompt: aiQuery,
                    folder_id: folderId ? Number(folderId) : null,
                    document_ids: docIds.length > 0 ? docIds : undefined,
                },
                (event) => {
                    if (event.type === 'token' && event.content) {
                        setAiResponse(prev => prev + event.content);
                    } else if (event.type === 'done' || event.type === 'error') {
                        setAiStreaming(false);
                    }
                }
            );
        } catch {
            setAiResponse(prev => prev || 'Failed to process the AI query.');
        } finally {
            setAiStreaming(false);
        }
    };

    // ── Toggle doc checkbox ──
    const toggleDocCheckbox = (docId: number) => {
        setSelectedDocIds(prev => {
            const next = new Set(prev);
            if (next.has(docId)) next.delete(docId);
            else next.add(docId);
            return next;
        });
    };

    const totalMatches = results.reduce((sum, r) => sum + r.match_count, 0);

    return (
        <div className="h-full flex flex-col bg-white dark:bg-slate-900">
            {/* ── Mode Toggle ── */}
            <div className="p-2 border-b border-slate-100 dark:border-slate-700 shrink-0">
                <div className="flex bg-slate-100 dark:bg-slate-800 p-0.5 rounded-lg">
                    <button
                        onClick={() => setMode('manual')}
                        className={`flex-1 flex items-center justify-center gap-1.5 px-2 py-1.5 text-[10px] font-semibold rounded-md transition-all ${mode === 'manual'
                            ? 'bg-white dark:bg-slate-700 text-slate-800 dark:text-white shadow-sm'
                            : 'text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-300'
                            }`}
                    >
                        <Search className="w-3 h-3" />
                        Manual Search
                    </button>
                    <button
                        onClick={() => setMode('ai')}
                        className={`flex-1 flex items-center justify-center gap-1.5 px-2 py-1.5 text-[10px] font-semibold rounded-md transition-all ${mode === 'ai'
                            ? 'bg-white dark:bg-slate-700 text-slate-800 dark:text-white shadow-sm'
                            : 'text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-300'
                            }`}
                    >
                        <Sparkles className="w-3 h-3" />
                        AI Search
                    </button>
                </div>
            </div>

            {mode === 'manual' ? (
                <>
                    {/* ── Search Input ── */}
                    <div className="p-2 border-b border-slate-100 dark:border-slate-700 shrink-0 space-y-1.5">
                        <div className="relative flex items-center gap-1">
                            <div className="relative flex-1">
                                <Search className="absolute left-2 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-slate-400" />
                                <input
                                    ref={inputRef}
                                    type="text"
                                    value={query}
                                    onChange={(e) => setQuery(e.target.value)}
                                    placeholder="Searching documents..."
                                    className="w-full pl-7 pr-7 py-1.5 text-xs bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-md focus:outline-none focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500 text-slate-800 dark:text-slate-200 placeholder:text-slate-400"
                                    autoFocus
                                />
                                {query && (
                                    <button
                                        onClick={() => { setQuery(''); setResults([]); setViewingDocId(null); }}
                                        className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-300"
                                    >
                                        <X className="w-3.5 h-3.5" />
                                    </button>
                                )}
                            </div>
                            {searching && <Loader2 className="w-3.5 h-3.5 text-indigo-500 animate-spin shrink-0" />}
                        </div>

                        {/* ── Filters ── */}
                        <div className="flex items-center gap-1">
                            <button
                                onClick={() => setCaseSensitive(!caseSensitive)}
                                title="Match Case"
                                className={`p-1 rounded text-[10px] font-semibold transition-all border ${caseSensitive
                                    ? 'bg-indigo-100 dark:bg-indigo-900/50 border-indigo-300 dark:border-indigo-600 text-indigo-700 dark:text-indigo-300'
                                    : 'bg-slate-50 dark:bg-slate-800 border-slate-200 dark:border-slate-700 text-slate-400 hover:text-slate-600 dark:hover:text-slate-300'
                                    }`}
                            >
                                <CaseSensitive className="w-3.5 h-3.5" />
                            </button>
                            <button
                                onClick={() => setWholeWord(!wholeWord)}
                                title="Whole Word (Whole Word)"
                                className={`p-1 rounded text-[10px] font-semibold transition-all border ${wholeWord
                                    ? 'bg-indigo-100 dark:bg-indigo-900/50 border-indigo-300 dark:border-indigo-600 text-indigo-700 dark:text-indigo-300'
                                    : 'bg-slate-50 dark:bg-slate-800 border-slate-200 dark:border-slate-700 text-slate-400 hover:text-slate-600 dark:hover:text-slate-300'
                                    }`}
                            >
                                <WholeWord className="w-3.5 h-3.5" />
                            </button>
                            <button
                                onClick={() => setUseRegex(!useRegex)}
                                title="Regular Expression (Regex)"
                                className={`p-1 rounded text-[10px] font-semibold transition-all border ${useRegex
                                    ? 'bg-indigo-100 dark:bg-indigo-900/50 border-indigo-300 dark:border-indigo-600 text-indigo-700 dark:text-indigo-300'
                                    : 'bg-slate-50 dark:bg-slate-800 border-slate-200 dark:border-slate-700 text-slate-400 hover:text-slate-600 dark:hover:text-slate-300'
                                    }`}
                            >
                                <Regex className="w-3.5 h-3.5" />
                            </button>

                            {results.length > 0 && (
                                <span className="ml-auto text-[9px] font-medium text-slate-400 dark:text-slate-500">
                                    {totalMatches} result{totalMatches !== 1 ? 's' : ''} in {results.length} file{results.length !== 1 ? 's' : ''}
                                </span>
                            )}
                        </div>
                    </div>

                    {/* ── Results / Content View ── */}
                    <div className="flex-1 overflow-y-auto">
                        {viewingDocId && viewingContent !== null ? (
                            /* ── Inline Document Content with Highlights ── */
                            <div className="flex flex-col h-full">
                                <div className="flex items-center gap-2 px-2 py-1.5 bg-slate-50 dark:bg-slate-800 border-b border-slate-100 dark:border-slate-700 shrink-0">
                                    <button
                                        onClick={() => { setViewingDocId(null); setViewingContent(null); setSelectedMatch(null); }}
                                        className="p-0.5 hover:bg-slate-200 dark:hover:bg-slate-700 rounded transition-colors"
                                    >
                                        <ChevronRight className="w-3.5 h-3.5 text-slate-400 rotate-180" />
                                    </button>
                                    <FileText className="w-3 h-3 text-indigo-500 shrink-0" />
                                    <span className="text-[10px] font-semibold text-slate-700 dark:text-slate-200 truncate">
                                        {results.find(r => r.document_id === viewingDocId)?.filename || 'Document'}
                                    </span>
                                </div>
                                {loadingContent ? (
                                    <div className="flex items-center justify-center flex-1">
                                        <Loader2 className="w-5 h-5 animate-spin text-slate-400" />
                                    </div>
                                ) : (
                                    <div ref={contentRef} className="flex-1 overflow-y-auto p-3 text-[11px] leading-relaxed text-slate-700 dark:text-slate-300">
                                        <div className="prose prose-sm dark:prose-invert max-w-none [&_p]:indent-8">
                                            <ReactMarkdown rehypePlugins={[rehypeRaw]} remarkPlugins={[remarkGfm]}>
                                                {getHighlightedContent()}
                                            </ReactMarkdown>
                                        </div>
                                    </div>
                                )}
                            </div>
                        ) : results.length > 0 ? (
                            /* ── Results List ── */
                            <div className="divide-y divide-slate-100 dark:divide-slate-800">
                                {results.map((result) => (
                                    <div key={result.document_id}>
                                        {/* File header */}
                                        <button
                                            onClick={() => toggleDoc(result.document_id)}
                                            className="w-full flex items-center gap-2 px-3 py-2 hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors text-left"
                                        >
                                            {expandedDocs.has(result.document_id) ? (
                                                <ChevronDown className="w-3 h-3 text-slate-400 shrink-0" />
                                            ) : (
                                                <ChevronRight className="w-3 h-3 text-slate-400 shrink-0" />
                                            )}
                                            <FileText className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
                                            <span className="text-[11px] font-semibold text-slate-700 dark:text-slate-200 truncate flex-1">
                                                {result.filename}
                                            </span>
                                            <span className="text-[9px] font-semibold bg-indigo-100 dark:bg-indigo-900/50 text-indigo-600 dark:text-indigo-300 px-1.5 py-0.5 rounded-full min-w-[18px] text-center">
                                                {result.match_count}
                                            </span>
                                        </button>

                                        {/* Match lines */}
                                        {expandedDocs.has(result.document_id) && (
                                            <div className="bg-slate-50/50 dark:bg-slate-800/30">
                                                {result.matches.slice(0, 50).map((match, idx) => (
                                                    <button
                                                        key={`${result.document_id}-${idx}`}
                                                        onClick={() => viewDocumentContent(result.document_id, match.line_number)}
                                                        className="w-full flex items-start gap-2 px-4 py-1.5 hover:bg-indigo-50/50 dark:hover:bg-indigo-900/20 transition-colors text-left group"
                                                    >
                                                        <span className="text-[9px] font-mono text-slate-400 dark:text-slate-500 w-8 text-right shrink-0 leading-4">
                                                            {match.line_number}
                                                        </span>
                                                        <span className="text-[10px] text-slate-600 dark:text-slate-400 leading-4 truncate group-hover:text-slate-800 dark:group-hover:text-slate-200 transition-colors">
                                                            {highlightMatchInLine(match.line_content, query, caseSensitive, wholeWord, useRegex)}
                                                        </span>
                                                    </button>
                                                ))}
                                                {result.match_count > 50 && (
                                                    <div className="px-4 py-1.5 text-[9px] text-slate-400 italic">
                                                        ...e mais {result.match_count - 50} resultado(s)
                                                    </div>
                                                )}
                                            </div>
                                        )}
                                    </div>
                                ))}
                            </div>
                        ) : query.length >= 2 && !searching ? (
                            <div className="flex flex-col items-center justify-center h-full text-slate-400 dark:text-slate-500 gap-2 px-4">
                                <Search className="w-8 h-8 opacity-30" />
                                <p className="text-xs text-center">No results found</p>
                            </div>
                        ) : (
                            <div className="flex flex-col items-center justify-center h-full text-slate-400 dark:text-slate-500 gap-2 px-4">
                                <BookOpen className="w-10 h-10 opacity-20" />
                                <p className="text-[11px] text-center font-medium">Manual Search</p>
                                <p className="text-[10px] text-center max-w-[200px]">
                                    Search for regular terms, phrases or expressions in all your documents
                                </p>
                            </div>
                        )}
                    </div>
                </>
            ) : (
                /* ══════════ AI Mode ══════════ */
                <div className="flex-1 flex flex-col">
                    {/* ── AI Input ── */}
                    <div className="p-2 border-b border-slate-100 dark:border-slate-700 shrink-0 space-y-2">
                        <div className="relative flex items-center gap-1.5">
                            <div className="relative flex-1">
                                <Sparkles className="absolute left-2 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-amber-500" />
                                <input
                                    type="text"
                                    value={aiQuery}
                                    onChange={(e) => setAiQuery(e.target.value)}
                                    onKeyDown={(e) => { if (e.key === 'Enter') sendAiQuery(); }}
                                    placeholder="Ask AI about the documents..."
                                    className="w-full pl-7 pr-3 py-1.5 text-xs bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-md focus:outline-none focus:ring-1 focus:ring-amber-500 focus:border-amber-500 text-slate-800 dark:text-slate-200 placeholder:text-slate-400"
                                    autoFocus
                                />
                            </div>
                            <button
                                onClick={sendAiQuery}
                                disabled={!aiQuery.trim() || aiStreaming}
                                className="p-1.5 bg-amber-500 hover:bg-amber-600 text-white rounded-md transition-colors disabled:opacity-50 disabled:cursor-not-allowed shrink-0"
                                title="Send"
                            >
                                {aiStreaming ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
                            </button>
                        </div>

                        {/* ── Document Checkboxes ── */}
                        <div className="space-y-1">
                            <div className="flex items-center justify-between">
                                <span className="text-[9px] font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                                    Context Documents
                                </span>
                                <div className="flex gap-1">
                                    <button
                                        onClick={() => setSelectedDocIds(new Set(documents.map(d => d.id)))}
                                        className="text-[9px] text-indigo-500 hover:text-indigo-700 dark:hover:text-indigo-300 font-medium"
                                    >
                                        All
                                    </button>
                                    <span className="text-[9px] text-slate-300">|</span>
                                    <button
                                        onClick={() => setSelectedDocIds(new Set())}
                                        className="text-[9px] text-indigo-500 hover:text-indigo-700 dark:hover:text-indigo-300 font-medium"
                                    >
                                        None
                                    </button>
                                </div>
                            </div>
                            <div className="max-h-32 overflow-y-auto space-y-0.5 bg-slate-50 dark:bg-slate-800/50 rounded-md p-1.5 border border-slate-100 dark:border-slate-700">
                                {!docsLoaded ? (
                                    <div className="flex items-center justify-center py-2">
                                        <Loader2 className="w-3.5 h-3.5 animate-spin text-slate-400" />
                                    </div>
                                ) : documents.length === 0 ? (
                                    <p className="text-[10px] text-slate-400 text-center py-2">No document found</p>
                                ) : (
                                    documents.map((doc) => (
                                        <label
                                            key={doc.id}
                                            className="flex items-center gap-2 px-1.5 py-1 rounded hover:bg-slate-100 dark:hover:bg-slate-700/50 cursor-pointer transition-colors"
                                        >
                                            <input
                                                type="checkbox"
                                                checked={selectedDocIds.has(doc.id)}
                                                onChange={() => toggleDocCheckbox(doc.id)}
                                                className="w-3 h-3 rounded border-slate-200 dark:border-slate-600 text-indigo-600 focus:ring-accent-500/20 focus:border-accent-500 shrink-0"
                                            />
                                            <span className="text-[10px] text-slate-700 dark:text-slate-300 truncate">{doc.filename}</span>
                                        </label>
                                    ))
                                )}
                            </div>
                        </div>
                    </div>

                    {/* ── AI Response ── */}
                    <div className="flex-1 overflow-y-auto p-3">
                        {aiResponse ? (
                            <div className="prose prose-sm dark:prose-invert max-w-none text-[11px] leading-relaxed">
                                <ReactMarkdown rehypePlugins={[rehypeRaw]} remarkPlugins={[remarkGfm]}>
                                    {aiResponse}
                                </ReactMarkdown>
                                {aiStreaming && (
                                    <span className="inline-block w-1.5 h-3.5 bg-amber-500 animate-pulse rounded-sm ml-0.5 align-text-bottom" />
                                )}
                            </div>
                        ) : aiStreaming ? (
                            <div className="flex flex-col items-center justify-center h-full text-slate-400 gap-2">
                                <Loader2 className="w-6 h-6 animate-spin" />
                                <p className="text-[10px] font-medium">Processing with AI...</p>
                            </div>
                        ) : (
                            <div className="flex flex-col items-center justify-center h-full text-slate-400 dark:text-slate-500 gap-2 px-4">
                                <Sparkles className="w-10 h-10 opacity-20" />
                                <p className="text-[11px] text-center font-medium">AI Search</p>
                                <p className="text-[10px] text-center max-w-[200px]">
                                    Ask questions about the content of the selected documents using artificial intelligence
                                </p>
                            </div>
                        )}
                    </div>
                </div>
            )}
        </div>
    );
};

/**
 * Highlights matched text in a line for the results list (inline JSX, not HTML string).
 */
function highlightMatchInLine(
    line: string,
    query: string,
    caseSensitive: boolean,
    wholeWord: boolean,
    useRegex: boolean
): React.ReactNode {
    if (!query) return line;
    try {
        let pattern: RegExp;
        if (useRegex) {
            const flags = caseSensitive ? 'g' : 'gi';
            pattern = new RegExp(`(${query})`, flags);
        } else {
            const escaped = query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
            const patternStr = wholeWord ? `(\\b${escaped}\\b)` : `(${escaped})`;
            const flags = caseSensitive ? 'g' : 'gi';
            pattern = new RegExp(patternStr, flags);
        }
        const parts = line.split(pattern);
        if (parts.length <= 1) return line;

        return (
            <>
                {parts.map((part, i) => {
                    if (pattern.test(part)) {
                        // Reset lastIndex since we're reusing the regex
                        pattern.lastIndex = 0;
                        return (
                            <span
                                key={i}
                                className="bg-amber-200 dark:bg-amber-600/50 text-amber-900 dark:text-amber-100 font-semibold rounded px-0.5"
                            >
                                {part}
                            </span>
                        );
                    }
                    return <React.Fragment key={i}>{part}</React.Fragment>;
                })}
            </>
        );
    } catch {
        return line;
    }
}

export default ManualSearchTab;
