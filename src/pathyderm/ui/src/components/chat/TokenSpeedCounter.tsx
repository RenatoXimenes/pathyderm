import React, { useState, useEffect, useRef } from 'react';
import { Zap } from 'lucide-react';

interface TokenSpeedCounterProps {
    content: string;
    isGenerating: boolean;
}

const TokenSpeedCounter: React.FC<TokenSpeedCounterProps> = ({ content, isGenerating }) => {
    const [speed, setSpeed] = useState<number>(0);
    const contentRef = useRef(content);
    const historyRef = useRef<{time: number, chars: number}[]>([]);

    useEffect(() => {
        contentRef.current = content;
    }, [content]);

    useEffect(() => {
        if (!isGenerating) {
            setSpeed(0);
            return;
        }

        // Initial snapshot
        if (historyRef.current.length === 0) {
           historyRef.current = [{ time: performance.now(), chars: contentRef.current.length }];
        }

        const interval = setInterval(() => {
            const now = performance.now();
            const currentChars = contentRef.current.length;
            
            historyRef.current.push({ time: now, chars: currentChars });
            
            // Keep window of the last 1.5 seconds for snappier reaction
            historyRef.current = historyRef.current.filter(entry => entry.time > now - 1500);
            
            if (historyRef.current.length >= 2) {
                const oldest = historyRef.current[0];
                const deltaChars = currentChars - oldest.chars;
                const deltaSec = (now - oldest.time) / 1000;
                
                if (deltaSec > 0) {
                    // Estimate tokens: 1 token = ~4 characters
                    const instSpeed = (deltaChars / 4) / deltaSec;
                    setSpeed(instSpeed > 0 ? instSpeed : 0);
                }
            } else {
                 setSpeed(0);
            }
        }, 200);

        return () => {
            clearInterval(interval);
        };
    }, [isGenerating]);

    if (!isGenerating) return null;

    return (
        <div 
            className="flex items-center gap-1.5 text-[10px] font-mono text-slate-500 dark:text-slate-400 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700/60 shadow-sm px-2 py-[3px] rounded-md backdrop-blur-sm transition-opacity duration-300 pointer-events-none select-none"
            title="Instant generation speed (Tokens estimated per second)"
        >
            <Zap className={`w-[14px] h-[14px] text-amber-500 transition-all duration-300 ${speed > 0 ? 'fill-amber-500/20' : ''}`} />
            <span className="w-[45px] text-right">{speed.toFixed(1)}</span>
            <span className="opacity-60 text-[9px] -ml-0.5">tk/s</span>
        </div>
    );
};

export default TokenSpeedCounter;
