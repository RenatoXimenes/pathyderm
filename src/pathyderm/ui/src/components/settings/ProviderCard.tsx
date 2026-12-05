
import React from 'react';
import { LucideIcon, Check, AlertCircle, Key } from 'lucide-react';

interface ProviderCardProps {
    title: string;
    icon?: LucideIcon;
    children?: React.ReactNode;
    className?: string;
    onClick?: () => void;
    status?: 'connected' | 'key-only' | 'disconnected';
    modelCount?: number;
}

export const ProviderCard: React.FC<ProviderCardProps> = ({
    title,
    icon: Icon,
    children,
    className,
    onClick,
    status,
    modelCount,
}) => {
    // Compact clickable card mode (no children)
    if (onClick && !children) {
        return (
            <button
                type="button"
                onClick={onClick}
                className={`w-full bg-white dark:bg-slate-800 p-5 rounded-xl border border-slate-200 dark:border-slate-700 flex items-center gap-4 text-left hover:shadow-md hover:border-slate-300 dark:hover:border-slate-600 transition-all duration-200 cursor-pointer group active:scale-[0.98] ${className || ''}`}
            >
                <div className="w-10 h-10 rounded-lg bg-slate-100 dark:bg-slate-700 flex items-center justify-center shrink-0 group-hover:bg-blue-50 dark:group-hover:bg-blue-900/20 transition-colors">
                    {Icon && <Icon className="w-5 h-5 text-slate-500 group-hover:text-blue-500 transition-colors" />}
                </div>
                <div className="flex-1 min-w-0">
                    <h3 className="font-semibold text-slate-800 dark:text-slate-100 text-sm">{title}</h3>
                    <div className="flex items-center gap-2 mt-1">
                        {status === 'connected' && (
                            <span className="flex items-center gap-1 text-xs text-green-600 dark:text-green-400">
                                <Check className="w-3 h-3" /> Connected
                            </span>
                        )}
                        {status === 'key-only' && (
                            <span className="flex items-center gap-1 text-xs text-amber-600 dark:text-amber-400">
                                <Key className="w-3 h-3" /> API Key
                            </span>
                        )}
                        {status === 'disconnected' && (
                            <span className="flex items-center gap-1 text-xs text-slate-400 dark:text-slate-500">
                                <AlertCircle className="w-3 h-3" /> Not configured
                            </span>
                        )}
                        {modelCount !== undefined && modelCount > 0 && (
                            <span className="text-xs text-slate-400 dark:text-slate-500">
                                · {modelCount} Model{modelCount !== 1 ? 's' : ''}
                            </span>
                        )}
                    </div>
                </div>
                <svg className="w-4 h-4 text-slate-300 dark:text-slate-600 group-hover:text-slate-400 dark:group-hover:text-slate-500 transition-colors shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
                </svg>
            </button>
        );
    }

    // Legacy expanded card mode (with children)
    const cardClass = 'w-full bg-white p-6 rounded-lg shadow-sm border border-slate-200 dark:bg-slate-800 dark:border-slate-700 flex flex-col';
    return (
        <div className={`${cardClass} h-full ${className || ''}`}>
            <div className="flex items-center gap-2 mb-4 shrink-0">
                {Icon && <Icon className="w-5 h-5 text-slate-500" />}
                <h3 className=" font-semibold text-slate-800 dark:text-slate-100">{title}</h3>
            </div>
            <div className="space-y-4 flex flex-col flex-1">
                {children}
            </div>
        </div>
    );
};
