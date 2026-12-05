import React, { useState, useEffect, useMemo, useRef } from 'react';
import { X, Search, Plus, Loader2, Check, AlertCircle } from 'lucide-react';
import api from '../../services/api';

interface OpenRouterModel {
    id: string;
    name: string;
    context_length?: number;
    pricing?: {
        prompt: string;
        completion: string;
    };
    architecture?: {
        modality?: string;
    };
}

interface AddModelModalProps {
    isOpen: boolean;
    onClose: () => void;
    onModelsAdded: () => void;
    existingModelIds: string[];
}

export const AddModelModal: React.FC<AddModelModalProps> = ({
    isOpen,
    onClose,
    onModelsAdded,
    existingModelIds,
}) => {
    const [allModels, setAllModels] = useState<OpenRouterModel[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');
    const [searchQuery, setSearchQuery] = useState('');
    const [selectedModels, setSelectedModels] = useState<Set<string>>(new Set());
    const [saving, setSaving] = useState(false);
    const [existingCustomModels, setExistingCustomModels] = useState<any[]>([]);
    const searchRef = useRef<HTMLInputElement>(null);

    useEffect(() => {
        if (isOpen) {
            fetchAllModels();
            fetchExistingCustom();
            setSearchQuery('');
            setSelectedModels(new Set());
            setTimeout(() => searchRef.current?.focus(), 100);
        }
    }, [isOpen]);

    const fetchAllModels = async () => {
        setLoading(true);
        setError('');
        try {
            // Fetch directly from OpenRouter public API (no auth needed)
            // This avoids the backend proxy which can hang due to server network issues
            const res = await fetch('https://openrouter.ai/api/v1/models');
            if (res.ok) {
                const data = await res.json();
                setAllModels(data.data || []);
            } else {
                setError(`Failed to fetch models: HTTP ${res.status}`);
            }
        } catch (err: any) {
            setError(err.message || 'Network error connecting to OpenRouter');
        } finally {
            setLoading(false);
        }
    };

    const fetchExistingCustom = async () => {
        try {
            const res = await api.get('/users/settings/api/custom-models');
            setExistingCustomModels(res.data.models || []);
        } catch {
            setExistingCustomModels([]);
        }
    };

    const filteredModels = useMemo(() => {
        const existingSet = new Set(existingModelIds);
        const q = searchQuery.toLowerCase().trim();
        if (!q) return [];

        const terms = q.split(/\s+/);

        const matched = allModels.filter(m => {
            if (existingSet.has(m.id)) return false;
            const searchable = `${m.id} ${m.name}`.toLowerCase();
            return terms.every(term => searchable.includes(term));
        });

        // Better sorting: exact matches first, then partial matches
        matched.sort((a, b) => {
            const aId = a.id.toLowerCase();
            const bId = b.id.toLowerCase();
            
            // Exact ID match gets highest priority
            if (aId === q) return -1;
            if (bId === q) return 1;
            
            // If the search term appears directly in the ID (not just the name)
            const aIdIncludes = aId.includes(q);
            const bIdIncludes = bId.includes(q);
            if (aIdIncludes && !bIdIncludes) return -1;
            if (!aIdIncludes && bIdIncludes) return 1;

            return aId.localeCompare(bId);
        });

        return matched.slice(0, 50);
    }, [allModels, searchQuery, existingModelIds]);

    const toggleModel = (modelId: string) => {
        setSelectedModels(prev => {
            const next = new Set(prev);
            if (next.has(modelId)) next.delete(modelId);
            else next.add(modelId);
            return next;
        });
    };

    const handleAddSelected = async () => {
        if (selectedModels.size === 0) return;
        setSaving(true);

        const newModels = Array.from(selectedModels).map(id => {
            const model = allModels.find(m => m.id === id);
            return {
                id,
                name: model?.name || id,
                context_window: model?.context_length || 128000,
            };
        });

        const merged = [...existingCustomModels, ...newModels];

        try {
            await api.post('/users/settings/api/custom-models', { models: merged });
            onModelsAdded();
            onClose();
        } catch (err: any) {
            setError(err.message || 'Failed to save');
        } finally {
            setSaving(false);
        }
    };

    const formatPrice = (price?: string) => {
        if (!price) return '';
        const num = parseFloat(price);
        if (isNaN(num)) return '';
        return `$${(num * 1_000_000).toFixed(2)}/1M`;
    };

    if (!isOpen) return null;

    return (
        <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-slate-900/30">
            <div className="bg-white dark:bg-slate-900 rounded-xl shadow-2xl w-full max-w-2xl border border-slate-200 dark:border-slate-700 flex flex-col max-h-[85vh]">
                {/* Header */}
                <div className="flex items-center justify-between p-4 border-b border-slate-200 dark:border-slate-700">
                    <div>
                        <h2 className="text-lg font-semibold text-slate-800 dark:text-slate-100">
                            Add Model OpenRouter
                        </h2>
                        <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                            Pesquise entre {allModels.length > 0 ? allModels.length.toLocaleString() : '...'} available templates
                        </p>
                    </div>
                    <button
                        onClick={onClose}
                        className="p-1.5 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                    >
                        <X className="w-5 h-5" />
                    </button>
                </div>

                {/* Search */}
                <div className="p-4 border-b border-slate-200 dark:border-slate-700">
                    <div className="relative">
                        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
                        <input
                            ref={searchRef}
                            type="text"
                            value={searchQuery}
                            onChange={e => setSearchQuery(e.target.value)}
                            placeholder="Search model... (e.g. gemini 2.5, deepseek, claude)"
                            className="w-full pl-10 pr-4 py-2.5 text-sm rounded-lg border border-slate-200 dark:border-slate-600 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 outline-none transition-all placeholder:text-slate-400"
                        />
                    </div>
                    {selectedModels.size > 0 && (
                        <div className="flex items-center gap-2 mt-2 text-xs text-blue-600 dark:text-blue-400">
                            <Check className="w-3.5 h-3.5" />
                            {selectedModels.size} Model{selectedModels.size > 1 ? 's' : ''} selecionado{selectedModels.size > 1 ? 's' : ''}
                        </div>
                    )}
                </div>

                {/* Results */}
                <div className="flex-1 overflow-y-auto min-h-0 p-2">
                    {loading ? (
                        <div className="flex flex-col items-center justify-center py-12 text-slate-500">
                            <Loader2 className="w-8 h-8 animate-spin mb-3 text-blue-500" />
                            <span className="text-sm">Loading OpenRouter templates...</span>
                        </div>
                    ) : error ? (
                        <div className="flex items-center gap-2 p-4 text-sm text-red-600 dark:text-red-400 bg-red-50 dark:bg-red-900/20 rounded-lg mx-2">
                            <AlertCircle className="w-4 h-4 shrink-0" />
                            {error}
                        </div>
                    ) : searchQuery.trim() === '' ? (
                        <div className="flex flex-col items-center justify-center py-12 text-slate-500">
                            <Search className="w-10 h-10 mb-3 opacity-30" />
                            <span className="text-sm">Enter to search templates</span>
                            <span className="text-xs mt-1 opacity-70">Ex: "gemini 2.5", "claude haiku", "deepseek"</span>
                        </div>
                    ) : filteredModels.length === 0 ? (
                        <div className="flex flex-col items-center justify-center py-12 text-slate-500">
                            <span className="text-sm">No template found for "{searchQuery}"</span>
                        </div>
                    ) : (
                        <div className="space-y-1">
                            {filteredModels.map(model => {
                                const isSelected = selectedModels.has(model.id);
                                const inputPrice = formatPrice(model.pricing?.prompt);
                                const outputPrice = formatPrice(model.pricing?.completion);

                                return (
                                    <button
                                        key={model.id}
                                        onClick={() => toggleModel(model.id)}
                                        className={`w-full flex items-start gap-3 p-3 rounded-lg text-left transition-all group ${
                                            isSelected
                                                ? 'bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800'
                                                : 'hover:bg-slate-50 dark:hover:bg-slate-800/50 border border-transparent'
                                        }`}
                                    >
                                        <div className={`mt-0.5 w-4 h-4 rounded border-2 flex items-center justify-center shrink-0 transition-colors ${
                                            isSelected
                                                ? 'bg-blue-500 border-blue-500 text-white'
                                                : 'border-slate-200 dark:border-slate-600 group-hover:border-blue-400'
                                        }`}>
                                            {isSelected && <Check className="w-3 h-3" />}
                                        </div>
                                        <div className="flex-1 min-w-0">
                                            <div className="text-sm font-medium text-slate-800 dark:text-slate-200 truncate">
                                                {model.name || model.id}
                                            </div>
                                            <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 font-mono truncate">
                                                {model.id}
                                            </div>
                                            <div className="flex items-center gap-3 mt-1 text-xs text-slate-400 dark:text-slate-500">
                                                {model.context_length && (
                                                    <span>{(model.context_length / 1000).toFixed(0)}K ctx</span>
                                                )}
                                                {inputPrice && <span>In: {inputPrice}</span>}
                                                {outputPrice && <span>Out: {outputPrice}</span>}
                                            </div>
                                        </div>
                                    </button>
                                );
                            })}
                        </div>
                    )}
                </div>

                {/* Footer */}
                <div className="p-4 border-t border-slate-200 dark:border-slate-700 flex items-center justify-between bg-slate-50 dark:bg-slate-900/50 rounded-b-xl">
                    <button
                        onClick={onClose}
                        className="px-4 py-2 text-sm font-medium text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-800 rounded-lg transition-colors"
                    >
                        Cancel
                    </button>
                    <button
                        onClick={handleAddSelected}
                        disabled={selectedModels.size === 0 || saving}
                        className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg transition-colors shadow-sm"
                    >
                        {saving ? (
                            <Loader2 className="w-4 h-4 animate-spin" />
                        ) : (
                            <Plus className="w-4 h-4" />
                        )}
                        Add {selectedModels.size > 0 ? `(${selectedModels.size})` : ''}
                    </button>
                </div>
            </div>
        </div>
    );
};
