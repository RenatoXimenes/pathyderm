import React, { useState, useEffect, useRef } from 'react';
import { X, Save, Download, AlertTriangle, Settings, BrainCircuit } from 'lucide-react';
import { HierarchicalModelSelector } from '../common/HierarchicalModelSelector';
import { userAPI } from '../../services/api';
import MemoryManagementTab from './MemoryManagementTab';

interface SettingsModalProps {
    isOpen: boolean;
    onClose: () => void;
    messages?: any[];
    currentThreadId?: string | null;
    currentFolderId?: string | null;
}

// Lightweight message grouping for export (mirrors ChatPage's groupMessagesToTurns)
const groupMessagesForExport = (messages: any[]): any[] => {
    const turns: any[] = [];
    let currentTurn: any = null;

    messages.forEach(msg => {
        if (msg.isUser) {
            if (currentTurn) turns.push(currentTurn);
            currentTurn = { userMessage: msg.content, parts: [] };
        } else {
            if (!currentTurn) {
                currentTurn = { userMessage: "", parts: [] };
            }

            if (msg.thinkingSteps) {
                msg.thinkingSteps.forEach((step: any) => {
                    let type: 'tool' | 'reasoning' = 'tool';
                    if (
                        step.type === 'reasoning'
                        || (step.title && step.title.toLowerCase().includes('thinking'))
                        || (step.title && step.title.toLowerCase().includes('reasoning'))
                    ) {
                        type = 'reasoning';
                    }

                    let content = "";
                    const toolArgs = step.input || {};
                    let toolOutput = typeof step.output === 'string' ? step.output : JSON.stringify(step.output, null, 2);
                    const toolName = step.tool || step.title || 'Unknown Tool';

                    if ((step as any).content) content = (step as any).content;
                    if (step.items && step.items.length > 0) {
                        const itemsText = step.items.join("\n");
                        content = content ? `${content}\n${itemsText}` : itemsText;
                        if (!toolOutput && !step.output) {
                            const outputMatch = content.match(/(?:result|resultado): ([\s\S]*)/i);
                            if (outputMatch) toolOutput = outputMatch[1];
                        }
                    }

                    currentTurn.parts.push({ type, content, toolName, toolArgs, toolOutput });
                });
            }

            if (msg.content) {
                currentTurn.parts.push({ type: 'text', content: msg.content });
            }
        }
    });

    if (currentTurn) turns.push(currentTurn);
    return turns;
};

const SettingsModal: React.FC<SettingsModalProps> = ({ isOpen, onClose, messages, currentThreadId, currentFolderId }) => {
    const [activeTab, setActiveTab] = useState<'general' | 'memory'>('general');
    const [defaultModel, setDefaultModel] = useState('default');
    const [defaultTokens, setDefaultTokens] = useState(12000);
    const [defaultIterations, setDefaultIterations] = useState(0);
    const [graphModeDefault, setGraphModeDefault] = useState(true);
    const [showPropagateModal, setShowPropagateModal] = useState(false);
    const originalTokensRef = useRef<number>(12000);

    useEffect(() => {
        if (isOpen) {
            const savedModel = localStorage.getItem('pathrag_settings_model');
            if (savedModel) setDefaultModel(savedModel);

            // Load token budget from API (source of truth)
            userAPI.getAPISettings().then(response => {
                const settings = response.data;
                const apiTokens = settings?.max_token_for_text_unit || 12000;
                setDefaultTokens(apiTokens);
                originalTokensRef.current = apiTokens;
                setDefaultIterations(settings?.agent_max_iterations || 0);
                const adv = settings?.advanced_config || {};
                setGraphModeDefault(adv.graph_mode_default !== false); // default true
            }).catch(() => {
                // Fallback to localStorage if API fails
                const savedTokens = localStorage.getItem('pathrag_settings_context_tokens');
                if (savedTokens) {
                    const val = parseInt(savedTokens);
                    setDefaultTokens(val);
                    originalTokensRef.current = val;
                }
            });
        }
    }, [isOpen]);

    const handleSave = () => {
        localStorage.setItem('pathrag_settings_model', defaultModel);

        const parsed = parseInt(String(defaultTokens));
        const finalTokens = isNaN(parsed) || parsed < 2000 ? 2000 : parsed > 32000 ? 32000 : parsed;

        if (finalTokens !== originalTokensRef.current) {
            setDefaultTokens(finalTokens);
            setShowPropagateModal(true);
        } else {
            doSave(finalTokens, false);
        }
    };

    const doSave = async (tokens: number, propagateToExisting: boolean) => {
        // Save to API (source of truth)
        // POST /settings/api is a full-replace endpoint — we must send ALL current
        // settings as base, then override only the fields we want to change.
        // Otherwise, unset fields (model, chunk sizes, etc.) would be NULLed out.
        try {
            const currentSettings = await userAPI.getAPISettings();
            const base = currentSettings.data || {};
            await userAPI.updateAPISettings({
                ...base,
                max_token_for_text_unit: tokens,
                agent_max_iterations: defaultIterations,
                advanced_config: { ...base.advanced_config, graph_mode_default: graphModeDefault },
            });
        } catch (e) {
            console.error('Error saving settings to API:', e);
        }

        // Also update localStorage cache
        localStorage.setItem('pathrag_settings_context_tokens', tokens.toString());

        if (propagateToExisting) {
            const keysToUpdate: string[] = [];
            for (let i = 0; i < localStorage.length; i++) {
                const key = localStorage.key(i);
                if (key && key.startsWith('pathrag_chat_') && key.endsWith('_context_tokens')) {
                    keysToUpdate.push(key);
                }
            }
            keysToUpdate.forEach(key => {
                localStorage.setItem(key, tokens.toString());
            });
        }

        setShowPropagateModal(false);
        onClose();
    };

    const handleExport = () => {
        if (!messages || messages.length === 0) return;

        const turns = groupMessagesForExport(messages);
        const lines: string[] = [];
        const separator = '─'.repeat(60);

        lines.push(`CONVERSATION EXPORT — Pathyderm`);
        lines.push(`Date: ${new Date().toLocaleString('en-US')}`);
        if (currentThreadId) lines.push(`Thread: ${currentThreadId}`);
        lines.push(`${'═'.repeat(60)}\n`);

        turns.forEach((turn, turnIndex) => {
            if (turn.userMessage) {
                lines.push(`[USER]`);
                lines.push(turn.userMessage);
                lines.push('');
            }

            turn.parts.forEach((part: any) => {
                if (part.type === 'reasoning') {
                    lines.push(`[REASONING]`);
                    lines.push(part.content || '(empty)');
                    lines.push('');
                } else if (part.type === 'tool') {
                    lines.push(`[TOOL: ${part.toolName}]`);
                    if (part.toolArgs && Object.keys(part.toolArgs).length > 0) {
                        const argsStr = typeof part.toolArgs === 'string'
                            ? part.toolArgs
                            : JSON.stringify(part.toolArgs, null, 2);
                        lines.push(`Arguments: ${argsStr}`);
                    }
                    if (part.toolOutput) {
                        lines.push(`Result: ${part.toolOutput}`);
                    }
                    lines.push('');
                } else if (part.type === 'text') {
                    lines.push(`[ANSWER]`);
                    lines.push(part.content);
                    lines.push('');
                }
            });

            if (turnIndex < turns.length - 1) {
                lines.push(separator);
                lines.push('');
            }
        });

        const text = lines.join('\n');
        const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `conversation_${currentThreadId ? currentThreadId.substring(0, 8) : 'export'}_${new Date().toISOString().slice(0, 10)}.txt`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
    };

    if (!isOpen) return null;

    return (
        <>
            <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/30">
                <div className="bg-white dark:bg-slate-900 rounded-lg shadow-xl w-full max-w-xl border border-slate-200 dark:border-slate-700 flex flex-col max-h-[90vh]">

                    {/* Header */}
                    <div className="flex items-center justify-between p-2 border-b border-slate-200 dark:border-slate-800 shrink-0">
                        <div className="flex gap-2">
                            <button
                                onClick={() => setActiveTab('general')}
                                className={`flex items-center gap-2 px-3 py-2 text-sm font-medium rounded-lg transition-colors ${activeTab === 'general' ? 'bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-100' : 'text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'}`}
                            >
                                <Settings className="w-4 h-4" />
                                Default Settings
                            </button>
                            <button
                                onClick={() => setActiveTab('memory')}
                                className={`flex items-center gap-2 px-3 py-2 text-sm font-medium rounded-lg transition-colors ${activeTab === 'memory' ? 'bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-100' : 'text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'}`}
                            >
                                <BrainCircuit className="w-4 h-4" />
                                Agent Memory
                            </button>
                        </div>
                        <button
                            onClick={onClose}
                            className="p-1.5 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 rounded-full hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors mr-2"
                        >
                            <X className="w-5 h-5" />
                        </button>
                    </div>

                    {/* Content */}
                    <div className="flex-1 overflow-y-auto min-h-[400px]">
                        {activeTab === 'general' ? (
                            <div className="p-6 space-y-6">
                                <p className="text-sm text-slate-500 dark:text-slate-400">
                                    Set the default values for new conversations.
                                </p>

                        <div className="space-y-4">
                            {/* Default Model */}
                            <div className="flex flex-col gap-2">
                                <label className="text-sm font-medium text-slate-700 dark:text-slate-300">
                                    Default Template
                                </label>
                                <HierarchicalModelSelector
                                    value={defaultModel}
                                    onChange={setDefaultModel}
                                    className="w-full h-10 px-3 py-2 text-sm rounded-lg"
                                    defaultOption={{ label: 'Default (GPT-4o Mini)', value: 'default' }}
                                    rememberSelection={false}
                                />
                            </div>



                            {/* Default Context Tokens */}
                            <div className="flex flex-col gap-2">
                                <label className="text-sm font-medium text-slate-700 dark:text-slate-300">
                                    Context Tokens (Standard)
                                </label>
                                <div className="flex items-center gap-4">
                                    <input
                                        type="number"
                                        min="2000"
                                        max="32000"
                                        step="1000"
                                        value={defaultTokens}
                                        onChange={(e) => {
                                            const val = e.target.value;
                                            if (val === '') {
                                                setDefaultTokens('' as any);
                                            } else {
                                                setDefaultTokens(parseInt(val));
                                            }
                                        }}
                                        onBlur={() => {
                                            const parsed = parseInt(String(defaultTokens));
                                            if (isNaN(parsed) || parsed < 2000) setDefaultTokens(2000);
                                            else if (parsed > 32000) setDefaultTokens(32000);
                                        }}
                                        className="flex-1 p-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 outline-none transition-all"
                                    />
                                </div>
                                <p className="text-xs text-slate-500">
                                    Limit of context tokens recovered by default (2000-32000).
                                </p>
                            </div>

                            {/* Agent Max Iterations */}
                            <div className="flex flex-col gap-2">
                                <label className="text-sm font-medium text-slate-700 dark:text-slate-300">
                                    Iterations of the Agent
                                </label>
                                <select
                                    value={defaultIterations}
                                    onChange={(e) => setDefaultIterations(parseInt(e.target.value))}
                                    className="w-full p-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-sm focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 outline-none transition-all"
                                >
                                    <option value={0}>. Auto (model decides)</option>
                                    <option value={3}>3 iterations (fast)</option>
                                    <option value={5}>5 iterations</option>
                                    <option value={8}>8 iterations</option>
                                    <option value={10}>10 iterations</option>
                                    <option value={15}>15 iterations (deep)</option>
                                </select>
                                <p className="text-xs text-slate-500">
                                    Auto allows the agent to investigate freely. Fixed values limit cycles.
                                </p>
                            </div>



                            {/* Graph Mode Default */}
                            <div className="flex flex-col gap-2">
                                <label className="text-sm font-medium text-slate-700 dark:text-slate-300">
                                    Modo Grafo (PathRAG)
                                </label>
                                <div className="flex items-center gap-3">
                                    <button
                                        onClick={() => setGraphModeDefault(!graphModeDefault)}
                                        className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${graphModeDefault
                                            ? 'bg-teal-500'
                                            : 'bg-slate-300 dark:bg-slate-600'
                                            }`}
                                    >
                                        <span className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform shadow-sm ${graphModeDefault ? 'translate-x-6' : 'translate-x-1'}`} />
                                    </button>
                                    <span className="text-sm text-slate-600 dark:text-slate-400">
                                        {graphModeDefault ? 'Enabled by default' : 'Deactivated by default'}
                                    </span>
                                </div>
                                <p className="text-xs text-slate-500">
                                    When enabled, new conversations use Knowledge Graph (PathRAG). Deactivated = only vector search + BM25.
                                </p>
                            </div>

                            {/* Export Conversation */}
                            {messages && messages.length > 0 && (
                                <div className="pt-2 border-t border-slate-200 dark:border-slate-700">
                                    <button
                                        onClick={handleExport}
                                        className="w-full flex items-center justify-center gap-2 px-4 py-2.5 text-sm font-medium text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 rounded-lg transition-colors border border-slate-200 dark:border-slate-600"
                                    >
                                        <Download className="w-4 h-4" />
                                        Exportar Conversa (.txt)
                                    </button>
                                    <p className="text-xs text-slate-500 mt-1.5 text-center">
                                        Includes questions, thought, tools and answers.
                                    </p>
                                </div>
                            )}
                        </div>
                    </div>
                        ) : (
                            <MemoryManagementTab currentFolderId={currentFolderId || null} />
                        )}
                    </div>

                    {/* Footer */}
                    <div className="p-4 border-t border-slate-200 dark:border-slate-800 flex justify-end gap-3 rounded-b-lg bg-slate-50 dark:bg-slate-900/50">
                        <button
                            onClick={onClose}
                            className="px-4 py-2 text-sm font-medium text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-800 rounded-lg transition-colors"
                        >
                            Cancel
                        </button>
                        {activeTab === 'general' && (
                            <button
                                onClick={handleSave}
                                className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition-colors shadow-sm"
                            >
                                <Save className="w-4 h-4" />
                                Save
                            </button>
                        )}
                    </div>
                </div>
            </div>

            {/* Propagation Confirmation Modal */}
            {showPropagateModal && (
                <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-slate-900/30">
                    <div className="bg-white dark:bg-slate-900 rounded-xl shadow-2xl w-full max-w-sm border border-slate-200 dark:border-slate-700 p-6">
                        <div className="flex items-center gap-3 mb-4">
                            <div className="p-2 bg-amber-100 dark:bg-amber-900/30 rounded-lg">
                                <AlertTriangle className="w-5 h-5 text-amber-600 dark:text-amber-400" />
                            </div>
                            <h3 className="text-base font-semibold text-slate-800 dark:text-slate-100">
                                Apply Change
                            </h3>
                        </div>
                        <p className="text-sm text-slate-600 dark:text-slate-400 mb-1">
                            Context tokens changed from <strong>{originalTokensRef.current}</strong> to <strong>{defaultTokens}</strong>.
                        </p>
                        <p className="text-sm text-slate-600 dark:text-slate-400 mb-5">
                            Do you want to apply to all existing chats or just to the next ones?
                        </p>
                        <div className="flex flex-col gap-2">
                            <button
                                onClick={() => doSave(defaultTokens, true)}
                                className="w-full px-4 py-2.5 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition-colors"
                            >
                                Apply to all chats
                            </button>
                            <button
                                onClick={() => doSave(defaultTokens, false)}
                                className="w-full px-4 py-2.5 text-sm font-medium text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 rounded-lg transition-colors border border-slate-200 dark:border-slate-600"
                            >
                                New chats only
                            </button>
                            <button
                                onClick={() => setShowPropagateModal(false)}
                                className="w-full px-4 py-2 text-xs text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 transition-colors"
                            >
                                Cancel
                            </button>
                        </div>
                    </div>
                </div>
            )}

        </>
    );
};

export default SettingsModal;
