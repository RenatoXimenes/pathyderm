import React, { useState, useEffect, useRef } from 'react';
import { RefreshCw, Layers, MessageSquare, Database, DollarSign, Activity, Settings, Plus, Trash2, Check, Loader2 } from 'lucide-react';
import { HierarchicalModelSelector } from '../components/common/HierarchicalModelSelector';

const API_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

const getAuthHeaders = () => {
    const token = localStorage.getItem('token');
    return {
        'Content-Type': 'application/json',
        'Authorization': token ? `Bearer ${token}` : ''
    };
};

interface UsageSummary {
    total_cost_usd: number;
    total_tokens: number;
    extraction_tokens: number;
    chat_tokens: number;
}

interface FolderAuditItem {
    folder_id: string;
    name: string;
    embedding_models: string[];
    extraction_models: string[];
    total_tokens: number;
    cost_usd: number;
    embedding_tokens: number;
    extraction_tokens: number;
    extraction_prompt_tokens: number;
    extraction_completion_tokens: number;
    embedding_cost: number;
    extraction_cost: number;
}

interface ThreadUsage {
    thread_uuid: string;
    title: string;
    models_used: string[];
    total_tokens: number;
    prompt_tokens: number;
    completion_tokens: number;
    cost_usd: number;
}

interface PricingConfig {
    [model: string]: { input: number; output: number; embedding?: number };
}

const AuditPage: React.FC = () => {
    const [summary, setSummary] = useState<UsageSummary | null>(null);
    const [byFolder, setByFolder] = useState<FolderAuditItem[]>([]);
    const [byThread, setByThread] = useState<ThreadUsage[]>([]);
    const [quote, setQuote] = useState<number>(5.50);
    const [isLoading, setIsLoading] = useState(true);
    const [currency, setCurrency] = useState<'USD' | 'BRL'>('BRL');
    const [activeTab, setActiveTab] = useState<'folders' | 'chats' | 'pricing'>('folders');
    
    // Pricing state
    const [pricing, setPricing] = useState<PricingConfig>({});
    const [isSaving, setIsSaving] = useState(false);
    const [saveSuccess, setSaveSuccess] = useState(false);
    
    // Selector State
    const [selectedNewModel, setSelectedNewModel] = useState<string>('');
    const [newModelInput, setNewModelInput] = useState<string>('');
    const [newModelOutput, setNewModelOutput] = useState<string>('');
    const [isFetchingPrice, setIsFetchingPrice] = useState(false);
    const openRouterCacheRef = useRef<Map<string, {prompt: string; completion: string}>>(new Map());
    const deepInfraCacheRef = useRef<Map<string, {input: number; output: number}>>(new Map());
    const litellmCacheRef = useRef<Map<string, {input: number; output: number}>>(new Map());
    const [newModelEmbedding, setNewModelEmbedding] = useState<string>('');

    const fetchData = async () => {
        setIsLoading(true);
        try {
            const quoteRes = await fetch(`${API_URL}/api/audit/quote`);
            const quoteData = await quoteRes.json();
            setQuote(quoteData.usd_to_brl || 5.50);

            const usageRes = await fetch(`${API_URL}/api/audit/usage`, {
                headers: getAuthHeaders()
            });
            const usageData = await usageRes.json();
            
            setSummary(usageData.summary);
            setByFolder(usageData.by_folder);
            setByThread(usageData.by_thread);

            const pricingRes = await fetch(`${API_URL}/api/audit/pricing`, {
                headers: getAuthHeaders()
            });
            const pricingData: PricingConfig = await pricingRes.json();

            // Fetch user settings to discover all configured models
            const settingsRes = await fetch(`${API_URL}/users/settings/api`, {
                headers: getAuthHeaders()
            });
            if (settingsRes.ok) {
                const settingsData = await settingsRes.json();
                const modelFields = [
                    settingsData.default_chat_model,
                    settingsData.secondary_chat_model,
                    settingsData.default_prompt_model,
                    settingsData.secondary_prompt_model,
                    settingsData.keyword_extraction_model,
                    settingsData.worker_agent_model,
                    settingsData.embedding_model,
                ];

                // Extract unique model slugs (format: "provider:modelId" → modelId)
                const configuredModels: { provider: string; modelId: string }[] = [];
                for (const raw of modelFields) {
                    if (!raw || raw === 'default') continue;
                    const parts = raw.split(':');
                    if (parts.length >= 2) {
                        const provider = parts[0];
                        const modelId = parts.slice(1).join(':');
                        if (modelId && !configuredModels.some(m => m.modelId === modelId)) {
                            configuredModels.push({ provider, modelId });
                        }
                    }
                }

                // Find models not yet in the pricing table (using substring matching like the backend)
                const missingModels = configuredModels.filter(({ modelId }) => {
                    const modelLower = modelId.toLowerCase();
                    return !Object.keys(pricingData).some(key => modelLower.includes(key.toLowerCase()) || key.toLowerCase().includes(modelLower));
                });

                if (missingModels.length > 0) {
                    // Check if any are OpenRouter models → fetch pricing
                    const hasOpenRouter = missingModels.some(m => m.provider === 'openrouter');
                    let orPricing = openRouterCacheRef.current;

                    if (hasOpenRouter && orPricing.size === 0) {
                        try {
                            const orRes = await fetch('https://openrouter.ai/api/v1/models');
                            if (orRes.ok) {
                                const orData = await orRes.json();
                                for (const m of (orData.data || [])) {
                                    if (m.pricing) {
                                        orPricing.set(m.id, {
                                            prompt: m.pricing.prompt || '0',
                                            completion: m.pricing.completion || '0',
                                        });
                                    }
                                }
                            }
                        } catch (err) {
                            console.warn('Failed to fetch OpenRouter pricing for auto-fill:', err);
                        }
                    }

                    // Check if any are DeepInfra models → fetch pricing
                    const hasDeepInfra = missingModels.some(m => m.provider === 'deepinfra');
                    let diPricing = deepInfraCacheRef.current;

                    if (hasDeepInfra && diPricing.size === 0) {
                        try {
                            const diRes = await fetch('https://api.deepinfra.com/models/list');
                            if (diRes.ok) {
                                const diData = await diRes.json();
                                for (const m of diData) {
                                    if (m.pricing && m.pricing.type === 'tokens' && m.model_name) {
                                        // cents_per_token → USD/1M = cents * 1M / 100
                                        const inputPer1M = (m.pricing.cents_per_input_token || 0) * 1_000_000 / 100;
                                        const outputPer1M = (m.pricing.cents_per_output_token || 0) * 1_000_000 / 100;
                                        diPricing.set(m.model_name, { input: inputPer1M, output: outputPer1M });
                                    }
                                }
                            }
                        } catch (err) {
                            console.warn('Failed to fetch DeepInfra pricing for auto-fill:', err);
                        }
                    }

                    // Add missing models to pricing table
                    const additions: PricingConfig = {};

                    // Helper: ensure LiteLLM cache is loaded (for providers without their own API)
                    const needsLiteLLM = missingModels.some(m => !['openrouter', 'deepinfra'].includes(m.provider));
                    if (needsLiteLLM && litellmCacheRef.current.size === 0) {
                        try {
                            const llRes = await fetch('https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json');
                            if (llRes.ok) {
                                const llData = await llRes.json();
                                for (const [key, val] of Object.entries(llData)) {
                                    const v = val as any;
                                    if (v && typeof v === 'object' && v.input_cost_per_token != null) {
                                        litellmCacheRef.current.set(key, {
                                            input: (v.input_cost_per_token || 0) * 1_000_000,
                                            output: (v.output_cost_per_token || 0) * 1_000_000,
                                        });
                                    }
                                }
                            }
                        } catch (err) {
                            console.warn('Failed to fetch LiteLLM pricing for auto-fill:', err);
                        }
                    }

                    // LiteLLM key lookup helper: tries exact, then prefixed
                    const litellmPrefixMap: Record<string, string> = {
                        openai: '', anthropic: '', gemini: 'gemini', deepseek: 'deepseek',
                    };
                    const findLiteLLM = (provider: string, modelId: string) => {
                        const llCache = litellmCacheRef.current;
                        // Try exact key
                        let match = llCache.get(modelId);
                        if (match) return match;
                        // Try with provider prefix
                        const prefix = litellmPrefixMap[provider] ?? provider;
                        if (prefix) {
                            match = llCache.get(`${prefix}/${modelId}`);
                            if (match) return match;
                        }
                        return null;
                    };

                    for (const { provider, modelId } of missingModels) {
                        if (provider === 'openrouter') {
                            const orMatch = orPricing.get(modelId);
                            if (orMatch) {
                                const inputPer1M = parseFloat((parseFloat(orMatch.prompt) * 1_000_000).toFixed(3));
                                const outputPer1M = parseFloat((parseFloat(orMatch.completion) * 1_000_000).toFixed(3));
                                additions[modelId] = { input: inputPer1M, output: outputPer1M, embedding: inputPer1M };
                                continue;
                            }
                        }
                        if (provider === 'deepinfra') {
                            const diMatch = diPricing.get(modelId);
                            if (diMatch) {
                                const inputPer1M = parseFloat(diMatch.input.toFixed(3));
                                const outputPer1M = parseFloat(diMatch.output.toFixed(3));
                                additions[modelId] = { input: inputPer1M, output: outputPer1M, embedding: inputPer1M };
                                continue;
                            }
                        }
                        // Fallback: LiteLLM community database
                        const llMatch = findLiteLLM(provider, modelId);
                        if (llMatch) {
                            const inputPer1M = parseFloat(llMatch.input.toFixed(3));
                            const outputPer1M = parseFloat(llMatch.output.toFixed(3));
                            additions[modelId] = { input: inputPer1M, output: outputPer1M, embedding: inputPer1M };
                            continue;
                        }
                        additions[modelId] = { input: 0, output: 0, embedding: 0 };
                    }

                    // Merge additions into pricing
                    const merged = { ...pricingData, ...additions };
                    setPricing(merged);
                    return; // avoid double-set below
                }
            }

            setPricing(pricingData);

        } catch (error) {
            console.error("Failed to load audit data:", error);
        } finally {
            setIsLoading(false);
        }
    };


    useEffect(() => {
        fetchData();
    }, []);

    // Auto-save logic debounced for pricing changes
    useEffect(() => {
        if (!pricing || Object.keys(pricing).length === 0) return;
        
        setIsSaving(true);
        const timerId = setTimeout(() => {
            fetch(`${API_URL}/api/audit/pricing`, {
                method: 'POST',
                headers: { ...getAuthHeaders(), 'Content-Type': 'application/json' },
                body: JSON.stringify({ models_pricing: pricing })
            }).then(() => {
                setIsSaving(false);
                setSaveSuccess(true);
                setTimeout(() => setSaveSuccess(false), 2000);
            }).catch(e => {
                console.error(e);
                setIsSaving(false);
            });
        }, 1500);
        
        return () => clearTimeout(timerId);
    }, [pricing]);

    const deleteLogs = async (folder_id?: string, thread_uuid?: string, deleteAll: boolean = false, forceGlobal: boolean = false) => {
        const descArea = forceGlobal ? 'the entire system (including chats and extraction)' : (activeTab === 'folders' ? 'folders' : 'conversations');
        if (!window.confirm(deleteAll ? `Delete all logs for ${descArea}?` : `Delete these cost records? This will reduce the displayed total.`)) return;
        
        try {
            await fetch(`${API_URL}/api/audit/logs`, {
                method: 'DELETE',
                headers: getAuthHeaders(),
                body: JSON.stringify({
                    folder_id: folder_id || null,
                    thread_uuid: thread_uuid || null,
                    delete_all: deleteAll,
                    type_filter: forceGlobal ? null : activeTab
                })
            });
            fetchData();
        } catch (error) {
            console.error("Failed to delete logs:", error);
        }
    };

    const formatMoney = (val: number) => {
        return currency === 'BRL' 
            ? new Intl.NumberFormat('en-US', {
                style: 'currency', currency: 'BRL', minimumFractionDigits: 3, maximumFractionDigits: 3 
              }).format(val * quote)
            : new Intl.NumberFormat('en-US', { 
                style: 'currency', currency: 'USD', minimumFractionDigits: 3, maximumFractionDigits: 3 
              }).format(val);
    };

    const handlePricingChange = (model: string, type: 'input'|'output'|'embedding', val: string) => {
        setPricing(prev => ({
            ...prev,
            [model]: {
                ...prev[model],
                [type]: parseFloat(val) || 0
            }
        }));
    };

    const handleSelectNewModelForPricing = async (val: string) => {
        // val is formatted as "provider:modelId", e.g. "openai:gpt-4o"
        const parts = val.split(':');
        const provider = parts.length > 1 ? parts[0] : '';
        const modelId = parts.length > 1 ? parts.slice(1).join(':') : val;
        setSelectedNewModel(modelId);

        // Auto-fetch pricing from OpenRouter, DeepInfra, or LiteLLM
        if (modelId) {
            setIsFetchingPrice(true);
            try {
                if (provider === 'openrouter') {
                    // Check cache first
                    let cached = openRouterCacheRef.current.get(modelId);
                    if (!cached && openRouterCacheRef.current.size === 0) {
                        const res = await fetch('https://openrouter.ai/api/v1/models');
                        if (res.ok) {
                            const data = await res.json();
                            for (const m of (data.data || [])) {
                                if (m.pricing) {
                                    openRouterCacheRef.current.set(m.id, {
                                        prompt: m.pricing.prompt || '0',
                                        completion: m.pricing.completion || '0',
                                    });
                                }
                            }
                        }
                        cached = openRouterCacheRef.current.get(modelId);
                    }
                    if (cached) {
                        const inputPer1M = (parseFloat(cached.prompt) * 1_000_000).toFixed(3);
                        const outputPer1M = (parseFloat(cached.completion) * 1_000_000).toFixed(3);
                        setNewModelInput(inputPer1M);
                        setNewModelOutput(outputPer1M);
                        setNewModelEmbedding(inputPer1M);
                    }
                } else if (provider === 'deepinfra') {
                    let cached = deepInfraCacheRef.current.get(modelId);
                    if (!cached && deepInfraCacheRef.current.size === 0) {
                        const res = await fetch('https://api.deepinfra.com/models/list');
                        if (res.ok) {
                            const data = await res.json();
                            for (const m of data) {
                                if (m.pricing && m.pricing.type === 'tokens' && m.model_name) {
                                    const inputPer1M = (m.pricing.cents_per_input_token || 0) * 1_000_000 / 100;
                                    const outputPer1M = (m.pricing.cents_per_output_token || 0) * 1_000_000 / 100;
                                    deepInfraCacheRef.current.set(m.model_name, { input: inputPer1M, output: outputPer1M });
                                }
                            }
                        }
                        cached = deepInfraCacheRef.current.get(modelId);
                    }
                    if (cached) {
                        setNewModelInput(cached.input.toFixed(3));
                        setNewModelOutput(cached.output.toFixed(3));
                        setNewModelEmbedding(cached.input.toFixed(3));
                    }
                } else {
                    // All other providers: fallback to LiteLLM
                    if (litellmCacheRef.current.size === 0) {
                        const res = await fetch('https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json');
                        if (res.ok) {
                            const llData = await res.json();
                            for (const [key, val] of Object.entries(llData)) {
                                const v = val as any;
                                if (v && typeof v === 'object' && v.input_cost_per_token != null) {
                                    litellmCacheRef.current.set(key, {
                                        input: (v.input_cost_per_token || 0) * 1_000_000,
                                        output: (v.output_cost_per_token || 0) * 1_000_000,
                                    });
                                }
                            }
                        }
                    }
                    // Lookup: try exact, then prefixed
                    const prefixMap: Record<string, string> = {
                        openai: '', anthropic: '', gemini: 'gemini', deepseek: 'deepseek',
                    };
                    const prefix = prefixMap[provider] ?? provider;
                    let cached = litellmCacheRef.current.get(modelId)
                        || (prefix ? litellmCacheRef.current.get(`${prefix}/${modelId}`) : null);
                    if (cached) {
                        setNewModelInput(cached.input.toFixed(3));
                        setNewModelOutput(cached.output.toFixed(3));
                        setNewModelEmbedding(cached.input.toFixed(3));
                    }
                }
            } catch (err) {
                console.warn(`Failed to fetch ${provider} pricing:`, err);
            } finally {
                setIsFetchingPrice(false);
            }
        }
    };

    const confirmAddNewModel = async () => {
        if (!selectedNewModel) return;

        const newPricingState = {
            ...pricing,
            [selectedNewModel]: { 
                input: parseFloat(newModelInput) || 0, 
                output: parseFloat(newModelOutput) || 0,
                embedding: parseFloat(newModelEmbedding) || 0
            }
        };

        setPricing(newPricingState);
        setSelectedNewModel('');
        setNewModelInput('');
        setNewModelOutput('');
        setNewModelEmbedding('');
    };

    const deleteModel = async (model: string) => {
        let newPricingState = {...pricing};
        delete newPricingState[model];
        setPricing(newPricingState);
    };

    const renameModel = (oldName: string, newName: string) => {
        if (!newName || newName === oldName) return;
        setPricing(prev => {
            const next = {...prev};
            next[newName] = next[oldName];
            delete next[oldName];
            return next;
        });
    };

    if (isLoading) {
        return (
            <div className="flex flex-col items-center justify-center h-full text-slate-500 dark:text-slate-400">
                <RefreshCw className="w-8 h-8 text-blue-500 animate-spin" />
                <p className="mt-4">Calculating cost audit...</p>
            </div>
        );
    }

    const tabClasses = (isActive: boolean) => isActive 
        ? "py-2 px-4 rounded-t-lg font-medium bg-white dark:bg-slate-800 text-blue-600 dark:text-blue-400 border-t border-l border-r border-slate-200 dark:border-slate-700 relative z-10 -mb-px transition-colors"
        : "py-2 px-4 rounded-t-lg font-medium text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors border border-transparent";

    return (
        <div className="flex flex-col h-full overflow-hidden p-2 sm:p-6 w-full max-w-7xl mx-auto">
            <div className="flex-none pb-8">
                <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
                    <div>
                        <h1 className="text-xl font-semibold tracking-tight flex items-center gap-2 text-slate-900 dark:text-slate-100">
                            <Activity className="w-5 h-5 text-slate-400" />
                            API Cost Audit
                        </h1>
                        <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                            Track real-time tokens and money spending on all folder and chat extracts.
                        </p>
                    </div>
                    <div>
                        <button 
                            onClick={() => deleteLogs(undefined, undefined, true, true)}
                            className="bg-white hover:bg-red-50 text-red-600 px-4 py-2 rounded-lg text-sm font-medium flex items-center gap-2 transition-colors border border-red-200 dark:bg-transparent dark:text-red-400 dark:border-red-900"
                        >
                            <Trash2 className="w-4 h-4" />
                            Reset Global System
                        </button>
                    </div>
                </div>
            </div>

            {/* Resumo */}
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">
                <div className="bg-white dark:bg-slate-800 rounded-lg p-5 border border-slate-200 dark:border-slate-700 shadow-sm flex items-center justify-between">
                    <div>
                        <p className="text-sm text-slate-500 dark:text-slate-400 mb-1 font-medium">Global Total Cost</p>
                        <h2 className="text-2xl font-semibold text-emerald-600 dark:text-emerald-400">{formatMoney(summary?.total_cost_usd || 0)}</h2>
                    </div>
                    <div className="p-3 bg-emerald-50 dark:bg-slate-900/50 rounded-full border border-emerald-100 dark:border-slate-700">
                        <DollarSign className="w-6 h-6 text-emerald-600 dark:text-emerald-500" />
                    </div>
                </div>
                
                <div className="bg-white dark:bg-slate-800 rounded-lg p-5 border border-slate-200 dark:border-slate-700 shadow-sm flex items-center justify-between">
                    <div>
                        <p className="text-sm text-slate-500 dark:text-slate-400 mb-1 font-medium">Total Tokens (System)</p>
                        <h2 className="text-2xl font-semibold text-blue-600 dark:text-blue-400">{(summary?.total_tokens || 0).toLocaleString()}</h2>
                    </div>
                    <div className="p-3 bg-blue-50 dark:bg-slate-900/50 rounded-full border border-blue-100 dark:border-slate-700">
                        <Database className="w-6 h-6 text-blue-600 dark:text-blue-500" />
                    </div>
                </div>
                
                <div className="bg-white dark:bg-slate-800 rounded-lg p-5 border border-slate-200 dark:border-slate-700 shadow-sm flex items-center justify-between">
                    <div>
                        <p className="text-sm text-slate-500 dark:text-slate-400 mb-1 font-medium">Extraction Tokens (AGI)</p>
                        <h2 className="text-2xl font-semibold text-amber-600 dark:text-amber-400">{(summary?.extraction_tokens || 0).toLocaleString()}</h2>
                    </div>
                    <div className="p-3 bg-amber-50 dark:bg-slate-900/50 rounded-full border border-amber-100 dark:border-slate-700">
                        <Layers className="w-6 h-6 text-amber-600 dark:text-amber-500" />
                    </div>
                </div>

                <div className="bg-white dark:bg-slate-800 rounded-lg p-5 border border-slate-200 dark:border-slate-700 shadow-sm flex items-center justify-between">
                    <div>
                        <p className="text-sm text-slate-500 dark:text-slate-400 mb-1 font-medium">Chat Tokens</p>
                        <h2 className="text-2xl font-semibold text-purple-600 dark:text-purple-400">{(summary?.chat_tokens || 0).toLocaleString()}</h2>
                    </div>
                    <div className="p-3 bg-purple-50 dark:bg-slate-900/50 rounded-full border border-purple-100 dark:border-slate-700">
                        <MessageSquare className="w-6 h-6 text-purple-600 dark:text-purple-500" />
                    </div>
                </div>
            </div>

            {/* Controle Moeda */}
            <div className="mb-4 flex flex-col sm:flex-row gap-4 items-start sm:items-center justify-between">
                <div className="flex border border-slate-200 dark:border-slate-700 rounded-lg overflow-hidden bg-white dark:bg-slate-800 w-max shadow-sm">
                    <button
                        onClick={() => setCurrency('BRL')}
                        className={`px-4 py-2 text-sm font-medium transition-colors ${
                            currency === 'BRL' 
                            ? 'bg-blue-50/50 dark:bg-slate-700 text-blue-600 dark:text-white border-b-2 border-blue-600' 
                            : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-50 dark:hover:bg-slate-700/50 border-b-2 border-transparent'
                        }`}
                    >
                        Real (R$)
                    </button>
                    <button
                        onClick={() => setCurrency('USD')}
                        className={`px-4 py-2 text-sm font-medium transition-colors border-l border-slate-200 dark:border-slate-700 ${
                            currency === 'USD' 
                            ? 'bg-blue-50/50 dark:bg-slate-700 text-blue-600 dark:text-white border-b-2 border-blue-600' 
                            : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-50 dark:hover:bg-slate-700/50 border-b-2 border-transparent'
                        }`}
                    >
                        Dollar ($)
                    </button>
                </div>
                {currency === 'BRL' && (
                    <div className="text-sm text-slate-500 dark:text-slate-400 italic bg-blue-50 dark:bg-slate-800/50 px-3 py-1.5 rounded-full border border-blue-100 dark:border-slate-700/50">
                        Reference rate: 1 USD = {new Intl.NumberFormat('en-US', { style: 'currency', currency: 'BRL' }).format(quote)}
                    </div>
                )}
            </div>

            <div className="flex gap-2 border-b border-slate-200 dark:border-slate-700 flex-shrink-0">
                <button
                    className={tabClasses(activeTab === 'folders')}
                    onClick={() => setActiveTab('folders')}
                >
                    Folder Extracts
                </button>
                <button
                    className={tabClasses(activeTab === 'chats')}
                    onClick={() => setActiveTab('chats')}
                >
                    Conversas (Chat)
                </button>
                <button
                    className={`${tabClasses(activeTab === 'pricing')} ml-auto flex items-center pr-1`}
                    onClick={() => setActiveTab('pricing')}
                >
                    <Settings className="w-4 h-4 mr-2"/> <span className="hidden sm:inline">Prices / Models</span>
                </button>
            </div>

            <div className="flex-1 overflow-y-auto min-h-0 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-b-lg rounded-tl-none rounded-tr-lg shadow-sm border-t-0 p-0 relative z-0">
                {activeTab === 'folders' && (
                    <div className="overflow-x-auto">
                        <div className="flex justify-between items-center p-4 border-b border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800/50">
                            <div></div>
                            <button onClick={() => deleteLogs(undefined, undefined, true)} className="flex items-center gap-2 px-3 py-1.5 text-xs font-medium text-red-600 bg-red-50 hover:bg-red-100 dark:bg-red-900/30 dark:text-red-400 dark:hover:bg-red-900/50 rounded transition-colors">
                                <Trash2 className="w-3 h-3" /> Clear All Displayed
                            </button>
                        </div>
                        <table className="w-full text-left">
                            <thead className="bg-slate-50 dark:bg-slate-900/50 border-b border-slate-200 dark:border-slate-700">
                                <tr>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300">Folder / Corpus</th>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300">Model(s)</th>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300 text-right">Embedding</th>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300 text-right">Input LLM</th>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300 text-right">Output LLM</th>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300 text-right">Total Tokens</th>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300 text-right">Total Cost</th>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300 text-right"></th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                                {byFolder.length === 0 ? (
                                    <tr>
                                        <td colSpan={5} className="px-6 py-8 text-center text-slate-500 dark:text-slate-400">No costs recorded in folders.</td>
                                    </tr>
                                ) : (
                                    byFolder.flatMap(f => {
                                        const rows = [];
                                        
                                        if (f.embedding_tokens > 0 || (f.embedding_tokens === 0 && f.extraction_tokens === 0)) {
                                            rows.push(
                                                <tr key={`${f.folder_id}-emb`} className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors">
                                                    <td className="px-6 py-4 font-medium text-slate-800 dark:text-slate-200">{f.name || 'Root/No Folder'} <span className="text-xs text-slate-400 font-normal ml-2 bg-slate-100 dark:bg-slate-700 px-2 py-0.5 rounded">Embedding</span></td>
                                                    <td className="px-6 py-4 text-slate-600 dark:text-slate-400 text-xs">{(f.embedding_models || []).join(', ') || 'N/A'}</td>
                                                    <td className="px-6 py-4 text-slate-600 dark:text-slate-400 text-right">{f.embedding_tokens.toLocaleString()}</td>
                                                    <td className="px-6 py-4 text-slate-600 dark:text-slate-400 text-right">-</td>
                                                    <td className="px-6 py-4 text-slate-600 dark:text-slate-400 text-right">-</td>
                                                    <td className="px-6 py-4 text-slate-600 dark:text-slate-400 font-medium text-right">{f.embedding_tokens.toLocaleString()}</td>
                                                    <td className="px-6 py-4 text-slate-800 dark:text-emerald-400 font-semibold text-right">{formatMoney(f.embedding_cost)}</td>
                                                    <td className="px-6 py-4 text-right">
                                                        {rows.length === 0 && (
                                                            <button onClick={() => deleteLogs(f.folder_id)} className="p-1.5 text-slate-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 rounded transition-colors" title="Clear all logs in this folder (Do not delete folder)">
                                                                <Trash2 className="w-4 h-4" />
                                                            </button>
                                                        )}
                                                    </td>
                                                </tr>
                                            );
                                        }
                                        
                                        if (f.extraction_tokens > 0) {
                                            rows.push(
                                                <tr key={`${f.folder_id}-ext`} className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors">
                                                    <td className="px-6 py-4 font-medium text-slate-800 dark:text-slate-200">{f.name || 'Root/No Folder'} <span className="text-xs text-amber-500 font-normal ml-2 bg-amber-50 dark:bg-amber-900/20 px-2 py-0.5 rounded">LLM Extraction</span></td>
                                                    <td className="px-6 py-4 text-slate-600 dark:text-slate-400 text-xs">{(f.extraction_models || []).join(', ') || 'N/A'}</td>
                                                    <td className="px-6 py-4 text-slate-600 dark:text-slate-400 text-right">-</td>
                                                    <td className="px-6 py-4 text-slate-600 dark:text-slate-400 text-right">{f.extraction_prompt_tokens?.toLocaleString() || '-'}</td>
                                                    <td className="px-6 py-4 text-slate-600 dark:text-slate-400 text-right">{f.extraction_completion_tokens?.toLocaleString() || '-'}</td>
                                                    <td className="px-6 py-4 text-slate-600 dark:text-slate-400 font-medium text-right">{f.extraction_tokens.toLocaleString()}</td>
                                                    <td className="px-6 py-4 text-slate-800 dark:text-emerald-400 font-semibold text-right">{formatMoney(f.extraction_cost)}</td>
                                                    <td className="px-6 py-4 text-right">
                                                        {rows.length === 0 && (
                                                            <button onClick={() => deleteLogs(f.folder_id)} className="p-1.5 text-slate-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 rounded transition-colors" title="Clear all logs in this folder (Do not delete folder)">
                                                                <Trash2 className="w-4 h-4" />
                                                            </button>
                                                        )}
                                                    </td>
                                                </tr>
                                            );
                                        }

                                        return rows;
                                    })
                                )}
                            </tbody>
                        </table>
                    </div>
                )}

                {activeTab === 'chats' && (
                    <div className="overflow-x-auto">
                        <div className="flex justify-between items-center p-4 border-b border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800/50">
                            <div></div>
                            <button onClick={() => deleteLogs(undefined, undefined, true)} className="flex items-center gap-2 px-3 py-1.5 text-xs font-medium text-red-600 bg-red-50 hover:bg-red-100 dark:bg-red-900/30 dark:text-red-400 dark:hover:bg-red-900/50 rounded transition-colors">
                                <Trash2 className="w-3 h-3" /> Clear All Displayed
                            </button>
                        </div>
                        <table className="w-full text-left">
                            <thead className="bg-slate-50 dark:bg-slate-900/50 border-b border-slate-200 dark:border-slate-700">
                                <tr>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300">Chat Topic</th>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300">Model(s)</th>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300 text-right">Input LLM</th>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300 text-right">Output LLM</th>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300 text-right">Total Tokens</th>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300 text-right">Total Cost</th>
                                    <th className="px-6 py-4 text-sm font-semibold text-slate-700 dark:text-slate-300 text-right"></th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                                {byThread.length === 0 ? (
                                    <tr>
                                        <td colSpan={3} className="px-6 py-8 text-center text-slate-500 dark:text-slate-400">No cost recorded in conversations.</td>
                                    </tr>
                                ) : (
                                    byThread.map((t, idx) => (
                                        <tr key={idx} className="hover:bg-slate-50 dark:hover:bg-slate-700/30 transition-colors">
                                            <td className="px-6 py-4 text-slate-800 dark:text-slate-200 flex items-center gap-3">
                                                <MessageSquare className="w-4 h-4 text-slate-400 dark:text-slate-500" />
                                                <span className={(t.title === "Untitled Chat" || t.title === "Chat Sem Título") ? "italic text-slate-500" : "font-medium"}>{t.title}</span>
                                            </td>
                                            <td className="px-6 py-4 text-slate-600 dark:text-slate-400 text-xs">{(t.models_used || []).join(', ')}</td>
                                            <td className="px-6 py-4 text-slate-600 dark:text-slate-400 text-right">{t.prompt_tokens?.toLocaleString() || '-'}</td>
                                            <td className="px-6 py-4 text-slate-600 dark:text-slate-400 text-right">{t.completion_tokens?.toLocaleString() || '-'}</td>
                                            <td className="px-6 py-4 text-purple-600 dark:text-purple-400 text-right font-medium">{t.total_tokens.toLocaleString()}</td>
                                            <td className="px-6 py-4 text-emerald-600 dark:text-emerald-400 text-right font-semibold">{formatMoney(t.cost_usd)}</td>
                                            <td className="px-6 py-4 text-right">
                                                <button onClick={() => deleteLogs(undefined, t.thread_uuid)} className="p-1.5 text-slate-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 rounded transition-colors" title="Clear logs of this conversation (Do not delete conversation)">
                                                    <Trash2 className="w-4 h-4" />
                                                </button>
                                            </td>
                                        </tr>
                                    ))
                                )}
                            </tbody>
                        </table>
                    </div>
                )}

                {activeTab === 'pricing' && (
                    <div className="p-4 sm:p-6">
                        <div className="flex flex-col md:flex-row justify-between items-start md:items-center mb-6 gap-4">
                            <div>
                                <h3 className="text-lg font-medium text-slate-800 dark:text-slate-100 mb-1">Tariff Table (Base USD / 1 Million Tokens)</h3>
                                <p className="text-sm text-slate-500 dark:text-slate-400">Fees are saved automatically after any modification.</p>
                            </div>
                            <div className="flex items-center">
                                {isSaving ? <span className="text-sm text-slate-500 flex items-center gap-2"><RefreshCw className="w-4 h-4 animate-spin"/> Saving...</span>
                                : saveSuccess ? <span className="text-sm text-emerald-600 flex items-center gap-2"><Check className="w-4 h-4"/> Auto save</span> : null}
                            </div>
                        </div>
                        
                        <div className="overflow-hidden border border-slate-200 dark:border-slate-700 rounded-lg shadow-sm">
                            <table className="w-full text-left bg-white dark:bg-slate-900/50">
                                <thead className="bg-slate-50 dark:bg-slate-800 border-b border-slate-200 dark:border-slate-700">
                                    <tr>
                                        <th className="px-4 py-3 text-sm font-semibold text-slate-700 dark:text-slate-300 w-1/3">Template (name pattern)</th>
                                        <th className="px-4 py-3 text-sm font-semibold text-slate-700 dark:text-slate-300">Input Cost (USD) / 1M</th>
                                        <th className="px-4 py-3 text-sm font-semibold text-slate-700 dark:text-slate-300">Output Cost (USD) / 1M</th>
                                        <th className="px-4 py-3 text-sm font-semibold text-slate-700 dark:text-slate-300">Embd Cost (USD) / 1M</th>
                                        <th className="px-4 py-3 text-sm font-semibold text-slate-700 dark:text-slate-300 text-right">Action</th>
                                    </tr>
                                </thead>
                                <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                                    {Object.entries(pricing).map(([modelName, priceConfig], idx) => (
                                        <tr key={idx}>
                                            <td className="px-4 py-3">
                                                <input 
                                                    type="text" 
                                                    value={modelName}
                                                    onChange={(e) => renameModel(modelName, e.target.value)}
                                                    className="w-full bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-600 rounded px-3 py-2 text-sm text-slate-800 dark:text-slate-100 focus:outline-none focus:border-blue-500 focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500"
                                                />
                                            </td>
                                            <td className="px-4 py-3">
                                                <div className="relative">
                                                    <span className="absolute left-3 top-2.5 text-slate-400 dark:text-slate-500 text-sm font-medium">$</span>
                                                    <input 
                                                        type="number" 
                                                        step="0.01"
                                                        value={priceConfig.input}
                                                        onChange={(e) => handlePricingChange(modelName, 'input', e.target.value)}
                                                        className="w-full bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-600 rounded pl-7 pr-3 py-2 text-sm text-slate-800 dark:text-slate-100 focus:outline-none focus:border-blue-500 focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500"
                                                    />
                                                </div>
                                            </td>
                                            <td className="px-4 py-3">
                                                <div className="relative">
                                                    <span className="absolute left-3 top-2.5 text-slate-400 dark:text-slate-500 text-sm font-medium">$</span>
                                                    <input 
                                                        type="number" 
                                                        step="0.01"
                                                        value={priceConfig.output}
                                                        onChange={(e) => handlePricingChange(modelName, 'output', e.target.value)}
                                                        className="w-full bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-600 rounded pl-7 pr-3 py-2 text-sm text-slate-800 dark:text-slate-100 focus:outline-none focus:border-blue-500 focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500"
                                                    />
                                                </div>
                                            </td>
                                            <td className="px-4 py-3">
                                                <div className="relative">
                                                    <span className="absolute left-3 top-2.5 text-slate-400 dark:text-slate-500 text-sm font-medium">$</span>
                                                    <input 
                                                        type="number" 
                                                        step="0.01"
                                                        value={priceConfig.embedding || 0}
                                                        onChange={(e) => handlePricingChange(modelName, 'embedding', e.target.value)}
                                                        className="w-full bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-600 rounded pl-7 pr-3 py-2 text-sm text-slate-800 dark:text-slate-100 focus:outline-none focus:border-blue-500 focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500"
                                                    />
                                                </div>
                                            </td>
                                            <td className="px-4 py-3 text-right">
                                                <button onClick={() => deleteModel(modelName)} className="p-2 text-slate-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 rounded transition-colors" title="Remove">
                                                    <Trash2 className="w-4 h-4" />
                                                </button>
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                            {/* Add Model Area */}
                            <div className="p-5 border-t border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50 flex flex-col items-start gap-4">
                                <span className="text-sm font-semibold text-slate-700 dark:text-slate-300">Add new model and its pricing</span>
                                <div className="flex flex-col md:flex-row items-center gap-3 w-full">
                                    <div className="flex-1 w-full relative z-50">
                                        <HierarchicalModelSelector
                                            value={selectedNewModel ? `custom:${selectedNewModel}` : ''}
                                            onChange={handleSelectNewModelForPricing}
                                            placeholder="Select from the list to add..."
                                            rememberSelection={false}
                                        />
                                    </div>
                                    <span className="text-sm text-slate-400 font-medium">or</span>
                                    <input 
                                        type="text" 
                                        placeholder="Manual name..."
                                        value={selectedNewModel}
                                        onChange={(e) => setSelectedNewModel(e.target.value)}
                                        className="w-full md:w-36 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-600 rounded px-3 py-2 text-sm text-slate-800 dark:text-slate-100 focus:outline-none focus:border-blue-500"
                                    />
                                    <div className="flex flex-wrap items-center gap-2 w-full md:w-auto">
                                        <div className={`flex items-center gap-1 bg-white dark:bg-slate-800 border rounded px-2 transition-colors ${newModelInput ? 'border-emerald-400 dark:border-emerald-600' : 'border-slate-200 dark:border-slate-600'}`}>
                                            <span className="text-slate-500 dark:text-slate-400 text-xs font-semibold">$</span>
                                            <input 
                                                type="number" 
                                                placeholder="Input / 1M"
                                                value={newModelInput}
                                                onChange={(e) => setNewModelInput(e.target.value)}
                                                className="w-24 bg-transparent py-2 text-sm text-slate-800 dark:text-slate-100 focus:outline-none"
                                            />
                                        </div>
                                        <div className={`flex items-center gap-1 bg-white dark:bg-slate-800 border rounded px-2 transition-colors ${newModelOutput ? 'border-emerald-400 dark:border-emerald-600' : 'border-slate-200 dark:border-slate-600'}`}>
                                            <span className="text-slate-500 dark:text-slate-400 text-xs font-semibold">$</span>
                                            <input 
                                                type="number" 
                                                placeholder="Output / 1M"
                                                value={newModelOutput}
                                                onChange={(e) => setNewModelOutput(e.target.value)}
                                                className="w-20 bg-transparent py-2 text-sm text-slate-800 dark:text-slate-100 focus:outline-none"
                                            />
                                        </div>
                                        <div className={`flex items-center gap-1 bg-white dark:bg-slate-800 border rounded px-2 transition-colors ${newModelEmbedding ? 'border-emerald-400 dark:border-emerald-600' : 'border-slate-200 dark:border-slate-600'}`}>
                                            <span className="text-slate-500 dark:text-slate-400 text-xs font-semibold">$</span>
                                            <input 
                                                type="number" 
                                                placeholder="Embd / 1M"
                                                value={newModelEmbedding}
                                                onChange={(e) => setNewModelEmbedding(e.target.value)}
                                                className="w-20 bg-transparent py-2 text-sm text-slate-800 dark:text-slate-100 focus:outline-none"
                                            />
                                        </div>
                                        {isFetchingPrice && (
                                            <span className="flex items-center gap-1 text-xs text-blue-500 dark:text-blue-400 animate-pulse">
                                                <Loader2 className="w-3 h-3 animate-spin" /> Looking for a price...
                                            </span>
                                        )}
                                        <button
                                            onClick={confirmAddNewModel}
                                            disabled={!selectedNewModel}
                                            className="flex items-center justify-center gap-1 px-4 py-2 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed rounded transition-colors"
                                        >
                                            <Plus className="w-4 h-4" /> Add
                                        </button>
                                    </div>
                                </div>
                            </div>
                        </div>

                        <div className="mt-6 p-4 bg-blue-50/50 dark:bg-blue-900/10 border border-blue-100 dark:border-blue-900/30 rounded-lg">
                            <h4 className="text-sm font-semibold text-blue-800 dark:text-blue-300 mb-2">How does model research work?</h4>
                            <p className="text-sm text-blue-700/80 dark:text-blue-200/70 mb-2">
                                During a model call, the system scans the table above to see if the official name of the model contains the set key.
                                For example, if API calls <code>gpt-4o-mini-2024-07-18</code>, it will use the configured table for <code>gpt-4o-mini</code>.
                            </p>
                        </div>
                    </div>
                )}
            </div>
        </div>
    );
};

export default AuditPage;
