import React, { useState, useEffect, useRef, useCallback } from 'react';
import { X, FileText, ZoomIn, ZoomOut, Loader2, List, Network, Sparkles, BarChart3, Share2, RefreshCw, Wand2, Code2, Copy, Check as CheckIcon, ChevronLeft, ChevronRight, Search } from 'lucide-react';
import ManualSearchTab from './ManualSearchTab';
import { HierarchicalModelSelector } from './HierarchicalModelSelector';
import { CITATION_STRIP_REGEX } from '../../utils/citationConstants';
import mermaid from 'mermaid';
import ReactMarkdown from 'react-markdown';
import rehypeRaw from 'rehype-raw';
import remarkGfm from 'remark-gfm';
import remarkBreaks from 'remark-breaks';
import { Document, Page } from 'react-pdf';
import { knowledgeGraphAPI, promptAPI, documentAPI } from '../../services/api';
import GraphFast from '../knowledge-graph/GraphFast';
import GraphPropagation, { PropagationPath } from '../knowledge-graph/GraphPropagation';

interface CitationSidebarProps {
    open: boolean;
    onClose: () => void;
    filename: string;
    documentId: string | null;
    page: string | number | (string | number)[];
    chunkContent: string;
    loading: boolean;
    pdfBlobUrl: string | null;
    lines?: string;
    /**
     * Answer sentence or excerpt around [N] clicked. Highlight Fallback
     * when `lines` is undefined: try to find this text inside chunkContent
     * via regex tolerante a whitespace + line markers, e wrap em <mark>.
     */
    citedSnippet?: string;
    onLoadPdf?: () => void;
    onOpenFull?: () => void;
    className?: string; // Allow custom styling
    allSources?: any[]; // All sources used for this answer
    onSourceSelect?: (source: any, index: number) => void; // Callback when user picks a different source
    currentCitationIndex?: number | null; // Currently viewed citation index
    sourceCitationNumbers?: (number | null)[]; // Citation number for each source (matching response)
    chatQuery?: string | null;
    folderId?: string | null;
    retrievalMeta?: any;
}

const CitationSidebar: React.FC<CitationSidebarProps> = ({
    open,
    onClose,
    filename,
    documentId,
    page,
    chunkContent,
    loading,
    pdfBlobUrl,
    lines,
    citedSnippet,
    onLoadPdf,
    onOpenFull,
    className,
    allSources,
    onSourceSelect,
    currentCitationIndex,
    sourceCitationNumbers,
    chatQuery,
    folderId,
    retrievalMeta
}) => {
    const [viewMode, setViewMode] = useState<'text' | 'pdf' | 'sources' | 'graph' | 'diagram' | 'manual'>('text');
    const [pdfScale, setPdfScale] = useState(1.0);
    const scrollRef = useRef<HTMLDivElement>(null);
    const [graphData, setGraphData] = useState<any>(null);
    const [graphPaths, setGraphPaths] = useState<PropagationPath[]>([]);
    const [graphPrunedEdges, setGraphPrunedEdges] = useState<any[]>([]);
    const [loadingGraph, setLoadingGraph] = useState(false);
    const [graphMode, setGraphMode] = useState<'static' | 'propagation'>('propagation');

    // Diagram (Mermaid) state
    const [diagramCode, setDiagramCode] = useState<string | null>(null);
    const [diagramSvg, setDiagramSvg] = useState<string | null>(null);
    const [loadingDiagram, setLoadingDiagram] = useState(false);
    const [diagramError, setDiagramError] = useState<string | null>(null);
    const [diagramZoom, setDiagramZoom] = useState(1.0);
    const [diagramModel, setDiagramModel] = useState<string>('default');
    const [diagramStarted, setDiagramStarted] = useState(false);
    const [showDiagramCode, setShowDiagramCode] = useState(false);
    const [codeCopied, setCodeCopied] = useState(false);
    const [panX, setPanX] = useState(0);
    const [panY, setPanY] = useState(0);
    const [isDragging, setIsDragging] = useState(false);
    const dragStartRef = useRef<{ x: number; y: number; panX: number; panY: number } | null>(null);
    const diagramIdRef = useRef(0);

    const [fullMarkdown, setFullMarkdown] = useState<string | null>(null);
    const [loadingFullMarkdown, setLoadingFullMarkdown] = useState(false);
    const [visiblePage, setVisiblePage] = useState<number | null>(null);
    const prevDocumentIdRef = useRef<string | null>(null);

    // Initialize visiblePage from `page` prop when opened
    useEffect(() => {
        if (open && page) {
            setVisiblePage(parseInt(Array.isArray(page) ? String(page[0]) : String(page)) || null);
        }
    }, [open, page]);

    const handleScroll = useCallback((e: React.UIEvent<HTMLDivElement>) => {
        if (viewMode !== 'text') return;
        const container = e.currentTarget;
        const markers = container.querySelectorAll('.sidebar-page-marker');
        if (markers.length === 0) return;
        
        let current = visiblePage;
        let found = false;

        markers.forEach(marker => {
            const rect = marker.getBoundingClientRect();
            const containerRect = container.getBoundingClientRect();
            // 60px buffer to detect page when it reaches the top area
            if (rect.top <= containerRect.top + 60) {
                 const pageStr = marker.getAttribute('data-page');
                 if (pageStr) {
                     current = parseInt(pageStr);
                     found = true;
                 }
            }
        });

        if (!found && markers.length > 0) {
             const pageStr = markers[0].getAttribute('data-page');
             if (pageStr) current = parseInt(pageStr);
        }

        if (current !== visiblePage && current !== null) {
            setVisiblePage(current);
        }
    }, [visiblePage, viewMode]);

    // Unified match effect: Shoots at any change of documentId.
    // Before there were 2 useEffects (reset + match) that created race condition:
    // setFullMarkdown(null) and the match competed for the same state
    // single effect manages the cycle: aborts the previous, resets, fetcha the new.
    useEffect(() => {
        if (!open || viewMode !== 'text' || !documentId) return;
        if (documentId === prevDocumentIdRef.current && fullMarkdown !== null) return;

        const abortController = new AbortController();
        prevDocumentIdRef.current = documentId;
        setFullMarkdown(null);
        setLoadingFullMarkdown(true);

        // Citations emit `id_doc:doc-<hash>` (hash-based) or numerical ID.
        // The endpoint /documents/{id}/extracted accepts numerical only, then
        // we solved hash → numerical via /documents/lookup/{hash} before the match.
        const resolveAndFetch = async () => {
            let effectiveId = documentId;
            if (!/^\d+$/.test(documentId)) {
                try {
                    const lookup = await documentAPI.lookupDocument(documentId);
                    if (lookup?.data?.id) {
                        effectiveId = String(lookup.data.id);
                    } else {
                        if (!abortController.signal.aborted) {
                            console.warn("[CitationSidebar] lookup vazio para", documentId);
                            setFullMarkdown('');
                        }
                        return;
                    }
                } catch (err) {
                    if (!abortController.signal.aborted) {
                        console.warn("[CitationSidebar] hash→numeric lookup falhou:", err);
                        setFullMarkdown('');
                    }
                    return;
                }
            }
            if (abortController.signal.aborted) return;
            try {
                const res = await documentAPI.getDocumentExtractedText(effectiveId);
                if (!abortController.signal.aborted) {
                    const content = res?.data?.content || '';
                    console.debug(
                        `[CitationSidebar] fullMarkdown carregado: docId=${documentId} → ${effectiveId}, ${content.length} chars`
                    );
                    setFullMarkdown(content);
                }
            } catch (err) {
                if (!abortController.signal.aborted) {
                    console.error("[CitationSidebar] Error fetching full doc:", err);
                    setFullMarkdown('');
                }
            }
        };

        resolveAndFetch().finally(() => {
            if (!abortController.signal.aborted) {
                setLoadingFullMarkdown(false);
            }
        });

        return () => { abortController.abort(); };
    }, [open, viewMode, documentId, fullMarkdown]);

    // Clear on close
    useEffect(() => {
        if (!open) {
             setFullMarkdown(null);
             prevDocumentIdRef.current = null;
        }
    }, [open]);

    // Persist expanded state across opens
    const [sidebarExpanded, setSidebarExpanded] = useState<boolean>(() => {
        try { return localStorage.getItem('pathrag_sidebar_expanded') === 'true'; } catch { return false; }
    });
    const [handleHovered, setHandleHovered] = useState(false);
    const toggleSidebar = () => {
        const next = !sidebarExpanded;
        setSidebarExpanded(next);
        try { localStorage.setItem('pathrag_sidebar_expanded', String(next)); } catch (_) { }
    };

    const [highlightColor, setHighlightColor] = useState<'yellow' | 'blue' | 'green'>(() => {
        if (typeof window !== 'undefined') {
            return (localStorage.getItem('pathrag_highlight_color') as any) || 'yellow';
        }
        return 'yellow';
    });
    const [showPalette, setShowPalette] = useState(false);
    const [palettePos, setPalettePos] = useState({ top: 0, left: 0 });

    const highlightColorMap = {
        yellow: 'bg-yellow-200 dark:bg-yellow-900/50',
        blue: 'bg-blue-200 dark:bg-blue-900/50',
        green: 'bg-green-200 dark:bg-green-900/50'
    };
    const currentHighlightClass = highlightColorMap[highlightColor];

    useEffect(() => {
        const handleColorChange = () => {
            setHighlightColor((localStorage.getItem('pathrag_highlight_color') as any) || 'yellow');
        };
        window.addEventListener('pathrag_highlight_color_changed', handleColorChange);
        return () => window.removeEventListener('pathrag_highlight_color_changed', handleColorChange);
    }, []);

    // Reset view mode when opening a new citation (if closed)
    // Actually, usually we might want to persist it, but let's default to text.
    // However, if the user switches citation while open, we might want to keep the mode?
    // Let's keep it simple: reset if closed.
    useEffect(() => {
        if (!open) {
            setViewMode('text');
            setPdfScale(1.0);
            setDiagramCode(null);
            setDiagramSvg(null);
            setDiagramError(null);
            setDiagramZoom(1.0);
            setDiagramStarted(false);
            setPanX(0);
            setPanY(0);
        }
    }, [open]);

    const hasSources = allSources && allSources.length > 0;

    // ── Diagram cache key ─────────────────────────────────────
    const getDiagramCacheKey = useCallback(() => {
        const pageStr = Array.isArray(page) ? page.join('-') : String(page ?? '');
        const snippet = chunkContent ? chunkContent.substring(0, 120) : '';
        let hash = 0;
        for (let i = 0; i < snippet.length; i++) {
            hash = (hash * 31 + snippet.charCodeAt(i)) & 0xffffffff;
        }
        return `pathrag_diagram_${documentId ?? 'nd'}_p${pageStr}_h${Math.abs(hash)}`;
    }, [documentId, page, chunkContent]);

    // Auto-load cached diagram when sidebar opens
    useEffect(() => {
        if (!open) return;
        try {
            const cached = localStorage.getItem(getDiagramCacheKey());
            if (cached) {
                const { code } = JSON.parse(cached);
                if (code) {
                    setDiagramCode(code);
                    setDiagramStarted(true);
                }
            }
        } catch (_) { /* ignore */ }
    }, [open, getDiagramCacheKey]);

    // ── Strip raw citation markers from text for clean context ───────
    const stripCitationsFromText = (text: string) =>
        text
            .replace(CITATION_STRIP_REGEX, '') // Use shared strip regex
            .replace(/\[(?:L|ln):?\d+(?:-\d+)?\]/gi, '')               // [L10] line markers
            .replace(/\s{2,}/g, ' ');

    const isStructuralMarkdownLine = (line: string) => {
        const trimmed = line.trim();
        return (
            trimmed === '' ||
            /^#{1,6}\s/.test(trimmed) ||
            /^(?:[-*+]\s|\d+\.\s|>\s)/.test(trimmed) ||
            /^\|.*\|$/.test(trimmed) ||
            /^<\/?(?:div|table|thead|tbody|tr|td|th)\b/i.test(trimmed) ||
            /^<!--\s*Page\s+\d+\s*-->$/i.test(trimmed)
        );
    };

    const normalizeSidebarLineBreaks = (text: string) => {
        const fixedEmails = text.replace(
            /([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.)\s*\n+\s*([a-zA-Z]{2,})(?=\b)/g,
            '$1$2',
        );

        const lines = fixedEmails.split('\n');
        const normalized: string[] = [];

        for (const line of lines) {
            const previous = normalized[normalized.length - 1];
            const shouldPreserveBreak =
                previous === undefined ||
                isStructuralMarkdownLine(previous) ||
                isStructuralMarkdownLine(line);

            if (shouldPreserveBreak) {
                normalized.push(line);
            } else {
                normalized[normalized.length - 1] = `${previous.trimEnd()} ${line.trimStart()}`;
            }
        }

        return normalized.join('\n');
    };

    // ── Diagram generation ──────────────────────────────────────────
    const generateDiagram = useCallback(async (modelValue?: string) => {
        const previousError = diagramError;
        setLoadingDiagram(true);
        setDiagramError(null);
        setDiagramCode(null);
        setDiagramSvg(null);

        // Clean context (strip inline citations that confuse the LLM)
        const cleanChunk = chunkContent ? stripCitationsFromText(chunkContent).substring(0, 2000) : '';
        const cleanContext = retrievalMeta?.context ? stripCitationsFromText(retrievalMeta.context.substring(0, 3000)) : '';

        // Build context string from available data
        const contextParts: string[] = [];
        if (cleanChunk) contextParts.push(`Document excerpt:\n${cleanChunk}`);
        if (cleanContext) contextParts.push(`Retrieved context:\n${cleanContext}`);
        if (chatQuery) contextParts.push(`Original question: ${chatQuery}`);
        if (previousError) contextParts.push(`Previous Mermaid validation or rendering error to correct:\n${previousError}`);

        const contextStr = contextParts.join('\n\n---\n\n') || 'No context available.';

        const prompt = `Generate a valid Mermaid mind map.

Formatting requirements:
1. Return only a code block in this format:
\`\`\`mermaid
<code here>
\`\`\`
2. Keep all text inside the block.
3. Follow Mermaid mind map syntax. For example:
mindmap
  root((Central Topic))
    Topic 1
      Subtopic A
      Subtopic B
    Topic 2
      Subtopic C
4. Use at most 15 nodes.
5. Use characters that Mermaid supports in mind maps.

Context:
${contextStr}`;

        // Parse provider/model from selector value (format: "provider:model" or "default")
        const mv = modelValue || diagramModel;
        let provider: string | undefined = undefined;
        let model: string | undefined = undefined;
        if (mv && mv !== 'default' && mv.includes(':')) {
            const [p, ...rest] = mv.split(':');
            provider = p;
            model = rest.join(':');
        }

        let accumulated = '';
        try {
            await promptAPI.generateValueStream(
                { prompt, provider, model, chunk_count: 0 },
                (event: any) => {
                    if (event.type === 'token') {
                        accumulated += (event.content || '');
                    } else if (event.type === 'error') {
                        accumulated += `[Error: ${event.content || ''}]`;
                    }
                }
            );
        } catch (err: any) {
            setDiagramError(`Failed to call the AI: ${err?.message || err}`);
            setLoadingDiagram(false);
            return;
        }

        // Extract mermaid code block — try strict first, then loose
        const strictMatch = accumulated.match(/```mermaid\s*([\s\S]*?)```/);
        let code = strictMatch ? strictMatch[1].trim() : '';

        // If no block found, check if response itself looks like mermaid code
        if (!code) {
            const trimmed = accumulated.trim();
            const mermaidKeywords = /^(flowchart|graph|sequenceDiagram|classDiagram|mindmap|stateDiagram|erDiagram|gantt|pie)/i;
            if (mermaidKeywords.test(trimmed)) {
                code = trimmed;
            }
        }

        if (!code) {
            setDiagramError('The AI did not return a valid Mermaid diagram. Try to regenerate or choose another model.');
            setLoadingDiagram(false);
            return;
        }

        setDiagramCode(code);
        // Persist to cache so it doesn't need regeneration for the same citation
        try { localStorage.setItem(getDiagramCacheKey(), JSON.stringify({ code, ts: Date.now() })); } catch (_) { }
    }, [chunkContent, retrievalMeta, chatQuery, diagramModel, getDiagramCacheKey]);

    // ── Render Mermaid SVG when code changes ─────────────────────────
    useEffect(() => {
        if (!diagramCode) return;
        const id = `pathrag-mermaid-${++diagramIdRef.current}`;
        setLoadingDiagram(true);
        setDiagramSvg(null);

        // Palette of vivid colors
        const PALETTE = [
            '#4f46e5', '#0ea5e9', '#10b981', '#f59e0b',
            '#ef4444', '#8b5cf6', '#06b6d4', '#f97316',
            '#ec4899', '#14b8a6', '#84cc16', '#a855f7',
        ];
        // Darken a hex color by ~20% for border
        const darken = (hex: string) => {
            const n = parseInt(hex.slice(1), 16);
            const r = Math.max(0, ((n >> 16) & 0xff) - 40);
            const g = Math.max(0, ((n >> 8) & 0xff) - 40);
            const b = Math.max(0, (n & 0xff) - 40);
            return `#${((r << 16) | (g << 8) | b).toString(16).padStart(6, '0')}`;
        };

        // Post-process SVG to color each node
        const colorifySvg = (svg: string): string => {
            try {
                const parser = new DOMParser();
                const doc = parser.parseFromString(svg, 'image/svg+xml');
                // Select all node groups — Mermaid wraps each node in a <g class="node ...">
                const nodeGroups = doc.querySelectorAll('g.node');
                nodeGroups.forEach((group, idx) => {
                    const color = PALETTE[idx % PALETTE.length];
                    const border = darken(color);
                    // Color fill targets: rect, circle, polygon, ellipse, path (not arrows)
                    const shapes = group.querySelectorAll('rect, circle, polygon, ellipse, path.label-container');
                    shapes.forEach(shape => {
                        (shape as SVGElement).style.fill = color;
                        (shape as SVGElement).style.stroke = border;
                    });
                    // Make label text white for contrast
                    group.querySelectorAll('span, text, .label, .nodeLabel').forEach(el => {
                        (el as HTMLElement).style.color = '#ffffff';
                        (el as SVGElement).style.fill = '#ffffff';
                    });
                });
                const serializer = new XMLSerializer();
                return serializer.serializeToString(doc.documentElement);
            } catch (_) {
                return svg; // fallback to original if DOM manipulation fails
            }
        };

        try {
            mermaid.initialize({
                startOnLoad: false,
                theme: 'base',
                securityLevel: 'loose',
                suppressErrorRendering: true,
                themeVariables: {
                    primaryColor: '#4f46e5',
                    primaryTextColor: '#ffffff',
                    primaryBorderColor: '#4338ca',
                    lineColor: '#94a3b8',
                    background: '#f8fafc',
                    edgeLabelBackground: '#f1f5f9',
                    fontFamily: 'Inter, system-ui, sans-serif',
                    fontSize: '13px',
                }
            });
            mermaid.setParseErrorHandler(() => {});
        } catch (_) { /* ignore */ }

        const renderChart = async () => {
            try {
                const parsed = await mermaid.parse(diagramCode, { suppressErrors: true });
                if (parsed === false) {
                    throw new Error("Mermaid syntax error");
                }
                const { svg } = await mermaid.render(id, diagramCode);
                setDiagramSvg(colorifySvg(svg));
                setDiagramError(null);
            } catch (err: any) {
                setDiagramError(`Failed to render diagram: ${err?.message || err}`);
                const errorDiv = document.getElementById(`d${id}`);
                if (errorDiv) errorDiv.remove();
            } finally {
                setLoadingDiagram(false);
            }
        };
        
        renderChart();
    }, [diagramCode]);

    // Trigger diagram generation when switching to diagram tab
    useEffect(() => {
        if (viewMode === 'diagram' && !diagramCode && !loadingDiagram) {
            generateDiagram();
        }
    }, [viewMode]); // eslint-disable-line react-hooks/exhaustive-deps

    // Trigger PDF load
    useEffect(() => {
        if (viewMode === 'pdf' && documentId && onLoadPdf) {
            onLoadPdf();
        }
    }, [viewMode, documentId, onLoadPdf]);

    // Simple CSV parser helper
    const parseCSV = (text: string) => {
        const lines = text.split(/\r?\n/).filter(line => line.trim());
        if (lines.length === 0) return [];
        const headers = lines[0].split(',').map(h => h.trim());
        const rows = [];
        for (let i = 1; i < lines.length; i++) {
            const rowStr = lines[i];
            const row: Record<string, string> = {};
            let inQuotes = false;
            let currentVal = '';
            let colIdx = 0;
            for (let j = 0; j < rowStr.length; j++) {
                const char = rowStr[j];
                if (char === '"') {
                    if (inQuotes && rowStr[j + 1] === '"') {
                        currentVal += '"';
                        j++;
                    } else {
                        inQuotes = !inQuotes;
                    }
                } else if (char === ',' && !inQuotes) {
                    row[headers[colIdx] || colIdx.toString()] = currentVal.trim();
                    currentVal = '';
                    colIdx++;
                } else {
                    currentVal += char;
                }
            }
            if (headers[colIdx] || colIdx.toString()) {
                row[headers[colIdx] || colIdx.toString()] = currentVal.trim();
            }
            if (Object.keys(row).length > 0) rows.push(row);
        }
        return rows;
    };

    const parseGraphFromContext = (contextStr: string, chunkContent: string, query?: string | null) => {
        let nodes: any[] = [];
        let edges: any[] = [];
        const edgeKeys = new Set<string>();
        const propagationPaths: PropagationPath[] = [];
        let pathOrder = 0;

        try {
            // Find both high-level and low-level entity blocks
            const entityBlockRegex = /-----(?:high|low)-level entity information-----\s*```csv\s*([\s\S]*?)```/g;
            let entityBlockMatch;
            while ((entityBlockMatch = entityBlockRegex.exec(contextStr)) !== null) {
                const parsedNodes = parseCSV(entityBlockMatch[1]);
                parsedNodes.forEach(n => {
                    const idStr = String(n.entity || '').trim();
                    if (idStr && !nodes.some(existing => existing.id === idStr)) {
                        nodes.push({
                            id: idStr,
                            label: idStr,
                            type: String(n.type || 'Unknown').trim(),
                            description: String(n.description || '').trim(),
                            highlighted: true,
                            metadata: { ...n }
                        });
                    }
                });
            }

            // Find both high-level and low-level relation blocks
            const relBlockRegex = /-----(?:high|low)-level relationship information-----\s*```csv\s*([\s\S]*?)```/g;
            let relBlockMatch;
            while ((relBlockMatch = relBlockRegex.exec(contextStr)) !== null) {
                const parsedRels = parseCSV(relBlockMatch[1]);
                parsedRels.forEach(r => {
                    const ctx = String(r.context || '');

                    // Strict matching up to ". The entity", " and The entity", or end of string
                    const edgeRegex = /(?:through edge|através da relação|atrave?s da rela[cç][aã]o)\s*\(([^)]+)\)\s*(?:(?:(?:to connect to|para conectar a)\s+)|(?:conectando(?:\s+a)?\s+))(.+?)\s+(?:and|e)\s+(.+?)(?=\.\s*The entity|\.\s*A entidade|\s+and\s+The entity|\s+e\s+A entidade|$)/gi;
                    let match;
                    // Track path nodes for this relation context
                    const pathNodesForCtx: string[] = [];
                    while ((match = edgeRegex.exec(ctx)) !== null) {
                        const edgeContent = match[1];
                        let labelsStr = edgeContent;
                        let descriptionStr = ctx;

                        // Parse "keywords: description" format if present
                        if (edgeContent.includes(': ')) {
                            const firstColon = edgeContent.indexOf(': ');
                            labelsStr = edgeContent.substring(0, firstColon);
                            descriptionStr = edgeContent.substring(firstColon + 2).trim();
                        }

                        const labels = labelsStr.split(',');
                        const source = match[2].trim();
                        let target = match[3].trim();

                        // Clean up trailing quotes or spaces that regex lazyness might leave at end of document
                        if (target.endsWith('"')) target = target.slice(0, -1).trim();

                        // Build path nodes sequence
                        if (pathNodesForCtx.length === 0) {
                            pathNodesForCtx.push(source);
                        }
                        if (!pathNodesForCtx.includes(target)) {
                            pathNodesForCtx.push(target);
                        }

                        labels.forEach(label => {
                            const cleanLabel = String(label).trim();
                            // Sort source and target to treat A->B and B->A as the same exact edge if label is the same
                            const sortedNodes = [source, target].sort();
                            const edgeKey = `${sortedNodes[0]}|${sortedNodes[1]}|${cleanLabel}`;

                            if (!edgeKeys.has(edgeKey)) {
                                edgeKeys.add(edgeKey);
                                edges.push({
                                    source,
                                    target,
                                    label: cleanLabel,
                                    highlighted: true,
                                    weight: 1.0,
                                    description: descriptionStr !== ctx ? descriptionStr : undefined,
                                    metadata: { description: descriptionStr !== ctx ? descriptionStr : ctx }
                                });
                            }
                        });
                    }

                    // Record this path if we found nodes
                    if (pathNodesForCtx.length >= 2) {
                        propagationPaths.push({
                            nodes: pathNodesForCtx,
                            order: pathOrder++,
                        });
                    }
                });
            }

            // Ensure all edges have matching nodes to prevent react-force-graph crash
            const nodeIds = new Set(nodes.map(n => n.id));
            edges.forEach(e => {
                if (!nodeIds.has(e.source)) {
                    nodes.push({ id: e.source, label: e.source, type: 'Unknown', description: 'Extracted from edge context', highlighted: true, metadata: {} });
                    nodeIds.add(e.source);
                }
                if (!nodeIds.has(e.target)) {
                    nodes.push({ id: e.target, label: e.target, type: 'Unknown', description: 'Extracted from edge context', highlighted: true, metadata: {} });
                    nodeIds.add(e.target);
                }
            });

            // Filter nodes strictly related to the citation's chunk text
            if (chunkContent) {
                const chunkLower = chunkContent.toLowerCase();
                const queryLower = query ? query.toLowerCase() : '';
                let relevantNodeIds = new Set();
                const mainEntityCandidates: { node: any; matchedQuery: boolean; matchedChunk: boolean }[] = [];

                // Count edge connections per node for centrality scoring
                const edgeCount: Record<string, number> = {};
                edges.forEach(e => {
                    edgeCount[e.source] = (edgeCount[e.source] || 0) + 1;
                    edgeCount[e.target] = (edgeCount[e.target] || 0) + 1;
                });

                nodes.forEach(n => {
                    const idStrs = n.id.toLowerCase().split(/[\-\(\),|]/).map((s: string) => s.trim()).filter((s: string) => s.length > 3);
                    let isChunkMatch = idStrs.some((str: string) => chunkLower.includes(str));
                    if (!isChunkMatch && chunkLower.includes(n.id.toLowerCase())) isChunkMatch = true;

                    let isQueryMatch = false;
                    if (queryLower) {
                        isQueryMatch = idStrs.some((str: string) => queryLower.includes(str));
                        if (!isQueryMatch && queryLower.includes(n.id.toLowerCase())) isQueryMatch = true;
                    }

                    if (isChunkMatch) {
                        relevantNodeIds.add(n.id);
                    }

                    if (isChunkMatch || isQueryMatch) {
                        mainEntityCandidates.push({ node: n, matchedQuery: isQueryMatch, matchedChunk: isChunkMatch });
                    }
                });

                // Pick ONLY the single most relevant node as mainEntity
                if (mainEntityCandidates.length > 0) {
                    // Count how many times each entity appears in the chunk (frequency = importance)
                    const countOccurrences = (text: string, term: string): number => {
                        const termLower = term.toLowerCase();
                        if (termLower.length < 2) return 0;
                        let count = 0;
                        let pos = 0;
                        const textLower = text.toLowerCase();
                        while ((pos = textLower.indexOf(termLower, pos)) !== -1) {
                            count++;
                            pos += termLower.length;
                        }
                        return count;
                    };

                    mainEntityCandidates.sort((a, b) => {
                        // Priority 1: query match — if the user asks about "solicitante", the entity SOLICITANTE 
                        // or a person named in the query should pulse, not just the most frequent entity in the chunk
                        if (a.matchedQuery !== b.matchedQuery) return a.matchedQuery ? -1 : 1;
                        // Priority 2: entity description mentions query terms (e.g. description says "solicitante")
                        if (queryLower) {
                            const queryWords = queryLower.split(/\s+/).filter(w => w.length > 3);
                            const aDescScore = queryWords.filter(w => (a.node.description || '').toLowerCase().includes(w)).length;
                            const bDescScore = queryWords.filter(w => (b.node.description || '').toLowerCase().includes(w)).length;
                            if (aDescScore !== bDescScore) return bDescScore - aDescScore;
                        }
                        // Priority 3: frequency of entity name in chunk content
                        const aFreq = countOccurrences(chunkContent, a.node.id) + countOccurrences(chunkContent, a.node.label);
                        const bFreq = countOccurrences(chunkContent, b.node.id) + countOccurrences(chunkContent, b.node.label);
                        if (aFreq !== bFreq) return bFreq - aFreq;
                        // Priority 4: edge connections as final tiebreaker
                        const aEdges = edgeCount[a.node.id] || 0;
                        const bEdges = edgeCount[b.node.id] || 0;
                        if (aEdges !== bEdges) return bEdges - aEdges;
                        return 0;
                    });
                    mainEntityCandidates[0].node.mainEntity = true;
                }

                // If we found relevant nodes, filter the whole graph. Otherwise default to showing everything
                if (relevantNodeIds.size > 0) {
                    // Expand to 1-hop neighbors
                    edges.forEach(e => {
                        if (relevantNodeIds.has(e.source)) relevantNodeIds.add(e.target);
                        if (relevantNodeIds.has(e.target)) relevantNodeIds.add(e.source);
                    });

                    nodes = nodes.filter(n => relevantNodeIds.has(n.id));
                    edges = edges.filter(e => relevantNodeIds.has(e.source) && relevantNodeIds.has(e.target));
                }
            }

        } catch (err) {
            console.error("Failed to parse local context graph:", err);
        }

        if (nodes.length > 0) {
            return { nodes, edges, paths: propagationPaths };
        }
        return null;
    };

    // Fetch Graph Data
    useEffect(() => {
        if (viewMode === 'graph') {
            setLoadingGraph(true);

            // 1. Try to parse from local retrieval context first
            if (retrievalMeta?.context) {
                const localGraph = parseGraphFromContext(retrievalMeta.context, chunkContent, chatQuery);
                if (localGraph && localGraph.nodes.length > 0) {
                    setGraphData(localGraph);
                    setGraphPaths(localGraph.paths || []);
                    setLoadingGraph(false);

                    // Fetch full KG subgraph to identify pruned edges
                    const nodeIds = new Set(localGraph.nodes.map((n: any) => n.id));
                    const contextEdgeKeys = new Set(
                        localGraph.edges.map((e: any) => {
                            const s = typeof e.source === 'object' ? e.source.id : e.source;
                            const t = typeof e.target === 'object' ? e.target.id : e.target;
                            return [s, t].sort().join('|||');
                        })
                    );

                    const searchStr = chatQuery || chunkContent?.substring(0, 500) || '';
                    if (searchStr) {
                        knowledgeGraphAPI.queryGraph(searchStr, folderId, 50)
                            .then(res => {
                                if (res.data?.edges) {
                                    const pruned = res.data.edges.filter((e: any) => {
                                        const s = typeof e.source === 'object' ? e.source.id : e.source;
                                        const t = typeof e.target === 'object' ? e.target.id : e.target;
                                        // Edge must connect to our nodes but NOT be in context
                                        const connects = nodeIds.has(s) && nodeIds.has(t);
                                        const edgeKey = [s, t].sort().join('|||');
                                        return connects && !contextEdgeKeys.has(edgeKey);
                                    });
                                    setGraphPrunedEdges(pruned);
                                }
                            })
                            .catch(() => { }); // Silently fail
                    }

                    return;
                }
            }

            // 2. Fallback: Search api
            const cleanContent = chunkContent ? chunkContent.replace(/\[(?:L|ln):?\d+\]/gi, '').replace(/<[^>]*>/g, '').trim() : '';
            const searchStr = cleanContent ? cleanContent.substring(0, 1000) : chatQuery;
            const topK = cleanContent ? 30 : 20;

            if (searchStr) {
                knowledgeGraphAPI.queryGraph(searchStr, folderId, topK)
                    .then(res => {
                        if (res.data.nodes) {
                            let relevantNodeIds = new Set<string>();
                            const highlightedNodes: any[] = [];
                            res.data.nodes.forEach((n: any) => {
                                if (n.highlighted) {
                                    highlightedNodes.push(n);
                                    relevantNodeIds.add(n.id);
                                }
                            });

                            // Count edge connections for centrality scoring
                            const apiEdgeCount: Record<string, number> = {};
                            (res.data.edges || []).forEach((e: any) => {
                                apiEdgeCount[e.source] = (apiEdgeCount[e.source] || 0) + 1;
                                apiEdgeCount[e.target] = (apiEdgeCount[e.target] || 0) + 1;
                            });

                            // Pick the single most relevant node as mainEntity
                            const queryLower = chatQuery ? chatQuery.toLowerCase() : '';
                            let bestCandidates = highlightedNodes.map(n => {
                                const idStrs = n.id.toLowerCase().split(/[\-\(\),|]/).map((s: string) => s.trim()).filter((s: string) => s.length > 3);
                                let matchesQuery = false;
                                if (queryLower) {
                                    matchesQuery = idStrs.some((str: string) => queryLower.includes(str));
                                    if (!matchesQuery && queryLower.includes(n.id.toLowerCase())) matchesQuery = true;
                                }
                                return { node: n, matchesQuery, edges: apiEdgeCount[n.id] || 0 };
                            });

                            if (!cleanContent && chatQuery) {
                                // Also consider non-highlighted nodes that match the query
                                res.data.nodes.forEach((n: any) => {
                                    if (highlightedNodes.includes(n)) return;
                                    const idStrs = n.id.toLowerCase().split(/[\-\(\),|]/).map((s: string) => s.trim()).filter((s: string) => s.length > 3);
                                    let matchesQuery = idStrs.some((str: string) => queryLower.includes(str));
                                    if (!matchesQuery && queryLower.includes(n.id.toLowerCase())) matchesQuery = true;
                                    if (matchesQuery) {
                                        bestCandidates.push({ node: n, matchesQuery: true, edges: apiEdgeCount[n.id] || 0 });
                                    }
                                });
                            }

                            if (bestCandidates.length > 0) {
                                // Count occurrences in chunk for frequency scoring
                                const chunkText = cleanContent || chunkContent || '';
                                const countOccurrences = (text: string, term: string): number => {
                                    const termLower = term.toLowerCase();
                                    if (termLower.length < 2) return 0;
                                    let count = 0;
                                    let pos = 0;
                                    const textLower = text.toLowerCase();
                                    while ((pos = textLower.indexOf(termLower, pos)) !== -1) {
                                        count++;
                                        pos += termLower.length;
                                    }
                                    return count;
                                };

                                bestCandidates.sort((a, b) => {
                                    // Priority 1: query match
                                    if (a.matchesQuery !== b.matchesQuery) return a.matchesQuery ? -1 : 1;
                                    // Priority 2: frequency in chunk content
                                    const aFreq = countOccurrences(chunkText, a.node.id) + countOccurrences(chunkText, a.node.label || '');
                                    const bFreq = countOccurrences(chunkText, b.node.id) + countOccurrences(chunkText, b.node.label || '');
                                    if (aFreq !== bFreq) return bFreq - aFreq;
                                    // Priority 3: edge connections as tiebreaker
                                    if (a.edges !== b.edges) return b.edges - a.edges;
                                    return 0;
                                });
                                bestCandidates[0].node.mainEntity = true;
                            }

                            if (relevantNodeIds.size > 0 && cleanContent) {
                                // Expand to 1-hop neighbors
                                res.data.edges.forEach((e: any) => {
                                    if (relevantNodeIds.has(e.source)) relevantNodeIds.add(e.target);
                                    if (relevantNodeIds.has(e.target)) relevantNodeIds.add(e.source);
                                });

                                res.data.nodes = res.data.nodes.filter((n: any) => relevantNodeIds.has(n.id));
                                res.data.edges = res.data.edges.filter((e: any) => relevantNodeIds.has(e.source) && relevantNodeIds.has(e.target));
                            }
                        }
                        setGraphData(res.data);
                    })
                    .catch(console.error)
                    .finally(() => setLoadingGraph(false));
            } else {
                setGraphData({ nodes: [], edges: [] });
                setLoadingGraph(false);
            }
        }
    }, [viewMode, chatQuery, folderId, retrievalMeta, chunkContent]);

    // Highlighting Logic (Adapted from ChatPage)
    // Auto-scroll for 1st Highlight when we have `lines` OR `citedSnippet`
    // (text matching fallback). Without either, it gets scroll top.
    useEffect(() => {
        const hasHighlightSignal = !!lines || !!citedSnippet;
        if (open && viewMode === 'text' && chunkContent && hasHighlightSignal && scrollRef.current) {
            setTimeout(() => {
                if (!scrollRef.current) return;
                const highlightedElements = scrollRef.current.querySelectorAll('.pathrag-highlight');
                if (highlightedElements.length > 0) {
                    highlightedElements[0].scrollIntoView({ behavior: 'smooth', block: 'center' });

                    // Simple pulse animation
                    highlightedElements.forEach((el) => {
                        const element = el as HTMLElement;
                        element.classList.add('animate-pulse');
                        setTimeout(() => element.classList.remove('animate-pulse'), 2000);
                    });
                } else {
                    scrollRef.current.scrollTop = 0;
                }
            }, 300);
        } else if (open && viewMode === 'text' && scrollRef.current) {
            scrollRef.current.scrollTop = 0;
        }
    }, [open, viewMode, chunkContent, lines, citedSnippet]);

    if (!open) return null;

    /**
     * Fallback de highlight via text matching.
     *
     * When LLM omitted line markers and `lines` is undefined, we tried to find
     * the sniper (sentence around the [N] clicked) inside the chunk.
     *
     * Strategy:
     * 1. Limpa snippet (remove citation markers, line markers, html).
     * 2. Try progressively smaller fragments (full → 60% → 40%) — LLM
     *    can paraphrase slightly, then seek short prefix increases hit rate.
     * 3. Build regex tolerant to `\s+` and line markers `[ln:N]` in the middle of words.
     * 4. If match: wrap on `<mark>` preserving exact position on the original chunk.
     *
     * In case of failure, the chunk returns as it is (legacy behavior).
     */
    const getProcessedContentFromSnippet = (
        text: string,
        snippet: string | undefined,
        highlightClass: string,
    ): string => {
        if (!snippet || !text) return text;

        const cleanSnippet = snippet
            .replace(/\[(?:L|ln):?\s*\d+(?:-\d+)?\s*\]/gi, '')
            .replace(/<[^>]*>/g, '')
            .replace(/\s+/g, ' ')
            .trim();

        if (cleanSnippet.length < 15) return text;

        // Tenta progressivamente: full → 70% → 50% → 30% → 20 palavras → 10 palavras
        const words = cleanSnippet.split(/\s+/);
        const tries: string[] = [
            cleanSnippet,
            words.slice(0, Math.max(8, Math.floor(words.length * 0.7))).join(' '),
            words.slice(0, Math.max(6, Math.floor(words.length * 0.5))).join(' '),
            words.slice(0, Math.min(20, words.length)).join(' '),
            words.slice(0, Math.min(10, words.length)).join(' '),
        ].filter((s, idx, arr) => s.length >= 15 && arr.indexOf(s) === idx);

        for (const tryText of tries) {
            try {
                const escaped = tryText.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
                // Whitespace flexible + tolerates line marks `[ln:N]` in the middle
                const pattern = escaped.replace(
                    /\s+/g,
                    '(?:\\s|\\[(?:L|ln):?\\s*\\d+(?:-\\d+)?\\s*\\])+',
                );
                const regex = new RegExp(pattern, 'i');
                const match = regex.exec(text);
                if (match) {
                    const before = text.slice(0, match.index);
                    const matched = match[0];
                    const after = text.slice(match.index + matched.length);
                    const markClass = `${highlightClass} pathrag-highlight text-slate-900 dark:text-slate-100 rounded px-0.5 cursor-pointer pointer-events-auto`;
                    return `${before}<mark class="${markClass}">${matched}</mark>${after}`;
                }
            } catch (err) {
                // regex may fail with exotic characters — skip this tryText
                continue;
            }
        }

        return text;
    };

    // Helper to process content with highlighting
    const getProcessedContent = () => {
        // Prefer chunkContent when it has per-line markers. fullMarkdown
        // (raw extracted_text) has no per-line numbering, so absolute line
        // numbers in the citation can't be located in it.
        const chunkHasLineMarkers = !!chunkContent && /\[(?:L|ln):?\d+\]/i.test(chunkContent);
        const textToProcess = chunkHasLineMarkers ? chunkContent : (fullMarkdown || chunkContent);
        if (!textToProcess) return textToProcess;

        // Highlight Fallback: without `lines`, but with `citedSnippet` (Snippet
        // Answer around [N] clicked). Try regex match against chunk
        // tolerando whitespace + line markers; wrap match em <mark>.
        // Covers the classic case: Chunk with range > 10 lines + LLM omitted ln:N.
        if (!lines) {
            return getProcessedContentFromSnippet(textToProcess, citedSnippet, currentHighlightClass);
        }

        // Parse lines
        const lineSet = new Set<number>();
        const ranges = lines.split(',').map(s => s.trim());
        ranges.forEach(range => {
            if (range.includes('-')) {
                const [start, end] = range.split('-').map(Number);
                if (!isNaN(start) && !isNaN(end)) {
                    for (let i = start; i <= end; i++) lineSet.add(i);
                }
            } else {
                const num = Number(range);
                if (!isNaN(num)) lineSet.add(num);
            }
        });

        const hasLineMarkers = /\[(?:L|ln):?\d+\]/i.test(textToProcess);

        // When the lineSet is very narrow (e.g. start_line==end_line like "524-524") 
        // it often points to just a page marker (<!-- Page 60 -->) with no visible text.
        // In this case, expand lineSet to cover ALL [ln:N] markers in the chunk content
        // so the user sees the entire chunk highlighted instead of nothing.
        if (hasLineMarkers && lineSet.size > 0 && lineSet.size <= 3) {
            // CHECKS IF THE LINE REQUIREMENTS EXIST AND HAVE TEXT
            // If yes, DO NOT expand. Only expand if the desired line is only metadata (e.g. <!-- Page -->)
            // To simplify and correct the front-end bug by overwriting surgical LLM quotes:
            // We've disabled macrocyclic expansion. Backend already guarantees fallback clipping.
            /* 
            const allLnMarkers = textToProcess.match(/\[(?:L|ln):?(\d+)\]/gi) || [];
            const allLnNums = allLnMarkers.map(m => {
                const numMatch = m.match(/(\d+)/);
                return numMatch ? parseInt(numMatch[1]) : -1;
            }).filter(n => n >= 0);
            
            if (allLnNums.length > lineSet.size) {
                // Expand: add all line numbers from the chunk content
                // allLnNums.forEach(n => lineSet.add(n)); // AQUI ESTAVA O DOUBLE-INJECTION (Front-end override)
            }
            */
        }

        // If lineSet only has 0, it means it's a 0-0 fallback — DO NOT highlight everything
        // This was causing entire documents to be highlighted when line numbers were missing
        const matchAllLines = false;

        if (!hasLineMarkers && (lineSet.size > 0 || matchAllLines) && textToProcess.trim() !== '') {
            // Compensates the offset of the current line by recovering it from Original Source
            let startLineOffset = 1;
            if (allSources && currentCitationIndex !== null && currentCitationIndex !== undefined) {
                const currentSource = allSources[currentCitationIndex];
                if (currentSource) {
                    const sStart = currentSource.start_line ?? currentSource.meta?.start_line;
                    if (sStart !== undefined && sStart !== null) {
                        startLineOffset = parseInt(String(sStart), 10);
                        if (isNaN(startLineOffset)) startLineOffset = 1;
                    }
                }
            }

            let absoluteLineNum = startLineOffset;
            let highlightCount = 0;
            
            const processedLines = textToProcess.split(/\n/).map((line, idx) => {
                const blockMatch = line.match(/^(\s*(?:#+\s*|\* |\- |\+ |\d+\.\s*|> \s*)*)(.*)$/);
                const prefix = blockMatch ? blockMatch[1] : '';
                const content = blockMatch ? blockMatch[2] : line;
                
                // Keep blank lines untouched, don't increment counter
                if (!content.trim()) {
                    return line;
                }
                
                const currentLineNum = absoluteLineNum;
                absoluteLineNum++; // HIGHLIGHT MAGIC: increments only for lines with text
                
                const shouldHighlight = matchAllLines || lineSet.has(currentLineNum);
                if (shouldHighlight) {
                    highlightCount++;
                    if (/<(table|tr|td|th|tbody|thead)[\s>]/i.test(content)) {
                        let modifiedContent = content.replace(/<(td|th|tr)\b([^>]*)>/gi, `<$1$2 class=\"${currentHighlightClass} pathrag-highlight text-slate-900 dark:text-slate-100 cursor-pointer pointer-events-auto\">`);
                        return `${prefix}${modifiedContent}`;
                    }
                    return `${prefix}<mark class=\"${currentHighlightClass} pathrag-highlight text-slate-900 dark:text-slate-100 rounded px-0.5 cursor-pointer pointer-events-auto\">${content}</mark>`;
                }
                return line;
            });
            
            return processedLines.join('\n');
        }

        const parts = textToProcess.split(/(\[(?:L|ln):?\d+\])/gi);
        let processed = '';
        let currentLine = -1;

        for (const part of parts) {
            const match = part.match(/^\[(?:L|ln):?(\d+)\]$/i);
            if (match) {
                currentLine = parseInt(match[1]);
            } else {
                const cleanPart = part.replace(/<[^>]*>/g, '').trim();
                const shouldHighlight = (currentLine !== -1 && lineSet.has(currentLine)) || matchAllLines;
                if (shouldHighlight && cleanPart !== '') {
                    if (/<(table|td|th|tr|tbody|thead)[\s>]/i.test(part)) {
                        processed += part.replace(/<(td|th|tr)\b([^>]*)>/gi, `<$1$2 class=\"${currentHighlightClass} pathrag-highlight text-slate-900 dark:text-slate-100 cursor-pointer pointer-events-auto\">`);
                    } else {
                        const processedPartLines = part.split(/\n/).map(line => {
                            if (!line.trim()) return line;
                            const blockMatch = line.match(/^(\s*(?:#+\s*|\* |\- |\+ |\d+\.\s*|> \s*)*)(.*)$/);
                            const prefix = blockMatch ? blockMatch[1] : '';
                            const content = blockMatch ? blockMatch[2] : line;

                            if (!content.trim()) return line;

                            return `${prefix}<mark class=\"${currentHighlightClass} pathrag-highlight text-slate-900 dark:text-slate-100 rounded px-0.5 cursor-pointer pointer-events-auto\">${content}</mark>`;
                        });
                        processed += processedPartLines.join('\n');
                    }
                } else {
                    processed += part;
                }
            }
        }
        return processed || textToProcess;
    };

    // Use raw content if no highlighting possible, otherwise processed.
    // getProcessedContent is called both with `lines` (highlight per line)
    // or without `lines` (fall back to citedSnippet). When both are missing,
    // `getProcessedContent` returns unchanged text.
    const shouldProcess = !!lines || !!citedSnippet;
    const rawDisplayContent = shouldProcess ? getProcessedContent() : (fullMarkdown !== null ? (fullMarkdown || chunkContent) : chunkContent);
    const displayContent = rawDisplayContent
        ? normalizeSidebarLineBreaks(rawDisplayContent.replace(/(?:#|<!--)\s*Page\s+(\d+)\s*(?:-->)?/gi, (match, p1) => {
            return `\n\n<div class="sidebar-page-marker" data-page="${p1}"></div>\n\n${match}\n\n`;
        }).replace(/\[(?:L|ln):?\s*\d+(?:-\d+)?\]\s*/gi, ''))
        : '';

    return (
        <>
            <div className="fixed inset-0 bg-black/10 z-[49]" onClick={onClose} />
            <div className={`
                ${className || `
                absolute z-50 shadow-2xl left-0 top-4 bottom-4
                ${sidebarExpanded
                    ? 'w-[calc((100vw-min(100vw,80rem))/2_+_34rem)] md:w-[calc((100vw-min(100vw,80rem))/2_+_35rem)] lg:w-[calc((100vw-min(100vw,80rem))/2_+_35rem)]'
                    : 'w-[calc((100vw-min(100vw,80rem))/2_+_17rem)] md:w-[calc((100vw-min(100vw,80rem))/2_+_17.5rem)] lg:w-[calc((100vw-min(100vw,80rem))/2_+_17.5rem)]'
                } md:top-6 md:bottom-6 lg:top-6 lg:bottom-6 bg-white dark:bg-slate-900 border-r border-slate-200 dark:border-slate-700 flex flex-col animate-in slide-in-from-left duration-300
                transition-[width] ease-in-out
                `}
            `}>
                {/* Right-edge resize handle */}
                {!className && (
                    <div
                        onMouseEnter={() => setHandleHovered(true)}
                        onMouseLeave={() => setHandleHovered(false)}
                        onClick={toggleSidebar}
                        className="absolute top-0 bottom-0 -right-4 w-8 z-[51] flex items-center justify-center cursor-pointer group"
                        title={sidebarExpanded ? 'Collapse' : 'Expand'}
                    >
                        {/* Subtle line background indicator on hover */}
                        <div className={`absolute top-0 bottom-0 right-4 w-0.5 bg-indigo-500/20 transition-opacity duration-300 ${handleHovered ? 'opacity-100' : 'opacity-0'}`} />

                        {/* Modern pill indicator */}
                        <div className={`
                            relative z-10 flex items-center justify-center h-14 w-4 rounded-full shadow-sm border transition-all duration-300
                            ${handleHovered
                                ? 'bg-indigo-500 scale-110 shadow-md border-indigo-600 text-white'
                                : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 text-slate-400 dark:text-slate-500'
                            }
                        `}>
                            {sidebarExpanded ? (
                                <ChevronRight className="w-3 h-3" strokeWidth={3} />
                            ) : (
                                <ChevronLeft className="w-3 h-3" strokeWidth={3} />
                            )}
                        </div>
                    </div>
                )}
                <div className="p-3 border-b border-slate-100 dark:border-slate-700 flex justify-between items-center bg-slate-50 dark:bg-slate-800 shrink-0">
                    <div className="flex flex-col min-w-0">
                        <h3 className="font-semibold text-slate-800 dark:text-slate-100 text-xs uppercase flex items-center gap-2">
                            <FileText className="w-3.5 h-3.5 text-indigo-500" />
                            Reference (Doc {documentId || '?'})
                        </h3>
                        <span className="text-xs text-slate-500 font-medium truncate" title={filename}>{filename || 'Unknown'}</span>
                    </div>
                    <button onClick={onClose} className="p-1 hover:bg-slate-200 dark:hover:bg-slate-700 rounded-full transition-colors" title="Close">
                        <X className="w-4 h-4 text-slate-500" />
                    </button>
                </div>

                <div className="p-2 flex flex-col gap-2 border-b border-slate-100 dark:border-slate-700 shrink-0">
                    <div className="flex items-center justify-between">
                        <div className="flex bg-slate-100 p-0.5 rounded dark:bg-slate-700">
                            <button
                                onClick={() => setViewMode('text')}
                                className={`px-2 py-1 text-xs font-medium rounded transition-all ${viewMode === 'text' ? 'bg-white text-slate-800 shadow-sm dark:bg-slate-600 dark:text-white' : 'text-slate-500 hover:text-slate-700 dark:text-slate-400'}`}
                            >
                                Text
                            </button>
                            <button
                                onClick={() => setViewMode('pdf')}
                                disabled={!documentId}
                                className={`px-2 py-1 text-xs font-medium rounded transition-all ${viewMode === 'pdf' ? 'bg-white text-slate-800 shadow-sm dark:bg-slate-600 dark:text-white' : 'text-slate-500 hover:text-slate-700 dark:text-slate-400'} disabled:opacity-50 disabled:cursor-not-allowed`}
                            >
                                PDF
                            </button>
                            <button
                                onClick={() => setViewMode('manual')}
                                className={`px-2 py-1 text-xs font-medium rounded transition-all flex items-center gap-1 ${viewMode === 'manual' ? 'bg-white text-slate-800 shadow-sm dark:bg-slate-600 dark:text-white' : 'text-slate-500 hover:text-slate-700 dark:text-slate-400'}`}
                            >
                                <Search className="w-3 h-3" />
                                Manual
                            </button>
                            <button
                                onClick={() => setViewMode('diagram')}
                                className={`px-2 py-1 text-xs font-medium rounded transition-all flex items-center gap-1 ${viewMode === 'diagram' ? 'bg-white text-slate-800 shadow-sm dark:bg-slate-600 dark:text-white' : 'text-slate-500 hover:text-slate-700 dark:text-slate-400'}`}
                            >
                                <Share2 className="w-3 h-3" />
                                Diagram
                            </button>
                            <button
                                onClick={() => setViewMode('graph')}
                                className={`px-2 py-1 text-xs font-medium rounded transition-all flex items-center gap-1 ${viewMode === 'graph' ? 'bg-white text-slate-800 shadow-sm dark:bg-slate-600 dark:text-white' : 'text-slate-500 hover:text-slate-700 dark:text-slate-400'}`}
                            >
                                <Network className="w-3 h-3" />
                                Graph
                            </button>
                            <button
                                onClick={() => setViewMode('sources')}
                                disabled={!hasSources}
                                className={`px-2 py-1 text-xs font-medium rounded transition-all flex items-center gap-1 ${viewMode === 'sources' ? 'bg-white text-slate-800 shadow-sm dark:bg-slate-600 dark:text-white' : 'text-slate-500 hover:text-slate-700 dark:text-slate-400'} disabled:opacity-50 disabled:cursor-not-allowed`}
                            >
                                <List className="w-3 h-3" />
                                Sources
                                {hasSources && (
                                    <span className="bg-blue-100 dark:bg-blue-900/50 text-blue-600 dark:text-blue-300 text-[9px] font-semibold px-1 py-0.5 rounded-full min-w-[14px] text-center leading-none">
                                        {allSources!.length}
                                    </span>
                                )}
                            </button>
                        </div>
                        {viewMode === 'text' && (
                            <div className="flex items-center gap-2">
                                <span className="text-[10px] font-medium text-slate-400">Ref: {Array.isArray(page) ? page.join(', ') : page}</span>
                                {visiblePage && (
                                    <span className={`text-xs font-semibold px-2 py-0.5 rounded transition-all ${
                                        String(visiblePage) === String(Array.isArray(page) ? page[0] : page) 
                                            ? 'bg-blue-100 text-blue-700 dark:bg-blue-900/60 dark:text-blue-300 ring-1 ring-blue-300/50 dark:ring-blue-500/50' 
                                            : 'text-slate-600 dark:text-slate-300 bg-slate-200 dark:bg-slate-700'
                                    }`}>
                                        Page. {visiblePage}
                                    </span>
                                )}
                            </div>
                        )}
                    </div>
                    {viewMode === 'pdf' && (
                        <div className="flex items-center justify-center gap-2 bg-slate-50 p-1 rounded border border-slate-100 dark:bg-slate-800 dark:border-slate-700">
                            <button onClick={() => setPdfScale(s => Math.max(0.3, s - 0.1))} className="p-0.5 hover:bg-white rounded dark:hover:bg-slate-600"><ZoomOut className="w-3 h-3" /></button>
                            <span className="text-[9px] font-mono w-8 text-center">{Math.round(pdfScale * 100)}%</span>
                            <button onClick={() => setPdfScale(s => Math.min(2.0, s + 0.1))} className="p-0.5 hover:bg-white rounded dark:hover:bg-slate-600"><ZoomIn className="w-3 h-3" /></button>
                        </div>
                    )}
                    {viewMode === 'diagram' && diagramStarted && (
                        <div className="flex items-center justify-between gap-2 bg-slate-50 p-1 rounded border border-slate-100 dark:bg-slate-800 dark:border-slate-700">
                            <div className="flex items-center gap-1">
                                <button onClick={() => setDiagramZoom(z => Math.max(0.3, +(z - 0.1).toFixed(1)))} className="p-0.5 hover:bg-white rounded dark:hover:bg-slate-600" title="Zoom out"><ZoomOut className="w-3 h-3" /></button>
                                <span className="text-[9px] font-mono w-8 text-center">{Math.round(diagramZoom * 100)}%</span>
                                <button onClick={() => setDiagramZoom(z => Math.min(3.0, +(z + 0.1).toFixed(1)))} className="p-0.5 hover:bg-white rounded dark:hover:bg-slate-600" title="Zoom in"><ZoomIn className="w-3 h-3" /></button>
                                {diagramCode && (
                                    <button
                                        onClick={() => setShowDiagramCode(v => !v)}
                                        className={`p-0.5 rounded transition-colors ${showDiagramCode ? 'bg-indigo-100 dark:bg-indigo-900/50 text-indigo-600' : 'hover:bg-white dark:hover:bg-slate-600 text-slate-500'}`}
                                        title="View Mermaid code"
                                    >
                                        <Code2 className="w-3 h-3" />
                                    </button>
                                )}
                            </div>
                            <div className="flex items-center gap-1">
                                <button
                                    onClick={() => { setDiagramCode(null); setDiagramSvg(null); setDiagramError(null); generateDiagram(); }}
                                    disabled={loadingDiagram}
                                    className="flex items-center gap-1 px-2 py-0.5 text-[9px] font-medium text-slate-500 hover:text-slate-800 dark:hover:text-slate-200 hover:bg-white dark:hover:bg-slate-700 rounded transition-all disabled:opacity-50"
                                    title="Regenerate diagram"
                                >
                                    <RefreshCw className={`w-3 h-3 ${loadingDiagram ? 'animate-spin' : ''}`} />
                                    Regenerate
                                </button>
                                <button
                                    onClick={() => { setDiagramCode(null); setDiagramSvg(null); setDiagramError(null); setDiagramStarted(false); }}
                                    disabled={loadingDiagram}
                                    className="flex items-center gap-1 px-2 py-0.5 text-[9px] font-medium text-slate-500 hover:text-slate-800 dark:hover:text-slate-200 hover:bg-white dark:hover:bg-slate-700 rounded transition-all disabled:opacity-50"
                                    title="Change model"
                                >
                                    Change model
                                </button>
                                {(panX !== 0 || panY !== 0) && (
                                    <button
                                        onClick={() => { setPanX(0); setPanY(0); }}
                                        className="flex items-center gap-1 px-2 py-0.5 text-[9px] font-medium text-slate-500 hover:text-slate-800 dark:hover:text-slate-200 hover:bg-white dark:hover:bg-slate-700 rounded transition-all"
                                        title="Center"
                                    >
                                        Center
                                    </button>
                                )}
                            </div>
                        </div>
                    )}
                    {/* Mermaid code panel */}
                    {viewMode === 'diagram' && diagramStarted && showDiagramCode && diagramCode && (
                        <div className="bg-slate-900 border-t border-slate-700 shrink-0 max-h-40 overflow-auto">
                            <div className="flex items-center justify-between px-2 py-1 border-b border-slate-700 bg-slate-800 sticky top-0">
                                <span className="text-[9px] font-mono font-semibold text-slate-400 uppercase tracking-wider">Mermaid</span>
                                <button
                                    onClick={() => {
                                        navigator.clipboard.writeText(diagramCode);
                                        setCodeCopied(true);
                                        setTimeout(() => setCodeCopied(false), 1500);
                                    }}
                                    className="flex items-center gap-1 text-[9px] text-slate-400 hover:text-white transition-colors"
                                >
                                    {codeCopied ? <CheckIcon className="w-3 h-3 text-green-400" /> : <Copy className="w-3 h-3" />}
                                    {codeCopied ? 'Copied!' : 'Copy'}
                                </button>
                            </div>
                            <pre className="p-2 text-[10px] font-mono text-green-300 whitespace-pre-wrap break-all leading-relaxed">{diagramCode}</pre>
                        </div>
                    )}
                </div>

                <div className="flex-1 bg-slate-50 overflow-hidden relative dark:bg-slate-900/50">
                    {viewMode === 'text' ? (
                        <div
                            ref={scrollRef}
                            className="h-full overflow-y-auto p-3 text-[11px] dark:text-slate-300 leading-relaxed relative"
                            onScroll={handleScroll}
                            onClick={(e) => {
                                const target = e.target as HTMLElement;
                                const markElement = target.closest('.pathrag-highlight');
                                if (markElement) {
                                    const containerRect = e.currentTarget.getBoundingClientRect();
                                    const markRect = markElement.getBoundingClientRect();
                                    setPalettePos({
                                        top: markRect.bottom - containerRect.top + e.currentTarget.scrollTop + 5,
                                        left: markRect.left - containerRect.left + e.currentTarget.scrollLeft
                                    });
                                    setShowPalette(true);
                                } else {
                                    setShowPalette(false);
                                }
                            }}
                        >
                            {showPalette && (
                                <div
                                    className="absolute z-50 flex gap-2 p-2 bg-white dark:bg-slate-800 rounded-lg shadow-lg border border-slate-200 dark:border-slate-700"
                                    style={{ top: palettePos.top, left: palettePos.left }}
                                    onClick={(e) => e.stopPropagation()}
                                >
                                    <button onClick={() => { setHighlightColor('yellow'); localStorage.setItem('pathrag_highlight_color', 'yellow'); window.dispatchEvent(new Event('pathrag_highlight_color_changed')); setShowPalette(false); }} className={`w-6 h-6 rounded-full bg-yellow-400 border-2 ${highlightColor === 'yellow' ? 'border-slate-800 dark:border-white' : 'border-transparent'}  transition-transform`} title="Yellow"></button>
                                    <button onClick={() => { setHighlightColor('blue'); localStorage.setItem('pathrag_highlight_color', 'blue'); window.dispatchEvent(new Event('pathrag_highlight_color_changed')); setShowPalette(false); }} className={`w-6 h-6 rounded-full bg-blue-400 border-2 ${highlightColor === 'blue' ? 'border-slate-800 dark:border-white' : 'border-transparent'}  transition-transform`} title="Blue"></button>
                                    <button onClick={() => { setHighlightColor('green'); localStorage.setItem('pathrag_highlight_color', 'green'); window.dispatchEvent(new Event('pathrag_highlight_color_changed')); setShowPalette(false); }} className={`w-6 h-6 rounded-full bg-green-400 border-2 ${highlightColor === 'green' ? 'border-slate-800 dark:border-white' : 'border-transparent'}  transition-transform`} title="Green"></button>
                                </div>
                            )}
                            {loading ? (
                                <div className="flex justify-center p-4"><Loader2 className="w-4 h-4 animate-spin text-slate-400" /></div>
                            ) : displayContent ? (
                                <div className="prose prose-sm dark:prose-invert max-w-none [&_p]:indent-8">
                                    <ReactMarkdown rehypePlugins={[rehypeRaw]} remarkPlugins={[remarkGfm, remarkBreaks]}>
                                        {displayContent}
                                    </ReactMarkdown>
                                </div>
                            ) : (
                                <p className="text-slate-400 italic text-center mt-10">Unavailable Content</p>
                            )}
                        </div>
                    ) : viewMode === 'sources' ? (
                        /* ── Sources View ── */
                        <div className="h-full overflow-y-auto p-3 space-y-2">
                            {hasSources ? (
                                <>
                                    <p className="text-[10px] text-slate-400 dark:text-slate-500 font-medium uppercase tracking-wider mb-2">
                                        {allSources!.length} fonte{allSources!.length !== 1 ? 's' : ''} utilizada{allSources!.length !== 1 ? 's' : ''} na resposta
                                    </p>
                                    {allSources!
                                        .map((source, idx) => ({ source, originalIdx: idx }))
                                        .sort((a, b) => {
                                            const numA = sourceCitationNumbers?.[a.originalIdx];
                                            const numB = sourceCitationNumbers?.[b.originalIdx];
                                            if (numA != null && numB != null) return numA - numB;
                                            if (numA != null) return -1;
                                            if (numB != null) return 1;
                                            return a.originalIdx - b.originalIdx;
                                        })
                                        .map(({ source, originalIdx: idx }) => {
                                            const srcFilename = source.source_filename || source.filename || 'Unknown';
                                            const srcPage = source.page_number;
                                            const srcContent = source.content || source.content_preview || source.meta?.description || source.meta?.content || '';
                                            const preview = srcContent.replace(/\[(?:L|ln):?\d+\]/gi, '').replace(/<[^>]*>/g, '').trim().substring(0, 180);
                                            const isCurrentCitation = currentCitationIndex !== null && currentCitationIndex !== undefined && idx === currentCitationIndex;
                                            const citationNum = sourceCitationNumbers?.[idx] ?? (idx + 1);

                                            return (
                                                <button
                                                    key={`source-${idx}`}
                                                    onClick={() => {
                                                        if (onSourceSelect) {
                                                            onSourceSelect(source, idx);
                                                        }
                                                        setViewMode('text');
                                                    }}
                                                    className={`w-full text-left p-2.5 rounded-lg border transition-all duration-200 hover:shadow-md group ${isCurrentCitation
                                                        ? 'border-blue-400 dark:border-blue-500 bg-blue-50/80 dark:bg-blue-900/30 ring-1 ring-blue-300 dark:ring-blue-600'
                                                        : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:border-slate-300 dark:hover:border-slate-600'
                                                        }`}
                                                >
                                                    <div className="flex items-start gap-2">
                                                        {/* Index badge */}
                                                        <span className={`flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center text-[9px] font-semibold ${isCurrentCitation
                                                            ? 'bg-blue-500 text-white'
                                                            : 'bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300 group-hover:bg-blue-100 dark:group-hover:bg-blue-900/50 group-hover:text-blue-600 dark:group-hover:text-blue-300'
                                                            } transition-colors`}>
                                                            {citationNum !== null ? citationNum : '—'}
                                                        </span>

                                                        <div className="flex-1 min-w-0">
                                                            {/* Filename + page */}
                                                            <div className="flex items-center gap-1.5 mb-1">
                                                                <FileText className={`w-3 h-3 flex-shrink-0 ${isCurrentCitation ? 'text-blue-500' : 'text-slate-400'
                                                                    }`} />
                                                                <span className="text-[11px] font-semibold text-slate-700 dark:text-slate-200 truncate">
                                                                    {srcFilename}
                                                                </span>
                                                                {srcPage && (
                                                                    <span className="text-[9px] font-mono text-slate-400 dark:text-slate-500 flex-shrink-0">
                                                                        p.{Array.isArray(srcPage) ? srcPage.join(',') : srcPage}
                                                                    </span>
                                                                )}
                                                            </div>

                                                            {/* Content preview */}
                                                            {preview && (
                                                                <p className="text-[10px] text-slate-500 dark:text-slate-400 leading-snug line-clamp-3">
                                                                    {preview}{srcContent.length > 180 ? '…' : ''}
                                                                </p>
                                                            )}
                                                        </div>

                                                        {/* Current indicator */}
                                                        {isCurrentCitation && (
                                                            <span className="flex-shrink-0 text-[8px] font-semibold text-blue-500 dark:text-blue-400 uppercase tracking-wider mt-0.5">current</span>
                                                        )}
                                                    </div>
                                                </button>
                                            );
                                        })}
                                </>
                            ) : (
                                <p className="text-slate-400 italic text-center mt-10 text-xs">No font available</p>
                            )}
                        </div>
                    ) : viewMode === 'graph' ? (
                        /* ── Graph View ── */
                        <div className="h-full overflow-hidden bg-slate-50 dark:bg-slate-900/50 relative flex flex-col">
                            {/* Graph Mode Toggle */}
                            {graphData && graphData.nodes?.length > 0 && (
                                <div className="flex items-center justify-center gap-1 py-1.5 px-2 bg-slate-100 dark:bg-slate-800/80 border-b border-slate-200 dark:border-slate-700 shrink-0">
                                    <button
                                        onClick={() => setGraphMode('propagation')}
                                        className={`flex items-center gap-1.5 px-3 py-1 text-[10px] font-semibold rounded-md transition-all ${graphMode === 'propagation'
                                            ? 'bg-indigo-600 text-white shadow-sm'
                                            : 'text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200 hover:bg-slate-200 dark:hover:bg-slate-700'
                                            }`}
                                    >
                                        <Sparkles className="w-3 h-3" />
                                        Propagation
                                    </button>
                                    <button
                                        onClick={() => setGraphMode('static')}
                                        className={`flex items-center gap-1.5 px-3 py-1 text-[10px] font-semibold rounded-md transition-all ${graphMode === 'static'
                                            ? 'bg-slate-700 text-white shadow-sm dark:bg-slate-600'
                                            : 'text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200 hover:bg-slate-200 dark:hover:bg-slate-700'
                                            }`}
                                    >
                                        <BarChart3 className="w-3 h-3" />
                                        Static
                                    </button>
                                </div>
                            )}
                            <div className="flex-1 overflow-hidden relative">
                                {loadingGraph ? (
                                    <div className="flex flex-col items-center justify-center h-full text-slate-400">
                                        <Loader2 className="w-8 h-8 animate-spin mb-2 text-slate-400" />
                                        <p className="text-xs">Loading graph...</p>
                                    </div>
                                ) : graphData && graphData.nodes?.length > 0 ? (
                                    graphMode === 'propagation' && graphPaths.length > 0 ? (
                                        <GraphPropagation data={graphData} paths={graphPaths} prunedEdges={graphPrunedEdges} />
                                    ) : (
                                        <GraphFast data={graphData} folderId={folderId} isSearchResult={true} />
                                    )
                                ) : (
                                    <div className="flex flex-col items-center justify-center h-full text-slate-400 px-4 text-center">
                                        <Network className="w-12 h-12 mb-3 opacity-50" />
                                        <p className="text-xs">No graph data available for this answer.</p>
                                    </div>
                                )}
                            </div>
                        </div>
                    ) : viewMode === 'diagram' ? (
                        /* ── Diagram (Mermaid) View ── */
                        <div className="h-full overflow-hidden bg-slate-50 dark:bg-slate-900/50 relative flex flex-col">
                            {!diagramStarted ? (
                                /* ── Config screen: choose model then generate ── */
                                <div className="flex flex-col items-center justify-center h-full px-5 gap-5">
                                    <div className="flex flex-col items-center gap-2 text-slate-400 dark:text-slate-500">
                                        <Share2 className="w-10 h-10 opacity-40" />
                                        <p className="text-xs font-medium text-slate-600 dark:text-slate-300 text-center">
                                            Generate a Mermaid diagram from the context of this quote
                                        </p>
                                    </div>
                                    <div className="w-full flex flex-col gap-1.5">
                                        <label className="text-[10px] font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                                            AI model
                                        </label>
                                        <HierarchicalModelSelector
                                            value={diagramModel}
                                            onChange={setDiagramModel}
                                            placeholder="Use default template..."
                                            defaultOption={{ label: 'Default template (chat settings)', value: 'default' }}
                                            rememberSelection={false}
                                        />
                                    </div>
                                    <button
                                        onClick={() => { setDiagramStarted(true); generateDiagram(); }}
                                        className="flex items-center gap-2 px-4 py-2 text-xs font-semibold bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 transition-colors shadow-sm w-full justify-center"
                                    >
                                        <Wand2 className="w-3.5 h-3.5" />
                                        Generate Diagram
                                    </button>
                                </div>
                            ) : loadingDiagram ? (
                                <div className="flex flex-col items-center justify-center h-full text-slate-400">
                                    <Loader2 className="w-8 h-8 animate-spin mb-3" />
                                    <p className="text-xs font-medium">Generating diagram with AI...</p>
                                    <p className="text-[10px] text-slate-400 mt-1">This could take a few seconds</p>
                                </div>
                            ) : diagramError ? (
                                <div className="flex flex-col items-center justify-center h-full text-slate-400 px-4 text-center gap-3">
                                    <Share2 className="w-10 h-10 opacity-40" />
                                    <p className="text-xs text-red-500 dark:text-red-400">{diagramError}</p>
                                    <div className="flex gap-2">
                                        <button
                                            onClick={() => { setDiagramCode(null); setDiagramSvg(null); setDiagramError(null); generateDiagram(); }}
                                            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-indigo-600 text-white rounded-md hover:bg-indigo-700 transition-colors"
                                        >
                                            <RefreshCw className="w-3 h-3" />
                                            Try again
                                        </button>
                                        <button
                                            onClick={() => { setDiagramCode(null); setDiagramSvg(null); setDiagramError(null); setDiagramStarted(false); }}
                                            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-200 rounded-md hover:bg-slate-300 dark:hover:bg-slate-600 transition-colors"
                                        >
                                            Change model
                                        </button>
                                    </div>
                                </div>
                            ) : diagramSvg ? (
                                <div
                                    className="flex-1 overflow-hidden bg-white dark:bg-slate-900 relative"
                                    style={{ cursor: isDragging ? 'grabbing' : 'grab' }}
                                    onMouseDown={(e) => {
                                        if (e.button !== 0) return;
                                        setIsDragging(true);
                                        dragStartRef.current = { x: e.clientX, y: e.clientY, panX, panY };
                                        e.preventDefault();
                                    }}
                                    onMouseMove={(e) => {
                                        if (!isDragging || !dragStartRef.current) return;
                                        setPanX(dragStartRef.current.panX + (e.clientX - dragStartRef.current.x));
                                        setPanY(dragStartRef.current.panY + (e.clientY - dragStartRef.current.y));
                                    }}
                                    onMouseUp={() => setIsDragging(false)}
                                    onMouseLeave={() => setIsDragging(false)}
                                    onWheel={(e) => {
                                        e.preventDefault();
                                        const delta = e.deltaY > 0 ? -0.1 : 0.1;
                                        setDiagramZoom(z => Math.min(3.0, Math.max(0.3, +(z + delta).toFixed(1))));
                                    }}
                                >
                                    <div
                                        style={{
                                            transform: `translate(${panX}px, ${panY}px) scale(${diagramZoom})`,
                                            transformOrigin: 'center center',
                                            transition: isDragging ? 'none' : 'transform 0.15s ease',
                                            width: '100%',
                                            height: '100%',
                                            display: 'flex',
                                            alignItems: 'center',
                                            justifyContent: 'center',
                                        }}
                                        dangerouslySetInnerHTML={{ __html: diagramSvg }}
                                    />
                                </div>
                            ) : (
                                <div className="flex flex-col items-center justify-center h-full text-slate-400 px-4 text-center">
                                    <Share2 className="w-12 h-12 mb-3 opacity-30" />
                                    <p className="text-xs">In the diagram available.</p>
                                </div>
                            )}
                        </div>
                    ) : viewMode === 'manual' ? (
                        /* ── Manual Search View ── */
                        <ManualSearchTab
                            folderId={folderId}
                            documentId={documentId}
                            allSources={allSources}
                        />
                    ) : (
                        <div className="h-full overflow-y-auto bg-slate-200/50 flex justify-center dark:bg-black/20">
                            {pdfBlobUrl ? (
                                <Document file={pdfBlobUrl} loading={<Loader2 className="animate-spin text-slate-400 w-6 h-6" />} className="shadow-sm">
                                    <Page
                                        pageNumber={Number(Array.isArray(page) ? page[0] : page) || 1}
                                        scale={pdfScale}
                                        renderTextLayer={false}
                                        renderAnnotationLayer={false}
                                        className="shadow-md"
                                    />
                                </Document>
                            ) : (
                                <div className="flex flex-col items-center justify-center h-full text-slate-400 text-[10px]">
                                    <Loader2 className="w-6 h-6 animate-spin mb-1" />
                                    <p>Loading...</p>
                                </div>
                            )}
                        </div>
                    )}
                </div>

                {onOpenFull && (
                    <div className="p-2 border-t border-slate-100 dark:border-slate-700 shrink-0">
                        <button
                            onClick={onOpenFull}
                            disabled={!documentId}
                            className="w-full flex items-center justify-center gap-1.5 px-2 py-2 bg-blue-600 text-white rounded hover:bg-blue-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed text-xs font-medium shadow-sm"
                        >
                            <FileText className="w-3 h-3" />
                            View Full
                        </button>
                    </div>
                )}
            </div >
        </>
    );
};

export default CitationSidebar;
