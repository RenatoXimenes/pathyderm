import React, { useEffect, useRef, useState, useCallback } from 'react';
// @ts-ignore
import ForceGraph2D from 'react-force-graph-2d';
import { Maximize, Minimize, FileText, X, Merge } from 'lucide-react';
import { Modal, Button } from '../UI/UI';
import DocumentViewer from '../documents/DocumentViewer';
import { documentAPI, knowledgeGraphAPI } from '../../services/api';
import { toast } from 'sonner';

interface Node { id: string; label: string; type: string; description?: string; metadata?: any; x?: number; y?: number; fx?: number; fy?: number; }
interface Edge { id: string; source: string | Node; target: string | Node; weight: number; label?: string; description?: string; highlighted?: boolean; metadata?: any; }
interface GraphData { nodes: Node[]; edges: Edge[]; }
export interface PhysicsConfig {
    repulsion: number;
    linkDistance: number;
    centerGravity: number;
    particles: boolean;
    textScale: number;
    bgColor?: string;
}
interface GraphProps { data: GraphData; folderId?: string | null; onRefresh?: () => void; physicsConfig?: PhysicsConfig; isSearchResult?: boolean; }

const fixLegacyAccents = (str: string) => {
    return str.replace(/_/g, ' ')
        .replace(/\bRESPONS VAL POR\b/gi, 'RESPONSÁVEL POR')
        .replace(/\bRESPONS VEL POR\b/gi, 'RESPONSÁVEL POR')
        .replace(/\bRESPONSAVEL POR\b/gi, 'RESPONSÁVEL POR')
        .replace(/\bINTERPOSI O\b/gi, 'INTERPOSIÇÃO')
        .replace(/\bV TIMA\b/gi, 'VÍTIMA');
};

const InteractiveTag = ({ children, color }: { children: React.ReactNode; color: string }) => {
    const [expanded, setExpanded] = useState(false);
    const text = String(children);
    const isLong = text.length > 20;

    return (
        <span
            onClick={() => setExpanded(!expanded)}
            className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-medium cursor-pointer transition-all hover:opacity-90 mr-1 mb-1
            ${color === 'topics' ? 'bg-teal-600 text-white' : 'bg-indigo-600 text-white'}
        `}
            title={text}
        >
            {expanded || !isLong ? text : text.substring(0, 20) + '...'}
        </span>
    );
};

const EntityBadge = ({ name, entity }: { name: string; entity: any }) => {
    if (!entity) return <span className="font-semibold text-slate-700 dark:text-slate-200">{name}</span>;
    return (
        <span className="group inline-block align-middle cursor-default">
            <span className="relative px-1.5 py-0.5 bg-blue-50/80 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300 rounded font-semibold border border-blue-200/60 dark:border-blue-800/60 text-[11px] transition-colors group-hover:bg-blue-100 dark:group-hover:bg-blue-800 shadow-sm" title={!entity.description ? entity.type : undefined}>
                {fixLegacyAccents(name)}
            </span>
            {entity.description && (
                <span className="fixed z-[9999] p-3.5 w-64 bg-slate-800/95 backdrop-blur-sm text-white text-xs rounded-xl shadow-2xl border border-slate-700/80 opacity-0 group-hover:opacity-100 transition-all duration-200 pointer-events-none scale-95 flex flex-col gap-1.5 ml-2 -mt-10" style={{ transformOrigin: 'left bottom' }}>
                    <span className="font-semibold text-[10px] text-blue-300 uppercase border-b border-slate-600/50 pb-1.5 tracking-wider">{entity.type}</span>
                    <span className="leading-relaxed whitespace-pre-line font-normal text-slate-200/90">{entity.description.replace(/<SEP>/g, '\\n')}</span>
                </span>
            )}
        </span>
    );
};

const EDGE_EXPLANATIONS: Record<string, string> = {
    'UTILIZA': 'The source uses the target resource.',
    'AFETADO_POR': 'The target influences or affects the source.',
    'LOCALIZADO_EM': 'The source is located in or limited to the target.',
    'RESPONSAVEL_POR': 'The source is responsible for, authors, or manages the target.',
    'ACOMPANHA': 'The source accompanies or is attached to the target.',
    'VISTA_A': 'A deadline or notice for reviewing the proceeding.',
    'REFERE_SE_A': 'The source mentions or refers to the target.',
    'PERTENCE_A': 'The source belongs to or is a member of the target.',
    'EMITIDO_POR': 'The target created, issued, or supplied the source document.',
    'CONECTADO_A': 'The source and target have a strong contextual connection.',
    'INTERPOSI_O': 'Filing an appeal or petition.',
    'INTERPOSIÇÃO': 'Filing an appeal or petition in the proceeding.'
};

const EdgeBadge = ({ label, description }: { label: string; description: string }) => {
    const cleanLabel = fixLegacyAccents(label);
    const displayDesc = description || EDGE_EXPLANATIONS[label] || `Relationship type: ${cleanLabel}`;

    return (
        <span className="group inline-block align-middle cursor-default">
            <span className="relative px-2 py-0.5 bg-indigo-50/80 dark:bg-indigo-900/40 text-indigo-700 dark:text-indigo-300 rounded-full font-semibold border border-indigo-200/60 dark:border-indigo-800/60 text-[10px] uppercase tracking-wider transition-colors group-hover:bg-indigo-100 dark:group-hover:bg-indigo-800 shadow-sm" title={!displayDesc ? cleanLabel : undefined}>
                {cleanLabel}
            </span>
            {displayDesc && (
                <span className="fixed z-[9999] p-3 w-52 bg-slate-800/95 backdrop-blur-sm text-white text-xs rounded-xl shadow-2xl border border-slate-700/80 opacity-0 group-hover:opacity-100 transition-all duration-200 pointer-events-none scale-95 ml-2 -mt-8" style={{ transformOrigin: 'left bottom' }}>
                    <span className="leading-relaxed whitespace-pre-line font-normal text-slate-200/90 block text-center flex-1">{displayDesc}</span>
                </span>
            )}
        </span>
    );
};

const PathRAGContextRenderer = ({ text }: { text: string }) => {
    const hasEntityMatch = text.match(/(?:The entity|A entidade) /i);
    const hasEdgeMatch = text.match(/(?:through edge|atraves da relacao|através da relação)/i);

    if (!hasEntityMatch && !hasEdgeMatch) {
         return <p className="text-slate-600 dark:text-slate-300 text-sm leading-relaxed">{text}</p>;
    }

    const entities: Record<string, { type: string; description: string }> = {};
    const edges: Array<{ label: string; description: string; source: string; target: string }> = [];

    const entityRegex = /(?:The entity|A entidade) (.+?) (?:is a|é do tipo|é um|é uma) (.+?) (?:with the description|com a descrição|com a descri[cç][aã]o)\((.*?)\)(?= through edge\(| através da relação\(| atrave?s da rela[cç][aã]o\(| and The entity| e A entidade| and | e |\.|\\$)/gi;
    let match;
    while ((match = entityRegex.exec(text)) !== null) {
        entities[match[1].trim()] = { type: match[2].trim(), description: match[3].trim() };
    }

    const edgeRegex = /(?:through edge|através da relação|atrave?s da rela[cç][aã]o)\s*\((.+?)\)\s*(?:(?:(?:to connect to|para conectar a)\s+)|(?:conectando(?:\s+a)?\s+))(.+?)\s+(?:and|e)\s+(.+?)(?=\.\s*The entity|\.\s*A entidade|\s+and\s+The entity|\s+e\s+A entidade|\.$|\. |$)/gi;
    while ((match = edgeRegex.exec(text)) !== null) {
        let edgeData = match[1];
        let label = edgeData;
        let edgeDesc = "";
        if (edgeData.includes(': ')) {
            const splitIdx = edgeData.indexOf(': ');
            label = edgeData.substring(0, splitIdx);
            edgeDesc = edgeData.substring(splitIdx + 2).trim();
        }
        let target = match[3].trim();
        if (target.endsWith('.')) target = target.slice(0, -1).trim();
        edges.push({ label: label.trim(), description: edgeDesc.trim(), source: match[2].trim(), target });
    }

    if (edges.length === 0) {
        return <p className="text-slate-600 dark:text-slate-300 text-sm leading-relaxed">{text}</p>;
    }

    return (
        <div className="flex flex-col gap-2.5 mt-2">
            <div className="text-[10px] font-semibold text-slate-400 dark:text-slate-500 uppercase tracking-wider mb-0.5">Relationship Path</div>
            {edges.map((edge, i) => (
                <div key={i} className="flex flex-wrap items-center justify-center gap-2.5 bg-slate-50 dark:bg-slate-800/80 p-3 rounded-xl border border-slate-200 dark:border-slate-700/80 shadow-sm relative">
                    <EntityBadge name={edge.source} entity={entities[edge.source]} />
                    <span className="text-slate-400 dark:text-slate-500 font-semibold mb-0.5 text-xs">→</span>
                    <EdgeBadge label={edge.label} description={edge.description} />
                    <span className="text-slate-400 dark:text-slate-500 font-semibold mb-0.5 text-xs">→</span>
                    <EntityBadge name={edge.target} entity={entities[edge.target]} />
                </div>
            ))}
        </div>
    );
};

const TypewriterHUD = ({ node, rank, total, bgColor, onComplete }: { node: any, rank: number, total: number, bgColor?: string, onComplete: () => void }) => {
    const [displayedText, setDisplayedText] = useState("");
    const [isDoneTyping, setIsDoneTyping] = useState(false);
    const fullTextRef = useRef("");

    useEffect(() => {
        setDisplayedText("");
        setIsDoneTyping(false);

        let text = node.description ? node.description.replace(/<SEP>/g, '\n') : "No description available.";
        if (text.length > 300) {
            const sub = text.substring(0, 300);
            const lastDot = sub.lastIndexOf('.');
            if (lastDot > 100) {
                text = sub.substring(0, lastDot + 1);
            } else {
                const lastSpace = sub.lastIndexOf(' ');
                text = sub.substring(0, lastSpace > 0 ? lastSpace : 300) + '...';
            }
        }
        fullTextRef.current = text;

        let currentIndex = 0;
        const intervalId = setInterval(() => {
            currentIndex++;
            setDisplayedText(fullTextRef.current.substring(0, currentIndex));
            
            if (currentIndex >= fullTextRef.current.length) {
                clearInterval(intervalId);
                setIsDoneTyping(true);
                setTimeout(onComplete, 2000);
            }
        }, 15);

        return () => clearInterval(intervalId);
    }, [node, onComplete]);

    return (
        <div className="absolute bottom-12 left-1/2 -translate-x-1/2 z-20 pointer-events-none flex flex-col items-center justify-center animate-fade-in w-full max-w-2xl px-4">
            <div 
                className="w-full backdrop-blur-sm border shadow-2xl p-6 text-left transform transition-all duration-500 overflow-hidden relative"
                style={{ 
                    backgroundColor: bgColor ? `color-mix(in srgb, ${bgColor} 20%, transparent)` : 'rgba(15, 23, 42, 0.2)',
                    borderColor: bgColor ? `color-mix(in srgb, ${bgColor} 60%, rgba(255,255,255,0.15))` : 'rgba(51, 65, 85, 0.3)'
                }}
            >
                <div className="absolute top-0 right-0 p-3 opacity-50">
                    <div className="flex gap-1.5">
                        <span className="w-1.5 h-1.5 rounded-full bg-slate-400 animate-pulse"></span>
                        <span className="w-1.5 h-1.5 rounded-full bg-slate-500 animate-pulse" style={{ animationDelay: '0.2s' }}></span>
                        <span className="w-1.5 h-1.5 rounded-full bg-slate-600 animate-pulse" style={{ animationDelay: '0.4s' }}></span>
                    </div>
                </div>
                
                <div 
                    className="flex items-center gap-3 mb-4 pb-3 border-b"
                    style={{ borderColor: bgColor ? `color-mix(in srgb, ${bgColor} 40%, transparent)` : '#1e293b' }}
                >
                    <span 
                        className="font-mono text-[10px] uppercase tracking-widest font-semibold px-2 py-1 rounded"
                        style={{ 
                            backgroundColor: bgColor ? `color-mix(in srgb, ${bgColor} 50%, transparent)` : '#1e293b',
                            color: bgColor ? `color-mix(in srgb, ${bgColor} 20%, white)` : '#64748b'
                        }}
                    >
                        [{rank}/{total}]
                    </span>
                    <h2 className="text-lg font-semibold text-slate-200 uppercase tracking-widest">
                        {fixLegacyAccents(node.label || node.id)}
                    </h2>
                    <span className="inline-block border border-slate-700 px-2 py-0.5 text-[9px] font-mono font-semibold rounded text-slate-400">
                        {node.type}
                    </span>
                </div>
                
                <div className="text-slate-300 font-mono text-sm leading-relaxed min-h-[80px]">
                    {displayedText}
                    {!isDoneTyping && <span className="inline-block w-2 h-4 bg-slate-500 animate-pulse ml-1 align-middle">&nbsp;</span>}
                </div>
            </div>
            <div className="text-slate-400 font-mono text-[9px] uppercase tracking-widest mt-3 opacity-60">
                Press 'ESC', click or drag through the canvas to ignore
            </div>
        </div>
    );
};

const GraphFast: React.FC<GraphProps> = ({ data, folderId, onRefresh, physicsConfig, isSearchResult }) => {
    const fgRef = useRef<any>(null);
    const containerRef = useRef<HTMLDivElement>(null);
    const [dimensions, setDimensions] = useState({ width: 800, height: 600 });
    const [isFullScreen, setIsFullScreen] = useState(false);
    
    // Setup graphic data, tracking degrees and types manually to construct score inside component.
    const graphData = React.useMemo(() => {
        const startProcessing = performance.now();
        console.log(`[PERF_LOG] GraphFast data mapped started...`);

        let maxDegree = 1;
        const degrees = new Map<string, number>();
        const edgePairs: Record<string, number> = {};
        const edgeIndices: Record<string, number> = {};

        data.edges.forEach(e => {
            const sid = typeof e.source === 'object' ? (e.source as Node).id : String(e.source);
            const tid = typeof e.target === 'object' ? (e.target as Node).id : String(e.target);
            const pair = [sid, tid].sort().join('|||');
            edgePairs[pair] = (edgePairs[pair] || 0) + 1;
        });

        const links = data.edges.map(e => {
            const sid = typeof e.source === 'object' ? (e.source as Node).id : String(e.source);
            const tid = typeof e.target === 'object' ? (e.target as Node).id : String(e.target);
            degrees.set(sid, (degrees.get(sid) || 0) + 1);
            degrees.set(tid, (degrees.get(tid) || 0) + 1);
            const pair = [sid, tid].sort().join('|||');
            const total = edgePairs[pair];
            const idx = edgeIndices[pair] || 0;
            edgeIndices[pair] = idx + 1;

            let maxCurve = 0;
            if (total > 1) {
                const step = 0.35;
                maxCurve = (idx - (total - 1) / 2) * step;
            }

            return {
                ...e,
                source: sid,
                target: tid,
                _pair: pair,
                _targetCurvature: maxCurve,
                currentCurvature: 0
            }
        });

        // Compute degree multiplier bounds early
        degrees.forEach(val => { if(val > maxDegree) maxDegree = val; });
        
        const TYPE_MULTIPLIERS: Record<string, number> = {
            'person': 3.0, 'organization': 2.5, 'event': 2.0, 'geo': 1.5, 'category': 0.3, 'Unknown': 0.1
        };

        const nodes = data.nodes.map(n => {
            const deg = degrees.get(n.id) || 0;
            const score = deg * (TYPE_MULTIPLIERS[n.type] || 1.0);
            return {
                ...n,
                degree: deg,
                val: (deg / maxDegree) * 3 + 0.5, // much smaller nodes
                score
            }
        });
        
        const endProcessing = performance.now();
        console.log(`[PERF_LOG] GraphFast data mapped finished in ${(endProcessing - startProcessing).toFixed(2)} ms.`);
        return { nodes, edges: links };
    }, [data]);

    const topNodes = React.useMemo(() => {
         // If it is searched, the Back-end has already returned the anchored nodes ordered by the semantic (vector) relevance in the first positions of the array.
         // Therefore, we directly took the first `[0]` node to the focus of Canvas without reordering by Hub Score.
         if (isSearchResult) {
             // Returns only the first node in the original list (most relevant of vector query)
             return graphData.nodes.length > 0 ? [graphData.nodes[0]] : [];
         }
         
         // If it is full folder opening, the priorities are the "Estrelas/Hubs" of the documentary (Score = Grade connections)
         const sorted = [...graphData.nodes].sort((a, b) => b.score - a.score);
         return sorted.slice(0, 30);
    }, [graphData, isSearchResult]);

    // Fast-intro state mapping
    const [selectedEdge, setSelectedEdge] = useState<Edge | null>(null);
    const [selectedNode, setSelectedNode] = useState<Node | null>(null);
    const [viewingDocId, setViewingDocId] = useState<string | null>(null);
    const [viewerLoading, setViewerLoading] = useState(false);

    // Merge States
    const [isMergingMode, setIsMergingMode] = useState(false);
    const [searchQuery, setSearchQuery] = useState('');
    const [selectedNodesToMerge, setSelectedNodesToMerge] = useState<string[]>([]);
    const [isMerging, setIsMerging] = useState(false);

    // Gradual Render States
    const [renderData, setRenderData] = useState<{nodes: Node[], links: Edge[]}>({ nodes: [], links: [] });

    const hoveredPairRef = useRef<string | null>(null);
    const lockedPairRef = useRef<string | null>(null);
    const lockedPairUntilRef = useRef<number>(0);
    const mousePosRef = useRef<{ x: number, y: number } | null>(null);
    const redrawPendingRef = useRef(false);

    const perfRef = useRef({
        mouseMoves: 0, mouseMoveTimeMs: 0,
        nodeDraws: 0, nodeDrawTimeMs: 0,
        frames: 0, lastReportTime: performance.now()
    });

    // Gradual rendering effect
    useEffect(() => {
        if (!graphData || graphData.nodes.length === 0) {
            setRenderData({ nodes: [], links: [] });
            return;
        }

        // Restoring instant rendering (feeding all data directly to the WebGL/Force Engine)
        setRenderData({ nodes: graphData.nodes, links: graphData.edges });
        
        // Reheat immediately to spread physics
        if (fgRef.current) {
            fgRef.current.d3ReheatSimulation();
        }
    }, [graphData]);

    // Synchronize physics properties dynamically
    useEffect(() => {
        if (!fgRef.current || !physicsConfig) return;
        try {
            const fg = fgRef.current;
            fg.d3Force('charge').strength(-physicsConfig.repulsion).distanceMax(500);
            fg.d3Force('link').distance(physicsConfig.linkDistance);

            // Apply center gravity (if d3Force center is available, D3v4+ allows center strength tuning slightly differently, or via d3.forceRadial)
            // React-force-graph supports overwriting center force. The default center force has no strength attribute on older D3 bindings, but the newer ones do.
            // As a fallback, we configure the custom X and Y forces towards the origin (0,0) scaled by centerGravity.
            fg.d3Force('x', fg.d3Force('x') || window.d3?.forceX?.(0) );
            fg.d3Force('y', fg.d3Force('y') || window.d3?.forceY?.(0) );
            
            // If d3 is bound to window (react-force-graph usually bundles it)
            // We use simple heuristic: d3Force supports injecting custom forces. 
            // The simplest approach supported by default react-force-graph-2d is tweaking the d3Force center if available.
            const centerForce = fg.d3Force('center');
            if (centerForce && typeof centerForce.strength === 'function') {
                centerForce.strength(physicsConfig.centerGravity + 0.01);
            }
            
            // Re-ignite the simulation slightly to smoothly re-balance positions
            fg.d3ReheatSimulation();
        } catch (e) {
            console.error("Physics tuning failed", e);
        }
    }, [physicsConfig]);

    // Link animation loop
    useEffect(() => {
        let animationFrameId: number;
        const animateLinks = () => {
            let changed = false;
            
            const now = Date.now();
            if (lockedPairRef.current && now > lockedPairUntilRef.current) {
                lockedPairRef.current = null;
                changed = true;
            }
            
            graphData.edges.forEach((e: any) => {
                const isHovered = (hoveredPairRef.current === e._pair || lockedPairRef.current === e._pair);
                const target = isHovered && e._targetCurvature !== 0 ? e._targetCurvature : 0;
                
                if (Math.abs(e.currentCurvature - target) > 0.005) {
                    e.currentCurvature += (target - e.currentCurvature) * 0.12; 
                    changed = true;
                } else {
                    e.currentCurvature = target;
                }
            });

            if (changed) {
                const z = fgRef.current?.zoom();
                if (z) fgRef.current?.zoom(z); // Force redraw hook
            }
            
            animationFrameId = requestAnimationFrame(animateLinks);
        };
        
        animationFrameId = requestAnimationFrame(animateLinks);
        return () => cancelAnimationFrame(animationFrameId);
    }, [graphData]);

    const handleViewSource = async (docHashId: string) => {
        setViewerLoading(true);
        try {
            const response = await documentAPI.lookupDocument(docHashId);
            setViewingDocId(response.data.id);
        } catch (e) {
            alert("Original document not found.");
        } finally {
            setViewerLoading(false);
        }
    };

    const handleMergeConfirm = async () => {
        if (!selectedNode || selectedNodesToMerge.length === 0) return;

        const currentName = fixLegacyAccents(selectedNode.label || selectedNode.id);
        const finalName = window.prompt("What will be the final name of the merged entity?", currentName);

        if (!finalName || !finalName.trim()) return;

        setIsMerging(true);
        try {
            const merges = selectedNodesToMerge.map(nodeId => {
                const node = graphData.nodes.find(n => n.id === nodeId);
                return { source: node?.label || nodeId, target: finalName.trim() };
            });

            if (currentName !== finalName.trim()) {
                merges.push({ source: currentName, target: finalName.trim() });
            }

            const uniqueMerges = merges.filter((v, i, a) => a.findIndex(v2 => (v2.source === v.source)) === i);

            await knowledgeGraphAPI.applyDeduplication(uniqueMerges, folderId || null);
            toast.success("Merge accomplished successfully!");

            setIsMergingMode(false);
            setSearchQuery('');
            setSelectedNodesToMerge([]);

            if (onRefresh) onRefresh();
            setSelectedNode(null);
        } catch (error: any) {
            console.error(error);
            toast.error(error.response?.data?.detail || "Failed to merge entities.");
        } finally {
            setIsMerging(false);
        }
    };

    const renderMetadata = (metadata: any) => {
        if (!metadata) return null;
        return (
            <div className="mt-4 pt-4 border-t border-slate-100 dark:border-slate-800">
                {metadata.topics && (
                    <div className="mb-2">
                        <span className="block text-xs font-semibold text-slate-500 mb-1">Topics:</span>
                        <div className="flex flex-wrap">
                            {Array.isArray(metadata.topics) ? metadata.topics.map((t: string, i: number) => <InteractiveTag key={i} color='topics'>{t}</InteractiveTag>) : metadata.topics}
                        </div>
                    </div>
                )}
                {metadata.keywords && (
                    <div className="mb-2">
                        <span className="block text-xs font-semibold text-slate-500 mb-1">Keywords:</span>
                        <div className="flex flex-wrap">
                            {Array.isArray(metadata.keywords) ? metadata.keywords.map((k: string, i: number) => <InteractiveTag key={i} color='keywords'>{k}</InteractiveTag>) : metadata.keywords}
                        </div>
                    </div>
                )}
                {metadata.doc_id && (
                    <Button onClick={() => handleViewSource(metadata.doc_id)} disabled={viewerLoading}>
                        <FileText className="w-4 h-4 mr-2" />
                        View Source
                    </Button>
                )}
            </div>
        );
    };

    const [introActive, setIntroActive] = useState(false);
    const [typingNodeData, setTypingNodeData] = useState<{ node: any; rank: number; total: number; onComplete: () => void } | null>(null);
    const introCanceledRef = useRef(false);
    const introTimeoutRef = useRef<NodeJS.Timeout | null>(null);

    // Initial Intro Loop
    useEffect(() => {
        if (!graphData.nodes.length || topNodes.length === 0) return;
        introCanceledRef.current = false;
        
        setIntroActive(true);
        setTypingNodeData(null);

        const playIntroNode = (index: number) => {
            if (introCanceledRef.current || !fgRef.current) return;
            
            if (index >= topNodes.length) {
                setIntroActive(false);
                setTypingNodeData(null);
                fgRef.current.zoomToFit(1000, 20);
                return;
            }

            const targetNode = topNodes[index];
            
            // WebGL/Canvas smooth pan & zoom API
            if(targetNode.x !== undefined && targetNode.y !== undefined) {
                targetNode.fx = targetNode.x;
                targetNode.fy = targetNode.y;
                fgRef.current.centerAt(targetNode.x as number, targetNode.y as number, 1000);
                fgRef.current.zoom(2.5, 1000);
            }

            introTimeoutRef.current = setTimeout(() => {
                if (introCanceledRef.current) {
                    targetNode.fx = undefined;
                    targetNode.fy = undefined;
                    return;
                }
                
                setTypingNodeData({
                    node: targetNode,
                    rank: index + 1,
                    total: topNodes.length,
                    onComplete: () => {
                        targetNode.fx = undefined;
                        targetNode.fy = undefined;
                        if (introCanceledRef.current) return;
                        playIntroNode(index + 1);
                    }
                });
            }, 1200); // 1.2s flight time
        };

        // Wait physics simulation to settle somewhat (2.0s)
        introTimeoutRef.current = setTimeout(() => playIntroNode(0), 2000);
        
        return () => {
             introCanceledRef.current = true;
             if (introTimeoutRef.current) clearTimeout(introTimeoutRef.current);
        };
    }, [graphData, topNodes]);

    // Container sizing
    useEffect(() => {
        const resizeObserver = new ResizeObserver(entries => {
            if (!entries || entries.length === 0) return;
            const { width, height } = entries[0].contentRect;
            setDimensions({ width, height });
        });
        if (containerRef.current) resizeObserver.observe(containerRef.current);
        return () => resizeObserver.disconnect();
    }, [isFullScreen]);

    const cancelIntro = useCallback(() => {
        if (!introCanceledRef.current) {
            introCanceledRef.current = true;
            topNodes.forEach((n: any) => { n.fx = undefined; n.fy = undefined; });
            setIntroActive(false);
            setTypingNodeData(null);
            if (introTimeoutRef.current) clearTimeout(introTimeoutRef.current);
        }
    }, [topNodes]);

    const toggleFullScreen = () => {
        if (!document.fullscreenElement) {
            containerRef.current?.requestFullscreen();
            setIsFullScreen(true);
        } else {
            document.exitFullscreen();
            setIsFullScreen(false);
        }
    };

    const typeColors: Record<string, string> = {
        'person': '#3b82f6', 'organization': '#f97316', 'event': '#ef4444', 
        'geo': '#06b6d4', 'category': '#22c55e', 'Unknown': '#a855f7'
    };

    return (
        <div ref={containerRef} 
             className={`relative flex flex-col w-full h-full min-h-[600px] border border-slate-200 dark:border-slate-800 overflow-hidden ${isFullScreen ? 'fixed inset-0 z-50 !h-screen !w-screen !rounded-none' : 'rounded-lg'}`}
             style={{ 
                 background: physicsConfig?.bgColor || '#18181b',
             }}
             onWheelCapture={cancelIntro}
             onMouseDownCapture={cancelIntro}
             onTouchStartCapture={cancelIntro}
             onClick={cancelIntro}
             onMouseMove={(e) => {
                 const startPerf = performance.now();
                 try {
                     if (!fgRef.current || introActive) return;
                     const rect = containerRef.current?.getBoundingClientRect();
                     if (!rect) return;
                     mousePosRef.current = fgRef.current.screen2GraphCoords(e.clientX - rect.left, e.clientY - rect.top);
                     
                     if (!redrawPendingRef.current) {
                         redrawPendingRef.current = true;
                         requestAnimationFrame(() => {
                             if (fgRef.current) {
                                 const z = fgRef.current.zoom();
                                 if (z) fgRef.current.zoom(z);
                             }
                             redrawPendingRef.current = false;
                         });
                     }
                 } finally {
                     perfRef.current.mouseMoveTimeMs += (performance.now() - startPerf);
                     perfRef.current.mouseMoves++;
                 }
             }}
             onMouseLeave={() => {
                 mousePosRef.current = null;
                 const z = fgRef.current?.zoom();
                 if (z) fgRef.current?.zoom(z);
             }}
        >
            <ForceGraph2D
                // @ts-ignore
                ref={fgRef}
                cooldownTicks={100}
                cooldownTime={2000}
                d3AlphaDecay={0.05}
                d3VelocityDecay={0.3}
                onEngineStop={() => {
                     // Ensure no further blocking once physics stabilizes
                     // WebGL internal engine stops automatically with cooldownTicks.
                }}
                onRenderFramePre={() => {
                     perfRef.current.frames++;
                     const now = performance.now();
                     if (now - perfRef.current.lastReportTime > 2000) {
                         const deltaSec = (now - perfRef.current.lastReportTime) / 1000;
                         const fps = perfRef.current.frames / deltaSec;
                         
                         const avgNodeTime = perfRef.current.nodeDraws > 0 ? (perfRef.current.nodeDrawTimeMs / perfRef.current.nodeDraws) : 0;
                         const avgMouseMoveTime = perfRef.current.mouseMoves > 0 ? (perfRef.current.mouseMoveTimeMs / perfRef.current.mouseMoves) : 0;

                         const memoryObj = (performance as any).memory;
                         const memStr = memoryObj ? `${(Math.round(memoryObj.usedJSHeapSize / 1048576))} MB` : 'N/A';

                         console.warn(`📊 [PERF LOG] FPS: ${fps.toFixed(1)} | Memória JS: ${memStr}`);
                         console.table({
                             "Total Nodes/s": `${(perfRef.current.nodeDraws / deltaSec).toFixed(0)} draw/s`,
                             "Node.Canvas(ms) avg": `${avgNodeTime.toFixed(4)} ms`,
                             "MouseMoves/s": `${(perfRef.current.mouseMoves / deltaSec).toFixed(0)} moves/s`,
                             "MouseMove(ms) avg": `${avgMouseMoveTime.toFixed(4)} ms`
                         });

                         perfRef.current = {
                             mouseMoves: 0, mouseMoveTimeMs: 0,
                             nodeDraws: 0, nodeDrawTimeMs: 0,
                             frames: 0, lastReportTime: now
                         };
                     }
                }}
                width={dimensions.width}
                height={dimensions.height}
                graphData={{ nodes: renderData.nodes, links: renderData.links }}
                nodeRelSize={2}
                nodeVal={(n: any) => n.val}
                nodeColor={(n: any) => {
                    const base = typeColors[n.type] || '#cbd5e1';
                    if (!introActive || !typingNodeData) return base;
                    return typingNodeData.node.id === n.id ? base : `${base}22`;
                }}
                nodeLabel={(n: any) => `${fixLegacyAccents(n.label || n.id)}\n(${n.type})`}
                linkColor={(link: any) => {
                    if (!introActive || !typingNodeData) return 'rgba(148, 163, 184, 0.4)';
                    const targetId = typingNodeData.node.id;
                    const sId = typeof link.source === 'object' ? link.source.id : link.source;
                    const tId = typeof link.target === 'object' ? link.target.id : link.target;
                    return (sId === targetId || tId === targetId) ? 'rgba(148, 163, 184, 0.5)' : 'rgba(148, 163, 184, 0.05)';
                }}
                linkWidth={(link: any) => (hoveredPairRef.current === link._pair || lockedPairRef.current === link._pair) ? 1.5 : 0.5}
                linkCurvature={(link: any) => link.currentCurvature || 0}
                linkDirectionalParticles={(physicsConfig?.particles && !introActive && !typingNodeData) ? 2 : 0}
                linkDirectionalParticleWidth={1.5}
                linkDirectionalParticleSpeed={0.005}
                onNodeClick={(node: any, event: any) => {
                    cancelIntro();
                    setSelectedNode(node as Node);
                    setSelectedEdge(null);
                    fgRef.current?.centerAt(node.x, node.y, 500);
                    fgRef.current?.zoom(3, 500);
                }}
                onLinkHover={(link: any) => {
                    if (link) {
                        hoveredPairRef.current = link._pair;
                        if (containerRef.current) containerRef.current.style.cursor = 'pointer';
                        
                        lockedPairRef.current = link._pair;
                        lockedPairUntilRef.current = Date.now() + 10000;
                    } else {
                        hoveredPairRef.current = null;
                        if (containerRef.current) containerRef.current.style.cursor = 'default';
                    }
                }}
                onLinkClick={(link: any, event: any) => {
                    cancelIntro();
                    setSelectedEdge(link as Edge);
                    setSelectedNode(null);
                }}
                onNodeHover={(node: any) => {
                    if (containerRef.current) {
                        containerRef.current.style.cursor = node ? 'pointer' : 'default';
                    }
                }}
                nodeCanvasObjectMode={() => 'after'}
                nodeCanvasObject={(node: any, ctx: any, globalScale: any) => {
                    const startPerf = performance.now();
                    const isFadedIntro = introActive && typingNodeData && typingNodeData.node.id !== node.id;
                    
                    let isTargetNode = false;
                    if (introActive && typingNodeData) {
                        isTargetNode = typingNodeData.node.id === node.id;
                    } else if (isSearchResult && topNodes.length > 0) {
                        isTargetNode = topNodes[0].id === node.id;
                    }

                    const label = fixLegacyAccents(node.label || node.id);
                    
                    // Draw Canvas-native Pulse Effect for targeted entity
                    if (isTargetNode) {
                        const time = performance.now();
                        const phase1 = (time % 1200) / 1200;
                        const phase2 = ((time + 600) % 1200) / 1200;
                        
                        const drawPulse = (phase: number) => {
                            const maxEx = 25 / globalScale; // Scale wave relative to zoom
                            const r = (node.val || 2) + (phase * maxEx);
                            const op = (1 - Math.pow(phase, 1.5)) * 0.6;
                            
                            ctx.beginPath();
                            ctx.arc(node.x, node.y, r, 0, 2 * Math.PI, false);
                            ctx.strokeStyle = `rgba(148, 163, 184, ${op})`;
                            ctx.lineWidth = 1.5 / globalScale;
                            ctx.stroke();
                        };
                        drawPulse(phase1);
                        drawPulse(phase2);
                    }

                    // Fixed graph space size (like the nodes) so it physically scales when you zoom out/in
                    const fontSizeBase = 3.5 * (physicsConfig ? physicsConfig.textScale : 1.0); 
                    let targetFontSize = fontSizeBase;
                    let targetOpacity = isFadedIntro ? 0.1 : 0.7;

                    if (!introActive && mousePosRef.current) {
                        const mPos = mousePosRef.current;
                        const dx = node.x - mPos.x;
                        const dy = node.y - mPos.y;
                        const dist = Math.sqrt(dx * dx + dy * dy);
                        const screenDist = dist * globalScale;
                        const maxScreenDist = 200; // pixels radius for the wave effect

                        if (screenDist < maxScreenDist) {
                            const intensity = Math.pow(1 - (screenDist / maxScreenDist), 2.5);
                            targetFontSize = fontSizeBase * (0.8 + intensity * 2.0); // Swell up to 2.8x
                            targetOpacity = 0.2 + (intensity * 0.8); // Fade from 0.2 up to 1.0
                        } else {
                            targetFontSize = fontSizeBase * 0.8;
                            targetOpacity = 0.2;
                        }
                    }

                    // Visibility Culling: Do not draw text if it's too small to read on screen (saves massive CPU on zoom out)
                    const screenFontSize = targetFontSize * globalScale;
                    if (screenFontSize >= 2.5) {
                        // Math.round limits string allocation and parser overhead for font string
                        const roundedSize = Math.round(targetFontSize * 10) / 10;
                        const roundedOpacity = Math.round(targetOpacity * 100) / 100;
                        
                        ctx.font = `${roundedSize}px Sans-Serif`;
                        ctx.textAlign = 'center';
                        ctx.textBaseline = 'middle';
                        ctx.fillStyle = `rgba(255, 255, 255, ${roundedOpacity})`;
                        ctx.fillText(label, node.x, node.y + (node.val * 2.5) + targetFontSize * 0.8);
                    }
                    
                    perfRef.current.nodeDrawTimeMs += (performance.now() - startPerf);
                    perfRef.current.nodeDraws++;
                }}
            />

            {/* DUAL LAYER HUD OVERLAYS */}

            {introActive && typingNodeData && (
                 <TypewriterHUD
                    node={typingNodeData.node}
                    rank={typingNodeData.rank}
                    total={typingNodeData.total}
                    bgColor={physicsConfig?.bgColor}
                    onComplete={typingNodeData.onComplete}
                 />
            )}

            {/* MODALS */}
            <Modal isOpen={!!selectedNode || !!selectedEdge} onClose={() => { setSelectedNode(null); setSelectedEdge(null); setIsMergingMode(false); setSearchQuery(''); setSelectedNodesToMerge([]); }} title={selectedNode ? "Node Details" : "Relationship Details"}>
                <div className="space-y-4">
                    {selectedNode && !isMergingMode && (
                        <div className="relative">
                            <button
                                onClick={() => setIsMergingMode(true)}
                                className="absolute top-0 right-0 flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-indigo-50 text-indigo-700 hover:bg-indigo-100 dark:bg-indigo-900/40 dark:text-indigo-300 dark:hover:bg-indigo-900/60 rounded-md transition-colors shadow-sm"
                            >
                                <Merge className="w-3.5 h-3.5" />
                                Merge
                            </button>
                            <h3 className="text-xl font-semibold text-slate-800 dark:text-slate-100 pr-24">{fixLegacyAccents(selectedNode.label || selectedNode.id)}</h3>
                            <span className="inline-block mt-2 px-2 py-1 text-xs font-semibold rounded bg-blue-100 text-blue-800 dark:bg-blue-900 dark:text-blue-300 uppercase">{selectedNode.type}</span>
                            {selectedNode.description && (
                                <p className="mt-4 text-slate-600 dark:text-slate-300 whitespace-pre-line">{selectedNode.description.replace(/<SEP>/g, '\n')}</p>
                            )}
                            {renderMetadata(selectedNode.metadata)}
                        </div>
                    )}
                    {selectedNode && isMergingMode && (
                        <div className="space-y-4">
                            <div className="flex items-center justify-between mb-4">
                                <h3 className="text-lg font-semibold text-slate-800 dark:text-slate-100">
                                    Merge with {fixLegacyAccents(selectedNode.label || selectedNode.id)}
                                </h3>
                                <button
                                    onClick={() => {
                                        setIsMergingMode(false);
                                        setSearchQuery('');
                                        setSelectedNodesToMerge([]);
                                    }}
                                    className="text-sm text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 font-medium"
                                >
                                    Cancel
                                </button>
                            </div>

                            <div className="space-y-3">
                                <label className="block text-sm font-semibold text-slate-700 dark:text-slate-300">
                                    Search entities to merge
                                </label>
                                <input
                                    type="text"
                                    placeholder="Enter entity name..."
                                    value={searchQuery}
                                    onChange={e => setSearchQuery(e.target.value)}
                                    className="w-full p-2 border border-slate-200 rounded-md bg-white dark:bg-slate-900 dark:border-slate-700 text-sm focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 outline-none"
                                />

                                {/* Selected Nodes */}
                                {selectedNodesToMerge.length > 0 && (
                                    <div className="mt-2 p-3 bg-slate-50 dark:bg-slate-800/50 rounded-lg border border-slate-200 dark:border-slate-700">
                                        <span className="block text-xs font-semibold text-slate-500 mb-2 uppercase tracking-wide">Selecionadas ({selectedNodesToMerge.length})</span>
                                        <div className="flex flex-wrap gap-2">
                                            {selectedNodesToMerge.map(nodeId => {
                                                const n = data.nodes.find(dn => dn.id === nodeId);
                                                if (!n) return null;
                                                return (
                                                    <span key={nodeId} className="inline-flex items-center px-2.5 py-1 rounded bg-indigo-100 text-indigo-800 dark:bg-indigo-900 dark:text-indigo-200 text-xs font-medium">
                                                        {fixLegacyAccents(n.label || n.id)}
                                                        <button
                                                            onClick={() => setSelectedNodesToMerge(prev => prev.filter(id => id !== nodeId))}
                                                            className="ml-1.5 hover:text-indigo-950 dark:hover:text-indigo-100"
                                                        >
                                                            <X className="w-3 h-3" />
                                                        </button>
                                                    </span>
                                                );
                                            })}
                                        </div>
                                    </div>
                                )}

                                {/* Search Results */}
                                {searchQuery.trim().length > 0 && (
                                    <div className="max-h-[200px] overflow-y-auto border border-slate-200 dark:border-slate-700 rounded-md">
                                        {data.nodes
                                            .filter(n => n.id !== selectedNode.id && (n.label || n.id).toLowerCase().includes(searchQuery.toLowerCase()))
                                            .slice(0, 50)
                                            .map(n => (
                                                <label key={n.id} className="flex items-center p-2.5 hover:bg-slate-50 dark:hover:bg-slate-800/80 cursor-pointer border-b border-slate-100 dark:border-slate-800 last:border-0 transition-colors">
                                                    <input
                                                        type="checkbox"
                                                        className="mr-3 w-4 h-4 rounded text-indigo-600 focus:ring-accent-500/20 focus:border-accent-500"
                                                        checked={selectedNodesToMerge.includes(n.id)}
                                                        onChange={(e) => {
                                                            if (e.target.checked) {
                                                                setSelectedNodesToMerge(prev => [...prev, n.id]);
                                                            } else {
                                                                setSelectedNodesToMerge(prev => prev.filter(id => id !== n.id));
                                                            }
                                                        }}
                                                    />
                                                    <div>
                                                        <div className="font-semibold text-slate-800 dark:text-slate-200 text-sm">
                                                            {fixLegacyAccents(n.label || n.id)}
                                                        </div>
                                                        <div className="text-xs text-slate-500">{n.type}</div>
                                                    </div>
                                                </label>
                                            ))}
                                        {data.nodes.filter(n => n.id !== selectedNode.id && (n.label || n.id).toLowerCase().includes(searchQuery.toLowerCase())).length === 0 && (
                                            <div className="p-4 text-center text-sm text-slate-500">
                                                No entities found.
                                            </div>
                                        )}
                                    </div>
                                )}

                                <div className="pt-4 border-t border-slate-100 dark:border-slate-800 flex justify-end">
                                    <Button
                                        onClick={handleMergeConfirm}
                                        disabled={selectedNodesToMerge.length === 0 || isMerging}
                                        loading={isMerging}
                                    >
                                        Continue and Merge
                                    </Button>
                                </div>
                            </div>
                        </div>
                    )}
                    {selectedEdge && (
                        <div>
                            <div className="grid grid-cols-2 gap-4 text-sm mb-4">
                                <div>
                                    <span className="block text-slate-500 font-medium mb-1 uppercase tracking-wider text-xs">Source</span>
                                    <div className="font-semibold text-slate-800 dark:text-slate-200">
                                        {typeof selectedEdge.source === 'object' ? fixLegacyAccents((selectedEdge.source as any).label || (selectedEdge.source as any).id) : fixLegacyAccents(String(selectedEdge.source))}
                                    </div>
                                </div>
                                <div>
                                    <span className="block text-slate-500 font-medium mb-1 uppercase tracking-wider text-xs">Target</span>
                                    <div className="font-semibold text-slate-800 dark:text-slate-200">
                                        {typeof selectedEdge.target === 'object' ? fixLegacyAccents((selectedEdge.target as any).label || (selectedEdge.target as any).id) : fixLegacyAccents(String(selectedEdge.target))}
                                    </div>
                                </div>
                            </div>
                            {selectedEdge.label && selectedEdge.label.length <= 50 ? (
                                <div className="mb-3">
                                    <span className="inline-block px-2 py-1 text-xs font-semibold rounded bg-indigo-50 text-indigo-700 dark:bg-indigo-900/40 dark:text-indigo-300 border border-indigo-100 dark:border-indigo-800 uppercase tracking-widest shadow-sm">
                                        {fixLegacyAccents(selectedEdge.label)}
                                    </span>
                                </div>
                            ) : null}

                            {(() => {
                                const desc = selectedEdge.description || (selectedEdge.label && selectedEdge.label.length > 50 ? selectedEdge.label : selectedEdge.metadata?.description);
                                if (desc && desc !== selectedEdge.label) {
                                    return <PathRAGContextRenderer text={desc} />;
                                }
                                if (selectedEdge.label && selectedEdge.label.length > 50) {
                                    return <PathRAGContextRenderer text={selectedEdge.label} />;
                                }
                                return null;
                            })()}
                            {renderMetadata(selectedEdge.metadata)}
                        </div>
                    )}
                </div>
            </Modal>

            <Modal
                isOpen={!!viewingDocId}
                onClose={() => { setViewingDocId(null); }}
                title="Document Viewer"
                className="max-w-5xl"
                contentClassName="h-[80vh] p-0 overflow-hidden"
            >
                {viewingDocId && (
                    <div className="h-full w-full">
                        <DocumentViewer
                            documentId={viewingDocId}
                            onClose={() => { setViewingDocId(null); }}
                        />
                    </div>
                )}
            </Modal>

           {/* Controls overlay */}
           <div className="absolute top-4 right-4 flex flex-col gap-2 z-10 pointer-events-auto items-end">
                <button onClick={toggleFullScreen} title="Full Screen" className="p-2 bg-slate-800/80 hover:bg-slate-700 text-slate-300 rounded-lg backdrop-blur shadow border border-slate-600 transition-colors">
                    {isFullScreen ? <Minimize className="w-5 h-5" /> : <Maximize className="w-5 h-5" />}
                </button>
            </div>
            
        </div>
    );
};

export default GraphFast;
