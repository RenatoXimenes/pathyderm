
import React, { useEffect, useRef, useState, useCallback } from 'react';
import * as d3 from 'd3';
import { Play, Pause, RotateCcw, Zap } from 'lucide-react';
import { Modal } from '../UI/UI';
import '../../styles/graph-propagation.css';

// ── Types ──
interface PropNode {
    id: string;
    label: string;
    type: string;
    description?: string;
    highlighted?: boolean;
    mainEntity?: boolean;
    x?: number;
    y?: number;
    fx?: number | null;
    fy?: number | null;
}

interface PropEdge {
    source: string | PropNode;
    target: string | PropNode;
    label?: string;
    weight: number;
    highlighted?: boolean;
    description?: string;
    metadata?: any;
    _curvature?: number;
    _pairKey?: string;
}

export interface PropagationPath {
    nodes: string[];
    order: number;
    weight?: number;
}

interface GraphPropagationProps {
    data: {
        nodes: PropNode[];
        edges: PropEdge[];
    };
    paths: PropagationPath[];
    prunedEdges?: PropEdge[];
}

type AnimPhase = 'idle' | 'seeds' | 'propagating' | 'pruning' | 'done';

const PHASE_LABELS: Record<AnimPhase, string> = {
    idle: 'Ready to start',
    seeds: 'Stage 1 · Seed Nodes',
    propagating: 'Stage 2 · Propagation',
    pruning: 'Stage 3 · Path Pruning',
    done: 'Complete',
};

// Color scale — same as Graph.tsx, uses d3.scaleOrdinal to handle any type string
const colorScale = d3.scaleOrdinal<string>()
    .domain(['person', 'organization', 'event', 'geo', 'category', 'Unknown'])
    .range(['#3b82f6', '#f97316', '#ef4444', '#06b6d4', '#22c55e', '#a855f7']);

const fixLegacyAccents = (str: string) => {
    return str.replace(/_/g, ' ')
        .replace(/\bRESPONS VAL POR\b/gi, 'RESPONSÁVEL POR')
        .replace(/\bRESPONS VEL POR\b/gi, 'RESPONSÁVEL POR')
        .replace(/\bRESPONSAVEL POR\b/gi, 'RESPONSÁVEL POR')
        .replace(/\bINTERPOSI O\b/gi, 'INTERPOSIÇÃO')
        .replace(/\bV TIMA\b/gi, 'VÍTIMA');
};

const GraphPropagation: React.FC<GraphPropagationProps> = ({ data, paths, prunedEdges = [] }) => {
    const svgRef = useRef<SVGSVGElement>(null);
    const containerRef = useRef<HTMLDivElement>(null);
    const animRef = useRef<{ cancel: boolean; timeouts: ReturnType<typeof setTimeout>[] }>({ cancel: false, timeouts: [] });
    const simulationRef = useRef<d3.Simulation<any, any> | null>(null);

    const [phase, setPhase] = useState<AnimPhase>('idle');
    const [isPlaying, setIsPlaying] = useState(false);
    const [speed, setSpeed] = useState(3.0);
    const [currentStep, setCurrentStep] = useState(0);
    const [totalSteps, setTotalSteps] = useState(0);

    const [selectedNode, setSelectedNode] = useState<PropNode | null>(null);
    const [selectedEdge, setSelectedEdge] = useState<PropEdge | null>(null);

    const speedRef = useRef(speed);
    useEffect(() => { speedRef.current = speed; }, [speed]);

    const delay = useCallback((ms: number) => {
        return new Promise<void>((resolve) => {
            const t = setTimeout(resolve, ms / speedRef.current);
            animRef.current.timeouts.push(t);
        });
    }, []);

    const clearAnim = useCallback(() => {
        animRef.current.cancel = true;
        animRef.current.timeouts.forEach(clearTimeout);
        animRef.current.timeouts = [];
    }, []);

    const computeEdgeCurvatures = useCallback((edges: PropEdge[]) => {
        const pairCount: Record<string, number> = {};
        const pairIdx: Record<string, number> = {};
        const processed = edges.map(e => {
            const srcId = typeof e.source === 'object' ? e.source.id : e.source;
            const tgtId = typeof e.target === 'object' ? e.target.id : e.target;
            const pk = [srcId, tgtId].sort().join('|||');
            pairCount[pk] = (pairCount[pk] || 0) + 1;
            return { ...e, _pairKey: pk };
        });
        return processed.map(e => {
            const total = pairCount[e._pairKey];
            const idx = pairIdx[e._pairKey] || 0;
            pairIdx[e._pairKey] = idx + 1;
            let curvature = 0;
            if (total > 1) {
                curvature = (idx % 2 === 0 ? 1 : -1) * (Math.floor(idx / 2) + 1) * 40;
            }
            return { ...e, _curvature: curvature };
        });
    }, []);

    const getPathLookup = useCallback(() => {
        const edgesInPaths = new Set<string>();
        const nodesInPaths = new Set<string>();
        const seedNodes = new Set<string>();
        const mainEntityNodes = new Set<string>();
        data.nodes.forEach(n => {
            if (n.mainEntity) {
                seedNodes.add(n.id);
                mainEntityNodes.add(n.id);
            }
        });
        paths.forEach(p => {
            if (p.nodes.length > 0) {
                seedNodes.add(p.nodes[0]);
                seedNodes.add(p.nodes[p.nodes.length - 1]);
            }
            p.nodes.forEach(n => nodesInPaths.add(n));
            for (let i = 0; i < p.nodes.length - 1; i++) {
                edgesInPaths.add([p.nodes[i], p.nodes[i + 1]].sort().join('|||'));
            }
        });
        return { edgesInPaths, nodesInPaths, seedNodes, mainEntityNodes };
    }, [data.nodes, paths]);

    const computeLinkPath = useCallback((d: any) => {
        const sx = d.source.x, sy = d.source.y;
        const tx = d.target.x, ty = d.target.y;
        const curvature = d._curvature || 0;
        if (curvature === 0) return `M ${sx} ${sy} L ${tx} ${ty}`;
        const mx = (sx + tx) / 2, my = (sy + ty) / 2;
        const dx = tx - sx, dy = ty - sy;
        const len = Math.sqrt(dx * dx + dy * dy) || 1;
        return `M ${sx} ${sy} Q ${mx + (-dy / len) * curvature} ${my + (dx / len) * curvature} ${tx} ${ty}`;
    }, []);

    const getNodeColor = (type: string) => colorScale(type.toLowerCase());

    // ── Main Animation ──
    const runAnimation = useCallback(async () => {
        if (!svgRef.current || !data.nodes.length) return;

        clearAnim();
        animRef.current = { cancel: false, timeouts: [] };

        const svg = d3.select(svgRef.current);
        svg.selectAll('*').remove();

        const width = 800, height = 600;
        svg.attr('viewBox', `0 0 ${width} ${height}`);

        // White bg
        svg.append('rect').attr('width', width).attr('height', height).attr('fill', '#fff');

        // Subtle dot grid
        const dotG = svg.append('g').attr('class', 'dots');
        for (let x = 20; x < width; x += 30) {
            for (let y = 20; y < height; y += 30) {
                dotG.append('circle').attr('cx', x).attr('cy', y).attr('r', 0.8).attr('fill', '#e2e8f0');
            }
        }

        const g = svg.append('g');

        // Zoom
        svg.call(d3.zoom<SVGSVGElement, unknown>()
            .scaleExtent([0.2, 6])
            .on('zoom', (event) => g.attr('transform', event.transform)));

        const edgesWithCurvature = computeEdgeCurvatures(data.edges);
        const { edgesInPaths, seedNodes, mainEntityNodes } = getPathLookup();

        // ── Simulation ──
        const sim = d3.forceSimulation(data.nodes as d3.SimulationNodeDatum[])
            .force('link', d3.forceLink(edgesWithCurvature).id((d: any) => d.id).distance(130))
            .force('charge', d3.forceManyBody().strength(-400))
            .force('center', d3.forceCenter(width / 2, height / 2))
            .force('collision', d3.forceCollide().radius(60));
        simulationRef.current = sim;

        // ── Draw edges ──
        const linkG = g.append('g');
        const links = linkG.selectAll('.link-group')
            .data(edgesWithCurvature)
            .join('g')
            .attr('class', 'link-group')
            .style('cursor', 'pointer')
            .on('mouseover', function () {
                d3.select(this as Element).select('.link-path')
                    .transition().duration(150)
                    .attr('stroke', '#3b82f6')
                    .attr('stroke-width', 3)
                    .attr('stroke-opacity', 1);
            })
            .on('mouseout', function (_, d: any) {
                const pathEl = d3.select(this as Element).select('.link-path');
                const current = pathEl.attr('stroke');
                // Don't reset if it was already animated (active/pruned)
                if (current === '#2563eb' || current === '#ef4444') return;
                pathEl.transition().duration(150)
                    .attr('stroke', '#e2e8f0')
                    .attr('stroke-width', 1)
                    .attr('stroke-opacity', 0.4);
            })
            .on('click', (event: any, d: any) => {
                event.stopPropagation();
                setSelectedEdge(d as PropEdge);
                setSelectedNode(null);
            });

        links.append('path')
            .attr('class', 'link-path')
            .attr('fill', 'none')
            .attr('stroke', '#e2e8f0')
            .attr('stroke-width', 1)
            .attr('stroke-opacity', 0.4);

        // Hit area for easier clicking
        links.append('path')
            .attr('class', 'link-hitbox')
            .attr('fill', 'none')
            .attr('stroke', 'transparent')
            .attr('stroke-width', 12);

        // ── Draw nodes ──
        const nodeG = g.append('g');
        const nodes = nodeG.selectAll('.node')
            .data(data.nodes)
            .join('g')
            .attr('class', 'node')
            .style('cursor', 'pointer')
            .on('click', (event: any, d: any) => {
                event.stopPropagation();
                setSelectedNode(d as PropNode);
                setSelectedEdge(null);
            })
            .call(d3.drag<any, any>()
                .on('start', (event, d) => {
                    if (!event.active) sim.alphaTarget(0.3).restart();
                    d.fx = d.x; d.fy = d.y;
                })
                .on('drag', (event, d) => { d.fx = event.x; d.fy = event.y; })
                .on('end', (event, d) => {
                    if (!event.active) sim.alphaTarget(0);
                    d.fx = null; d.fy = null;
                })
            );

        // Node circles — start very faint
        nodes.append('circle')
            .attr('class', 'main-circle')
            .attr('r', 8)
            .attr('fill', (d: any) => getNodeColor(d.type))
            .attr('stroke', '#fff')
            .attr('stroke-width', 2)
            .attr('opacity', 0.1);

        // Labels — hidden
        nodes.append('text')
            .attr('dx', 12)
            .attr('dy', 4)
            .text((d: any) => d.label)
            .attr('fill', '#000')
            .style('font-size', '10px')
            .style('font-weight', '600')
            .style('pointer-events', 'none')
            .attr('opacity', 0);

        // ── Tick ──
        sim.on('tick', () => {
            links.select('.link-path').attr('d', (d: any) => computeLinkPath(d));
            links.select('.link-hitbox').attr('d', (d: any) => computeLinkPath(d));
            nodes.attr('transform', (d: any) => `translate(${d.x},${d.y})`);
        });

        setPhase('idle');
        setCurrentStep(0);
        const total = 1 + paths.length + 1;
        setTotalSteps(total);

        await delay(1200);
        if (animRef.current.cancel) return;

        // ═══ PHASE 1: SEEDS ═══
        setPhase('seeds');
        setCurrentStep(1);

        const seedArr = Array.from(seedNodes);
        for (let i = 0; i < seedArr.length; i++) {
            if (animRef.current.cancel) return;
            const sid = seedArr[i];

            nodes.filter((d: any) => d.id === sid).each(function () {
                const el = d3.select(this as Element);

                // Only add pulse rings for the mainEntity node
                if (mainEntityNodes.has(sid)) {
                    // Outer expanding ring (in filter!)
                    el.insert('circle', '.main-circle')
                        .attr('r', 10)
                        .attr('fill', 'none')
                        .attr('stroke', '#f59e0b')
                        .attr('stroke-width', 2.5)
                        .attr('opacity', 0.8)
                        .call((ring) => {
                            function pulse() {
                                ring.attr('r', 10).attr('opacity', 0.7)
                                    .transition().duration(1800).ease(d3.easeCubicOut)
                                    .attr('r', 40).attr('opacity', 0)
                                    .on('end', pulse);
                            }
                            pulse();
                        });

                    // Second ring offset
                    el.insert('circle', '.main-circle')
                        .attr('r', 10)
                        .attr('fill', 'none')
                        .attr('stroke', '#f59e0b')
                        .attr('stroke-width', 1.5)
                        .attr('opacity', 0.5)
                        .call((ring) => {
                            function pulse() {
                                ring.attr('r', 10).attr('opacity', 0.5)
                                    .transition().delay(600).duration(1800).ease(d3.easeCubicOut)
                                    .attr('r', 40).attr('opacity', 0)
                                    .on('end', pulse);
                            }
                            pulse();
                        });
                }

                // Reveal node — keep type color, add outer ring for seed indicator
                el.select('.main-circle')
                    .transition().duration(500)
                    .attr('opacity', 1)
                    .attr('r', mainEntityNodes.has(sid) ? 14 : 11)
                    .attr('stroke', '#fff')
                    .attr('stroke-width', 2.5);

                // Outer seed indicator ring (behind main circle) — only for mainEntity
                if (mainEntityNodes.has(sid)) {
                    el.insert('circle', '.main-circle')
                        .attr('class', 'seed-indicator')
                        .attr('r', 18)
                        .attr('fill', 'none')
                        .attr('stroke', '#f59e0b')
                        .attr('stroke-width', 2)
                        .attr('opacity', 0.7);
                }

                // Show label
                el.select('text')
                    .transition().delay(200).duration(400)
                    .attr('opacity', 1)
                    .attr('fill', '#000');
            });

            await delay(250);
        }

        await delay(600);
        if (animRef.current.cancel) return;

        // ═══ PHASE 2: PROPAGATION ═══
        setPhase('propagating');
        const sortedPaths = [...paths].sort((a, b) => a.order - b.order);
        const revealedNodes = new Set<string>(seedNodes);
        const revealedEdges = new Set<string>();

        for (let pi = 0; pi < sortedPaths.length; pi++) {
            if (animRef.current.cancel) return;
            const path = sortedPaths[pi];
            setCurrentStep(2 + pi);

            for (let hi = 0; hi < path.nodes.length - 1; hi++) {
                if (animRef.current.cancel) return;
                const srcId = path.nodes[hi];
                const tgtId = path.nodes[hi + 1];
                const edgeKey = [srcId, tgtId].sort().join('|||');

                if (revealedEdges.has(edgeKey)) continue;
                revealedEdges.add(edgeKey);

                // Animate edge
                links.filter((d: any) => {
                    const s = typeof d.source === 'object' ? d.source.id : d.source;
                    const t = typeof d.target === 'object' ? d.target.id : d.target;
                    return [s, t].sort().join('|||') === edgeKey;
                }).each(function () {
                    const linkEl = d3.select(this as Element);
                    const pathEl = linkEl.select('.link-path');
                    const pathNode = pathEl.node() as SVGPathElement;

                    if (pathNode) {
                        const totalLen = pathNode.getTotalLength();

                        // Draw edge with stroke-dashoffset animation
                        pathEl
                            .attr('stroke', '#2563eb')
                            .attr('stroke-width', 2.5)
                            .attr('stroke-opacity', 0.8)
                            .attr('stroke-dasharray', `${totalLen}`)
                            .attr('stroke-dashoffset', totalLen)
                            .transition()
                            .duration(450 / speedRef.current)
                            .ease(d3.easeLinear)
                            .attr('stroke-dashoffset', 0);

                        // Traveling particle — simple colored circle, NO filter
                        const particle = linkEl.append('circle')
                            .attr('r', 5)
                            .attr('fill', '#2563eb')
                            .attr('stroke', '#fff')
                            .attr('stroke-width', 2)
                            .attr('opacity', 1);

                        const startPt = pathNode.getPointAtLength(0);
                        particle.attr('cx', startPt.x).attr('cy', startPt.y);

                        particle.transition()
                            .duration(450 / speedRef.current)
                            .ease(d3.easeLinear)
                            .tween('along-path', function () {
                                return function (t: number) {
                                    const pt = pathNode.getPointAtLength(t * totalLen);
                                    d3.select(particle.node()).attr('cx', pt.x).attr('cy', pt.y);
                                };
                            })
                            .transition()
                            .duration(200)
                            .attr('r', 0)
                            .remove();

                        // Leave a subtle trail dot at midpoint
                        const midPt = pathNode.getPointAtLength(totalLen / 2);
                        linkEl.append('circle')
                            .attr('cx', midPt.x).attr('cy', midPt.y)
                            .attr('r', 0).attr('fill', '#2563eb').attr('opacity', 0.3)
                            .transition().duration(300)
                            .attr('r', 3)
                            .transition().delay(1500).duration(600)
                            .attr('opacity', 0).remove();
                    }
                });

                // Reveal target
                if (!revealedNodes.has(tgtId)) {
                    revealedNodes.add(tgtId);
                    nodes.filter((d: any) => d.id === tgtId).each(function () {
                        const el = d3.select(this as Element);
                        el.select('.main-circle')
                            .transition().duration(350)
                            .attr('opacity', 1).attr('r', 11)
                            .attr('stroke', '#fff').attr('stroke-width', 2);
                        el.select('text')
                            .transition().delay(100).duration(300)
                            .attr('opacity', 0.9).attr('fill', '#000');
                    });
                }

                // Reveal source
                if (!revealedNodes.has(srcId)) {
                    revealedNodes.add(srcId);
                    nodes.filter((d: any) => d.id === srcId).each(function () {
                        const el = d3.select(this as Element);
                        el.select('.main-circle')
                            .transition().duration(350)
                            .attr('opacity', 1).attr('r', 11)
                            .attr('stroke', '#fff').attr('stroke-width', 2);
                        el.select('text')
                            .transition().delay(100).duration(300)
                            .attr('opacity', 0.9).attr('fill', '#000');
                    });
                }

                await delay(500);
            }
            await delay(180);
        }

        if (animRef.current.cancel) return;

        // ═══ PHASE 3: PRUNING ═══
        setPhase('pruning');
        setCurrentStep(total);

        // Draw actual pruned edges from the KG
        if (prunedEdges.length > 0) {
            const prunedG = g.insert('g', ':first-child'); // behind everything

            for (let pi = 0; pi < prunedEdges.length; pi++) {
                if (animRef.current.cancel) return;

                const pe = prunedEdges[pi];
                const srcId = typeof pe.source === 'object' ? pe.source.id : pe.source;
                const tgtId = typeof pe.target === 'object' ? pe.target.id : pe.target;

                // Find source and target node positions
                const srcNode = data.nodes.find(n => n.id === srcId);
                const tgtNode = data.nodes.find(n => n.id === tgtId);
                if (!srcNode || !tgtNode || !srcNode.x || !tgtNode.x) continue;

                // Draw dashed red line
                const prunedPath = prunedG.append('path')
                    .attr('d', `M ${srcNode.x} ${srcNode.y} L ${tgtNode.x} ${tgtNode.y}`)
                    .attr('fill', 'none')
                    .attr('stroke', '#ef4444')
                    .attr('stroke-width', 1.5)
                    .attr('stroke-opacity', 0)
                    .attr('stroke-dasharray', '5,4');

                // Animate it: appear, then flash and fade to low opacity
                prunedPath
                    .transition().duration(300).delay(pi * 80)
                    .attr('stroke-opacity', 0.6)
                    .transition().duration(400)
                    .attr('stroke-opacity', 0.2);

                // "Cut" mark at midpoint — an X
                const mx = ((srcNode.x || 0) + (tgtNode.x || 0)) / 2;
                const my = ((srcNode.y || 0) + (tgtNode.y || 0)) / 2;
                const crossSize = 4;

                const crossG = prunedG.append('g')
                    .attr('transform', `translate(${mx},${my})`)
                    .attr('opacity', 0);

                crossG.append('line')
                    .attr('x1', -crossSize).attr('y1', -crossSize)
                    .attr('x2', crossSize).attr('y2', crossSize)
                    .attr('stroke', '#ef4444').attr('stroke-width', 2);
                crossG.append('line')
                    .attr('x1', crossSize).attr('y1', -crossSize)
                    .attr('x2', -crossSize).attr('y2', crossSize)
                    .attr('stroke', '#ef4444').attr('stroke-width', 2);

                crossG.transition().delay(pi * 80 + 150).duration(300)
                    .attr('opacity', 0.5);
            }
        } else {
            // Fallback: mark any existing non-path edges as pruned
            links.filter((d: any) => {
                const s = typeof d.source === 'object' ? d.source.id : d.source;
                const t = typeof d.target === 'object' ? d.target.id : d.target;
                return !edgesInPaths.has([s, t].sort().join('|||'));
            }).each(function () {
                d3.select(this as Element).select('.link-path')
                    .transition().duration(500)
                    .attr('stroke', '#ef4444')
                    .attr('stroke-width', 1.5)
                    .attr('stroke-opacity', 0.35)
                    .attr('stroke-dasharray', '5,4');
            });
        }

        // Dim unreached nodes
        nodes.filter((d: any) => !revealedNodes.has(d.id)).each(function () {
            const el = d3.select(this as Element);
            el.select('.main-circle')
                .transition().duration(500)
                .attr('opacity', 0.15).attr('r', 6);
        });

        await delay(prunedEdges.length > 0 ? prunedEdges.length * 80 + 800 : 1000);
        if (animRef.current.cancel) return;
        setPhase('done');
        setIsPlaying(false);

    }, [data, paths, prunedEdges, clearAnim, computeEdgeCurvatures, getPathLookup, computeLinkPath, delay]);

    const handlePlay = useCallback(() => { setIsPlaying(true); runAnimation(); }, [runAnimation]);
    const handlePause = useCallback(() => { clearAnim(); setIsPlaying(false); }, [clearAnim]);
    const handleRestart = useCallback(() => {
        clearAnim(); setIsPlaying(true);
        setTimeout(() => runAnimation(), 100);
    }, [clearAnim, runAnimation]);

    useEffect(() => {
        const timer = setTimeout(() => { setIsPlaying(true); runAnimation(); }, 500);
        return () => {
            clearTimeout(timer); clearAnim();
            if (simulationRef.current) simulationRef.current.stop();
        };
    }, [data, paths]); // eslint-disable-line react-hooks/exhaustive-deps

    return (
        <div ref={containerRef} className="propagation-container">
            <svg ref={svgRef} className="propagation-svg" />

            {/* Details Modal */}
            <Modal
                isOpen={!!selectedNode || !!selectedEdge}
                onClose={() => { setSelectedNode(null); setSelectedEdge(null); }}
                title={selectedNode ? "Node Details" : "Relationship Details"}
            >
                <div className="space-y-4">
                    {selectedNode && (
                        <div>
                            <h3 className="text-xl font-semibold text-slate-800 dark:text-slate-100">{fixLegacyAccents(selectedNode.label)}</h3>
                            <span
                                className="inline-block mt-2 px-2 py-1 text-xs font-semibold rounded uppercase text-white"
                                style={{ backgroundColor: colorScale(selectedNode.type.toLowerCase()) }}
                            >
                                {selectedNode.type}
                            </span>
                            {selectedNode.description && (
                                <p className="mt-4 text-slate-600 dark:text-slate-300 whitespace-pre-line">
                                    {selectedNode.description.replace(/<SEP>/g, '\n')}
                                </p>
                            )}
                        </div>
                    )}
                    {selectedEdge && (
                        <div>
                            <div className="grid grid-cols-2 gap-4 text-sm mb-4">
                                <div>
                                    <span className="block text-slate-500 font-medium mb-1 uppercase tracking-wider text-xs">Source</span>
                                    <div className="font-semibold text-slate-800 dark:text-slate-200">
                                        {typeof selectedEdge.source === 'object' ? fixLegacyAccents((selectedEdge.source as any).label || '') : fixLegacyAccents(String(selectedEdge.source))}
                                    </div>
                                </div>
                                <div>
                                    <span className="block text-slate-500 font-medium mb-1 uppercase tracking-wider text-xs">Target</span>
                                    <div className="font-semibold text-slate-800 dark:text-slate-200">
                                        {typeof selectedEdge.target === 'object' ? fixLegacyAccents((selectedEdge.target as any).label || '') : fixLegacyAccents(String(selectedEdge.target))}
                                    </div>
                                </div>
                            </div>
                            {selectedEdge.label && selectedEdge.label.length <= 50 && (
                                <div className="mb-3">
                                    <span className="inline-block px-2 py-1 text-xs font-semibold rounded bg-indigo-50 text-indigo-700 dark:bg-indigo-900/40 dark:text-indigo-300 border border-indigo-100 dark:border-indigo-800 uppercase tracking-widest shadow-sm">
                                        {fixLegacyAccents(selectedEdge.label)}
                                    </span>
                                </div>
                            )}
                            {selectedEdge.description && (
                                <p className="text-slate-600 dark:text-slate-300 text-sm leading-relaxed whitespace-pre-line">
                                    {selectedEdge.description}
                                </p>
                            )}
                        </div>
                    )}
                </div>
            </Modal>

            <div className="phase-label">
                {PHASE_LABELS[phase]}
                {totalSteps > 0 && phase !== 'idle' && phase !== 'done' && (
                    <span style={{ marginLeft: 8, opacity: 0.5 }}>{currentStep}/{totalSteps}</span>
                )}
            </div>

            <div className="propagation-legend">
                <div className="legend-item">
                    <span className="legend-dot" style={{ background: '#f59e0b' }} />
                    <span>Seed Node</span>
                </div>
                <div className="legend-item">
                    <span className="legend-dot" style={{ background: '#2563eb' }} />
                    <span>Reached Node</span>
                </div>
                <div className="legend-item">
                    <span className="legend-line" style={{ background: '#2563eb' }} />
                    <span>Active Path</span>
                </div>
                <div className="legend-item">
                    <span className="legend-line-dashed" />
                    <span>Pruned Path</span>
                </div>
            </div>

            <div className="propagation-controls">
                {!isPlaying ? (
                    <button onClick={handlePlay} title="Play"><Play className="w-4 h-4" /></button>
                ) : (
                    <button onClick={handlePause} title="Pause" className="active"><Pause className="w-4 h-4" /></button>
                )}
                <button onClick={handleRestart} title="Restart"><RotateCcw className="w-4 h-4" /></button>
                <div style={{ width: 1, height: 20, background: '#e2e8f0' }} />
                <Zap className="w-3.5 h-3.5" style={{ color: '#94a3b8', flexShrink: 0 }} />
                <input
                    type="range" className="speed-slider"
                    min={1} max={5} step={0.1}
                    value={speed} onChange={(e) => setSpeed(parseFloat(e.target.value))}
                    title={`Speed: ${speed.toFixed(1)}x`}
                />
                <span style={{ color: '#64748b', fontSize: 11, minWidth: 30, textAlign: 'right' }}>
                    {speed.toFixed(1)}x
                </span>
            </div>
        </div>
    );
};

export default GraphPropagation;
