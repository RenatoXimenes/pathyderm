import React, { useState, useEffect } from 'react';
import { X, Save, Network, AlertTriangle } from 'lucide-react';
import { toast } from 'sonner';
import { folderAPI } from '../../services/api';

type TriState = 'inherit' | 'on' | 'off';

interface FolderLike {
    id: string | number;
    name: string;
    fact_triples_enabled?: boolean | null;
}

interface FolderSettingsModalProps {
    isOpen: boolean;
    onClose: () => void;
    folder: FolderLike | null;
    onSaved?: (updated: FolderLike) => void;
}

const triFromBool = (v: boolean | null | undefined): TriState => {
    if (v === true) return 'on';
    if (v === false) return 'off';
    return 'inherit';
};

const boolFromTri = (t: TriState): boolean | null => {
    if (t === 'on') return true;
    if (t === 'off') return false;
    return null;
};

const FolderSettingsModal: React.FC<FolderSettingsModalProps> = ({ isOpen, onClose, folder, onSaved }) => {
    const [factTriples, setFactTriples] = useState<TriState>('inherit');
    const [saving, setSaving] = useState(false);

    useEffect(() => {
        if (isOpen && folder) {
            setFactTriples(triFromBool(folder.fact_triples_enabled));
        }
    }, [isOpen, folder]);

    if (!isOpen || !folder) return null;

    const handleSave = async () => {
        setSaving(true);
        try {
            const res = await folderAPI.updateFolder(folder.id, {
                fact_triples_enabled: boolFromTri(factTriples),
            });
            toast.success('Saved Folder Settings');
            if (onSaved) onSaved(res.data);
            onClose();
        } catch (err: any) {
            console.error(err);
            toast.error(err?.response?.data?.detail || 'Could not save settings');
        } finally {
            setSaving(false);
        }
    };

    const options: { value: TriState; label: string; hint: string }[] = [
        {
            value: 'inherit',
            label: 'Inherit from the global standard',
            hint: 'Uses the value set in Settings → Engine.',
        },
        {
            value: 'on',
            label: 'Always on',
            hint: 'Extract fact-triples during ingestion in this folder (cost +30–50%).',
        },
        {
            value: 'off',
            label: 'Always off',
            hint: 'Never extract triples in this folder, even if the global is connected.',
        },
    ];

    return (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/30">
            <div className="bg-white dark:bg-slate-900 rounded-lg shadow-xl w-full max-w-md border border-slate-200 dark:border-slate-700 flex flex-col max-h-[90vh]">
                <div className="flex items-center justify-between p-4 border-b border-slate-200 dark:border-slate-800">
                    <h2 className="text-lg font-semibold text-slate-800 dark:text-slate-100 flex items-center gap-2">
                        Folder Settings
                    </h2>
                    <button
                        onClick={onClose}
                        className="p-1 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 rounded-full hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                    >
                        <X className="w-5 h-5" />
                    </button>
                </div>

                <div className="p-6 space-y-5 overflow-y-auto">
                    <div className="text-xs text-slate-500 dark:text-slate-400">
                        Folder: <span className="font-medium text-slate-700 dark:text-slate-200">{folder.name}</span>
                    </div>

                    <div className="space-y-3">
                        <div className="flex items-center gap-2">
                            <Network className="w-4 h-4 text-slate-400" />
                            <h3 className="text-sm font-medium text-slate-700 dark:text-slate-200">
                                Fact-Triples (extraction of atomic facts)
                            </h3>
                        </div>
                        <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
                            When active, the intake extracts triples (subject → predicate → object) to enrich
                            Direct answers to factual questions. It works in parallel to PathRAG, does not change the algorithm.
                        </p>

                        <div className="flex items-start gap-2 bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-800 rounded-md p-2.5">
                            <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
                            <p className="text-xs text-amber-800 dark:text-amber-200">
                                Activate increases the consumption of tokens in the intake of this paste by 30–50%.
                            </p>
                        </div>

                        <div className="space-y-2 pt-2">
                            {options.map((opt) => {
                                const checked = factTriples === opt.value;
                                return (
                                    <label
                                        key={opt.value}
                                        className={`flex items-start gap-3 p-3 rounded-lg border cursor-pointer transition-colors ${
                                            checked
                                                ? 'border-blue-500 bg-blue-50 dark:bg-blue-900/20 dark:border-blue-400'
                                                : 'border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800/50'
                                        }`}
                                    >
                                        <input
                                            type="radio"
                                            name="fact_triples_enabled"
                                            value={opt.value}
                                            checked={checked}
                                            onChange={() => setFactTriples(opt.value)}
                                            className="mt-1 accent-blue-600"
                                        />
                                        <div className="flex-1">
                                            <div className="text-sm font-medium text-slate-800 dark:text-slate-100">
                                                {opt.label}
                                            </div>
                                            <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                                                {opt.hint}
                                            </div>
                                        </div>
                                    </label>
                                );
                            })}
                        </div>
                    </div>
                </div>

                <div className="p-4 border-t border-slate-200 dark:border-slate-800 flex justify-end gap-3 rounded-b-lg bg-slate-50 dark:bg-slate-900/50">
                    <button
                        onClick={onClose}
                        disabled={saving}
                        className="px-4 py-2 text-sm font-medium text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-800 rounded-lg transition-colors disabled:opacity-50"
                    >
                        Cancel
                    </button>
                    <button
                        onClick={handleSave}
                        disabled={saving}
                        className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition-colors shadow-sm disabled:opacity-50"
                    >
                        <Save className="w-4 h-4" />
                        {saving ? 'Saving...' : 'Save'}
                    </button>
                </div>
            </div>
        </div>
    );
};

export default FolderSettingsModal;
