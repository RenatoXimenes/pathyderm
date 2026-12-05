import React, { useRef, useEffect, useState } from 'react';
import { LucideIcon, ChevronRight } from 'lucide-react';

interface ConfigCardProps {
    title: string;
    subtitle: string;
    icon: LucideIcon;
    isOpen: boolean;
    onToggle: () => void;
    children: React.ReactNode;
    statusBadge?: React.ReactNode;
}

export const ConfigCard: React.FC<ConfigCardProps> = ({
    title,
    subtitle,
    icon: Icon,
    isOpen,
    onToggle,
    children,
    statusBadge,
}) => {
    const contentRef = useRef<HTMLDivElement>(null);
    const [height, setHeight] = useState(0);

    useEffect(() => {
        if (contentRef.current) {
            setHeight(contentRef.current.scrollHeight);
        }
    }, [isOpen, children]);

    return (
        <div className={`rounded-xl border transition-all duration-200 ${
            isOpen
                ? 'border-blue-200 dark:border-blue-800 bg-white dark:bg-slate-800 shadow-sm'
                : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:shadow-md hover:border-slate-300 dark:hover:border-slate-600'
        }`}>
            {/* Header — always visible */}
            <button
                type="button"
                onClick={onToggle}
                className="w-full flex items-center gap-4 p-5 text-left cursor-pointer group"
            >
                <div className={`w-10 h-10 rounded-lg flex items-center justify-center shrink-0 transition-colors ${
                    isOpen
                        ? 'bg-blue-50 dark:bg-blue-900/20'
                        : 'bg-slate-100 dark:bg-slate-700 group-hover:bg-blue-50 dark:group-hover:bg-blue-900/20'
                }`}>
                    <Icon className={`w-5 h-5 transition-colors ${
                        isOpen
                            ? 'text-blue-500'
                            : 'text-slate-500 group-hover:text-blue-500'
                    }`} />
                </div>
                <div className="flex-1 min-w-0">
                    <h3 className="font-semibold text-slate-800 dark:text-slate-100 text-sm">{title}</h3>
                    <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">{subtitle}</p>
                </div>
                {statusBadge && <div className="shrink-0">{statusBadge}</div>}
                <ChevronRight className={`w-4 h-4 text-slate-300 dark:text-slate-600 transition-transform duration-200 shrink-0 ${
                    isOpen ? 'rotate-90' : ''
                }`} />
            </button>

            {/* Expandable content */}
            <div
                className="overflow-hidden transition-[max-height] duration-300 ease-in-out"
                style={{ maxHeight: isOpen ? `${height}px` : '0px' }}
            >
                <div ref={contentRef} className="px-5 pb-5 pt-1 border-t border-slate-100 dark:border-slate-700/50">
                    {children}
                </div>
            </div>
        </div>
    );
};
