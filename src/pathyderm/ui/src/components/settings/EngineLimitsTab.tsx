import React, { useState, useEffect } from 'react';
import { Cpu, Activity, ShieldAlert, Zap, Brain, Eye, EyeOff, Info, Users, Scale } from 'lucide-react';
import { HierarchicalModelSelector } from '../common/HierarchicalModelSelector';
import { userAPI } from '../../services/api';

interface RerankerModelMeta {
    id: string;
    name: string;
    params_m: number;
    ram_mb: number;
    multilingual: boolean;
    speed_tag: string;
    notes: string;
    kind?: 'local' | 'api';
    provider?: string;
}

interface EngineLimitsTabProps {
    formValue: any;
    handleChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => void;
    setFormValue: React.Dispatch<React.SetStateAction<any>>;
}

const InfoIcon = ({ title }: { title: string }) => (
    <span title={title} className="inline-flex">
        <Info className="w-3.5 h-3.5 text-slate-400 hover:text-blue-500 transition-colors" />
    </span>
);

const SectionCard = ({
    icon,
    title,
    description,
    children,
    className = '',
}: {
    icon: React.ReactNode;
    title: string;
    description?: string;
    children: React.ReactNode;
    className?: string;
}) => (
    <section className={`rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm ${className}`}>
        <div className="px-5 py-4 border-b border-slate-100 dark:border-slate-800/70">
            <div className="flex items-center gap-2">
                {icon}
                <h3 className="font-semibold text-slate-900 dark:text-slate-100 tracking-tight">{title}</h3>
            </div>
            {description && <p className="text-xs text-slate-500 mt-1 ml-6">{description}</p>}
        </div>
        <div className="p-5 space-y-4">{children}</div>
    </section>
);

const FieldHeader = ({
    label,
    title,
    tone = '',
    right,
}: {
    label: string;
    title?: string;
    tone?: string;
    right?: React.ReactNode;
}) => (
    <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-1.5 min-w-0">
            <label className={`text-xs font-semibold uppercase tracking-wide text-slate-500 ${tone}`}>{label}</label>
            {title && <InfoIcon title={title} />}
        </div>
        {right}
    </div>
);

const ToggleRow = ({
    checked,
    onChange,
    label,
    title,
    description,
    disabled = false,
}: {
    checked: boolean;
    onChange: (checked: boolean) => void;
    label: string;
    title?: string;
    description: React.ReactNode;
    disabled?: boolean;
}) => (
    <label className={`flex items-start gap-3 rounded-xl border p-3 transition-colors ${disabled ? 'border-slate-200 dark:border-slate-800 opacity-60' : 'border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/40'} cursor-pointer`}>
        <input
            type="checkbox"
            checked={checked}
            disabled={disabled}
            onChange={(e) => onChange(e.target.checked)}
            className="mt-0.5 w-4 h-4 accent-blue-500"
        />
        <div className="flex-1 min-w-0">
            <div className="flex items-center gap-1.5">
                <span className="text-sm font-semibold text-slate-800 dark:text-slate-200">{label}</span>
                {title && <InfoIcon title={title} />}
            </div>
            <div className="text-xs text-slate-500 mt-1 leading-relaxed">{description}</div>
        </div>
    </label>
);

const ModelRow = ({
    label,
    tone,
    title,
    value,
    onChange,
    right,
}: {
    label: string;
    tone?: string;
    title?: string;
    value: string;
    onChange: (v: string) => void;
    right?: React.ReactNode;
}) => (
    <div className="space-y-1.5">
        <FieldHeader label={label} tone={tone} title={title} right={right} />
        <HierarchicalModelSelector
            value={value}
            onChange={(v) => onChange(v)}
            modelType="chat"
        />
    </div>
);

export const EngineLimitsTab: React.FC<EngineLimitsTabProps> = ({ formValue, handleChange, setFormValue }) => {

    const [rerankerModels, setRerankerModels] = useState<RerankerModelMeta[]>([]);
    const _legacyApiModel = formValue.advanced_config?.api_reranker_model;
    const _legacyApiEnabled = formValue.advanced_config?.api_reranker_enabled;
    const _legacyLocal = formValue.advanced_config?.cross_encoder_model;
    const _resolvedReranker = (
        formValue.advanced_config?.reranker_model
        || _legacyLocal
        || (_legacyApiEnabled === false ? '' : (_legacyApiModel || 'Qwen/Qwen3-Reranker-4B'))
    );
    const selectedRerankerUnified = rerankerModels.find((m) => m.id === _resolvedReranker);
    const selectedIsLocal = selectedRerankerUnified ? (selectedRerankerUnified.kind ?? 'local') === 'local' : false;
    const setUnifiedReranker = (modelId: string) => {
        const meta = rerankerModels.find((m) => m.id === modelId);
        const isLocal = meta && (meta.kind ?? 'local') === 'local';
        setFormValue((prev: any) => ({
            ...prev,
            advanced_config: {
                ...(prev.advanced_config || {}),
                reranker_model: modelId,
                cross_encoder_model: isLocal ? modelId : null,
                api_reranker_enabled: !isLocal,
                api_reranker_model: !isLocal ? modelId : '',
            },
        }));
    };
    useEffect(() => {
        userAPI.getRerankerModels()
            .then((res) => setRerankerModels(res.data?.models || []))
            .catch((err) => console.warn('Failed to fetch reranker models:', err));
    }, []);

    const classifyReasoning = (modelId: string): 'instruct' | 'native' | 'hybrid' => {
        if (!modelId) return 'instruct';
        const m = modelId.toLowerCase();
        if (/\bo[134]-/.test(m) || /\bo[134]\b/.test(m)) return 'native';
        if (m.includes('-r1') || m.includes('/qwq') || m.includes('-reasoner')) return 'native';
        if (m.includes('thinking') || m.includes('-think') || m.includes('distill')) return 'native';
        if (m.includes('gemma-4') || m.includes('qwen3.5') || m.includes('gemini-2.5') || m.includes('gpt-5') || m.includes('claude-opus-4') || m.includes('plus')) return 'hybrid';
        if (m.includes('qwen/qwen3-') && !m.includes('instruct') && !m.includes('vl') && !m.includes('coder') && !m.includes('embed')) return 'hybrid';
        return 'instruct';
    };

    const mainType = classifyReasoning(formValue.default_chat_model || '');
    const workerType = classifyReasoning(formValue.worker_agent_model || '');
    const keywordType = classifyReasoning(formValue.keyword_extraction_model || '');
    const toPositiveNumber = (value: any, fallback: number) => {
        const n = Number(value);
        return Number.isFinite(n) && n > 0 ? n : fallback;
    };
    const clampNumber = (value: any, fallback: number, min: number, max: number) => {
        const n = toPositiveNumber(value, fallback);
        return Math.min(max, Math.max(min, n));
    };

    // Phase 4: nomes novos (rerank_pool_k, final_context_k, max_chars_per_chunk)
    // have priority; falls to legacy names (small_model_*) when absent.
    const _readPoolK = () =>
        formValue.advanced_config?.rerank_pool_k
        ?? formValue.advanced_config?.small_model_retrieval_pool_k;
    const _readFinalK = () =>
        formValue.advanced_config?.final_context_k
        ?? formValue.advanced_config?.small_model_top_n_chunks;
    const _readMaxChars = () =>
        formValue.advanced_config?.max_chars_per_chunk
        ?? formValue.advanced_config?.small_model_max_chars_per_chunk;

    const kBase = clampNumber(formValue.default_chat_chunks, 15, 3, 200);
    const configuredRerankPool = clampNumber(_readPoolK(), kBase, 3, 500);
    const effectiveRerankPool = configuredRerankPool;
    const rerankPoolTooHigh = false;  // pool > kBase is valid (retrieval_multiplier compensates)
    const configuredFinalChunks = clampNumber(
        _readFinalK(),
        Math.min(8, effectiveRerankPool),
        3,
        effectiveRerankPool,
    );
    const effectiveFinalChunks = Math.min(configuredFinalChunks, effectiveRerankPool);

    const setNumericFieldDraft = (name: string, value: string) => {
        setFormValue((prev: any) => ({ ...prev, [name]: value === '' ? '' : Number(value) }));
    };

    const commitKBase = () => {
        const nextK = clampNumber(formValue.default_chat_chunks, 15, 3, 200);
        const currentPool = toPositiveNumber(_readPoolK(), nextK);
        const nextFinal = Math.min(
            toPositiveNumber(_readFinalK(), 8),
            currentPool,
        );
        setFormValue((prev: any) => ({
            ...prev,
            default_chat_chunks: nextK,
            advanced_config: {
                ...(prev.advanced_config || {}),
                rerank_pool_k: currentPool,
                final_context_k: nextFinal,
            },
        }));
    };

    const commitRerankPool = () => {
        const inputPool = clampNumber(_readPoolK(), kBase, 3, 500);
        setFormValue((prev: any) => ({
            ...prev,
            advanced_config: {
                ...(prev.advanced_config || {}),
                rerank_pool_k: inputPool,
                final_context_k: Math.min(toPositiveNumber(_readFinalK(), 8), inputPool),
            },
        }));
    };

    const commitFinalChunks = () => {
        const inputFinal = clampNumber(_readFinalK(), 8, 3, 200);
        // If Top-N is bigger than Rerank Pool or K-Base, we expand the whole hierarchy up!
        const nextPool = Math.max(configuredRerankPool, inputFinal);
        const nextK = Math.max(kBase, nextPool);
        
        setFormValue((prev: any) => ({
            ...prev,
            default_chat_chunks: nextK,
            advanced_config: {
                ...(prev.advanced_config || {}),
                rerank_pool_k: nextPool,
                final_context_k: inputFinal,
            },
        }));
    };

    const setAdvancedConfig = (patch: Record<string, any>) => {
        setFormValue((prev: any) => ({
            ...prev,
            advanced_config: {
                ...(prev.advanced_config || {}),
                ...patch,
            },
        }));
    };

    const numberInputClass = 'w-full p-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950/50 text-sm font-mono font-semibold focus:outline-none focus:ring-2 focus:ring-blue-500/30 focus:border-blue-400';
    const selectClass = 'w-full p-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950/50 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500/30 focus:border-blue-400';

    const renderReasoningButtons = (role: 'main' | 'worker' | 'keyword', reasoningType: 'instruct' | 'native' | 'hybrid') => {
        if (reasoningType === 'instruct') return null;
        const enableKey = `enable_reasoning_${role}` as const;
        const isEnabled = formValue[enableKey];

        return (
            <div className="flex items-center gap-1">
                {reasoningType === 'hybrid' && (
                    <button
                        type="button"
                        onClick={() => setFormValue((prev: any) => ({ ...prev, [enableKey]: !prev[enableKey] }))}
                        className={`flex items-center gap-1 px-2 py-1 rounded-md text-[10px] font-semibold transition-all duration-200 cursor-pointer select-none ${isEnabled ? 'bg-purple-500/15 text-purple-500 border border-purple-500/30' : 'bg-slate-100 dark:bg-slate-600/50 text-slate-400 border border-transparent hover:border-slate-300 dark:hover:border-slate-500'}`}
                    >
                        <Brain className="w-3 h-3" />
                        Think
                    </button>
                )}
                {reasoningType === 'native' && (
                    <span className="flex items-center gap-1 px-2 py-1 rounded-md text-[10px] font-semibold bg-amber-500/10 text-amber-600 border border-amber-500/20 select-none">
                        <Brain className="w-3 h-3" />
                        Always Thinks
                    </span>
                )}
                {role === 'main' && (isEnabled || reasoningType === 'native') && (
                    <button
                        type="button"
                        onClick={() => setFormValue((prev: any) => ({ ...prev, show_reasoning_main: !prev.show_reasoning_main }))}
                        className={`flex items-center gap-1 px-2 py-1 rounded-md text-[10px] font-semibold transition-all duration-200 cursor-pointer select-none ${formValue.show_reasoning_main !== false ? 'bg-blue-500/15 text-blue-500 border border-blue-500/30' : 'bg-slate-100 dark:bg-slate-600/50 text-slate-400 border border-transparent hover:border-slate-300 dark:hover:border-slate-500'}`}
                    >
                        {formValue.show_reasoning_main !== false ? <Eye className="w-3 h-3" /> : <EyeOff className="w-3 h-3" />}
                        Show
                    </button>
                )}
            </div>
        );
    };

    const professorCount = formValue.advanced_config?.professor_count ?? 1;
    const consensusMode = formValue.advanced_config?.consensus_mode ?? 'AND';
    const hasSecondary = professorCount === 2;

    const setProfessorCount = (count: number) => {
        const patch: Record<string, any> = { professor_count: count };
        if (count === 1) {
            patch.test_llm_model_secondary = null;
            patch.consensus_mode = 'AND';
        }
        setAdvancedConfig(patch);
    };

    // Reranker enable/disable (default true). When off, all 3 routes
    // (chunks, entities, fact_triples) are shut down.
    const rerankerEnabled = formValue.advanced_config?.reranker_enabled !== false;
    const setRerankerEnabled = (enabled: boolean) => {
        if (enabled) {
            setAdvancedConfig({ reranker_enabled: true });
        } else {
            setAdvancedConfig({
                reranker_enabled: false,
                rerank_chunks: false,
                rerank_entity_seeds: false,
                rerank_fact_triples: false,
            });
        }
    };

    return (
        <div className="w-full space-y-5 animate-in slide-in-from-bottom flex flex-col pt-2">
            <div className="px-1">
                <h2 className="text-xl font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-2 tracking-tight">
                    <Cpu className="w-5 h-5 text-blue-500" /> Engine & Limits
                </h2>
                <p className="text-sm text-slate-500 mt-1">Models, pipeline RAG, intake and competition.</p>
            </div>

            {/* “Significance” – “Significance” – “Significance” – “Inference” – “Inference” – “Inference” – “Inference” – “Inference” – “Inference” – “Inference” – “Inference” */}
            <SectionCard
                icon={<Zap className="w-4 h-4 text-amber-500" />}
                title="Models"
                description="Who operates the agent, investigation and rapid extraction."
            >
                <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                    <ModelRow
                        label="Architect"
                        title="Primary model: talk, plan and use tools."
                        value={formValue.default_chat_model}
                        onChange={(v) => handleChange({ target: { name: 'default_chat_model', value: v } } as any)}
                        right={renderReasoningButtons('main', mainType)}
                    />
                    <ModelRow
                        label="Investigator"
                        tone="text-blue-500"
                        title="Heavy rearguard for deep reading of long documents."
                        value={formValue.worker_agent_model || ''}
                        onChange={(v) => handleChange({ target: { name: 'worker_agent_model', value: v } } as any)}
                        right={renderReasoningButtons('worker', workerType)}
                    />
                    <ModelRow
                        label="Quick Extraction"
                        tone="text-emerald-500"
                        title="Overrun for bureaucratic tasks: keywords, corrections, columns."
                        value={formValue.keyword_extraction_model || ''}
                        onChange={(v) => handleChange({ target: { name: 'keyword_extraction_model', value: v } } as any)}
                        right={renderReasoningButtons('keyword', keywordType)}
                    />
                </div>
            </SectionCard>

            {/* ─────────── 2. RAG PIPELINE (Retrieval, Reranking, Budget) ─────────── */}
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">

                {/* 2.1 Recovery Funnel */}
                <SectionCard
                    icon={<Brain className="w-4 h-4 text-blue-500" />}
                    title="Recovery Funnel"
                    description="K-Base → Rerank Pool → Top-N (deliver to LLM)."
                >
                    <div className="grid grid-cols-3 gap-3">
                        <div className="space-y-1.5">
                            <FieldHeader label="K-Base" title="How many chunks to recover initially from the Vector Bank and BM25." />
                            <input
                                type="number"
                                name="default_chat_chunks"
                                min="3"
                                max="200"
                                step="1"
                                value={formValue.default_chat_chunks ?? 15}
                                onChange={(e) => setNumericFieldDraft('default_chat_chunks', e.target.value)}
                                onBlur={commitKBase}
                                className={`${numberInputClass} text-emerald-600 dark:text-emerald-400`}
                            />
                        </div>

                        <div className="space-y-1.5">
                            <FieldHeader label="Pool" title="How many Chunks (after retrieval) pass through the Rerank. It can be larger than K-Base thanks to retrieval_multiplier." />
                            <input
                                type="number"
                                min="3"
                                max="200"
                                step="1"
                                value={_readPoolK() ?? kBase}
                                onChange={(e) => setAdvancedConfig({ rerank_pool_k: e.target.value === '' ? '' : Number(e.target.value) })}
                                onBlur={commitRerankPool}
                                className={`${numberInputClass} ${rerankPoolTooHigh ? 'text-amber-600 dark:text-amber-400' : 'text-rose-600 dark:text-rose-400'}`}
                            />
                        </div>

                        <div className="space-y-1.5">
                            <FieldHeader label="Top-N" title="How many chunks survive the Rerank and enter the LLM prompt." />
                            <input
                                type="number"
                                min="3"
                                max="200"
                                step="1"
                                value={_readFinalK() ?? 8}
                                onChange={(e) => setAdvancedConfig({ final_context_k: e.target.value === '' ? '' : Number(e.target.value) })}
                                onBlur={commitFinalChunks}
                                className={`${numberInputClass} text-blue-600 dark:text-blue-400`}
                            />
                        </div>
                    </div>

                    <div className="rounded-xl bg-slate-50 dark:bg-slate-950/40 border border-slate-200 dark:border-slate-800 px-3 py-2 text-[11px] text-slate-500">
                        {rerankPoolTooHigh
                            ? <span className="text-amber-600 dark:text-amber-400">Pool larger than K-Base ({kBase}); it will adjust K-Base when saving.</span>
                            : <>Pipeline: K-Base <b className="text-emerald-600">{kBase}</b> → Pool <b className="text-rose-600">{effectiveRerankPool}</b> → Top-N <b className="text-blue-600">{effectiveFinalChunks}</b></>}
                    </div>

                    <div className="pt-3 border-t border-slate-100 dark:border-slate-800/70">
                        <div className="space-y-1.5">
                            <FieldHeader label="Tokens / chunk" title="Maximum size in tokens of each chunk sent to LLM (~4 chars/token). Total = Top-N × tokens." />
                            <input
                                type="number"
                                min="125"
                                max="2000"
                                step="125"
                                value={_readMaxChars() != null ? Math.round((_readMaxChars()) / 4) : 1000}
                                onChange={(e) => setAdvancedConfig({ max_chars_per_chunk: e.target.value === '' ? '' : (Number(e.target.value) * 4) })}
                                className={numberInputClass}
                            />
                            <p className="text-[11px] text-slate-400">
                                Total: {effectiveFinalChunks} × {Math.round((_readMaxChars() ?? 4000) / 4)} = <b>{(effectiveFinalChunks * Math.round((_readMaxChars() ?? 4000) / 4)).toLocaleString()}</b> tokens
                            </p>
                        </div>
                    </div>
                </SectionCard>

                {/* 2.2 Budget of Tokens */}
                <SectionCard
                    icon={<ShieldAlert className="w-4 h-4 text-purple-500" />}
                    title="Tokens budget"
                    description="How LLM divides attention between Chunks and Graph."
                >
                    <div className="space-y-1.5">
                        <FieldHeader label="Chunks" title="Rigid limit of tokens to accommodate the recovered texts (text_units)." />
                        <input type="number" name="max_token_for_text_unit" min="1000" max="128000" step="500" value={formValue.max_token_for_text_unit} onChange={handleChange} className={`${numberInputClass} text-blue-600 dark:text-blue-400`} />
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                        <div className="space-y-1.5">
                            <FieldHeader label="Local Graph" title="Token limit to inject Entities and Direct Relations into the prompt." />
                            <input type="number" min="0" max="128000" step="500" value={formValue.advanced_config?.max_token_for_local_context ?? 4000} onChange={(e) => setAdvancedConfig({ max_token_for_local_context: e.target.value === '' ? '' : Number(e.target.value) })} className={`${numberInputClass} text-purple-600 dark:text-purple-400`} />
                        </div>
                        <div className="space-y-1.5">
                            <FieldHeader label="Global Graph" title="Token limit for injecting Strategic Communities and Summary into the prompt." />
                            <input type="number" min="0" max="128000" step="500" value={formValue.advanced_config?.max_token_for_global_context ?? 4000} onChange={(e) => setAdvancedConfig({ max_token_for_global_context: e.target.value === '' ? '' : Number(e.target.value) })} className={`${numberInputClass} text-pink-600 dark:text-pink-400`} />
                        </div>
                    </div>
                </SectionCard>
            </div>

            {/* 2.3 Reranker (toggle on/off) */}
            <SectionCard
                icon={<Activity className="w-4 h-4 text-rose-500" />}
                title="Reranker"
                description="Reorder candidates before Top-N."
            >
                <ToggleRow
                    checked={rerankerEnabled}
                    onChange={setRerankerEnabled}
                    label="Enable reranker"
                    title="When off, the pipeline skips reordering. Top-N uses raw retrieval scores."
                    description="When active, reorder chunks/entities/triples using the model below. Off = faster but worse quality."
                />

                <div className={rerankerEnabled ? '' : 'opacity-50 pointer-events-none'}>
                    <div className="space-y-1.5">
                        <FieldHeader label="Model" title="Location: low HF weights (GPU/CPU). API: remote call." />
                        <select
                            value={_resolvedReranker}
                            onChange={(e) => setUnifiedReranker(e.target.value)}
                            className={`${selectClass} font-mono`}
                            disabled={!rerankerEnabled}
                        >
                            <option value="">— Select a reranker —</option>
                            <optgroup label="API (cloud, no download)">
                                {rerankerModels.filter((m) => m.kind === 'api').map((m) => (
                                    <option key={m.id} value={m.id}>
                                        {m.name} · {m.provider || 'api'} · {m.speed_tag}
                                    </option>
                                ))}
                            </optgroup>
                            <optgroup label="Local (HF + GPU/CPU)">
                                {rerankerModels.filter((m) => (m.kind ?? 'local') === 'local').map((m) => (
                                    <option key={m.id} value={m.id}>
                                        {m.name} · {m.params_m}M params · ~{m.ram_mb} MB · {m.speed_tag}
                                    </option>
                                ))}
                            </optgroup>
                        </select>

                        {selectedRerankerUnified ? (
                            <div className={`p-2.5 rounded-xl border text-[11px] text-slate-600 dark:text-slate-400 ${selectedIsLocal ? 'bg-slate-50 dark:bg-slate-950/40 border-slate-200 dark:border-slate-800' : 'bg-blue-50 dark:bg-blue-950/30 border-blue-100 dark:border-blue-900'}`}>
                                <div className="font-mono text-[10px] text-slate-500 mb-0.5">{selectedRerankerUnified.id}</div>
                                <div>{selectedRerankerUnified.notes}</div>
                                <div className="mt-1 text-[10px] text-slate-500">
                                    {selectedRerankerUnified.multilingual ? 'multilingual' : 'English'} ·{' '}
                                    {selectedIsLocal ? <><b>local</b> · {selectedRerankerUnified.params_m}M · ~{selectedRerankerUnified.ram_mb}MB</> : <><b>{selectedRerankerUnified.provider || 'api'}</b> · no download</>}
                                </div>
                            </div>
                        ) : _resolvedReranker ? (
                            <p className="text-[11px] text-slate-500">Model outside the catalogue: <code className="font-mono">{_resolvedReranker}</code></p>
                        ) : rerankerEnabled ? (
                            <p className="text-[11px] text-amber-600 dark:text-amber-400">No model selected: pipeline will use retrieval ranking.</p>
                        ) : null}
                    </div>

                    <div className="pt-3 mt-3 border-t border-slate-200 dark:border-slate-800 space-y-2">
                        <p className="text-[11px] text-slate-500">Routes (all use the same model):</p>
                        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                            <ToggleRow
                                checked={rerankerEnabled && (formValue.advanced_config?.rerank_chunks === undefined ? true : Boolean(formValue.advanced_config?.rerank_chunks))}
                                disabled={!rerankerEnabled || !selectedRerankerUnified}
                                onChange={(checked) => setAdvancedConfig({ rerank_chunks: checked })}
                                label="Chunks"
                                description={<span>Reorders Chunks before Top-N.</span>}
                            />
                            <ToggleRow
                                checked={rerankerEnabled && Boolean(formValue.advanced_config?.rerank_entity_seeds)}
                                disabled={!rerankerEnabled || !selectedRerankerUnified}
                                onChange={(checked) => setAdvancedConfig({ rerank_entity_seeds: checked })}
                                label="Entities"
                                description={<span>Reorders candidates from the <code className="font-mono">entities_vdb</code>.</span>}
                            />
                            <ToggleRow
                                checked={rerankerEnabled && Boolean(formValue.advanced_config?.rerank_fact_triples)}
                                disabled={!rerankerEnabled || !selectedRerankerUnified}
                                onChange={(checked) => setAdvancedConfig({ rerank_fact_triples: checked })}
                                label="Fact-triples"
                                description={<span>It requires active facts in the intake.</span>}
                            />
                        </div>
                    </div>
                </div>
            </SectionCard>

            {/* “Ask, say, say, say, say, “I love you. ” */}
            <SectionCard
                icon={<Zap className="w-4 h-4 text-purple-500" />}
                title="Context Compression"
                description="Compact the context before sending to the final LLM."
            >
                <ToggleRow
                    checked={!!formValue.advanced_config?.llm_context_compression_enabled}
                    onChange={(checked) => setAdvancedConfig({ llm_context_compression_enabled: checked })}
                    label="Enable compression before LLM"
                    title="In citable contexts preserves line tags and markers; only compresses the textual content of lines."
                    description="Backend calls the configured template to reduce text before the main LLM. Off = passes raw context."
                />

                <div className={`grid grid-cols-1 lg:grid-cols-3 gap-3 ${formValue.advanced_config?.llm_context_compression_enabled ? '' : 'opacity-50 pointer-events-none'}`}>
                    <div className="lg:col-span-2 space-y-1.5">
                        <FieldHeader label="Model" title="Model registered in Providers/APIs. For blocks with [ln:N]/[id_doc:...]/XML, keep delimiters intact." />
                        <HierarchicalModelSelector
                            value={formValue.advanced_config?.llm_context_compression_model || ''}
                            onChange={(v) => setAdvancedConfig({ llm_context_compression_model: v })}
                            modelType="chat"
                            placeholder="Select a compression model..."
                            rememberSelection={false}
                        />
                    </div>

                    <div className="space-y-1.5">
                        <FieldHeader label="Rate" title="0.5 = ~half of the content. Value sent as rate." />
                        <input
                            type="number"
                            min="0.05"
                            max="1"
                            step="0.05"
                            disabled={!formValue.advanced_config?.llm_context_compression_enabled}
                            value={formValue.advanced_config?.llm_context_compression_ratio ?? 0.5}
                            onChange={(e) => setAdvancedConfig({ llm_context_compression_ratio: e.target.value === '' ? '' : Number(e.target.value) })}
                            onBlur={() => {
                                const ratio = clampNumber(formValue.advanced_config?.llm_context_compression_ratio, 0.5, 0.05, 1);
                                setAdvancedConfig({ llm_context_compression_ratio: ratio });
                            }}
                            className={`${numberInputClass} text-purple-600 dark:text-purple-400`}
                        />
                    </div>
                </div>
            </SectionCard>

            {/* ÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂ ́ÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂÂ */}
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
                <SectionCard
                    icon={<Brain className="w-4 h-4 text-emerald-500" />}
                    title="Ingestion"
                    description="What to extract during upload."
                >
                    <ToggleRow
                        checked={Boolean(formValue.advanced_config?.fact_triples_enabled)}
                        onChange={(checked) => setAdvancedConfig({ fact_triples_enabled: checked })}
                        label="Extract atomic facts"
                        title="Extract triples (subject, predicate, object) during ingestion and index for direct retrieval."
                        description={<><b>+30-50% tokens</b> Ingestion. It can improve factoid questions.</>}
                    />
                </SectionCard>

                <SectionCard
                    icon={<Activity className="w-4 h-4 text-rose-500" />}
                    title="Competition"
                    description="Parallelism limits."
                >
                    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
                        <div className="space-y-1.5">
                            <FieldHeader label="Agent" title="Maximum tool calls before forcing final response (Agent Mode)." />
                            <select name="agent_max_iterations" value={formValue.agent_max_iterations || 0} onChange={handleChange} className={`${selectClass} font-semibold text-center`}>
                                <option value={0}>Auto</option>
                                <option value={3}>3</option>
                                <option value={5}>5</option>
                                <option value={8}>8</option>
                                <option value={15}>15</option>
                            </select>
                        </div>
                        <div className="space-y-1.5">
                            <FieldHeader label="LLM" title="Simultaneous calls to the inference provider." />
                            <input type="number" name="concurrent_requests_llm" min="1" max="100" value={formValue.concurrent_requests_llm || 8} onChange={handleChange} className={`${numberInputClass} text-center`} />
                        </div>
                        <div className="space-y-1.5">
                            <FieldHeader label="Embeddings" title="Simultaneous calls to the embedding provider." />
                            <input type="number" name="concurrent_requests_embedding" min="1" max="100" value={formValue.concurrent_requests_embedding || 24} onChange={handleChange} className={`${numberInputClass} text-center`} />
                        </div>
                        <div className="space-y-1.5">
                            <FieldHeader label="Rerank" title="Calls simultaneous to the reranker. Global limit to avoid 500 in rerank server self-hosted." />
                            <input type="number" name="concurrent_requests_rerank" min="1" max="32" value={formValue.concurrent_requests_rerank || 4} onChange={handleChange} className={`${numberInputClass} text-center`} />
                        </div>
                        <div className="space-y-1.5">
                            <FieldHeader label="PDF/OCR" title="Simultaneous heavy parse processes." />
                            <input type="number" name="concurrent_requests" min="1" max="50" value={formValue.concurrent_requests || 16} onChange={handleChange} className={`${numberInputClass} text-center`} />
                        </div>
                    </div>
                </SectionCard>
            </div>

            {/* “BENCHMARK VALUATION” (last — less frequent use) “Furthermore” “BENCHMARK VALUATION” – “BENCHMARK” */}
            <SectionCard
                icon={<Users className="w-4 h-4 text-pink-500" />}
                title="Benchmark Evaluation"
                description="Judge models for the QA (run_benchmark) accuracy test."
            >
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                    <ModelRow
                        label="Primary Judge"
                        tone="text-pink-500"
                        title="LLM main evaluation in test_qa_accuracy."
                        value={formValue.test_llm_model || ''}
                        onChange={(v) => handleChange({ target: { name: 'test_llm_model', value: v } } as any)}
                    />
                    <div className={hasSecondary ? '' : 'opacity-40 pointer-events-none'}>
                        <ModelRow
                            label="Secondary Judge"
                            tone="text-purple-500"
                            title="Second judge to stabilize the metric (consensus)."
                            value={formValue.advanced_config?.test_llm_model_secondary || ''}
                            onChange={(v) => setAdvancedConfig({ test_llm_model_secondary: v || null })}
                        />
                    </div>
                </div>

                <div className="flex flex-wrap items-center gap-4 pt-1">
                    <div className="flex items-center gap-2">
                        <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">Judges</span>
                        <div className="flex rounded-lg border border-slate-200 dark:border-slate-700 overflow-hidden">
                            <button
                                type="button"
                                onClick={() => setProfessorCount(1)}
                                className={`px-3 py-1.5 text-xs font-semibold transition-colors ${professorCount === 1 ? 'bg-blue-500 text-white' : 'bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-700'}`}
                            >1</button>
                            <button
                                type="button"
                                onClick={() => setProfessorCount(2)}
                                className={`px-3 py-1.5 text-xs font-semibold transition-colors ${professorCount === 2 ? 'bg-blue-500 text-white' : 'bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-700'}`}
                            >2</button>
                        </div>
                    </div>

                    {hasSecondary && (
                        <div className="flex items-center gap-2">
                            <span className="text-xs font-semibold uppercase tracking-wide text-slate-500 flex items-center gap-1">
                                <Scale className="w-3.5 h-3.5" />
                                Consensus
                            </span>
                            <div className="flex rounded-lg border border-slate-200 dark:border-slate-700 overflow-hidden">
                                <button
                                    type="button"
                                    onClick={() => setAdvancedConfig({ consensus_mode: 'AND' })}
                                    className={`px-3 py-1.5 text-xs font-semibold transition-colors ${consensusMode === 'AND' ? 'bg-rose-500 text-white' : 'bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-700'}`}
                                    title="More conservative, reduces false positives."
                                >AND</button>
                                <button
                                    type="button"
                                    onClick={() => setAdvancedConfig({ consensus_mode: 'OR' })}
                                    className={`px-3 py-1.5 text-xs font-semibold transition-colors ${consensusMode === 'OR' ? 'bg-emerald-500 text-white' : 'bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-700'}`}
                                    title="Just 1 say correct. More permissive, reduces false negatives."
                                >OR</button>
                            </div>
                        </div>
                    )}

                    <div className="flex items-center gap-2 ml-auto">
                        <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">Temp</span>
                        <input
                            type="number"
                            min="0"
                            max="2"
                            step="0.1"
                            value={formValue.advanced_config?.eval_temperature === undefined ? 0 : Number(formValue.advanced_config.eval_temperature)}
                            onChange={(e) => {
                                const v = e.target.value;
                                setAdvancedConfig({ eval_temperature: v === '' ? 0 : Math.max(0, Math.min(2, Number(v))) });
                            }}
                            title="0.0 = deterministic (recommended for reproduction). 0.7 = creative. It affects only the LLM of the answer — judges have their own time."
                            className={`w-20 ${numberInputClass} text-orange-600 dark:text-orange-400 text-center`}
                        />
                    </div>
                </div>

                <div className="rounded-xl bg-slate-50 dark:bg-slate-950/40 border border-slate-200 dark:border-slate-800 px-3 py-2 text-[11px] text-slate-500">
                    {professorCount === 1
                        ? <>Single evaluator — faster, lower cost.</>
                        : consensusMode === 'AND'
                            ? <><b className="text-rose-600 dark:text-rose-400">AND</b>: both must agree (conservative, reduces false positives).</>
                            : <><b className="text-emerald-600 dark:text-emerald-400">OR</b>: just 1 say correct (permissive, reduces false negatives).</>}
                </div>
            </SectionCard>
        </div>
    );
};
