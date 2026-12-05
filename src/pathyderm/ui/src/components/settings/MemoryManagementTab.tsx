import React, { useState, useEffect } from 'react';
import { chatAPI } from '../../services/api';
import { Loader2, Trash2, AlertTriangle, CheckSquare, Square, RefreshCw } from 'lucide-react';
import { toast } from 'sonner';

interface MemoryManagementTabProps {
    currentFolderId: string | null;
}

const MemoryManagementTab: React.FC<MemoryManagementTabProps> = ({ currentFolderId }) => {
    const [loading, setLoading] = useState(true);
    const [facts, setFacts] = useState<string[]>([]);
    const [validIds, setValidIds] = useState<string[]>([]);
    const [selectedFacts, setSelectedFacts] = useState<Set<number>>(new Set());
    const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
    const [activeTab, setActiveTab] = useState<'facts' | 'ids'>('facts');
    const [isSaving, setIsSaving] = useState(false);
    const [idToFilename, setIdToFilename] = useState<Record<string, string>>({});

    const namespace = currentFolderId ? String(currentFolderId) : "root";

    const fetchMemory = async () => {
        setLoading(true);
        try {
            const res = await chatAPI.getNamespaceMemory(namespace);
            setFacts(res.data.facts || []);
            setValidIds(res.data.valid_ids || []);
            setIdToFilename(res.data.id_to_filename || {});
            setSelectedFacts(new Set());
            setSelectedIds(new Set());
        } catch (error) {
            console.error("Error fetching namespace memory", error);
            toast.error("Error loading agent memory.");
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        fetchMemory();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [namespace]);

    const handleSave = async (newFacts: string[], newIds: string[]) => {
        setIsSaving(true);
        try {
            await chatAPI.updateNamespaceMemory(namespace, newFacts, newIds);
            setFacts(newFacts);
            setValidIds(newIds);
            setSelectedFacts(new Set());
            setSelectedIds(new Set());
            toast.success("Memory updated successfully.");
        } catch (error) {
            console.error("Error saving namespace memory", error);
            toast.error("Error updating agent memory.");
        } finally {
            setIsSaving(false);
        }
    };

    const handleDeleteSelected = () => {
        if (activeTab === 'facts') {
            const newFacts = facts.filter((_, idx) => !selectedFacts.has(idx));
            handleSave(newFacts, validIds);
        } else {
            const newIds = validIds.filter((_, idx) => !selectedIds.has(idx));
            handleSave(facts, newIds);
        }
    };

    const handleClearAll = () => {
        if (activeTab === 'facts') {
            handleSave([], validIds);
        } else {
            handleSave(facts, []);
        }
    };

    const toggleSelection = (idx: number) => {
        if (activeTab === 'facts') {
            const next = new Set(selectedFacts);
            if (next.has(idx)) next.delete(idx);
            else next.add(idx);
            setSelectedFacts(next);
        } else {
            const next = new Set(selectedIds);
            if (next.has(idx)) next.delete(idx);
            else next.add(idx);
            setSelectedIds(next);
        }
    };

    const toggleSelectAll = () => {
        if (activeTab === 'facts') {
            if (selectedFacts.size === facts.length) setSelectedFacts(new Set());
            else setSelectedFacts(new Set(facts.map((_, i) => i)));
        } else {
            if (selectedIds.size === validIds.length) setSelectedIds(new Set());
            else setSelectedIds(new Set(validIds.map((_, i) => i)));
        }
    };

    const hasSelection = activeTab === 'facts' ? selectedFacts.size > 0 : selectedIds.size > 0;
    const currentList = activeTab === 'facts' ? facts : validIds;
    const allSelected = currentList.length > 0 && 
        (activeTab === 'facts' ? selectedFacts.size === facts.length : selectedIds.size === validIds.length);

    if (loading) {
        return (
            <div className="flex flex-col items-center justify-center p-8 text-slate-500">
                <Loader2 className="w-8 h-8 animate-spin mb-4" />
                <p className="text-sm">Loading workingspace memories...</p>
            </div>
        );
    }

    return (
        <div className="flex flex-col h-full overflow-hidden">
            <div className="bg-blue-50 dark:bg-blue-900/20 p-4 border-b border-blue-100 dark:border-blue-800 flex gap-4 items-start shrink-0">
                <AlertTriangle className="w-5 h-5 text-blue-600 dark:text-blue-400 mt-0.5 shrink-0" />
                <div className="text-sm text-blue-800 dark:text-blue-300">
                    <p className="font-semibold mb-1">Automatic Memory</p>
                    <p>Agent "remembers" important facts from the last conversations in this folder. Delete unwanted items to prevent them from being reloaded in New Chats.</p>
                </div>
            </div>

            <div className="flex border-b border-slate-200 dark:border-slate-700 shrink-0">
                <button
                    onClick={() => setActiveTab('facts')}
                    className={`flex-1 py-3 text-sm font-medium border-b-2 transition-colors ${activeTab === 'facts' ? 'border-blue-500 text-blue-600 dark:text-blue-400' : 'border-transparent text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'}`}
                >
                    Fatos Descobertos ({facts.length})
                </button>
                <button
                    onClick={() => setActiveTab('ids')}
                    className={`flex-1 py-3 text-sm font-medium border-b-2 transition-colors ${activeTab === 'ids' ? 'border-blue-500 text-blue-600 dark:text-blue-400' : 'border-transparent text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'}`}
                >
                    References ({validIds.length})
                </button>
            </div>

            <div className="flex items-center justify-between p-3 border-b border-slate-100 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/50 shrink-0">
                <div className="flex items-center gap-3">
                    <button
                        onClick={toggleSelectAll}
                        disabled={currentList.length === 0}
                        className="flex items-center gap-2 text-sm text-slate-600 dark:text-slate-400 hover:text-slate-800 disabled:opacity-50"
                    >
                        {allSelected ? <CheckSquare className="w-4 h-4 text-blue-500" /> : <Square className="w-4 h-4" />}
                        <span className="font-medium">Select All</span>
                    </button>
                </div>
                
                <div className="flex items-center gap-2">
                    <button
                        onClick={fetchMemory}
                        disabled={isSaving}
                        className="p-1.5 text-slate-400 hover:text-blue-500 transition-colors"
                        title="Reload"
                    >
                        <RefreshCw className="w-4 h-4" />
                    </button>
                    {hasSelection && (
                        <button
                            onClick={handleDeleteSelected}
                            disabled={isSaving}
                            className="flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium text-red-600 bg-red-50 hover:bg-red-100 dark:bg-red-900/20 dark:hover:bg-red-900/40 rounded-md transition-colors"
                        >
                            <Trash2 className="w-3.5 h-3.5" />
                            Delete Selected
                        </button>
                    )}
                    {currentList.length > 0 && !hasSelection && (
                        <button
                            onClick={handleClearAll}
                            disabled={isSaving}
                            className="flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium text-red-600 border border-red-200 dark:border-red-800 hover:bg-red-50 dark:hover:bg-red-900/20 rounded-md transition-colors"
                        >
                            <Trash2 className="w-3.5 h-3.5" />
                            Clear {activeTab === 'facts' ? 'All Facts' : 'All Refs'}
                        </button>
                    )}
                </div>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-2 bg-slate-50/50 dark:bg-slate-950">
                {currentList.length === 0 ? (
                    <div className="text-center text-slate-400 dark:text-slate-500 mt-10">
                        No {activeTab === 'facts' ? 'facts' : 'references'} stored in this folder yet.
                    </div>
                ) : currentList.map((item, idx) => {
                    const isSelected = activeTab === 'facts' ? selectedFacts.has(idx) : selectedIds.has(idx);
                    return (
                        <div 
                            key={idx}
                            onClick={() => toggleSelection(idx)}
                            className={`flex items-start gap-3 p-3 rounded-xl border cursor-pointer transition-all ${isSelected ? 'bg-blue-50/50 border-blue-200 dark:bg-blue-900/20 dark:border-blue-800' : 'bg-white border-slate-200 hover:border-blue-200 dark:bg-slate-900 dark:border-slate-800 dark:hover:border-slate-600'}`}
                        >
                            <div className="mt-0.5 shrink-0 text-slate-400">
                                {isSelected ? <CheckSquare className="w-5 h-5 text-blue-500" /> : <Square className="w-5 h-5" />}
                            </div>
                            <div className={`text-sm ${isSelected ? 'text-blue-900 dark:text-blue-200' : 'text-slate-700 dark:text-slate-300'}`}>
                                {activeTab === 'ids' && idToFilename[item] ? (
                                    <span>
                                        <span className="font-medium text-slate-900 dark:text-slate-100">{idToFilename[item]}</span>
                                        <span className="text-slate-400 dark:text-slate-500 ml-2 font-mono text-xs">({item})</span>
                                    </span>
                                ) : (
                                    item
                                )}
                            </div>
                        </div>
                    );
                })}
            </div>
            
            {isSaving && (
                <div className="absolute inset-0 bg-white/50 dark:bg-slate-900/50 backdrop-blur-sm flex items-center justify-center z-10">
                    <Loader2 className="w-8 h-8 animate-spin text-blue-500" />
                </div>
            )}
        </div>
    );
};

export default MemoryManagementTab;
