import React from 'react';
import { Play, RefreshCw, Settings, ExternalLink, Trash2, FileText } from 'lucide-react';
import HoverTooltip from '../../../components/common/HoverTooltip';
import RetrievalInfoTooltip from '../../../components/common/RetrievalInfoTooltip';
import CitationButton from '../../../components/common/CitationButton';
import { extractCitations } from '../../../utils/citationUtils';
import { Variable } from '../types';

interface VariableCardProps {
    variable: Variable;
    onUpdate: (id: string, updates: Partial<Variable>) => void;
    onDelete: (id: string) => void;
    onGenerate: (variable: Variable) => void;
    onConfig: (id: string) => void;
    onCitationClick: (filename: string, page: string | number, chatId: string, index: number, lines?: string, instanceId?: string) => void;
    onExpandPrompt: (id: string) => void;
    onExpandValue: (id: string) => void;
    onOpenDocumentSelector?: (id: string) => void;
}

export const VariableCard: React.FC<VariableCardProps> = ({
    variable,
    onUpdate,
    onDelete,
    onGenerate,
    onConfig,
    onCitationClick,
    onExpandPrompt,
    onExpandValue,
    onOpenDocumentSelector
}) => {
    // Helper to resolve quotes (extracted from original page)
    const renderCitations = () => {
        const citations = extractCitations(variable.value || '');
        if (citations.length === 0) return null;

        return citations.map((c, i) => {
            let finalFilename = c.filename || c.sourceId || '';
            let finalLines = c.lines;
            let contextDoc: any = null;

            if (variable.contextData && Array.isArray(variable.contextData)) {
                if (c.sourceId) {
                    contextDoc = variable.contextData.find((doc: any) =>
                        String(doc.id) === String(c.sourceId) ||
                        String(doc.document_id) === String(c.sourceId) ||
                        String(doc.index) === String(c.sourceId)
                    );
                }
                if (!contextDoc && c.sourceId && /^\d+$/.test(c.sourceId)) {
                    const idx = parseInt(c.sourceId);
                    if (idx >= 0 && idx < variable.contextData.length) {
                        contextDoc = variable.contextData[idx];
                    }
                }
                if (!contextDoc && finalFilename === 'Unknown' && c.index && variable.contextData[Number(c.index) - 1]) {
                    contextDoc = variable.contextData[Number(c.index) - 1];
                }
            }

            if (contextDoc) {
                finalFilename = contextDoc.filename || 'Unknown';
                if (!finalLines || finalLines === '0-0') {
                    const sStart = contextDoc.start_line ?? contextDoc.meta?.start_line;
                    const sEnd = contextDoc.end_line ?? contextDoc.meta?.end_line;
                    if (sStart !== undefined && sEnd !== undefined) {
                        finalLines = `${sStart}-${sEnd}`;
                    }
                }
            }

            return (
                <CitationButton
                    key={i}
                    index={c.index}
                    filename={finalFilename}
                    page={c.page || '1'}
                    onClick={() => onCitationClick(
                        finalFilename,
                        c.page || '1',
                        `prompt-${variable.id}`,
                        Number(c.index),
                        finalLines,
                        `footer-${variable.id}-${i}`
                    )}
                />
            );
        });
    };

    return (
        <div className="bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 shadow-sm p-3 hover:shadow-md transition-shadow group/card">
            {/* Header: Name + Top Controls */}
            <div className="flex items-center justify-between mb-2">
                <div className="flex items-center text-blue-600 font-mono font-semibold text-sm bg-blue-50 dark:bg-blue-900/20 px-2 py-0.5 rounded">
                    <span className="text-slate-400 select-none mr-0.5">{`{{`}</span>
                    <input
                        type="text"
                        value={variable.name}
                        onChange={(e) => onUpdate(variable.id, { name: e.target.value.replace(/\s+/g, '') })} // Atualiza estado local
                        onBlur={(e) => onUpdate(variable.id, { name: e.target.value.replace(/\s+/g, '') })} // Persiste
                        className="bg-transparent border-none focus:ring-0 p-0 w-auto min-w-[50px] max-w-[150px] text-blue-700 dark:text-blue-300 placeholder:text-blue-300"
                        placeholder="variable_name"
                    />
                    <span className="text-slate-400 select-none ml-0.5">{`}}`}</span>
                </div>

                <div className="flex items-center gap-1 shrink-0 ml-auto">
                    {(variable.provider !== 'function') && (
                        <button
                            onClick={() => onOpenDocumentSelector && onOpenDocumentSelector(variable.id)}
                            className="relative p-1.5 text-slate-400 hover:text-blue-500 hover:bg-slate-100 rounded dark:hover:bg-slate-700 transition-colors"
                            title="Context Documents"
                        >
                            <FileText className="w-4 h-4" />
                            {variable.document_ids && variable.document_ids.length > 0 && (
                                <span className="absolute -top-0.5 -right-0.5 w-2 h-2 bg-blue-500 rounded-full border border-white dark:border-slate-800"></span>
                            )}
                        </button>
                    )}
                    <button
                        onClick={() => onGenerate(variable)}
                        disabled={variable.isGenerating}
                        className={`p-1.5 rounded transition-colors ${variable.isGenerating ? 'text-blue-400 opacity-50' : 'text-green-600 hover:text-green-700 hover:bg-green-50 dark:text-green-500 dark:hover:bg-green-900/20'}`}
                        title="Generate"
                    >
                        {variable.isGenerating ? (
                            <RefreshCw className="w-4 h-4 animate-spin" />
                        ) : (
                            <Play className="w-4 h-4 fill-current" />
                        )}
                    </button>
                    <button
                        onClick={() => onConfig(variable.id)}
                        className="p-1.5 text-slate-400 hover:text-slate-600 hover:bg-slate-100 rounded dark:hover:bg-slate-700 dark:hover:text-slate-300 transition-colors"
                        title="Variable Settings"
                    >
                        <Settings className="w-4 h-4" />
                    </button>
                </div>
            </div>

            {/* Chat-like Inputs Area */}
            <div className="flex flex-col gap-2 mb-2">
                {/* Retrieval Query Input (Optional) - Only show if not a function */}
                {variable.provider !== 'function' && (
                    <div className="relative flex items-end bg-slate-50/50 dark:bg-slate-800/50 backdrop-blur-sm rounded-xl border border-dashed border-slate-200 dark:border-slate-600 transition-all focus-within:ring-1 focus-within:ring-slate-400 focus-within:border-slate-400 group/retrieval">
                        <textarea
                            value={variable.retrieval_query || ''}
                            onChange={(e) => {
                                e.target.style.height = 'auto';
                                e.target.style.height = `${Math.min(e.target.scrollHeight, 80)}px`;
                                onUpdate(variable.id, { retrieval_query: e.target.value });
                            }}
                            onBlur={(e) => onUpdate(variable.id, { retrieval_query: e.target.value })}
                            className="flex-1 bg-transparent border-none focus:ring-0 outline-none p-2 text-xs resize-none text-slate-700 dark:text-slate-300 placeholder-slate-400 overflow-y-auto italic"
                            placeholder="Search Question (Optional - Used only by RAG to find context)..."
                            rows={1}
                            style={{ minHeight: '36px' }}
                            ref={(el) => {
                                if (el && variable.retrieval_query) {
                                    el.style.height = 'auto';
                                    el.style.height = `${Math.min(el.scrollHeight, 80)}px`;
                                }
                            }}
                        />
                        <div className="absolute top-[-8px] left-3 bg-white dark:bg-slate-800 px-1 text-[10px] text-slate-400 font-medium">
                            Search (Retrieval)
                        </div>
                    </div>
                )}

                {/* Prompt Input */}
                <div className="relative flex items-end bg-slate-100/50 dark:bg-slate-700/50 backdrop-blur-sm rounded-xl border border-slate-200/50 dark:border-slate-600/50 transition-all focus-within:ring-2 focus-within:ring-blue-500/20 focus-within:border-blue-500/50 group/prompt mt-1">
                    <div className="absolute top-[-8px] left-3 bg-white dark:bg-slate-800 px-1 text-[10px] text-blue-500 font-semibold">
                        Prompt Final
                    </div>
                    <textarea
                        value={variable.prompt || ''}
                        onChange={(e) => {
                            e.target.style.height = 'auto';
                            e.target.style.height = `${Math.min(e.target.scrollHeight, 150)}px`;
                            onUpdate(variable.id, { prompt: e.target.value });
                        }}
                        onBlur={(e) => onUpdate(variable.id, { prompt: e.target.value })}
                        onKeyDown={(e) => {
                            if (e.key === 'Enter' && !e.shiftKey) {
                                e.preventDefault();
                                onGenerate(variable);
                            }
                        }}
                        className="flex-1 bg-transparent border-none focus:ring-0 outline-none p-3 text-sm resize-none text-slate-900 dark:text-slate-100 placeholder-slate-500 overflow-y-auto"
                        placeholder="Enter the prompt (use {{variavel}} for references)..."
                        rows={1}
                        style={{ minHeight: '48px' }}
                        ref={(el) => {
                            if (el && variable.prompt) {
                                el.style.height = 'auto';
                                el.style.height = `${Math.min(el.scrollHeight, 150)}px`;
                            }
                        }}
                    />
                    <div className="flex items-center self-end p-2 gap-1 shrink-0 bg-transparent">
                        <button
                            onClick={() => onExpandPrompt(variable.id)}
                            className="p-2 text-slate-400 hover:text-blue-500 opacity-0 group-hover/prompt:opacity-100 transition-opacity rounded-lg"
                            title="Expand Prompt"
                        >
                            <ExternalLink className="w-4 h-4" />
                        </button>
                        <button
                            onClick={() => onGenerate(variable)}
                            disabled={variable.isGenerating || !variable.prompt?.trim()}
                            className="p-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                            title="Generate (Enter)"
                        >
                            {variable.isGenerating ? (
                                <RefreshCw className="w-4 h-4 animate-spin" />
                            ) : (
                                <Play className="w-4 h-4 fill-current" />
                            )}
                        </button>
                    </div>
                </div>

                {/* Result Area */}
                {variable.value && (
                    <div className="relative flex items-start bg-blue-50/50 dark:bg-blue-900/10 rounded-xl border border-blue-100 dark:border-blue-800/50 group/result">
                        <HoverTooltip
                            content={variable.value}
                            className="flex-1 w-full relative"
                            enableMarkdown={true}
                            sources={Array.isArray(variable.contextData) ? variable.contextData : []}
                            onCitationClick={(citation) => onCitationClick(
                                citation.source,
                                citation.page,
                                `prompt-${variable.id}`,
                                citation.index || 0,
                                citation.lines
                            )}
                        >
                            <textarea
                                value={variable.value || ''}
                                readOnly
                                className="w-full bg-transparent border-none focus:ring-0 outline-none p-3 text-sm resize-none text-slate-700 dark:text-slate-300 cursor-default"
                                placeholder="Result..."
                                rows={1}
                                style={{ minHeight: '48px' }}
                                ref={(el) => {
                                    if (el && variable.value) {
                                        el.style.height = 'auto';
                                        el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
                                    }
                                }}
                            />
                        </HoverTooltip>

                        <div className="flex flex-col items-center gap-1 shrink-0 p-2">
                            <button
                                onClick={() => onExpandValue(variable.id)}
                                className="p-1.5 text-slate-400 hover:text-blue-500 opacity-0 group-hover/result:opacity-100 transition-opacity rounded"
                                title="Expand Result"
                            >
                                <ExternalLink className="w-4 h-4" />
                            </button>
                            {variable.retrievalMeta && (
                                <RetrievalInfoTooltip
                                    retrievalMeta={variable.retrievalMeta}
                                    message={variable.value}
                                />
                            )}
                        </div>
                    </div>
                )}
            </div>

            {/* Footer: Citations and Delete */}
            <div className="flex items-center justify-between mt-2 pt-1 border-t border-slate-100 dark:border-slate-800">
                <div className="flex flex-wrap gap-1">
                    {renderCitations()}
                </div>

                <button
                    onClick={() => { if (window.confirm("Delete?")) onDelete(variable.id) }}
                    className="p-1 text-slate-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 rounded transition-colors ml-auto"
                    title="Delete"
                >
                    <Trash2 className="w-3.5 h-3.5" />
                </button>
            </div>
        </div>
    );
};
