import React, { useState, useRef, useEffect } from 'react';
import { Info, X } from 'lucide-react';
import { createPortal } from 'react-dom';

interface HelpTooltipProps {
    content: string;
}

const HelpTooltip: React.FC<HelpTooltipProps> = ({ content }) => {
    const [isOpen, setIsOpen] = useState(false);
    const [position, setPosition] = useState({ top: 0, left: 0 });
    const triggerRef = useRef<HTMLButtonElement>(null);
    const popoverRef = useRef<HTMLDivElement>(null);

    useEffect(() => {
        if (isOpen && triggerRef.current) {
            const rect = triggerRef.current.getBoundingClientRect();
            const popoverWidth = 288; // W-72 is 18rem = 288px

            // Horizontally center the tooltip under the icon
            let calcLeft = rect.left + (rect.width / 2) - (popoverWidth / 2);

            // Ensure that you do not cross the edges of the screen horizontally
            calcLeft = Math.max(16, Math.min(calcLeft, window.innerWidth - popoverWidth - 16));

            setPosition({
                top: rect.bottom + 8, // element bottom (fixed position does not require scrollY)
                left: calcLeft
            });
        }
    }, [isOpen]);

    useEffect(() => {
        if (!isOpen) return;
        const handleClickOutside = (e: MouseEvent) => {
            if (
                triggerRef.current && !triggerRef.current.contains(e.target as Node) &&
                popoverRef.current && !popoverRef.current.contains(e.target as Node)
            ) {
                setIsOpen(false);
            }
        };
        document.addEventListener('mousedown', handleClickOutside);
        return () => document.removeEventListener('mousedown', handleClickOutside);
    }, [isOpen]);

    return (
        <>
            <button
                type="button"
                ref={triggerRef}
                onClick={(e) => {
                    e.preventDefault();
                    e.stopPropagation();

                    if (!isOpen && triggerRef.current) {
                        const rect = triggerRef.current.getBoundingClientRect();
                        const popoverWidth = 288;
                        let calcLeft = rect.left + (rect.width / 2) - (popoverWidth / 2);
                        calcLeft = Math.max(16, Math.min(calcLeft, window.innerWidth - popoverWidth - 16));
                        setPosition({
                            top: rect.bottom + 8,
                            left: calcLeft
                        });
                    }

                    setIsOpen(!isOpen);
                }}
                className="p-0.5 text-slate-400 hover:text-blue-500 transition-colors focus:outline-none"
                title="Click for more information"
            >
                <Info className="w-3.5 h-3.5" />
            </button>

            {isOpen && createPortal(
                <div
                    ref={popoverRef}
                    className="fixed z-[9999] bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-xl rounded-lg p-3 text-xs w-72 animate-in fade-in zoom-in-95 duration-100 dark:text-slate-300 text-slate-700"
                    style={{
                        top: position.top,
                        left: position.left,
                    }}
                    onClick={(e) => e.stopPropagation()}
                >
                    <div className="flex justify-between items-start mb-2">
                        <span className="font-semibold uppercase tracking-wider text-[10px] text-slate-400">Information</span>
                        <button type="button" onClick={() => setIsOpen(false)} className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200">
                            <X className="w-3.5 h-3.5" />
                        </button>
                    </div>
                    <div className="leading-relaxed whitespace-pre-wrap">
                        {content}
                    </div>
                </div>,
                document.body
            )}
        </>
    );
};

export default HelpTooltip;
