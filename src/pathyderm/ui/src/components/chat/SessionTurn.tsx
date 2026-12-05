import React, { useState, useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { User, ChevronDown, Brain } from 'lucide-react';
import { PathRAGLogo } from '../common/PathRAGLogo';
import MessagePart, { PartData } from './MessagePart';
import ThinkingSteps, { ThinkingStep } from './ThinkingSteps';
import AgentMessagePart, { PartData as AgentMessagePartData, ToolState } from './AgentMessageParts';
import { Terminal } from 'lucide-react';
import RetrievalInfoTooltip from '../common/RetrievalInfoTooltip';
import TokenSpeedCounter from './TokenSpeedCounter';

const BlackHoleAvatar: React.FC<{ isThinking: boolean }> = ({ isThinking }) => {
    const containerRef = useRef<HTMLDivElement>(null);
    const canvasRef = useRef<HTMLCanvasElement>(null);
    const mousePosRef = useRef({ x: 0, y: 0, active: false, distance: 9999, intensity: 0 });
    const particlesRef = useRef<any[]>([]);
    const ringRef = useRef<HTMLDivElement>(null);
    const isThinkingRef = useRef(isThinking);
    const [forceAnim, setForceAnim] = useState(false);
    const active = isThinking || forceAnim;
    const [isRendered, setIsRendered] = useState(active);
    const [isVisible, setIsVisible] = useState(true);

    useEffect(() => {
        isThinkingRef.current = active;
    }, [active]);

    useEffect(() => {
        const handleKey = (e: KeyboardEvent) => {
            const tag = (e.target as HTMLElement)?.tagName;
            if (tag === 'INPUT' || tag === 'TEXTAREA' || (e.target as HTMLElement)?.isContentEditable) return;
            if (e.key === 'y' || e.key === 'Y') {
                setForceAnim(prev => !prev);
            }
        };
        window.addEventListener('keydown', handleKey);
        return () => window.removeEventListener('keydown', handleKey);
    }, []);

    // Track if avatar is visible on screen to hide fixed particles when scrolled away
    useEffect(() => {
        if (!containerRef.current) return;
        const observer = new IntersectionObserver(([entry]) => {
            setIsVisible(entry.isIntersecting);
        }, { threshold: 0 });
        observer.observe(containerRef.current);
        return () => observer.disconnect();
    }, []);

    useEffect(() => {
        let timeout: ReturnType<typeof setTimeout>;
        if (active) {
            setIsRendered(true);
        } else {
            timeout = setTimeout(() => setIsRendered(false), 5500);
        }
        return () => clearTimeout(timeout);
    }, [active]);

    useEffect(() => {
        if (!isRendered) return;

        const handleMouseMove = (e: MouseEvent) => {
            if (!isThinkingRef.current) return;
            const canvas = canvasRef.current;
            if (!canvas) return;
            const rect = canvas.getBoundingClientRect();
            const mx = e.clientX - rect.left;
            const my = e.clientY - rect.top;
            const cx = canvas.width / 2;
            const cy = canvas.height / 2;
            const dist = Math.sqrt((mx - cx) ** 2 + (my - cy) ** 2);
            let intensity = 0;
            const magnetRadius = 400;
            if (dist < magnetRadius) intensity = Math.pow(1 - (dist / magnetRadius), 1.2);
            mousePosRef.current = { x: mx, y: my, active: true, distance: dist, intensity };
            if (ringRef.current) {
                if (intensity > 0) {
                    // ringRef rotation removed to let it spin continuously
                    ringRef.current.style.opacity = Math.min(1, 0.8 + intensity * 0.5).toString();
                } else {
                    ringRef.current.style.opacity = '0.8';
                }
            }
        };

        const handleMouseLeave = () => {
            if (!isThinkingRef.current) return;
            mousePosRef.current.active = false;
            mousePosRef.current.distance = 9999;
            mousePosRef.current.intensity = 0;
            if (ringRef.current) {
                ringRef.current.style.opacity = '0.8';
            }
        };

        window.addEventListener('mousemove', handleMouseMove);
        window.addEventListener('mouseout', handleMouseLeave);
        return () => {
            window.removeEventListener('mousemove', handleMouseMove);
            window.removeEventListener('mouseout', handleMouseLeave);
        };
    }, [isRendered]);

    useEffect(() => {
        if (!isRendered || !canvasRef.current) return;
        const canvas = canvasRef.current;
        const ctx = canvas.getContext('2d', { alpha: true, willReadFrequently: true })!;
        if (!ctx) return;

        let animationId: number;
        let internalFrameCount = 0;
        const cw = canvas.width;
        const ch = canvas.height;
        const cx = cw / 2;
        const cy = ch / 2;

        let lastTime = performance.now();
        let accumulator = 0;
        const TARGET_FPS = 30;
        const fixedDelta = 1000 / TARGET_FPS;

        const loop = (time: number) => {
            animationId = requestAnimationFrame(loop);
            
            // Calculate delta time robustly using DOMHighResTimeStamp from rAF
            if (!time) time = performance.now();
            let frameTime = time - lastTime;
            lastTime = time;

            // Cap frame time to prevent simulation explosion if tab is suspended
            if (frameTime > 100) frameTime = 100;
            accumulator += frameTime;

            // Update fixed canvas position to track the avatar regardless of scrolling
            if (canvasRef.current && containerRef.current) {
                const rect = containerRef.current.getBoundingClientRect();
                canvasRef.current.style.left = `${rect.left + rect.width / 2}px`;
                canvasRef.current.style.top = `${rect.top + rect.height / 2}px`;

                // If the avatar is sliding under the top navbar (usually ~64px tall), 
                // push the particles z-index behind the navbar. Otherwise, let them overlap freely.
                if (rect.top < 80) {
                    canvasRef.current.style.zIndex = "30";
                } else {
                    canvasRef.current.style.zIndex = "9998";
                }
            }

            const m = mousePosRef.current;
            const thinking = isThinkingRef.current;
            const hasInteraction = thinking && m.active && m.intensity > 0;
            const particles = particlesRef.current;

            let shouldRender = false;

            // Fixed-timestep simulation loop (guarantees exactly 60 physics updates per second regardless of monitor Hz)
            while (accumulator >= fixedDelta) {
                accumulator -= fixedDelta;
                internalFrameCount++;
                shouldRender = true;

                // --- PHYSICS TICK ---

                // Ambient orbital spawn
                if (thinking && internalFrameCount % 3 === 0) {
                    const angle = Math.random() * Math.PI * 2;
                    const cosAng = Math.cos(angle);
                    const sinAng = Math.sin(angle);
                    const orbitR = 28 + Math.random() * 4;
                    const speed = 0.6 + Math.random() * 0.3;
                    particles.push({
                        x: cx + cosAng * orbitR,
                        y: cy + sinAng * orbitR,
                        vx: -sinAng * speed,
                        vy: cosAng * speed,
                        life: 0.7 + Math.random() * 0.3,
                        size: Math.random() * 1.2 + 0.4,
                        color: Math.random() > 0.5 ? 0 : 1,
                        orbital: true
                    });
                }

                if (hasInteraction) {
                    const sysTime = Date.now() * 0.0025;
                    const infScale = 5;
                    const sinT = Math.sin(sysTime);
                    const cosT = Math.cos(sysTime);
                    const denom = 1 + sinT * sinT;
                    const localX = (infScale * cosT) / denom;
                    const localY = (infScale * sinT * cosT) / denom;
                    const angleToMouse = Math.atan2(m.y - cy, m.x - cx) + Math.PI / 2;
                    const cosA = Math.cos(angleToMouse);
                    const sinA = Math.sin(angleToMouse);
                    const targetX = m.x + (localX * cosA - localY * sinA);
                    const targetY = m.y + (localX * sinA + localY * cosA);

                    const spawnCount = Math.floor(m.intensity * 3) + 1;
                    for (let i = 0; i < spawnCount; i++) {
                        const angle = Math.random() * Math.PI * 2;
                        const cosAng = Math.cos(angle);
                        const sinAng = Math.sin(angle);
                        particles.push({
                            x: cx + cosAng * 26,
                            y: cy + sinAng * 26,
                            vx: cosAng * 1.5 + (Math.random() - 0.5),
                            vy: sinAng * 1.5 + (Math.random() - 0.5),
                            life: 1,
                            size: Math.random() * 1.8 + 0.6,
                            color: Math.random() > 0.6 ? 0 : (Math.random() > 0.5 ? 1 : 2),
                            orbital: false
                        });
                    }

                    let writeIdx = 0;
                    for (let i = 0; i < particles.length; i++) {
                        const p = particles[i];
                        const dx = targetX - p.x;
                        const dy = targetY - p.y;
                        const distSq = dx * dx + dy * dy;
                        const dist = Math.max(1, Math.sqrt(distSq));
                        const rx = dx / dist;
                        const ry = dy / dist;
                        const G = 8000 * m.intensity;
                        const softening = 12;
                        const baseMag = Math.min(G / (distSq + softening * softening), 5);
                        p.vx += (-ry) * baseMag * 0.15 + rx * baseMag * 0.8;
                        p.vy += rx * baseMag * 0.15 + ry * baseMag * 0.8;
                        p.vx += (Math.random() - 0.5) * 0.15;
                        p.vy += (Math.random() - 0.5) * 0.15;
                        p.vx *= 0.93;
                        p.vy *= 0.93;
                        p.x += p.vx;
                        p.y += p.vy;
                        p.life -= 0.008;
                        if (p.life > 0) particles[writeIdx++] = p;
                    }
                    particles.length = writeIdx;
                } else {
                    if (particles.length > 0 || thinking) {
                        let writeIdx = 0;
                        for (let i = 0; i < particles.length; i++) {
                            const p = particles[i];
                            if (p.orbital && thinking) {
                                const dx = cx - p.x;
                                const dy = cy - p.y;
                                const dist = Math.max(1, Math.sqrt(dx * dx + dy * dy));
                                const rx = dx / dist;
                                const ry = dy / dist;
                                const orbitSpeed = 0.08;
                                const radialCorrection = (dist - 30) * 0.01;
                                p.vx += (-ry) * orbitSpeed + rx * radialCorrection;
                                p.vy += rx * orbitSpeed + ry * radialCorrection;
                            }
                            p.vx += (Math.random() - 0.5) * 0.05;
                            p.vy += (Math.random() - 0.5) * 0.05;
                            p.vx *= 0.96;
                            p.vy *= 0.96;
                            p.x += p.vx;
                            p.y += p.vy;
                            p.life -= (p.orbital && thinking) ? 0.004 : 0.013;
                            if (p.life > 0) particles[writeIdx++] = p;
                        }
                        particles.length = writeIdx;
                    }
                }
            }

            if (shouldRender) {
                // --- RENDER TICK ---
                ctx.clearRect(0, 0, cw, ch);

                if (hasInteraction) {
                    ctx.fillStyle = '#ffffff';
                    ctx.globalAlpha = Math.max(0, Math.min(1, m.intensity * 0.8));
                    ctx.beginPath();
                    ctx.arc(m.x, m.y, 1.5, 0, Math.PI * 2);
                    ctx.fill();
                    ctx.globalAlpha = 1.0;
                }

                if (particles.length > 0) {
                    const hexColors = ['#93c5fd', '#60a5fa', '#ffffff'];
                    ctx.lineCap = 'round';
                    
                    const renderGroups: [any[], any[], any[]] = [[], [], []];
                    for (let i = 0; i < particles.length; i++) {
                        renderGroups[particles[i].color].push(particles[i]);
                    }

                    for (let c = 0; c < 3; c++) {
                        const group = renderGroups[c];
                        if (group.length === 0) continue;
                        ctx.strokeStyle = hexColors[c];
                        for (let j = 0; j < group.length; j++) {
                            const p = group[j];
                            ctx.globalAlpha = Math.max(0, Math.min(1, p.life));
                            ctx.lineWidth = p.size;
                            ctx.beginPath();
                            ctx.moveTo(p.x - p.vx * 1.5, p.y - p.vy * 1.5);
                            ctx.lineTo(p.x, p.y);
                            ctx.stroke();
                        }
                    }
                    ctx.globalAlpha = 1.0;
                }
            }
        };
        loop(performance.now());
        return () => cancelAnimationFrame(animationId);
    }, [isRendered]);

    return (
        <div ref={containerRef} className="flex-shrink-0 mt-1 relative z-0 w-12 h-12">
            {isRendered && createPortal(
                <canvas
                    ref={canvasRef}
                    width={1200}
                    height={1200}
                    className="pointer-events-none ease-out"
                    style={{ 
                        position: 'fixed', 
                        left: '50%', 
                        top: '50%', 
                        transform: 'translate(-50%, -50%)', 
                        zIndex: 9998, 
                        opacity: (active && isVisible) ? 1 : 0,
                        transition: isVisible ? 'opacity 5000ms ease-out' : 'opacity 150ms ease-out'
                    }}
                />,
                document.body
            )}
            {isRendered && (
                <div className={`absolute -inset-[6px] transition-opacity duration-[5000ms] ease-out pointer-events-none ${active ? 'opacity-100' : 'opacity-0'}`} style={{ zIndex: -1 }}>

                    <div
                        ref={ringRef}
                        className="absolute -inset-[2px] rounded-full animate-spin pointer-events-none transition-opacity duration-200"
                        style={{
                            animationDuration: '2.5s',
                            backgroundImage: 'conic-gradient(from 0deg, transparent 0 280deg, rgba(59,130,246,0.1) 310deg, rgba(59,130,246,0.6) 340deg, rgba(59,130,246,1) 360deg)',
                            WebkitMaskImage: 'radial-gradient(closest-side, transparent calc(100% - 1.5px), black calc(100% - 1px))',
                            maskImage: 'radial-gradient(closest-side, transparent calc(100% - 1.5px), black calc(100% - 1px))',
                            opacity: '0.8',
                            zIndex: 10
                        }}
                    >
                        {/* The leading point to make it pop like a bright dot */}
                        <div className="absolute top-0 left-1/2 w-1.5 h-1.5 bg-blue-400 rounded-full" style={{ transform: 'translate(-50%, -1px)', boxShadow: '0 0 4px 1px rgba(59,130,246,0.8)' }} />
                    </div>
                    <div className="absolute -inset-1 rounded-full bg-blue-400/5 blur-md animate-pulse pointer-events-none z-0" style={{ animationDuration: '3s' }} />
                </div>
            )}
            <div className={`w-12 h-12 rounded-full flex items-center justify-center shadow-sm relative bg-white dark:bg-slate-800 border p-[2px] overflow-hidden transition-colors duration-[5000ms] ease-out ${active ? 'border-blue-400/40 dark:border-blue-500/30' : 'border-slate-200 dark:border-slate-700'} z-[9999]`}>
                <PathRAGLogo className="w-full h-full scale-[1.6] translate-x-[2px] -translate-y-[2px] relative z-[9999]" animate={isThinking} />
            </div>
        </div>
    );
};


interface SessionTurnProps {
    userMessage: string;
    parts: PartData[];
    isThinking: boolean;
    modelName?: string;
    onCitationClick?: (filename: string, page: string | number, chatId: string, index: number | string, lines?: string, instanceId?: string, chatQuery?: string, retrievalMeta?: any) => void;
    sources?: any[];
    chatId?: string;
    retrievalMeta?: any;
    isAgentMode?: boolean;
    rawThinkingSteps?: ThinkingStep[];
    onOpenTrace?: (chatId: string) => void;
}

const SessionTurn: React.FC<SessionTurnProps> = ({
    userMessage,
    parts,
    isThinking,
    modelName,
    onCitationClick,
    sources,
    chatId,
    retrievalMeta,
    isAgentMode,
    rawThinkingSteps,
    onOpenTrace
}) => {
    // Filter parts into "Steps" (Reasoning/Tools) and "Response" (Final Text)
    const steps = parts.filter(p => p.type === 'tool' || p.type === 'reasoning');
    const responseParts = parts.filter(p => p.type === 'text');

    const hasSteps = rawThinkingSteps && rawThinkingSteps.length > 0;

    // Convert only the relationables and hide internal metadata from the orchestrator
    const filteredSteps = steps.filter(s => {
        if (s.toolName === 'llm_call') return false;
        if (s.id === 'agent_done') return false;
        if (s.toolName === 'merge_worker_summaries') return false;
        if (s.id?.startsWith('l2_merge_')) return false;
        if (s.id?.startsWith('agent_iter_')) return false;
        if (s.id?.startsWith('agent_boot')) return false;
        return true;
    });

    // Convert steps to PartData for AgentMessagePart
    const partsArray: AgentMessagePartData[] = filteredSteps.map(s => {
        const state: ToolState = {
            status: s.toolStatus === 'running' ? 'running' :
                s.toolStatus === 'error' ? 'error' :
                    s.toolStatus === 'completed' ? 'completed' : 'pending',
            input: s.toolArgs,
            output: s.toolOutput,
            error: s.toolStatus === 'error' ? s.content || 'Error occurred' : undefined
        };

        return {
            id: s.id,
            type: s.type === 'reasoning' ? 'reasoning' : 'tool',
            text: s.content, // For reasoning
            tool: s.toolName,
            state: s.type === 'tool' ? state : undefined
        };
    });

    const hasStepsData = steps.length > 0;

    // Auto-expand if thinking or if only steps exist (no final response yet)
    const [isExpanded, setIsExpanded] = useState(false);
    const scrollRef = useRef<HTMLDivElement>(null);

    useEffect(() => {
        if (isThinking) {
            setIsExpanded(true);
        }
    }, [isThinking]);

    const hasErrorStep = filteredSteps.some(step => step.toolStatus === 'error');
    const hasRunningStep = filteredSteps.some(step => step.toolStatus === 'running');

    useEffect(() => {
        if (isExpanded && scrollRef.current) {
            scrollRef.current.scrollTo({
                top: scrollRef.current.scrollHeight,
                behavior: 'smooth'
            });
        }
    }, [partsArray.length, isExpanded, hasRunningStep]);

    return (
        <div className="flex flex-col w-full mb-8 gap-6">

            {/* 1. User Message (Right Aligned Bubble) */}
            {userMessage && (
                <div className="flex justify-end w-full px-4">
                    <div className="flex flex-row-reverse items-end gap-2 max-w-[85%] sm:max-w-[75%]">
                        {/* User Avatar (Optional - maybe hidden for cleaner look, but kept for consistency if needed) */}
                        <div className="flex-shrink-0 mb-1 hidden sm:block">
                            <div className="w-8 h-8 rounded-full bg-slate-200 dark:bg-slate-700 flex items-center justify-center text-slate-500 dark:text-slate-400">
                                <User className="w-5 h-5" />
                            </div>
                        </div>

                        {/* Message Bubble */}
                        <div className="bg-blue-600 dark:bg-blue-600 text-white rounded-2xl rounded-tr-sm px-4 py-3 shadow-sm">
                            <div className="text-base leading-relaxed whitespace-pre-wrap">
                                {userMessage}
                            </div>
                        </div>
                    </div>
                </div>
            )}

            {/* 2. Assistant Response (Left Aligned Bubble) */}
            <div className="flex justify-start w-full px-4">
                <div className="flex items-start gap-3 max-w-full sm:max-w-[90%]">
                    {/* Bot Avatar — visible on desktop only */}
                    <div className="hidden sm:block">
                        <BlackHoleAvatar isThinking={isThinking} />
                    </div>
                    {/* Content Column */}
                    <div className="flex-1 min-w-0 space-y-2">

                        {/* Model Name & Tooltip */}
                        <div className="flex items-center gap-2 mb-1">
                            {modelName && (
                                <div className="text-[10px] font-mono text-slate-400 ml-1">
                                    {modelName}
                                </div>
                            )}
                        </div>

                        {/* Logic branching: Agent mode VS Standard RAG */}
                        {isAgentMode ? (
                            /* Collapsible "Process of Reasoning" Section for Agent mode */
                            (hasStepsData || isThinking) && (
                                <div className={`mb-3 rounded-xl border transition-all duration-200 overflow-hidden ${
                                    isThinking
                                        ? 'border-blue-200/70 dark:border-blue-800/40 bg-blue-50/40 dark:bg-blue-950/10 shadow-sm '
                                        : hasErrorStep
                                            ? 'border-red-200 dark:border-red-800/30 bg-red-50/30 dark:bg-red-900/10'
                                            : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800/60'
                                }`}>
                                    {/* Accordion Header — inside unified container */}
                                    <button
                                        onClick={() => setIsExpanded(!isExpanded)}
                                        className={`
                                            w-full flex items-center gap-3 px-3 py-2.5 text-[12px] font-medium
                                            transition-colors duration-200 cursor-pointer select-none
                                            ${isThinking
                                                ? 'text-blue-700 dark:text-blue-300'
                                                : hasErrorStep
                                                    ? 'text-red-600 dark:text-red-400'
                                                    : 'text-slate-500 dark:text-slate-400 hover:text-slate-600 dark:hover:text-slate-300'
                                            }
                                        `}
                                    >
                                        <span className={`flex h-6 w-6 items-center justify-center rounded-lg ${
                                            isThinking
                                                ? 'bg-blue-100 text-blue-600 dark:bg-blue-900/30 dark:text-blue-300'
                                                : hasErrorStep
                                                    ? 'bg-red-100 text-red-600 dark:bg-red-900/30 dark:text-red-300'
                                                    : 'bg-slate-100 text-slate-500 dark:bg-slate-700/60 dark:text-slate-300'
                                        }`}>
                                            <Brain className="h-3.5 w-3.5" />
                                        </span>

                                        <span className="text-[12px] font-semibold">
                                            {isThinking ? 'Reasoning' : hasErrorStep ? 'Reason for interruption' : 'Reason'}
                                        </span>

                                        {filteredSteps.length > 0 && (
                                            <span className={`text-[10px] font-semibold px-1.5 py-0.5 rounded-full ${isThinking ? 'bg-blue-100 dark:bg-blue-800/30 text-blue-500' : 'bg-slate-100 dark:bg-slate-700 text-slate-400'}`}>
                                                {filteredSteps.length}
                                            </span>
                                        )}

                                        <ChevronDown className={`w-3 h-3 ml-auto transition-transform duration-200 ${isExpanded ? 'rotate-180' : ''}`} />
                                    </button>

                                    {/* Collapsible Content — inside same container */}
                                    <div
                                        ref={scrollRef}
                                        className={`reasoning-scroll-panel transition-all duration-300 ease-out origin-top overflow-y-auto scroll-smooth ${isExpanded
                                            ? 'max-h-[420px] opacity-100 border-t border-slate-200/60 dark:border-slate-700/40 px-3 pb-3 pt-2'
                                            : 'max-h-0 opacity-0 overflow-hidden'
                                        }`}
                                    >
                                        <div className="flex flex-col w-full">
                                            {partsArray.map((part, idx) => (
                                                <AgentMessagePart
                                                    key={part.id || idx}
                                                    part={part}
                                                    isLast={idx === partsArray.length - 1}
                                                    isSessionThinking={isThinking}
                                                />
                                            ))}
                                        </div>
                                    </div>
                                </div>
                            )
                        ) : (
                            /* Standard PathRAG Thinking Steps */
                            rawThinkingSteps && (rawThinkingSteps.length > 0 || isThinking) && (
                                <ThinkingSteps steps={rawThinkingSteps} isThinking={isThinking} />
                            )
                        )}

                        {/* Final Response (Text Parts) - The Bubble */}
                        {responseParts.length > 0 && (
                            <div className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl px-5 py-4 shadow-sm text-slate-800 dark:text-slate-200 relative group overflow-hidden">
                                {/* Controls & Meters */}
                                {(isThinking || retrievalMeta || (hasSteps && chatId)) && (
                                    <div className="absolute top-2 right-2 flex items-center gap-2 opacity-30 hover:opacity-100 transition-opacity duration-200 z-10">
                                        <TokenSpeedCounter 
                                            content={responseParts.map(p => p.content || '').join('')} 
                                            isGenerating={isThinking} 
                                        />
                                        
                                        {retrievalMeta && (
                                            <RetrievalInfoTooltip retrievalMeta={retrievalMeta} message={responseParts.map(p => p.content || '').join('\n')} />
                                        )}
                                    </div>
                                )}
                                <div className="space-y-4 w-full">
                                    {responseParts.map((part) => (
                                        <MessagePart
                                            key={part.id}
                                            part={part}
                                            onCitationClick={(f, p, c, i, l, id) => onCitationClick?.(f, p, c, i, l, id, userMessage, retrievalMeta)}
                                            sources={sources}
                                            chatId={chatId}
                                        />
                                    ))}
                                </div>
                            </div>
                        )}

                        {/* If response is empty but thinking, show a loader or placeholder inside a bubble? 
                            OR just let the reasoning be visible. 
                            If not thinking and no response parts (e.g. only tool output in reasoning), we might want to show something.
                        */}
                    </div>
                </div>
            </div>

        </div >
    );
};

export default SessionTurn;
