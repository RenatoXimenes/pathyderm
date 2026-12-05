import React from 'react';
import { Menu, Folder, ChevronDown, Check, RefreshCw, Settings } from 'lucide-react';
import { Button } from '../../../components/UI/UI';
import { PromptGroup, OptionItem } from '../types';

interface PromptHeaderProps {
    sidebarOpen: boolean;
    setSidebarOpen: (open: boolean) => void;
    selectedGroup: PromptGroup | null;
    folders: OptionItem[];
    templates: OptionItem[];
    folderDropdownOpen: boolean;
    setFolderDropdownOpen: (open: boolean) => void;
    onUpdateGroup: (id: string, data: Partial<PromptGroup>) => void;
    onGenerateDocument: () => void;
    isSyncing: boolean;

    onOpenConfig: () => void;
}

export const PromptHeader: React.FC<PromptHeaderProps> = ({
    sidebarOpen,
    setSidebarOpen,
    selectedGroup,
    folders,
    templates,
    folderDropdownOpen,
    setFolderDropdownOpen,
    onUpdateGroup,
    onGenerateDocument,
    isSyncing,

    onOpenConfig
}) => {
    return (
        <div className="h-14 border-b border-slate-200 dark:border-slate-700 flex items-center justify-between px-4 shrink-0 bg-white dark:bg-slate-800 z-10">
            <div className="flex items-center gap-3">
                <button
                    onClick={() => setSidebarOpen(!sidebarOpen)}
                    className="p-2 hover:bg-slate-100 dark:hover:bg-slate-700 rounded-lg text-slate-600 dark:text-slate-300 transition-colors"
                >
                    <Menu className="w-5 h-5" />
                </button>

                {selectedGroup && (
                    <div className="relative">
                        <button
                            onClick={() => setFolderDropdownOpen(!folderDropdownOpen)}
                            className="flex items-center gap-2 px-3 py-1.5 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-700 transition-colors border border-transparent hover:border-slate-200 dark:hover:border-slate-600 group"
                        >
                            <div className="p-1 bg-blue-50 dark:bg-blue-900/30 rounded text-blue-600 dark:text-blue-400">
                                <Folder className="w-3.5 h-3.5" />
                            </div>
                            <span className="text-sm font-semibold text-slate-700 dark:text-slate-200 max-w-[200px] truncate">
                                {folders.find(f => String(f.value) === String(selectedGroup.folder_id))?.label || 'Root Folder (General)'}
                            </span>
                            <ChevronDown className={`w-4 h-4 text-slate-400 transition-transform duration-200 ${folderDropdownOpen ? 'rotate-180' : ''}`} />
                        </button>

                        {folderDropdownOpen && (
                            <>
                                <div
                                    className="fixed inset-0 z-10"
                                    onClick={() => setFolderDropdownOpen(false)}
                                />
                                <div className="absolute top-full left-0 mt-1 w-64 bg-white dark:bg-slate-800 rounded-xl shadow-xl border border-slate-200 dark:border-slate-700 py-1 z-[9999] animate-in fade-in zoom-in-95 duration-100">
                                    <div className="px-3 py-2 border-b border-slate-100 dark:border-slate-700">
                                        <span className="text-xs font-medium text-slate-500 uppercase tracking-wider">Select Context</span>
                                    </div>
                                    <div className="max-h-[300px] overflow-y-auto py-1">
                                        <button
                                            onClick={() => {
                                                onUpdateGroup(selectedGroup.id, { folder_id: '' });
                                                setFolderDropdownOpen(false);
                                            }}
                                            className={`w-full flex items-center gap-3 px-3 py-2 text-sm hover:bg-slate-50 dark:hover:bg-slate-700/50 transition-colors ${!selectedGroup.folder_id ? 'bg-blue-50/50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400' : 'text-slate-700 dark:text-slate-300'}`}
                                        >
                                            <div className={`p-1.5 rounded ${!selectedGroup.folder_id ? 'bg-blue-100 dark:bg-blue-900/50' : 'bg-slate-100 dark:bg-slate-700'}`}>
                                                <Folder className="w-4 h-4" />
                                            </div>
                                            <span className="flex-1 text-left font-medium">Root Folder (General)</span>
                                            {!selectedGroup.folder_id && <Check className="w-4 h-4" />}
                                        </button>

                                        {folders.map(f => (
                                            <button
                                                key={f.value}
                                                onClick={() => {
                                                    onUpdateGroup(selectedGroup.id, { folder_id: String(f.value) });
                                                    setFolderDropdownOpen(false);
                                                }}
                                                className={`w-full flex items-center gap-3 px-3 py-2 text-sm hover:bg-slate-50 dark:hover:bg-slate-700/50 transition-colors ${String(selectedGroup.folder_id) === String(f.value) ? 'bg-blue-50/50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400' : 'text-slate-700 dark:text-slate-300'}`}
                                            >
                                                <div className={`p-1.5 rounded ${String(selectedGroup.folder_id) === String(f.value) ? 'bg-blue-100 dark:bg-blue-900/50' : 'bg-slate-100 dark:bg-slate-700'}`}>
                                                    <Folder className="w-4 h-4" />
                                                </div>
                                                <span className="flex-1 text-left font-medium truncate">{f.label}</span>
                                                {String(selectedGroup.folder_id) === String(f.value) && <Check className="w-4 h-4" />}
                                            </button>
                                        ))}
                                    </div>
                                </div>
                            </>
                        )}
                    </div>
                )}
            </div>

            {selectedGroup && (
                <div className="flex items-center gap-2">
                    <div className="w-40 hidden md:block">
                        <select
                            className="w-full text-xs p-2 rounded border border-slate-200 dark:border-slate-600 bg-white dark:bg-slate-800"
                            value={selectedGroup.template_id || ''}
                            onChange={(e) => onUpdateGroup(selectedGroup.id, { template_id: e.target.value })}
                        >
                            <option value="">Select Template...</option>
                            {templates.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
                        </select>
                    </div>

                    <Button onClick={onGenerateDocument} loading={isSyncing} disabled={!selectedGroup.template_id}>
                        <RefreshCw className="w-3.5 h-3.5 mr-1" /> <span className="hidden sm:inline">Generate</span>
                    </Button>

                    <button
                        onClick={onOpenConfig}
                        className="p-2 text-slate-500 hover:text-slate-700 hover:bg-slate-100 rounded-lg dark:text-slate-400 dark:hover:bg-slate-700"
                        title="Settings"
                    >
                        <Settings className="w-5 h-5" />
                    </button>
                </div>
            )}
        </div>
    );
};
