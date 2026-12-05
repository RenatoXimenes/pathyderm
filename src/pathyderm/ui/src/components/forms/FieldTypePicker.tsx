import React from 'react';
import { Type, AlignLeft, Calendar, List, CircleDot, CheckSquare, UploadCloud, Database, Heading, MousePointer2, ListOrdered } from 'lucide-react';

interface FieldTypePickerProps {
    onSelect: (type: string) => void;
}

const FIELD_TYPES = [
    { type: 'text', label: 'Short Text', icon: Type, color: 'text-blue-500', bg: 'bg-blue-50 dark:bg-blue-900/20', border: 'border-blue-200 dark:border-blue-800' },
    { type: 'textarea', label: 'Long Text', icon: AlignLeft, color: 'text-indigo-500', bg: 'bg-indigo-50 dark:bg-indigo-900/20', border: 'border-indigo-200 dark:border-indigo-800' },
    { type: 'date', label: 'Date', icon: Calendar, color: 'text-emerald-500', bg: 'bg-emerald-50 dark:bg-emerald-900/20', border: 'border-emerald-200 dark:border-emerald-800' },
    { type: 'select', label: 'Single Selection (Dropdown)', icon: List, color: 'text-amber-500', bg: 'bg-amber-50 dark:bg-amber-900/20', border: 'border-amber-200 dark:border-amber-800' },
    { type: 'radio', label: 'Unique Selection (Radio)', icon: CircleDot, color: 'text-orange-500', bg: 'bg-orange-50 dark:bg-orange-900/20', border: 'border-orange-200 dark:border-orange-800' },
    { type: 'checkbox', label: 'Multiple Choice', icon: CheckSquare, color: 'text-rose-500', bg: 'bg-rose-50 dark:bg-rose-900/20', border: 'border-rose-200 dark:border-rose-800' },
    { type: 'file', label: 'File Upload', icon: UploadCloud, color: 'text-cyan-500', bg: 'bg-cyan-50 dark:bg-cyan-900/20', border: 'border-cyan-200 dark:border-cyan-800' },
    { type: 'dynamic_list', label: 'Numbered Boxes', icon: ListOrdered, color: 'text-pink-500', bg: 'bg-pink-50 dark:bg-pink-900/20', border: 'border-pink-200 dark:border-pink-800' },
    { type: 'entity_list', label: 'Dynamic List', icon: Database, color: 'text-violet-500', bg: 'bg-violet-50 dark:bg-violet-900/20', border: 'border-violet-200 dark:border-violet-800' },
    { type: 'section', label: 'Divisor / Title', icon: Heading, color: 'text-slate-600 dark:text-slate-400', bg: 'bg-slate-100 dark:bg-slate-800', border: 'border-slate-200 dark:border-slate-700' }
];

export const FieldTypePicker: React.FC<FieldTypePickerProps> = ({ onSelect }) => {
    return (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-3 gap-3 w-full max-w-3xl mx-auto p-2">
            {FIELD_TYPES.map(t => (
                <button
                    key={t.type}
                    onClick={() => onSelect(t.type)}
                    className="group relative flex flex-col items-center justify-center h-32 p-4 bg-white dark:bg-slate-800 border-2 border-slate-100 dark:border-slate-700 rounded-xl overflow-hidden transition-all duration-300 hover:border-blue-400 hover:shadow-md "
                >
                    {/* Default State (Icon + Label) */}
                    <div className="flex flex-col items-center justify-center space-y-2 transition-all duration-300 group-hover:opacity-0 ">
                        <div className={`p-2 rounded-lg ${t.bg} ${t.color}`}>
                            <t.icon className="w-6 h-6" />
                        </div>
                        <span className="text-xs font-semibold text-slate-700 dark:text-slate-300 text-center leading-tight">
                            {t.label}
                        </span>
                    </div>

                    {/* Hover Animation Container */}
                    <div className="absolute inset-0 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity duration-300 pointer-events-none translate-y-4 group-hover:translate-y-0">
                        <FieldAnimation type={t.type} colorClass={t.color} />
                    </div>
                </button>
            ))}
        </div>
    );
};

/* --- The Animations for each field type --- */

const FieldAnimation = ({ type, colorClass }: { type: string; colorClass: string }) => {
    switch (type) {
        case 'text':
            return (
                <div className="flex flex-col gap-2 w-24">
                    <div className="h-2 w-10 bg-slate-300 dark:bg-slate-600 rounded"></div>
                    <div className="h-6 w-full border border-slate-200 dark:border-slate-600 rounded flex items-center px-2 bg-slate-50 dark:bg-slate-700">
                        <div className="h-3 bg-blue-400 dark:bg-blue-500 rounded animate-[pulse_1s_ease-in-out_infinite] w-1.5 line-clamp-1"></div>
                        <div className="h-2 bg-slate-400 dark:bg-slate-400 rounded animate-[typing_1.5s_ease-out_infinite] ml-1"></div>
                    </div>
                </div>
            );
        case 'textarea':
            return (
                <div className="flex flex-col gap-2 w-24">
                    <div className="h-2 w-14 bg-slate-300 dark:bg-slate-600 rounded"></div>
                    <div className="h-10 w-full border border-slate-200 dark:border-slate-600 rounded p-1.5 flex flex-col gap-1 bg-slate-50 dark:bg-slate-700">
                        <div className="h-1.5 bg-indigo-300 dark:bg-indigo-500 rounded w-full animate-[fade_1.5s_ease-in-out_infinite]"></div>
                        <div className="h-1.5 bg-indigo-300 dark:bg-indigo-500 rounded w-4/5 animate-[fade_1.5s_ease-in-out_infinite_200ms]"></div>
                        <div className="h-1.5 bg-indigo-300 dark:bg-indigo-500 rounded w-3/5 animate-[fade_1.5s_ease-in-out_infinite_400ms]"></div>
                    </div>
                </div>
            );
        case 'date':
            return (
                <div className="relative w-16 h-16 border-2 border-slate-200 dark:border-slate-600 rounded-lg flex flex-col overflow-hidden bg-white dark:bg-slate-800">
                    <div className="h-4 bg-emerald-500 w-full"></div>
                    <div className="flex-1 flex items-center justify-center">
                        <span className="text-xl font-semibold font-mono text-slate-700 dark:text-slate-200 animate-[bounce_2s_infinite]">15</span>
                    </div>
                </div>
            );
        case 'select':
            return (
                <div className="relative w-28 flex flex-col items-center">
                    <div className="h-6 w-full border border-slate-200 dark:border-slate-600 rounded flex items-center justify-between px-2 bg-white dark:bg-slate-800 relative z-10">
                        <div className="h-1.5 bg-slate-300 dark:bg-slate-600 w-10"></div>
                        <div className="w-2 h-2 border-b border-r border-slate-300 rotate-45 mb-1"></div>
                    </div>
                    {/* Dropdown list appearing */}
                    <div className="absolute top-5 left-0 w-full bg-white dark:bg-slate-700 border border-slate-200 outline outline-1 outline-black/5 dark:border-slate-600 rounded rounded-t-none shadow-lg flex flex-col animate-[slidedown_2s_infinite]">
                        <div className="h-5 px-2 flex items-center"><div className="h-1.5 bg-slate-300 dark:bg-slate-500 w-12"></div></div>
                        <div className="h-5 px-2 flex items-center bg-amber-100 dark:bg-amber-900/40 relative">
                            <div className="h-1.5 bg-amber-500 w-14"></div>
                        </div>
                        <div className="h-5 px-2 flex items-center"><div className="h-1.5 bg-slate-300 dark:bg-slate-500 w-10"></div></div>
                    </div>
                    {/* Mouse pointer */}
                    <MousePointer2 className="w-4 h-4 text-black dark:text-white absolute z-20 animate-[mouse_2s_infinite]" style={{ filter: '(1px 1px 2px rgba(0,0,0,0.5))' }} />
                </div>
            );
        case 'radio':
            return (
                <div className="flex flex-col gap-2 w-20">
                    {[1, 2, 3].map((i) => (
                        <div key={i} className="flex items-center gap-2">
                            <div className="w-3 h-3 rounded-full border border-slate-300 dark:border-slate-500 flex items-center justify-center">
                                {i === 2 && <div className="w-1.5 h-1.5 bg-orange-500 rounded-full animate-[pop_1.5s_infinite]"></div>}
                            </div>
                            <div className="h-1.5 bg-slate-300 dark:bg-slate-600 w-10 rounded"></div>
                        </div>
                    ))}
                </div>
            );
        case 'checkbox':
            return (
                <div className="flex flex-col gap-2 w-20">
                    {[1, 2, 3].map((i) => (
                        <div key={i} className="flex items-center gap-2">
                            <div className={`w-3 h-3 rounded border ${i !== 2 ? 'bg-rose-500 border-rose-500 animate-[pop_1.5s_infinite]' : 'border-slate-300 dark:border-slate-500'} flex items-center justify-center`}>
                                {i !== 2 && <svg className="w-2 h-2 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}><path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" /></svg>}
                            </div>
                            <div className="h-1.5 bg-slate-300 dark:bg-slate-600 w-10 rounded"></div>
                        </div>
                    ))}
                </div>
            );
        case 'file':
            return (
                <div className="flex flex-col items-center justify-center w-full h-full p-2 relative">
                    <div className="w-16 h-12 border-2 border-dashed border-cyan-400 dark:border-cyan-600 rounded-xl flex items-center justify-center bg-cyan-50 dark:bg-cyan-900/20">
                        <UploadCloud className="w-6 h-6 text-cyan-500" />
                    </div>
                    <div className="absolute bottom-2 flex flex-col items-center animate-[upload_2s_infinite]">
                        <div className="w-6 h-8 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-600 rounded shadow-sm flex flex-col px-1 py-1.5 gap-1">
                            <div className="h-0.5 bg-cyan-400 w-3"></div>
                            <div className="h-0.5 bg-slate-300 w-4"></div>
                            <div className="h-0.5 bg-slate-300 w-2"></div>
                        </div>
                    </div>
                </div>
            );
        case 'dynamic_list':
            return (
                <div className="flex flex-col gap-2 w-28">
                    {[1, 2].map((i) => (
                        <div key={i} className="flex items-center gap-2">
                            <span className="text-xs font-semibold text-pink-500 font-mono">{i}.</span>
                            <div className="h-6 w-full border border-pink-200 dark:border-pink-800/50 rounded flex items-center px-1.5 bg-white dark:bg-slate-800 relative overflow-hidden">
                                {i === 2 && <div className="h-full bg-pink-100 dark:bg-pink-900/30 w-0 animate-[fillwidth_2s_infinite]"></div>}
                                <div className="h-1.5 bg-slate-300 dark:bg-slate-600 w-8 rounded absolute left-2"></div>
                            </div>
                        </div>
                    ))}
                    <div className="flex items-center gap-1.5 mt-0.5 animate-[pulse_2s_infinite] opacity-50">
                        <div className="w-3 h-3 rounded-full bg-pink-200 dark:bg-pink-800 flex items-center justify-center">
                            <div className="w-1.5 h-[1px] bg-pink-500"></div>
                            <div className="w-[1px] h-1.5 bg-pink-500 absolute"></div>
                        </div>
                        <div className="h-1.5 bg-pink-200 dark:bg-pink-800/50 w-12 rounded"></div>
                    </div>
                </div>
            );
        case 'entity_list':
            return (
                <div className="w-24 border border-violet-200 dark:border-violet-800 rounded bg-white dark:bg-slate-800 overflow-hidden shadow-sm flex flex-col relative">
                    <div className="h-4 bg-violet-100 dark:bg-violet-900/50 border-b border-violet-200 dark:border-violet-800 flex items-center px-1 gap-1">
                        <div className="h-1 bg-violet-300 w-4 rounded"></div>
                        <div className="h-1 bg-violet-300 w-6 rounded"></div>
                    </div>
                    <div className="h-4 border-b border-slate-100 dark:border-slate-700 flex items-center px-1 gap-1">
                        <div className="h-1 bg-slate-300 w-4 rounded"></div>
                        <div className="h-1 bg-slate-300 w-8 rounded"></div>
                    </div>
                    {/* Animating Row */}
                    <div className="h-4 border-b border-slate-100 dark:border-slate-700 flex items-center px-1 gap-1 bg-violet-50 dark:bg-violet-900/20 animate-[slidein_2s_infinite]">
                        <div className="h-1 bg-slate-300 w-5 rounded"></div>
                        <div className="h-1 bg-slate-300 w-7 rounded"></div>
                    </div>
                </div>
            );
        case 'section':
            return (
                <div className="flex flex-col w-24 relative overflow-hidden h-12 justify-center gap-1.5">
                    <div className="h-3 w-16 bg-slate-800 dark:bg-slate-200 rounded animate-[fade_2s_infinite]"></div>
                    <div className="h-1 w-24 bg-slate-200 dark:bg-slate-700 rounded-full">
                        <div className="h-full bg-slate-400 dark:bg-slate-500 w-0 animate-[fillwidth_2s_infinite]"></div>
                    </div>
                </div>
            );
        default:
            return null;
    }
};
