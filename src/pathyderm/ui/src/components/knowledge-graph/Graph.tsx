
import React, { useEffect, useRef, useState } from 'react';
import * as d3 from 'd3';
import { ZoomIn, ZoomOut, Maximize, Minimize, RefreshCw, FileText, Database, Merge, X, Network } from 'lucide-react';
import { documentAPI, knowledgeGraphAPI } from '../../services/api';
import { Modal, Button } from '../UI/UI';
import DocumentViewer from '../documents/DocumentViewer';
import { toast } from 'sonner';

interface Node {
    id: string;
    label: string;
    type: string;
    description?: string;
    metadata?: any;
    x?: number;
    y?: number;
    fx?: number | null;
    fy?: number | null;
    highlighted?: boolean;
    mainEntity?: boolean;
}

interface Edge {
    id: string;
    source: string | Node;
    target: string | Node;
    weight: number;
    label?: string;
    description?: string;
    keywords?: string[];
    metadata?: any;
    highlighted?: boolean;
}

interface GraphData {
    nodes: Node[];
    edges: Edge[];
}

interface GraphProps {
    data: GraphData;
    folderId?: string | null;
    onRefresh?: () => void;
}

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
        // Using portal so that z-index is not cut by the top hidden overflow
        <span className="group inline-block align-middle cursor-default">
            <span className="relative px-1.5 py-0.5 bg-blue-50/80 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300 rounded font-semibold border border-blue-200/60 dark:border-blue-800/60 text-[11px] transition-colors group-hover:bg-blue-100 dark:group-hover:bg-blue-800 shadow-sm" title={!entity.description ? entity.type : undefined}>
                {fixLegacyAccents(name)}
            </span>
            {entity.description && (
                <span className="fixed z-[9999] p-3.5 w-64 bg-slate-800/95 backdrop-blur-sm text-white text-xs rounded-xl shadow-2xl border border-slate-700/80 opacity-0 group-hover:opacity-100 transition-all duration-200 pointer-events-none scale-95 flex flex-col gap-1.5 ml-2 -mt-10" style={{ transformOrigin: 'left bottom' }}>
                    <span className="font-semibold text-[10px] text-blue-300 uppercase border-b border-slate-600/50 pb-1.5 tracking-wider">{entity.type}</span>
                    <span className="leading-relaxed whitespace-pre-line font-normal text-slate-200/90">{entity.description.replace(/<SEP>/g, '\n')}</span>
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

const fixLegacyAccents = (str: string) => {
    return str.replace(/_/g, ' ')
        .replace(/\bRESPONS VAL POR\b/gi, 'RESPONSÁVEL POR')
        .replace(/\bRESPONS VEL POR\b/gi, 'RESPONSÁVEL POR')
        .replace(/\bRESPONSAVEL POR\b/gi, 'RESPONSÁVEL POR')
        .replace(/\bINTERPOSI O\b/gi, 'INTERPOSIÇÃO')
        .replace(/\bV TIMA\b/gi, 'VÍTIMA');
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

    // Robust entity extraction for both English and Portuguese
    const entityRegex = /(?:The entity|A entidade) (.+?) (?:is a|é do tipo|é um|é uma) (.+?) (?:with the description|com a descrição|com a descri[cç][aã]o)\((.*?)\)(?= through edge\(| através da relação\(| atrave?s da rela[cç][aã]o\(| and The entity| e A entidade| and | e |\.|$)/gi;
    let match;
    while ((match = entityRegex.exec(text)) !== null) {
        entities[match[1].trim()] = {
            type: match[2].trim(),
            description: match[3].trim()
        };
    }

    // Robust edge extraction for both English and Portuguese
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

        const source = match[2].trim();
        const rawTarget = match[3].trim();

        let target = rawTarget;
        if (target.endsWith('.')) target = target.slice(0, -1).trim();

        edges.push({
            label: label.trim(),
            description: edgeDesc.trim(),
            source: source,
            target: target
        });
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

const TypewriterHUD = ({ node, rank, total, onComplete }: { node: any, rank: number, total: number, onComplete: () => void }) => {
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
            <div className="w-full bg-white/90 dark:bg-slate-900/90 backdrop-blur-sm border border-slate-200 dark:border-slate-700/80 shadow-2xl p-6 text-left transform transition-all duration-500 overflow-hidden relative">
                <div className="absolute top-0 right-0 p-3 opacity-50">
                    <div className="flex gap-1.5">
                        <span className="w-1.5 h-1.5 rounded-full bg-slate-400 animate-pulse"></span>
                        <span className="w-1.5 h-1.5 rounded-full bg-slate-500 animate-pulse" style={{ animationDelay: '0.2s' }}></span>
                        <span className="w-1.5 h-1.5 rounded-full bg-slate-600 animate-pulse" style={{ animationDelay: '0.4s' }}></span>
                    </div>
                </div>
                
                <div className="flex items-center gap-3 mb-4 pb-3 border-b border-slate-200 dark:border-slate-800">
                    <span className="text-slate-500 font-mono text-[10px] uppercase tracking-widest font-semibold bg-slate-100 dark:bg-slate-800 px-2 py-1 rounded">
                        [{rank}/{total}]
                    </span>
                    <h2 className="text-lg font-semibold text-slate-800 dark:text-slate-200 uppercase tracking-widest">
                        {fixLegacyAccents(node.label)}
                    </h2>
                    <span className="inline-block border border-slate-200 dark:border-slate-700 px-2 py-0.5 text-[9px] font-mono font-semibold rounded text-slate-500 dark:text-slate-400">
                        {node.type}
                    </span>
                </div>
                
                <div className="text-slate-600 dark:text-slate-300 font-mono text-sm leading-relaxed min-h-[80px]">
                    {displayedText}
                    {!isDoneTyping && <span className="inline-block w-2 h-4 bg-slate-400 dark:bg-slate-500 animate-pulse ml-1 align-middle">&nbsp;</span>}
                </div>
            </div>
            <div className="text-slate-400 font-mono text-[9px] uppercase tracking-widest mt-3 opacity-60">
                Press 'ESC', click or drag to ignore
            </div>
        </div>
    );
};


const Graph: React.FC<GraphProps> = ({ data, folderId, onRefresh }) => {
    const svgRef = useRef<SVGSVGElement>(null);
    const zoomRef = useRef<d3.ZoomBehavior<SVGSVGElement, unknown>>(null);
    const graphContainerRef = useRef<HTMLDivElement>(null);

    const [isFullScreen, setIsFullScreen] = useState(false);

    const [selectedEdge, setSelectedEdge] = useState<Edge | null>(null);
    const [selectedNode, setSelectedNode] = useState<Node | null>(null);
    const [viewingDocId, setViewingDocId] = useState<string | null>(null);
    const [viewingDocName, setViewingDocName] = useState<string | null>(null);
    const [viewerLoading, setViewerLoading] = useState(false);

    // Merging states
    const [isMergingMode, setIsMergingMode] = useState(false);
    const [searchQuery, setSearchQuery] = useState('');
    const [selectedNodesToMerge, setSelectedNodesToMerge] = useState<string[]>([]);
    const [isMerging, setIsMerging] = useState(false);

    // Intro Animation State
    const [introActive, setIntroActive] = useState(false);
    const [typingNodeData, setTypingNodeData] = useState<{ node: Node; rank: number; total: number; onComplete: () => void } | null>(null);
    const introCanceledRef = useRef(false);
    const introTimeoutRef = useRef<NodeJS.Timeout | null>(null);

    const handleMergeConfirm = async () => {
        if (!selectedNode || selectedNodesToMerge.length === 0) return;

        const defaultFinalName = fixLegacyAccents(selectedNode.label);
        const finalName = window.prompt("What will be the final name of the merged entity?", defaultFinalName);

        if (!finalName || !finalName.trim()) return;

        setIsMerging(true);
        try {
            const merges = selectedNodesToMerge.map(nodeId => {
                const node = data.nodes.find(n => n.id === nodeId);
                return { source: node?.label || nodeId, target: finalName.trim() };
            });

            if (fixLegacyAccents(selectedNode.label) !== finalName.trim() && selectedNode.label !== finalName.trim()) {
                merges.push({ source: selectedNode.label, target: finalName.trim() });
            }

            const uniqueMerges = merges.filter((v, i, a) => a.findIndex(v2 => (v2.source === v.source)) === i);

            await knowledgeGraphAPI.applyDeduplication(uniqueMerges, folderId || null);

            toast.success("Merge accomplished successfully!");

            setIsMergingMode(false);
            setSearchQuery('');
            setSelectedNodesToMerge([]);
            setSelectedNode(null);

            if (onRefresh) {
                onRefresh();
            }
        } catch (error: any) {
            console.error(error);
            toast.error(error.response?.data?.detail || "Failed to apply merge");
        } finally {
            setIsMerging(false);
        }
    };

    // Helper to handle Zoom
    const handleZoom = (factor: number) => {
        if (svgRef.current && zoomRef.current) {
            d3.select(svgRef.current).transition().duration(300).call(zoomRef.current.scaleBy, factor);
        }
    };
    const resetZoom = () => {
        if (svgRef.current && zoomRef.current) {
            d3.select(svgRef.current).transition().duration(500).call(zoomRef.current.transform, d3.zoomIdentity);
        }
    };

    const toggleFullScreen = () => {
        if (!document.fullscreenElement) {
            graphContainerRef.current?.requestFullscreen();
            setIsFullScreen(true);
        } else {
            document.exitFullscreen();
            setIsFullScreen(false);
        }
    };

    // D3 Logic
    useEffect(() => {
        if (!data || !data.nodes || !data.edges || data.nodes.length === 0 || !svgRef.current) return;

        // Clear previous
        d3.select(svgRef.current).selectAll('*').remove();

        const width = 800;
        const height = 600;

        const svg = d3.select(svgRef.current)
            .attr('viewBox', [0, 0, width, height]);

        // Create group for zoom
        const g = svg.append('g');

        const zoom = d3.zoom<SVGSVGElement, unknown>()
            .extent([[0, 0], [width, height]])
            .scaleExtent([0.1, 8])
            .on('zoom', (event) => {
                g.attr('transform', event.transform);
            });

        // @ts-ignore
        zoomRef.current = zoom;
        svg.call(zoom);

        // Color scale
        const color = d3.scaleOrdinal()
            .domain(['person', 'organization', 'event', 'geo', 'category', 'Unknown'])
            .range(['#3b82f6', '#f97316', '#ef4444', '#06b6d4', '#22c55e', '#a855f7']);

        // Pre-process edges for multi-edge curvature offsets
        const edgePairCount: Record<string, number> = {};
        const edgePairIndex: Record<string, number> = {};
        const processedEdges = data.edges.map((edge) => {
            const srcId = typeof edge.source === 'object' ? (edge.source as Node).id : edge.source;
            const tgtId = typeof edge.target === 'object' ? (edge.target as Node).id : edge.target;
            // Use canonical key (sorted) so A->B and B->A count together
            const pairKey = [srcId, tgtId].sort().join('|||');
            edgePairCount[pairKey] = (edgePairCount[pairKey] || 0) + 1;
            return { ...edge, _pairKey: pairKey };
        });

        // Assign curvature index to each edge
        const edgesWithCurvature = processedEdges.map((edge) => {
            const pairKey = edge._pairKey;
            const total = edgePairCount[pairKey];
            const index = (edgePairIndex[pairKey] || 0);
            edgePairIndex[pairKey] = index + 1;

            let curvature = 0;
            if (total > 1) {
                // Distribute edges evenly: -1, 1, -2, 2, etc.
                const halfIndex = Math.floor(index / 2) + 1;
                const sign = index % 2 === 0 ? 1 : -1;
                curvature = sign * halfIndex * 40; // 40px offset per level
            }
            return { ...edge, _curvature: curvature };
        });

        // Simulation
        const simulation = d3.forceSimulation(data.nodes as d3.SimulationNodeDatum[])
            .force('link', d3.forceLink(edgesWithCurvature).id((d: any) => d.id).distance(100))
            .force('charge', d3.forceManyBody().strength(-300))
            .force('center', d3.forceCenter(width / 2, height / 2))
            .force('collision', d3.forceCollide().radius(50));

        // Links — use <path> for curves, wrapped in groups for hit area
        const link = g.append('g')
            .selectAll('.link-group')
            .data(edgesWithCurvature)
            .join('g')
            .attr('class', 'link-group')
            .style('cursor', 'pointer')
            .on('mouseover', function (event, d: any) {
                d3.select(this).select('.link-visible')
                    .transition()
                    .duration(200)
                    .attr('stroke', '#3b82f6')
                    .attr('stroke-width', 4)
                    .attr('stroke-opacity', 1)
                    .style('filter', '(0 0 5px rgba(59, 130, 246, 0.8))');
            })
            .on('mouseout', function (event, d: any) {
                d3.select(this).select('.link-visible')
                    .transition()
                    .duration(200)
                    .attr('stroke', d.highlighted ? '#fbbf24' : '#94a3b8')
                    .attr('stroke-width', d.highlighted ? 2 : 0.5)
                    .attr('stroke-opacity', 0.4)
                    .style('filter', d.highlighted ? '(0 0 5px rgba(251, 191, 36, 0.8))' : 'none');
            })
            .on('click', (event, d) => {
                event.stopPropagation();
                setSelectedEdge(d as Edge);
                setSelectedNode(null);
            });

        // Visible path
        link.append('path')
            .attr('class', 'link-visible')
            .attr('fill', 'none')
            .attr('stroke', (d: any) => d.highlighted ? '#fbbf24' : '#94a3b8')
            .attr('stroke-width', (d: any) => d.highlighted ? 2 : 0.5)
            .attr('stroke-opacity', 0.4)
            .style('filter', (d: any) => d.highlighted ? '(0 0 5px rgba(251, 191, 36, 0.8))' : 'none');

        // Hit area path (invisible, wider for easier clicking)
        link.append('path')
            .attr('class', 'link-hitbox')
            .attr('fill', 'none')
            .attr('stroke', 'transparent')
            .attr('stroke-width', 15);

        // Nodes
        const node = g.append('g')
            .selectAll('.node')
            .data(data.nodes)
            .join('g')
            .attr('class', 'node')
            .style('cursor', 'pointer')
            .call(d3.drag<any, any>()
                .on('start', (event, d) => {
                    if (!event.active) simulation.alphaTarget(0.3).restart();
                    d.fx = d.x;
                    d.fy = d.y;
                })
                .on('drag', (event, d) => {
                    d.fx = event.x;
                    d.fy = event.y;
                })
                .on('end', (event, d) => {
                    if (!event.active) simulation.alphaTarget(0);
                    d.fx = null;
                    d.fy = null;
                })
            )
            .on('mouseover', function (event, d: any) {
                d3.select(this).select('circle')
                    .transition()
                    .duration(200)
                    .attr('r', d.highlighted ? 20 : 16)
                    .attr('stroke', '#3b82f6')
                    .attr('stroke-width', 3)
                    .style('filter', '(0 0 8px rgba(59, 130, 246, 0.8))');
            })
            .on('mouseout', function (event, d: any) {
                d3.select(this).select('circle')
                    .transition()
                    .duration(200)
                    .attr('r', d.highlighted ? 15 : 10)
                    .attr('stroke', d.highlighted ? '#fbbf24' : '#fff')
                    .attr('stroke-width', 2)
                    .style('filter', d.highlighted ? '(0 0 8px rgba(251, 191, 36, 0.8))' : 'none');
            })
            .on('click', (event, d) => {
                event.stopPropagation();
                setSelectedNode(d as Node);
                setSelectedEdge(null);
            });

        // Pulsing background for main entities
        node.filter((d: any) => d.mainEntity)
            .append('circle')
            .attr('r', 15)
            .attr('fill', 'none')
            .attr('stroke', 'rgba(59, 130, 246, 0.8)')
            .attr('stroke-width', 3)
            .style('pointer-events', 'none')
            .call(circle => {
                circle.append('animate')
                    .attr('attributeName', 'r')
                    .attr('values', '15; 40; 15')
                    .attr('dur', '2.5s')
                    .attr('repeatCount', 'indefinite');
                circle.append('animate')
                    .attr('attributeName', 'opacity')
                    .attr('values', '0.8; 0; 0.8')
                    .attr('dur', '2.5s')
                    .attr('repeatCount', 'indefinite');
            });

        node.append('circle')
            .attr('r', (d: any) => d.highlighted ? 15 : 10)
            .attr('fill', (d: any) => color(d.type) as string)
            .attr('stroke', (d: any) => d.highlighted ? '#fbbf24' : '#fff')
            .attr('stroke-width', 2)
            .style('filter', (d: any) => d.highlighted ? '(0 0 8px rgba(251, 191, 36, 0.8))' : 'none');

        node.append('text')
            .attr('dx', 15)
            .attr('dy', 4)
            .text((d: any) => d.label)
            .attr('fill', '#334155')
            .style('font-size', '12px')
            .style('font-weight', (d: any) => d.highlighted ? 'bold' : 'normal')
            .style('pointer-events', 'none');

        node.append('title')
            .text((d: any) => `${d.label}\n(${d.type})`);

        // Helper to compute curved path 'd' attribute
        const computeLinkPath = (d: any) => {
            const sx = d.source.x, sy = d.source.y;
            const tx = d.target.x, ty = d.target.y;
            const curvature = d._curvature || 0;

            if (curvature === 0) {
                // Straight line
                return `M ${sx} ${sy} L ${tx} ${ty}`;
            }

            // Quadratic Bézier curve with control point offset perpendicular to the line
            const mx = (sx + tx) / 2;
            const my = (sy + ty) / 2;
            const dx = tx - sx;
            const dy = ty - sy;
            const len = Math.sqrt(dx * dx + dy * dy) || 1;
            // Perpendicular unit vector
            const nx = -dy / len;
            const ny = dx / len;
            const cx = mx + nx * curvature;
            const cy = my + ny * curvature;
            return `M ${sx} ${sy} Q ${cx} ${cy} ${tx} ${ty}`;
        };

        simulation.on('tick', () => {
            link.selectAll('path')
                .attr('d', (d: any) => computeLinkPath(d));

            node.attr('transform', (d: any) => `translate(${d.x},${d.y})`);
        });

        // Calculate Top 10 nodes by Semantic Weighted Degree for Intro Animation
        // This hybrid scoring works universally across legal, medical, academic, and business domains.
        const TYPE_MULTIPLIERS: Record<string, number> = {
            'person': 3.0,          // Highly relevant in legal/medical/investigation (protagonists)
            'organization': 2.5,    // Companies, institutions, hospitals, unions
            'event': 2.0,           // Accidents, trials, procedures, major occurrences
            'geo': 1.5,             // Relevant locations
            'category': 0.3,        // Generic tags, structural elements, boilerplate concepts
            'Unknown': 0.1          // Uncertain entities
        };

        const degrees = new Map<string, number>();
        data.edges.forEach(edge => {
            const srcId = typeof edge.source === 'object' ? (edge.source as any).id : edge.source;
            const tgtId = typeof edge.target === 'object' ? (edge.target as any).id : edge.target;
            degrees.set(srcId, (degrees.get(srcId) || 0) + 1);
            degrees.set(tgtId, (degrees.get(tgtId) || 0) + 1);
        });

        const topNodes = [...data.nodes]
            .map(n => {
                const degree = degrees.get(n.id) || 0;
                const multiplier = TYPE_MULTIPLIERS[n.type] || 1.0; // Default weight for custom domains
                return { node: n, degree, score: degree * multiplier };
            })
            .sort((a, b) => b.score - a.score)
            .slice(0, 30);

        // Reset intro state when data changes
        introCanceledRef.current = false;
        if (introTimeoutRef.current) clearTimeout(introTimeoutRef.current);
        
        // Start animation after graph settles a bit
        if (topNodes.length > 0) {
            setIntroActive(true);
            setTypingNodeData(null);

            const playIntroNode = (index: number) => {
                if (introCanceledRef.current || !svgRef.current || !zoomRef.current) {
                    setIntroActive(false);
                    setTypingNodeData(null);
                    return;
                }
                
                if (index >= topNodes.length) {
                    setIntroActive(false);
                    setTypingNodeData(null);
                    if (svgRef.current) {
                        d3.select(svgRef.current).selectAll('.node').transition().duration(400).style('opacity', 1);
                        d3.select(svgRef.current).selectAll('.link-group').transition().duration(400).style('opacity', 1);
                    }
                    resetZoom();
                    return;
                }

                const targetData = topNodes[index];
                const targetNode = targetData.node;
                const nx = targetNode.x || width / 2;
                const ny = targetNode.y || height / 2;

                setTypingNodeData(null); // Clear typing state while camera moves

                node.transition().duration(400)
                    .style('opacity', (d: any) => d.id === targetNode.id ? 1 : 0.15);
                
                link.transition().duration(400)
                    .style('opacity', 0.15);

                node.filter((d: any) => d.id === targetNode.id)
                    .select('circle')
                    .transition().duration(200)
                    .attr('r', 20)
                    .attr('stroke', '#cbd5e1') // slate-300
                    .attr('stroke-width', 4)
                    .style('filter', '(0 0 10px rgba(148, 163, 184, 0.5))'); // slate-400

                const targetScale = 2.5;
                const transform = d3.zoomIdentity
                    .translate(width / 2 - nx * targetScale, height / 2 - ny * targetScale)
                    .scale(targetScale);

                d3.select(svgRef.current).transition()
                    .duration(1200)
                    .ease(d3.easeCubicInOut)
                    .call((zoomRef.current as any).transform, transform)
                    .on('end', () => {
                        if (introCanceledRef.current) { setIntroActive(false); return; }
                        
                        // Hand off to typewriter
                        setTypingNodeData({
                            node: targetNode,
                            rank: index + 1,
                            total: topNodes.length,
                            onComplete: () => {
                                if (introCanceledRef.current) return;
                                
                                // De-emphasize current node
                                node.filter((d: any) => d.id === targetNode.id)
                                    .select('circle')
                                    .transition().duration(200)
                                    .attr('r', (d: any) => d.highlighted ? 15 : 10)
                                    .attr('stroke', (d: any) => d.highlighted ? '#fbbf24' : '#fff')
                                    .attr('stroke-width', 2)
                                    .style('filter', (d: any) => d.highlighted ? '(0 0 8px rgba(251, 191, 36, 0.8))' : 'none');
                                    
                                playIntroNode(index + 1);
                            }
                        });
                    });
            };

            introTimeoutRef.current = setTimeout(() => {
                playIntroNode(0);
            }, 500);
        }

        return () => {
            simulation.stop();
            introCanceledRef.current = true;
            if (introTimeoutRef.current) clearTimeout(introTimeoutRef.current);
        };
    }, [data]);


    const handleViewSource = async (docHashId: string) => {
        setViewerLoading(true);
        try {
            const response = await documentAPI.lookupDocument(docHashId);
            setViewingDocId(response.data.id);
            if (response.data.filename) {
                setViewingDocName(response.data.filename);
            }
        } catch (e) {
            alert("Original document not found.");
        } finally {
            setViewerLoading(false);
        }
    };

    const renderMetadata = (metadata: any) => {
        if (!metadata) return null;
        return (
            <div className="mt-4 pt-4 border-t border-slate-100">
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

    const cancelIntro = () => {
        if (!introCanceledRef.current) {
            introCanceledRef.current = true;
            setIntroActive(false);
            setTypingNodeData(null);
            if (introTimeoutRef.current) clearTimeout(introTimeoutRef.current);
            if (svgRef.current) {
                d3.select(svgRef.current).interrupt();
                d3.select(svgRef.current).selectAll('.node').transition().duration(400).style('opacity', 1);
                d3.select(svgRef.current).selectAll('.link-group').transition().duration(400).style('opacity', 1);
            }
        }
    };

    return (
        <div ref={graphContainerRef} 
             className={`relative flex flex-col w-full h-full min-h-[600px] bg-white dark:bg-slate-900 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 overflow-hidden ${isFullScreen ? 'fixed inset-0 z-50 !h-screen !w-screen rounded-none' : ''}`}
             onWheelCapture={cancelIntro}
             onMouseDownCapture={cancelIntro}
             onTouchStartCapture={cancelIntro}
        >

            {/* Intro HUD */}
            {introActive && typingNodeData && (
                 <TypewriterHUD
                    node={typingNodeData.node}
                    rank={typingNodeData.rank}
                    total={typingNodeData.total}
                    onComplete={typingNodeData.onComplete}
                 />
            )}

            {/* Controls */}
            <div className="absolute top-4 left-4 flex gap-1 z-10 bg-white/90 dark:bg-slate-800/90 backdrop-blur p-1 rounded-lg border border-slate-200 dark:border-slate-700 shadow-sm">
                <button onClick={() => handleZoom(1.5)} className="p-1.5 hover:bg-slate-100 dark:hover:bg-slate-700 rounded text-slate-600 dark:text-slate-300" title="Zoom In"><ZoomIn className="w-5 h-5" /></button>
                <button onClick={() => handleZoom(1 / 1.5)} className="p-1.5 hover:bg-slate-100 dark:hover:bg-slate-700 rounded text-slate-600 dark:text-slate-300" title="Zoom Out"><ZoomOut className="w-5 h-5" /></button>
                <button onClick={resetZoom} className="p-1.5 hover:bg-slate-100 dark:hover:bg-slate-700 rounded text-slate-600 dark:text-slate-300" title="Reset"><RefreshCw className="w-5 h-5" /></button>
                <div className="w-px bg-slate-200 dark:bg-slate-600 mx-1"></div>
                <button onClick={toggleFullScreen} className="p-1.5 hover:bg-slate-100 dark:hover:bg-slate-700 rounded text-slate-600 dark:text-slate-300" title="Fullscreen">
                    {isFullScreen ? <Minimize className="w-5 h-5" /> : <Maximize className="w-5 h-5" />}
                </button>
            </div>

            {/* Details Modal */}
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
                            <h3 className="text-xl font-semibold text-slate-800 dark:text-slate-100 pr-24">{fixLegacyAccents(selectedNode.label)}</h3>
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
                                    Merge with {fixLegacyAccents(selectedNode.label)}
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
                                                        {fixLegacyAccents(n.label)}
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
                                            .filter(n => n.id !== selectedNode.id && n.label.toLowerCase().includes(searchQuery.toLowerCase()))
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
                                                    <div className="flex-1 overflow-hidden text-ellipsis whitespace-nowrap">
                                                        <span className="font-medium text-slate-800 dark:text-slate-200 text-sm">
                                                            {fixLegacyAccents(n.label)}
                                                        </span>
                                                        <span className="ml-2 text-xs text-slate-400 dark:text-slate-500">
                                                            ({n.type})
                                                        </span>
                                                    </div>
                                                </label>
                                            ))
                                        }
                                        {data.nodes.filter(n => n.id !== selectedNode.id && n.label.toLowerCase().includes(searchQuery.toLowerCase())).length === 0 && (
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
                                    <span className="block text-slate-500 font-medium mb-1 uppercase tracking-wider text-xs">Origem</span>
                                    <div className="font-semibold text-slate-800 dark:text-slate-200">
                                        {typeof selectedEdge.source === 'object' ? fixLegacyAccents((selectedEdge.source as any).label || '') : fixLegacyAccents(String(selectedEdge.source))}
                                    </div>
                                </div>
                                <div>
                                    <span className="block text-slate-500 font-medium mb-1 uppercase tracking-wider text-xs">Destino</span>
                                    <div className="font-semibold text-slate-800 dark:text-slate-200">
                                        {typeof selectedEdge.target === 'object' ? fixLegacyAccents((selectedEdge.target as any).label || '') : fixLegacyAccents(String(selectedEdge.target))}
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

            <svg ref={svgRef} className="w-full h-full bg-slate-50 dark:bg-slate-900" />

            {/* Document Viewer Modal */}
            <Modal
                isOpen={!!viewingDocId}
                onClose={() => { setViewingDocId(null); setViewingDocName(null); }}
                title="Document Viewer"
                className="max-w-5xl"
                contentClassName="h-[80vh] p-0 overflow-hidden"
            >
                {viewingDocId && (
                    <div className="h-full w-full">
                        <DocumentViewer
                            documentId={viewingDocId}
                            documentName={viewingDocName || undefined}
                            highlightText={selectedNode?.description || selectedNode?.label || selectedEdge?.description || selectedEdge?.label}
                            onClose={() => { setViewingDocId(null); setViewingDocName(null); }}
                        />
                    </div>
                )}
            </Modal>
        </div>
    );
};

export default Graph;
