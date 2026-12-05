import React, { useState, useEffect, useMemo, useRef } from 'react';
import ReactDOM from 'react-dom';
import { Button, Modal } from '../UI/UI'; // eslint-disable-next-line @typescript-eslint/no-unused-vars
import { X, Check, Loader2, AlertCircle, Search, Plus, ChevronRight, Settings2, Globe } from 'lucide-react';
import api from '../../services/api';
import { useModels } from '../../hooks/useModels';

type CustomModelProfile = {
    id: string;
    label?: string;
    base_url?: string;
    model?: string;
    api_key?: string;
};

// Provider metadata
export const PROVIDER_META: Record<string, {
    keyField?: string;
    keyLabel?: string;
    hasOAuth?: boolean;
    oauthId?: string;
    oauthLabel?: string;
    oauthHint?: string;
    apiKeyHint?: string;
    description?: string;
    link?: string;
    linkLabel?: string;
    extraFields?: { name: string; label: string; placeholder?: string }[];
    hasGoogleDrive?: boolean;
}> = {
    openai: {
        keyField: 'openai_api_key', hasOAuth: true, oauthId: 'openai', oauthLabel: 'ChatGPT Plus',
        oauthHint: 'Access to Codex (free GPT via ChatGPT Plus) models only.',
        apiKeyHint: 'Full access to all OpenAI models (GPT-4o, o1, o3, etc).',
    },
    gemini: {
        keyField: 'gemini_api_key', hasOAuth: true, oauthId: 'gemini', oauthLabel: 'Gemini CLI', hasGoogleDrive: true,
        oauthHint: 'Access via Gemini CLI (models limited by OAuth session).',
        apiKeyHint: 'Access to all Gemini models via API key.',
    },
    deepseek: { keyField: 'deepseek_api_key' },
    deepinfra: { keyField: 'deepinfra_api_key', keyLabel: 'API Key' },
    openrouter: {
        keyField: 'openrouter_api_key',
        description: 'Access hundreds of models from different providers.',
        link: 'https://openrouter.ai', linkLabel: 'openrouter.ai',
    },
    moonshot: {
        keyField: 'moonshot_api_key',
        description: 'Moonshot AI Kimi models.',
        link: 'https://platform.moonshot.cn', linkLabel: 'platform.moonshot.cn',
    },
    anthropic: {
        keyField: 'anthropic_api_key',
        description: 'Claude models from Anthropic.',
        link: 'https://console.anthropic.com', linkLabel: 'console.anthropic.com',
    },
    custom: {
        keyField: 'custom_api_key',
        extraFields: [
            { name: 'custom_api_base_url', label: 'Base URL', placeholder: 'https://api.example.com/v1' },
            { name: 'custom_api_model', label: 'Model Name', placeholder: 'gpt-4' },
        ],
    },
    mimo: {
        keyField: 'mimo_api_key',
        extraFields: [
            { name: 'mimo_model', label: 'Default Model', placeholder: 'mimo-v2-flash' },
        ],
    },
    zai: {
        keyField: 'zai_api_key',
        description: 'GLM-OCR Layout Parsing for extracting text from scanned documents.',
        link: 'https://open.bigmodel.cn', linkLabel: 'open.bigmodel.cn',
    },
    jina: {
        keyField: 'jina_api_key',
        description: 'Jina Embeddings and APIs focused on vector search and optimization.',
        link: 'https://jina.ai', linkLabel: 'jina.ai',
    },
    mistral: {
        keyField: 'mistral_api_key',
        description: 'High performance open weight models from Mistral AI.',
        link: 'https://console.mistral.ai', linkLabel: 'console.mistral.ai',
    },
    cohere: {
        keyField: 'cohere_api_key',
        description: 'Command R+ and advanced models for corporate RAG.',
        link: 'https://dashboard.cohere.com', linkLabel: 'dashboard.cohere.com',
    },
    xai: {
        keyField: 'xai_api_key',
        description: 'Access to the xAI Grok models with rapid inference.',
        link: 'https://console.x.ai', linkLabel: 'console.x.ai',
    },
    perplexity: {
        keyField: 'perplexity_api_key',
        description: 'Sonar models with integrated web access.',
        link: 'https://www.perplexity.ai/settings/api', linkLabel: 'perplexity.ai/settings',
    },
    groq: {
        keyField: 'groq_api_key',
        description: 'Ultra-rapid LPU inference to open LLMs.',
        link: 'https://console.groq.com/keys', linkLabel: 'console.groq.com',
    },
    sambanova: {
        keyField: 'sambanova_api_key',
        description: 'RDU accelerators for extremely high structured performance.',
        link: 'https://cloud.sambanova.ai', linkLabel: 'cloud.sambanova.ai',
    },
    together: {
        keyField: 'together_api_key',
        description: 'Platform for dozens of open source models.',
        link: 'https://api.together.xyz', linkLabel: 'api.together.xyz',
    },
    fireworks: {
        keyField: 'fireworks_api_key',
        description: 'Fastest inference in the world and experimental models.',
        link: 'https://fireworks.ai', linkLabel: 'fireworks.ai',
    },
    siliconflow: {
        keyField: 'siliconflow_api_key',
        description: 'Economic access to global models based in Asia.',
        link: 'https://cloud.siliconflow.cn', linkLabel: 'cloud.siliconflow.cn',
    },
    huggingface: {
        keyField: 'huggingface_api_key',
        description: 'Hugging Face Inference Endpoints.',
        link: 'https://huggingface.co/settings/tokens', linkLabel: 'huggingface.co',
    },
    aws: {
        keyField: 'aws_access_key',
        description: 'AWS Bedrock for foundation models at Cloud.',
        extraFields: [
            { name: 'aws_secret_key', label: 'AWS Secret Key' },
            { name: 'aws_region', label: 'AWS Region', placeholder: 'us-east-1' }
        ]
    },
    azure: {
        keyField: 'azure_api_key',
        description: 'Microsoft Azure AI Foundry.',
        extraFields: [
            { name: 'azure_endpoint', label: 'Azure Endpoint', placeholder: 'https://your-resource.openai.azure.com' }
        ]
    },
    ollama: {
        keyField: '',
        description: 'Models running locally on your computer.',
        extraFields: [
            { name: 'ollama_base_url', label: 'Base URL', placeholder: 'http://localhost:11434/v1' }
        ]
    },
};

interface ProviderDetailModalProps {
    isOpen: boolean;
    onClose: () => void;
    providerId: string;
    providerName: string;
    formValue: any;
    handleChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => void;
    setFormValue: React.Dispatch<React.SetStateAction<any>>;

    onOAuth: (providerId: string) => void;
    onDisconnectOAuth: (providerId: string) => void;
    authLoading: string | null;
    onRemoveModel: (modelId: string) => void;
    onRemoveModels?: (modelIds: string[]) => void;
    onAddModels: (modelIds: string[]) => void;
    onRefreshModels: () => void;
    onGoogleDriveConnect?: () => void;
    onGoogleDriveDisconnect?: () => void;
    onSave?: () => void;
}

// ── Add Model Search (generalized for all providers) ──
const AddModelSearch: React.FC<{
    providerId: string;
    existingModelIds: string[];
    baseModels: any[];
    customProfileBaseUrl?: string;
    customProfileApiKey?: string;
    onModelsAdded: (modelIds: string[], modelsData: any[]) => void | Promise<void>;
    onRefresh: () => void | Promise<void>;
}> = ({ providerId, existingModelIds, baseModels, customProfileBaseUrl, customProfileApiKey, onModelsAdded, onRefresh }) => {
    const [allModels, setAllModels] = useState<any[]>([]);
    const [loading, setLoading] = useState(false);
    const [searchQuery, setSearchQuery] = useState('');
    const [selectedModels, setSelectedModels] = useState<Set<string>>(new Set());
    const [saving, setSaving] = useState(false);
    const [isExpanded, setIsExpanded] = useState(false);
    const [existingCustomModels, setExistingCustomModels] = useState<any[]>([]);
    const [fetchError, setFetchError] = useState(''); // eslint-disable-next-line @typescript-eslint/no-unused-vars
    const searchRef = useRef<HTMLInputElement>(null);

    useEffect(() => {
        if (isExpanded && allModels.length === 0) {
            fetchModels();
            fetchExistingCustom();
        }
    // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [isExpanded]);

    const fetchModels = async () => {
        setLoading(true);
        setFetchError('');
        let models: any[] = [];

        try {
            if (providerId === 'openrouter') {
                const res = await fetch('https://openrouter.ai/api/v1/models');
                if (res.ok) {
                    const data = await res.json();
                    models = (data.data || []).map((m: any) => ({
                        id: m.id,
                        name: m.name || m.id,
                        context_length: m.context_length,
                        pricing: m.pricing,
                        source: 'api' as const,
                    }));
                }
            } else {
                const token = localStorage.getItem('token');
                const apiUrl = process.env.REACT_APP_API_URL || 'http://localhost:8000';
                const params = new URLSearchParams({ provider: providerId });
                if (providerId === 'custom' && customProfileBaseUrl) {
                    params.set('base_url', customProfileBaseUrl);
                }
                if (customProfileApiKey && !customProfileApiKey.startsWith('••••')) {
                    params.set('api_key', customProfileApiKey);
                }
                const res = await fetch(`${apiUrl}/users/settings/api/models?${params.toString()}`, {
                    headers: { 'Authorization': token ? `Bearer ${token}` : '' }
                });
                if (res.ok) {
                    const data = await res.json();
                    const liveModels = data.models || [];
                    models = liveModels.map((id: string) => ({
                        id,
                        name: id,
                        source: 'api' as const,
                        ...(providerId === 'custom' && customProfileBaseUrl ? { base_url: customProfileBaseUrl } : {})
                    }));
                } else {
                    setFetchError(`Failed to fetch models (HTTP ${res.status}). Check your API key.`);
                }
            }
        } catch (err) {
            setFetchError('Connection to the provider failed. Check the URL and key of API.');
        }

        // Build oauth compatibility map from baseModels (registry data)
        const oauthMap = new Map<string, boolean>();
        for (const m of baseModels) {
            if (m.oauth_compatible) {
                oauthMap.set(m.id.toLowerCase(), true);
            }
        }

        // Deduplicate and enrich with oauth_compatible flag
        const seen = new Set<string>();
        const deduped: any[] = [];

        for (const m of models) {
            if (!seen.has(m.id)) {
                seen.add(m.id);
                m.oauth_compatible = m.oauth_compatible || oauthMap.get(m.id.toLowerCase()) || false;
                deduped.push(m);
            }
        }

        setAllModels(deduped);
        setLoading(false);
    };

    const fetchExistingCustom = async () => {
        try {
            const res = await api.get('/users/settings/api/custom-models');
            setExistingCustomModels(res.data.models || []);
        } catch { setExistingCustomModels([]); }
    };

    const filteredModels = useMemo(() => {
        const existingSet = new Set(existingModelIds);
        const available = allModels.filter(m => !existingSet.has(m.id));
        const q = searchQuery.toLowerCase().trim();

        if (!q) return available;

        return available
            .filter(m => {
                const searchable = `${m.id} ${m.name}`.toLowerCase();
                return searchable.includes(q);
            });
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
        const ids = Array.from(selectedModels);

        const modelsData = ids.map(id => {
            const model = allModels.find(m => m.id === id);
            return { 
                id, 
                name: model?.name || id, 
                context_window: model?.context_length || 128000, 
                provider: providerId,
                ...(customProfileBaseUrl ? { base_url: customProfileBaseUrl } : {})
            };
        });

        const merged = [...existingCustomModels, ...modelsData];
        try {
            await api.post('/users/settings/api/custom-models', { models: merged });
        } catch { }

        await onModelsAdded(ids, modelsData);
        await onRefresh();
        setSelectedModels(new Set());
        setSearchQuery('');
        setIsExpanded(false);
        setSaving(false);
    };

    // eslint-disable-next-line @typescript-eslint/no-unused-vars
    const formatPrice = (price?: string) => {
        if (!price) return '';
        const num = parseFloat(price);
        if (isNaN(num)) return '';
        return `$${(num * 1_000_000).toFixed(2)}/1M`;
    };

    return (
        <React.Fragment>
            <button
                type="button"
                onClick={() => {
                    setIsExpanded(true);
                    setTimeout(() => searchRef.current?.focus(), 150);
                }}
                title="Add Templates"
                className="group flex items-center justify-center w-8 h-8 rounded-full bg-slate-100 hover:bg-slate-200 text-slate-500 hover:text-slate-800 dark:bg-slate-800 dark:hover:bg-slate-700/80 dark:text-slate-400 dark:hover:text-slate-200 transition-all focus:outline-none focus:ring-2 focus:ring-slate-400/20"
            >
                <Plus className="w-4 h-4 transition-transform " />
            </button>

            {isExpanded && ReactDOM.createPortal(
                <div className="fixed inset-0 z-[110] flex items-center justify-center p-3 sm:p-5 bg-slate-900/30 animate-in fade-in duration-300">
                    <div className="bg-white/95 dark:bg-slate-900/95 backdrop-blur-sm rounded-2xl shadow-2xl w-full max-w-md overflow-hidden border border-white/20 dark:border-white/5 animate-in zoom-in-95 duration-300 flex flex-col max-h-[85vh]">
                        <div className="flex flex-col p-5 pb-4 border-b border-slate-100 dark:border-slate-800/80 shrink-0 relative">
                            <button
                                onClick={() => { setIsExpanded(false); setSearchQuery(''); setSelectedModels(new Set()); }}
                                className="absolute top-4 right-4 text-slate-400 hover:text-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-full p-2 transition-colors dark:hover:text-slate-200"
                            >
                                <X className="w-4 h-4" />
                            </button>
                            <h3 className="font-semibold text-lg text-slate-900 dark:text-white tracking-tight">Fetch Models</h3>
                            
                            <div className="relative mt-4">
                                <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
                                <input
                                    ref={searchRef}
                                    type="text"
                                    value={searchQuery}
                                    onChange={e => setSearchQuery(e.target.value)}
                                    placeholder="Ex: qwen, claude, 3.5..."
                                    className="w-full pl-10 pr-4 py-2.5 text-sm rounded-xl border-0 bg-slate-100 dark:bg-slate-800/50 text-slate-900 dark:text-slate-100 focus:ring-2 focus:ring-black/5 dark:focus:ring-white/10 outline-none transition-all placeholder:text-slate-400"
                                />
                            </div>
                        </div>
                        
                        <div className="flex-1 overflow-y-auto bg-transparent min-h-[300px]">
                            {loading ? (
                                <div className="flex flex-col items-center justify-center h-full text-slate-500">
                                    <Loader2 className="w-5 h-5 animate-spin mb-3 text-slate-400" />
                                    <span className="text-sm">Searching...</span>
                                </div>
                            ) : filteredModels.length === 0 ? (
                                <div className="flex flex-col items-center justify-center h-full text-center text-slate-400 px-6">
                                    <div className="w-10 h-10 rounded-full bg-slate-100 dark:bg-slate-800/50 flex items-center justify-center mb-3">
                                        <Search className="w-4 h-4 text-slate-400" />
                                    </div>
                                    <p className="text-sm">
                                        {allModels.length === 0
                                            ? 'Empty catalog. Check your connection or API keys.'
                                            : 'No models found.'
                                        }
                                    </p>
                                </div>
                            ) : (
                                <div className="p-3 space-y-1">
                                    {filteredModels.map(model => {
                                        const sel = selectedModels.has(model.id);
                                        return (
                                            <button
                                                key={model.id}
                                                type="button"
                                                onClick={() => toggleModel(model.id)}
                                                className={`w-full flex items-center gap-3 px-3 py-2.5 text-left transition-all rounded-xl border ${sel
                                                    ? 'bg-slate-50 border-slate-200 text-slate-900 shadow-sm dark:bg-white/10 dark:border-white/20 dark:text-white'
                                                    : 'bg-transparent border-transparent hover:bg-slate-100 dark:hover:bg-slate-800/50 text-slate-700 dark:text-slate-200'
                                                    }`}
                                            >
                                                <div className={`w-4 h-4 rounded-full border flex items-center justify-center shrink-0 transition-all ${sel
                                                    ? 'bg-white border-slate-300 dark:bg-slate-800 dark:border-slate-500'
                                                    : 'border-slate-200 dark:border-slate-600'
                                                    }`}>
                                                    {sel && <div className="w-2 h-2 rounded-full bg-current" />}
                                                </div>
                                                <div className="flex-1 min-w-0">
                                                    <div className="text-sm font-medium truncate flex items-center gap-1.5">
                                                        {model.name || model.id}
                                                        {model.oauth_compatible && (
                                                            <span className="shrink-0 bg-purple-100 text-purple-700 dark:bg-purple-500/20 dark:text-purple-400 p-0.5 rounded flex items-center justify-center" title="Compatible with native system OAuth Login">
                                                                <Globe className="w-3 h-3" />
                                                            </span>
                                                        )}
                                                    </div>
                                                    {model.name !== model.id && (
                                                        <div className={`text-xs truncate ${sel ? 'opacity-70' : 'text-slate-400'}`}>{model.id}</div>
                                                    )}
                                                </div>
                                            </button>
                                        );
                                    })}
                                </div>
                            )}
                        </div>

                        {selectedModels.size > 0 && (
                            <div className="p-4 bg-white/50 dark:bg-slate-900/50 backdrop-blur-sm border-t border-slate-100 dark:border-slate-800/80 shrink-0">
                                <button
                                    type="button"
                                    onClick={handleAddSelected}
                                    disabled={saving}
                                    className="w-full flex items-center justify-center gap-2 py-2.5 text-sm font-semibold text-white bg-slate-900 hover:bg-slate-800 dark:bg-white dark:text-slate-900 dark:hover:bg-slate-100 disabled:opacity-50 rounded-xl transition-all shadow-sm focus:outline-none focus:ring-2  focus:ring-accent-500/20 dark:focus:ring-white dark:focus:ring-offset-slate-900"
                                >
                                    {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <span>Add {selectedModels.size} {selectedModels.size > 1 ? 'Models' : 'Model'}</span>}
                                </button>
                            </div>
                        )}
                    </div>
                </div>,
                document.body
            )}
        </React.Fragment>
    );
};


export const ProviderDetailModal: React.FC<ProviderDetailModalProps> = ({
    isOpen, onClose, providerId, providerName, formValue, handleChange, setFormValue,
    onOAuth, onDisconnectOAuth, authLoading,
    onRemoveModel, onRemoveModels, onAddModels, onRefreshModels,
    onGoogleDriveConnect, onGoogleDriveDisconnect, onSave,
}) => {
    const meta = PROVIDER_META[providerId] || {};
    const { providers } = useModels('chat');
    const providerModels = providers.find(p => p.id === providerId);

    const [testingProvider, setTestingProvider] = useState<string | null>(null);
    const [testResult, setTestResult] = useState<{ success: boolean; message: string } | null>(null);
    const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
    const [localSyncingFree, setLocalSyncingFree] = useState(false);
    const [alwaysFree, setAlwaysFree] = useState(() => localStorage.getItem('pathrag_openrouter_always_free') === 'true');
    const [localAddedModels, setLocalAddedModels] = useState<any[]>([]);
    const [dragProfileIdx, setDragProfileIdx] = useState<number | null>(null);
    const [dragOverProfileIdx, setDragOverProfileIdx] = useState<number | null>(null);

    // Track whether something was changed so we auto-save on close
    const dirtyRef = useRef(false);

    // Mark dirty when the user types a real (non-masked) key
    const handleChangeWithDirty = (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => {
        const { name, value } = e.target;
        // If it's a key field and a real value (not mask), mark dirty
        const keyFields = Object.values(PROVIDER_META).map(m => m.keyField).filter(Boolean);
        const extraFieldNames = Object.values(PROVIDER_META).flatMap(m => (m.extraFields || []).map(f => f.name));
        if ((keyFields.includes(name) || extraFieldNames.includes(name)) && value && !value.startsWith('••••')) {
            dirtyRef.current = true;
        }
        handleChange(e);
    };

    const handleClose = () => {
        if (dirtyRef.current && onSave) {
            onSave();
        }
        dirtyRef.current = false;
        setLocalAddedModels([]);
        onClose();
    };

    const isDualAuth = meta.hasOAuth && meta.keyField;
    const [authMode, setAuthMode] = useState<'oauth' | 'apikey'>(() => {
        if (!isDualAuth) return 'apikey';
        return (localStorage.getItem(`pathrag_auth_mode_${providerId}`) as 'oauth' | 'apikey') || 'oauth';
    });

    const switchAuthMode = (mode: 'oauth' | 'apikey') => {
        setAuthMode(mode);
        localStorage.setItem(`pathrag_auth_mode_${providerId}`, mode);
    };

    const isConnected = (id: string) => {
        if (id === 'openai' && formValue.openai_oauth_connected) return true;
        if (id === 'google' && formValue.google_oauth_connected) return true;
        if (id === 'gemini' && formValue.gemini_oauth_connected) return true;
        return false;
    };

    const hasKeyField = meta.keyField;
    const keyValue = hasKeyField ? formValue[meta.keyField!] : '';
    const hasKeyBoolField = `has_${providerId === 'gemini' ? 'gemini' : providerId}_key`;
    const hasKey = formValue[hasKeyBoolField];
    const [activeCustomProfileId, setActiveCustomProfileId] = useState<string>('default');
    const customProfiles = useMemo(() => {
        const stored = Array.isArray(formValue.advanced_config?.custom_model_profiles)
            ? formValue.advanced_config.custom_model_profiles
            : [];
        const normalized = stored
            .filter((p: any) => p?.id)
            .map((p: any, index: number) => ({
                id: String(p.id),
                label: p.label || `Custom ${index + 1}`,
                base_url: p.base_url || '',
                model: p.model || '',
                api_key: p.api_key || '',
            }));
        const firstStored = normalized[0];
        const firstProfile = {
            id: firstStored?.id || 'default',
            label: firstStored?.label || 'Custom 1',
            base_url: formValue.custom_api_base_url || firstStored?.base_url || '',
            model: formValue.custom_api_model || firstStored?.model || '',
            api_key: formValue.custom_api_key || firstStored?.api_key || '',
        };
        return [firstProfile, ...normalized.slice(1)];
    }, [formValue.advanced_config?.custom_model_profiles, formValue.custom_api_base_url, formValue.custom_api_model, formValue.custom_api_key]);
    const activeCustomProfile = customProfiles.find(p => p.id === activeCustomProfileId) || customProfiles[0];

    useEffect(() => {
        if (providerId === 'custom' && !customProfiles.some(p => p.id === activeCustomProfileId)) {
            setActiveCustomProfileId(customProfiles[0]?.id || 'default');
        }
    }, [providerId, customProfiles, activeCustomProfileId]);

    const persistCustomProfiles = (profiles: CustomModelProfile[], activeId: string, field?: 'base_url' | 'model' | 'api_key', value?: string) => {
        dirtyRef.current = true;
        setFormValue((prev: any) => {
            const normalized = profiles.map((p, index) => ({
                id: p.id,
                label: p.label || `Custom ${index + 1}`,
                base_url: p.base_url || '',
                model: p.model || '',
                api_key: p.api_key || '',
            }));
            const first = normalized[0] || { base_url: '', model: '', api_key: '' };
            return {
                ...prev,
                custom_api_base_url: first.base_url,
                custom_api_model: first.model,
                custom_api_key: first.api_key,
                advanced_config: {
                    ...(prev.advanced_config || {}),
                    custom_model_profiles: normalized.map((p) => (
                        p.id === activeId && field ? { ...p, [field]: value } : p
                    )),
                },
            };
        });
    };

    const updateCustomProfile = (field: 'base_url' | 'model' | 'api_key', value: any) => {
        const nextProfiles = customProfiles.map((p) => (
            p.id === activeCustomProfile.id ? { ...p, [field]: value } : p
        ));
        persistCustomProfiles(nextProfiles, activeCustomProfile.id);
    };

    const addCustomProfile = () => {
        const id = `custom_${Date.now()}`;
        const nextProfiles = [
            ...customProfiles,
            {
                id,
                label: `Custom ${customProfiles.length + 1}`,
                base_url: '',
                model: '',
                api_key: '',
            },
        ];
        setActiveCustomProfileId(id);
        persistCustomProfiles(nextProfiles, id);
    };

    const deleteCustomProfile = (profileId: string) => {
        const nextProfiles = customProfiles.filter(p => p.id !== profileId);
        if (nextProfiles.length === 0) return; // keep at least one
        const newActiveId = activeCustomProfileId === profileId
            ? (nextProfiles[0]?.id || 'default')
            : activeCustomProfileId;
        setActiveCustomProfileId(newActiveId);
        persistCustomProfiles(nextProfiles, newActiveId);
    };

    const handleProfileDragStart = (idx: number) => setDragProfileIdx(idx);
    const handleProfileDragOver = (e: React.DragEvent, idx: number) => {
        e.preventDefault();
        setDragOverProfileIdx(idx);
    };
    const handleProfileDrop = (e: React.DragEvent, toIdx: number) => {
        e.preventDefault();
        if (dragProfileIdx === null || dragProfileIdx === toIdx) {
            setDragProfileIdx(null);
            setDragOverProfileIdx(null);
            return;
        }
        const next = [...customProfiles];
        const [moved] = next.splice(dragProfileIdx, 1);
        next.splice(toIdx, 0, moved);
        persistCustomProfiles(next, activeCustomProfileId);
        setDragProfileIdx(null);
        setDragOverProfileIdx(null);
    };

    const testConnection = async () => {
        setTestingProvider(providerId);
        setTestResult(null);
        try {
            const clean = (v: string) => v && !v.startsWith('••••') ? v : '';
            const dataToTest: any = {
                provider: providerId,
                openai_api_key: clean(formValue.openai_api_key),
                deepseek_api_key: clean(formValue.deepseek_api_key),
                gemini_api_key: clean(formValue.gemini_api_key),
                deepinfra_api_key: clean(formValue.deepinfra_api_key),
                openrouter_api_key: clean(formValue.openrouter_api_key),
                custom_api_key: clean(providerId === 'custom' ? (activeCustomProfile.api_key || '') : formValue.custom_api_key),
                custom_api_base_url: providerId === 'custom' ? activeCustomProfile.base_url : formValue.custom_api_base_url,
                custom_api_model: providerId === 'custom' ? activeCustomProfile.model : formValue.custom_api_model,
                mimo_api_key: clean(formValue.mimo_api_key),
                mimo_model: formValue.mimo_model,
                moonshot_api_key: clean(formValue.moonshot_api_key),
                anthropic_api_key: clean(formValue.anthropic_api_key),
                zai_api_key: clean(formValue.zai_api_key),
                jina_api_key: clean(formValue.jina_api_key),
                mistral_api_key: clean(formValue.mistral_api_key),
                cohere_api_key: clean(formValue.cohere_api_key),
                xai_api_key: clean(formValue.xai_api_key),
                perplexity_api_key: clean(formValue.perplexity_api_key),
                groq_api_key: clean(formValue.groq_api_key),
                sambanova_api_key: clean(formValue.sambanova_api_key),
                together_api_key: clean(formValue.together_api_key),
                fireworks_api_key: clean(formValue.fireworks_api_key),
                siliconflow_api_key: clean(formValue.siliconflow_api_key),
                huggingface_api_key: clean(formValue.huggingface_api_key),
                aws_access_key: clean(formValue.aws_access_key),
                aws_secret_key: clean(formValue.aws_secret_key),
                aws_region: formValue.aws_region,
                azure_api_key: clean(formValue.azure_api_key),
                azure_endpoint: formValue.azure_endpoint,
                ollama_base_url: formValue.ollama_base_url,
            };
            const response = await api.post('/users/settings/api/test', dataToTest);
            setTestResult({
                success: response.data.success,
                message: response.data.details || response.data.message,
            });
            setTimeout(() => setTestResult(null), 6000);
        } catch (error: any) {
            setTestResult({
                success: false,
                message: error.response?.data?.details || error.message || 'Network error',
            });
        } finally {
            setTestingProvider(null);
        }
    };

    if (!isOpen) return null;

    return ReactDOM.createPortal(
        <React.Fragment>
            <div className="fixed inset-0 z-[100] flex items-center justify-center p-4 bg-slate-900/30 animate-in fade-in duration-300" onClick={handleClose}>
            <div className="bg-white dark:bg-[#0A0A0A] rounded-2xl shadow-xl w-full max-w-[498px] max-h-[90vh] flex flex-col border border-slate-100 dark:border-white/5 animate-in zoom-in-95 duration-300 overflow-hidden" onClick={e => e.stopPropagation()}>
                
                {/* Header */}
                <div className="flex items-center justify-between px-6 py-5 border-b border-slate-100 dark:border-white/5 shrink-0">
                    <h2 className="text-xl font-semibold text-slate-900 dark:text-white tracking-tight">{providerName}</h2>
                    <button type="button" onClick={handleClose} className="p-2 -mr-2 text-slate-400 hover:text-slate-800 dark:hover:text-slate-200 rounded-full hover:bg-slate-100 dark:hover:bg-white/10 transition-colors">
                        <X className="w-5 h-5" />
                    </button>
                </div>

                {/* Content */}
                <div className="flex-1 overflow-y-auto p-6 space-y-8 no-scrollbar">

                    {/* Authentication Section */}
                    <section className="space-y-4">
                        <div className="flex items-center justify-between">
                            <h3 className="text-sm font-medium text-slate-900 dark:text-white">Connection</h3>
                            {testResult && (
                                <div className={`text-[11px] font-medium px-2 py-0.5 rounded-full flex items-center gap-1 opacity-0 animate-[fadeIn_0.3s_ease-out_forwards] ${testResult.success
                                    ? 'bg-green-100/50 text-green-700 dark:bg-green-500/10 dark:text-green-400'
                                    : 'bg-red-100/50 text-red-700 dark:bg-red-500/10 dark:text-red-400'
                                    }`}>
                                    {testResult.success ? <Check className="w-3 h-3 shrink-0" /> : <AlertCircle className="w-3 h-3 shrink-0" />}
                                    <span className="truncate max-w-[200px]">{testResult.message}</span>
                                </div>
                            )}
                        </div>

                        {/* Auth Mode Toggle */}
                        {isDualAuth && (
                            <div className="flex p-0.5 bg-slate-100 dark:bg-slate-800/80 rounded-xl relative">
                                <button
                                    type="button"
                                    onClick={() => switchAuthMode('oauth')}
                                    className={`relative flex-1 py-1.5 text-sm font-medium transition-all rounded-lg z-10 ${
                                        authMode === 'oauth'
                                            ? 'text-slate-900 dark:text-white shadow-sm bg-white dark:bg-slate-700'
                                            : 'text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-300'
                                    }`}
                                >
                                    <span className="flex items-center justify-center gap-1.5">OAuth {isConnected(meta.oauthId!) && <span className="w-1.5 h-1.5 rounded-full bg-green-500"></span>}</span>
                                </button>
                                <button
                                    type="button"
                                    onClick={() => switchAuthMode('apikey')}
                                    className={`relative flex-1 py-1.5 text-sm font-medium transition-all rounded-lg z-10 ${
                                        authMode === 'apikey'
                                            ? 'text-slate-900 dark:text-white shadow-sm bg-white dark:bg-slate-700'
                                            : 'text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-300'
                                    }`}
                                >
                                    <span className="flex items-center justify-center gap-1.5">API Key {hasKey && <span className="w-1.5 h-1.5 rounded-full bg-green-500"></span>}</span>
                                </button>
                            </div>
                        )}

                        <div className="space-y-4">
                            {meta.hasOAuth && meta.oauthId && (authMode === 'oauth' || !isDualAuth) && (
                                <div className="space-y-3">
                                    <p className="text-xs text-slate-500 dark:text-slate-400">{meta.oauthHint || `Sign in with your account to use ${providerName}.`}</p>
                                    {isConnected(meta.oauthId) ? (
                                        <button type="button" onClick={() => onDisconnectOAuth(meta.oauthId!)} disabled={authLoading === `${meta.oauthId}-disconnect`}
                                            className="w-full py-2.5 bg-slate-100 hover:bg-red-50 dark:bg-white/5 dark:hover:bg-red-500/10 text-slate-700 hover:text-red-600 dark:text-slate-300 dark:hover:text-red-400 rounded-xl text-sm font-medium transition-colors flex items-center justify-center gap-2 group">
                                            {authLoading === `${meta.oauthId}-disconnect` ? <Loader2 className="w-4 h-4 animate-spin" /> : <><Settings2 className="w-4 h-4 text-slate-400 group-hover:hidden" /><X className="w-4 h-4 hidden group-hover:block" /> Disconnect</>}
                                        </button>
                                    ) : (
                                        <button type="button" onClick={() => onOAuth(meta.oauthId!)} disabled={authLoading === meta.oauthId}
                                            className="w-full py-2.5 bg-slate-900 hover:bg-slate-800 dark:bg-white dark:text-slate-900 dark:hover:bg-slate-200 text-white rounded-xl text-sm font-medium transition-all flex items-center justify-center gap-2">
                                            {authLoading === meta.oauthId ? <Loader2 className="w-4 h-4 animate-spin" /> : <span>Autenticar via {meta.oauthLabel || providerName}</span>}
                                        </button>
                                    )}
                                </div>
                            )}

                            {hasKeyField && (authMode === 'apikey' || !isDualAuth) && (
                                <div className="space-y-3">
                                    <p className="text-xs text-slate-500 dark:text-slate-400 mb-1">{meta.apiKeyHint || 'Enter your API key for full access.'}</p>
                                    {providerId !== 'custom' && meta.extraFields?.map(field => (
                                        <div key={field.name}>
                                            <label className="text-xs font-medium text-slate-500 dark:text-slate-400 mb-1.5 block">{field.label}</label>
                                            <input
                                                type="text"
                                                name={field.name}
                                                placeholder={field.placeholder || field.label}
                                                value={formValue[field.name] || ''}
                                                onChange={handleChangeWithDirty}
                                                className="w-full px-4 py-2.5 bg-slate-50 dark:bg-white/5 border border-transparent hover:border-slate-200 dark:hover:border-white/10 focus:border-slate-300 dark:focus:border-white/20 focus:bg-white dark:focus:bg-white/10 rounded-xl text-sm outline-none transition-all placeholder:text-slate-400"
                                            />
                                        </div>
                                    ))}
                                    {providerId === 'custom' && (
                                        <>
                                            <div className="flex items-center gap-1 overflow-x-auto p-0.5 bg-slate-100 dark:bg-slate-800/80 rounded-xl">
                                                {customProfiles.map((profile, idx) => (
                                                    <div
                                                        key={profile.id}
                                                        draggable
                                                        onDragStart={() => handleProfileDragStart(idx)}
                                                        onDragOver={(e) => handleProfileDragOver(e, idx)}
                                                        onDrop={(e) => handleProfileDrop(e, idx)}
                                                        onDragEnd={() => { setDragProfileIdx(null); setDragOverProfileIdx(null); }}
                                                        className={`group flex items-center rounded-lg transition-all ${
                                                            dragOverProfileIdx === idx && dragProfileIdx !== idx
                                                                ? 'ring-2 ring-blue-400'
                                                                : ''
                                                        } ${dragProfileIdx === idx ? 'opacity-40' : ''} ${
                                                            activeCustomProfileId === profile.id
                                                                ? 'bg-white dark:bg-slate-700 shadow-sm'
                                                                : ''
                                                        }`}
                                                    >
                                                        <button
                                                            type="button"
                                                            onClick={() => setActiveCustomProfileId(profile.id)}
                                                            className={`pl-3 ${customProfiles.length > 1 ? 'pr-1' : 'pr-3'} py-1.5 rounded-lg text-xs font-semibold transition-all whitespace-nowrap cursor-grab active:cursor-grabbing ${activeCustomProfileId === profile.id ? 'text-slate-900 dark:text-white' : 'text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200'}`}
                                                        >
                                                            {profile.model || profile.label}
                                                        </button>
                                                        {customProfiles.length > 1 && (
                                                            <button
                                                                type="button"
                                                                onClick={() => deleteCustomProfile(profile.id)}
                                                                className="opacity-0 group-hover:opacity-100 pr-2 py-1.5 text-slate-400 hover:text-red-500 transition-all"
                                                                title="Remove Connection"
                                                            >
                                                                <X className="w-3 h-3" />
                                                            </button>
                                                        )}
                                                    </div>
                                                ))}
                                                <button
                                                    type="button"
                                                    onClick={addCustomProfile}
                                                    className="px-2 py-1.5 rounded-lg text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200"
                                                    title="Add custom connection"
                                                >
                                                    <Plus className="w-3.5 h-3.5" />
                                                </button>
                                            </div>

                                            <div>
                                                <label className="text-xs font-medium text-slate-500 dark:text-slate-400 mb-1.5 block">Base URL</label>
                                                <input
                                                    type="text"
                                                    value={activeCustomProfile.base_url || ''}
                                                    onChange={(e) => updateCustomProfile('base_url', e.target.value)}
                                                    placeholder="http://host:port/v1"
                                                    className="w-full px-4 py-2.5 bg-slate-50 dark:bg-white/5 border border-transparent hover:border-slate-200 dark:hover:border-white/10 focus:border-slate-300 dark:focus:border-white/20 focus:bg-white dark:focus:bg-white/10 rounded-xl text-sm outline-none transition-all placeholder:text-slate-400"
                                                />
                                            </div>
                                            <div>
                                                <label className="text-xs font-medium text-slate-500 dark:text-slate-400 mb-1.5 block">Model Name</label>
                                                <input
                                                    type="text"
                                                    value={activeCustomProfile.model || ''}
                                                    onChange={(e) => updateCustomProfile('model', e.target.value)}
                                                    placeholder="Qwen_Qwen3.5-4B-bf16.gguf"
                                                    className="w-full px-4 py-2.5 bg-slate-50 dark:bg-white/5 border border-transparent hover:border-slate-200 dark:hover:border-white/10 focus:border-slate-300 dark:focus:border-white/20 focus:bg-white dark:focus:bg-white/10 rounded-xl text-sm outline-none transition-all font-mono placeholder:font-sans placeholder:text-slate-400"
                                                />
                                            </div>
                                            <div>
                                                <label className="text-xs font-medium text-slate-500 dark:text-slate-400 mb-1.5 block">API Key</label>
                                                <input
                                                    type="password"
                                                    value={activeCustomProfile.api_key || ''}
                                                    onChange={(e) => updateCustomProfile('api_key', e.target.value)}
                                                    placeholder="Enter API key"
                                                    className="w-full px-4 py-2.5 bg-slate-50 dark:bg-white/5 border border-transparent hover:border-slate-200 dark:hover:border-white/10 focus:border-slate-300 dark:focus:border-white/20 focus:bg-white dark:focus:bg-white/10 rounded-xl text-sm outline-none transition-all font-mono placeholder:font-sans placeholder:text-slate-400"
                                                />
                                            </div>
                                        </>
                                    )}
                                    {providerId !== 'custom' && <div>
                                        <label className="text-xs font-medium text-slate-500 dark:text-slate-400 mb-1.5 block">{meta.keyLabel || 'API Key'}</label>
                                        <div className="relative">
                                            <input
                                                type="password"
                                                name={meta.keyField!}
                                                placeholder="Enter API key"
                                                value={keyValue}
                                                onChange={handleChangeWithDirty}
                                                className="w-full px-4 py-2.5 bg-slate-50 dark:bg-white/5 border border-transparent hover:border-slate-200 dark:hover:border-white/10 focus:border-slate-300 dark:focus:border-white/20 focus:bg-white dark:focus:bg-white/10 rounded-xl text-sm outline-none transition-all font-mono placeholder:font-sans placeholder:text-slate-400"
                                            />
                                            {hasKey && <Check className="absolute right-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-green-500" />}
                                        </div>
                                    </div>}
                                    <div className="flex items-center gap-2">
                                        <button
                                            type="button"
                                            onClick={testConnection}
                                            disabled={testingProvider !== null}
                                            className={`flex-1 py-2.5 rounded-xl text-sm font-medium transition-all duration-300 flex items-center justify-center gap-2 ${
                                                testResult?.success ? 'bg-green-500 hover:bg-green-600 text-white shadow-sm'
                                                : testResult && !testResult.success ? 'bg-red-500 hover:bg-red-600 text-white shadow-sm'
                                                : 'bg-slate-100 hover:bg-slate-200 dark:bg-white/5 dark:hover:bg-white/10 text-slate-900 dark:text-white'
                                            }`}
                                        >
                                            {testingProvider ? (
                                                <Loader2 className="w-4 h-4 animate-spin" />
                                            ) : testResult?.success ? (
                                                <><Check className="w-4 h-4" /> Connection OK!</>
                                            ) : testResult && !testResult.success ? (
                                                <><AlertCircle className="w-4 h-4" /> Connection Failed</>
                                            ) : (
                                                <span>Test Key</span>
                                            )}
                                        </button>
                                        {(hasKey || keyValue) && (
                                            <button
                                                type="button"
                                                onClick={() => {
                                                    handleChangeWithDirty({ target: { name: meta.keyField!, value: '' } } as any);
                                                    if (meta.extraFields) {
                                                        meta.extraFields.forEach(f => {
                                                            handleChangeWithDirty({ target: { name: f.name, value: '' } } as any);
                                                        });
                                                    }
                                                }}
                                                className="px-3 py-2.5 bg-red-50 hover:bg-red-100 dark:bg-red-500/10 dark:hover:bg-red-500/20 text-red-600 dark:text-red-400 rounded-xl text-sm font-medium transition-all flex items-center justify-center gap-1.5 shrink-0"
                                                title="Disable API Key"
                                            >
                                                <X className="w-4 h-4 shrink-0" />
                                                <span className="hidden sm:inline">Disable</span>
                                            </button>
                                        )}
                                    </div>
                                </div>
                            )}
                        </div>
                    </section>

                    {meta.hasGoogleDrive && (
                        <section className="space-y-4">
                            <h3 className="text-sm font-medium text-slate-900 dark:text-white">Workspace</h3>
                            <button
                                type="button"
                                onClick={formValue.google_oauth_connected ? onGoogleDriveDisconnect : onGoogleDriveConnect}
                                className={`w-full flex items-center justify-between p-4 rounded-xl border transition-all ${
                                    formValue.google_oauth_connected
                                        ? 'bg-slate-50 border-slate-200 dark:bg-white/5 dark:border-white/5 hover:border-red-200 dark:hover:border-red-900/50 group'
                                        : 'bg-white border-slate-200 dark:bg-transparent dark:border-white/10 hover:border-slate-300 dark:hover:border-white/20'
                                }`}
                            >
                                <div className="text-left">
                                    <div className="text-sm font-medium text-slate-900 dark:text-white">Google Drive</div>
                                    <div className={`text-xs mt-0.5 ${formValue.google_oauth_connected ? 'text-slate-500 dark:text-slate-400 truncate max-w-[200px]' : 'text-slate-500 dark:text-slate-400'}`}>
                                        {formValue.google_oauth_connected ? formValue.google_oauth_email || 'Connected' : 'Connect to read files'}
                                    </div>
                                </div>
                                <div>
                                    {formValue.google_oauth_connected ? (
                                        <span className="text-xs font-medium text-slate-400 group-hover:text-red-500 transition-colors">Disconnect</span>
                                    ) : (
                                        <ChevronRight className="w-5 h-5 text-slate-400" />
                                    )}
                                </div>
                            </button>
                        </section>
                    )}

                    {/* Models Section */}
                    <section className="space-y-3">
                        {(() => {
                            const allowedLower = formValue.allowed_models ? formValue.allowed_models.map((id: string) => id.toLowerCase()) : [];
                            
                            // For dual-auth providers, if authMode is oauth, pull from the corresponding oauth provider registry
                            let baseModels = providerModels ? [...providerModels.models] : [];
                            if (authMode === 'oauth') {
                                if (providerId === 'gemini') {
                                    const oauthProvider = providers.find(p => p.id === 'google_oauth');
                                    if (oauthProvider) baseModels = [...oauthProvider.models];
                                } else if (providerId === 'openai') {
                                    const oauthProvider = providers.find(p => p.id === 'openai_oauth');
                                    if (oauthProvider) baseModels = [...oauthProvider.models];
                                }
                            }
                            
                            if (providerId === 'custom') {
                                const normalizeBaseUrl = (value?: string) => (value || '').trim().replace(/\/+$/, '');
                                const activeBaseUrl = normalizeBaseUrl(activeCustomProfile.base_url);
                                const activeModel = (activeCustomProfile.model || '').trim();
                                if (activeModel && activeBaseUrl && !baseModels.some(m => m.id === activeModel && normalizeBaseUrl(m.base_url) === activeBaseUrl)) {
                                    baseModels.push({
                                        id: activeModel,
                                        name: activeModel,
                                        context_window: 128000,
                                        base_url: activeCustomProfile.base_url,
                                    });
                                }
                            }

                            let combinedModels = [...baseModels];
                            if (providerId === 'custom') {
                                const normalizeBaseUrl = (value?: string) => (value || '').trim().replace(/\/+$/, '');
                                const activeBaseUrl = normalizeBaseUrl(activeCustomProfile.base_url);
                                combinedModels = combinedModels.filter(m => {
                                    const modelBaseUrl = normalizeBaseUrl(m.base_url);
                                    if (modelBaseUrl) return modelBaseUrl === activeBaseUrl;
                                    return m.id === activeCustomProfile.model;
                                });
                            }
                            for (const lm of localAddedModels) {
                                if (lm.provider === providerId && !combinedModels.find(m => m.id.toLowerCase() === lm.id.toLowerCase())) {
                                    if (providerId === 'custom') {
                                        const normalizeBaseUrl = (value?: string) => (value || '').trim().replace(/\/+$/, '');
                                        if (normalizeBaseUrl(lm.base_url) !== normalizeBaseUrl(activeCustomProfile.base_url)) continue;
                                    }
                                    combinedModels.push(lm);
                                }
                            }
                            
                            // Custom profile models are always visible (backend auto-includes them regardless of allowed_models)
                            const customProfileModelIds = new Set(
                                customProfiles.map(p => (p.model || '').toLowerCase()).filter(Boolean)
                            );
                            const visibleModels = combinedModels.filter(m =>
                                formValue.allowed_models === null ||
                                allowedLower.includes(m.id.toLowerCase()) ||
                                (providerId === 'custom' && customProfileModelIds.has(m.id.toLowerCase()))
                            );
                            return (
                                <div className="flex flex-col h-full space-y-3">
                                    <div className="flex items-center justify-between">
                                        <div className="flex items-center gap-2">
                                            <h3 className="text-sm font-medium text-slate-900 dark:text-white">Models</h3>
                                            <span className="bg-slate-100 dark:bg-white/10 text-slate-600 dark:text-slate-300 text-[10px] font-semibold px-2 py-0.5 rounded-full">{visibleModels.length}</span>
                                        </div>
                                        <AddModelSearch
                                            providerId={providerId}
                                            existingModelIds={combinedModels.map(m => m.id)}
                                            baseModels={combinedModels}
                                            customProfileBaseUrl={providerId === 'custom' ? activeCustomProfile.base_url : undefined}
                                            customProfileApiKey={providerId === 'custom' ? activeCustomProfile.api_key : undefined}
                                            onModelsAdded={async (ids, modelsData) => {
                                                await onAddModels(ids);
                                                setLocalAddedModels(prev => [...prev, ...modelsData]);
                                                await onRefreshModels();
                                            }}
                                            onRefresh={onRefreshModels}
                                        />
                                    </div>

                                    {visibleModels.length > 0 ? (
                                        <div className="grid grid-cols-2 gap-2 pt-2 pb-4">
                                            {visibleModels.map(model => (
                                                <div
                                                    key={model.id}
                                                    title={model.name}
                                                    className="group flex items-center justify-between gap-2 px-3 py-2 bg-slate-50 dark:bg-white/5 hover:bg-slate-100 dark:hover:bg-white/10 rounded-xl transition-all border border-transparent hover:border-slate-200 dark:hover:border-white/10 overflow-hidden"
                                                >
                                                    <span className="text-[12px] font-medium text-slate-700 dark:text-slate-300 truncate flex-1 min-w-0 flex items-center gap-1.5">
                                                        {model.name}
                                                        {model.oauth_compatible && (
                                                            <span className="shrink-0 bg-purple-100 text-purple-700 dark:bg-purple-500/20 dark:text-purple-400 p-0.5 rounded flex items-center justify-center" title="Compatible with native system OAuth Login">
                                                                <Globe className="w-3 h-3" />
                                                            </span>
                                                        )}
                                                    </span>
                                                        <button
                                                            type="button"
                                                            onClick={() => setConfirmDeleteId(model.id)}
                                                            className="p-1 rounded-md shrink-0 text-slate-400 hover:text-red-500 hover:bg-white dark:hover:bg-slate-800/80 transition-all opacity-0 group-hover:opacity-100"
                                                        >
                                                            <X className="w-3.5 h-3.5" />
                                                        </button>
                                                </div>
                                            ))}
                                        </div>
                                    ) : (
                                        <div className="mt-2 text-sm text-slate-500 dark:text-slate-400">
                                            No template enabled. Add templates to use this provider.
                                        </div>
                                    )}

                                    {providerId === 'openrouter' && (
                                        <div className="flex items-center justify-between p-3 mt-2 bg-slate-50 dark:bg-white/5 rounded-xl border border-slate-200 dark:border-white/10">
                                            <label className="flex items-center gap-3 cursor-pointer group">
                                                <div className="relative flex items-center">
                                                    <input 
                                                        type="checkbox" 
                                                        className="w-4 h-4 rounded border-slate-200 text-slate-900 focus:ring-accent-500/20 dark:border-slate-600 dark:bg-slate-700 dark:focus:ring-white transition-all cursor-pointer"
                                                        checked={alwaysFree}
                                                        onChange={async (e) => {
                                                            const checked = e.target.checked;
                                                            setAlwaysFree(checked);
                                                            localStorage.setItem('pathrag_openrouter_always_free', checked ? 'true' : 'false');
                                                            
                                                            const cachedFreeIdsStr = localStorage.getItem('pathrag_openrouter_free_model_ids') || '[]';
                                                            let cachedFreeIds: string[] = [];
                                                            try { cachedFreeIds = JSON.parse(cachedFreeIdsStr); } catch {}
                                                            
                                                            if (checked) {
                                                                if (cachedFreeIds.length > 0) {
                                                                    onAddModels(cachedFreeIds);
                                                                    setTimeout(() => onRefreshModels(), 50);
                                                                }
                                                                
                                                                setLocalSyncingFree(true);
                                                                try {
                                                                    const res = await fetch('https://openrouter.ai/api/v1/models');
                                                                    if (res.ok) {
                                                                        const data = await res.json();
                                                                        const freeModels = (data.data || []).filter((m: any) => m.pricing && m.pricing.prompt === '0' && m.pricing.completion === '0');
                                                                        
                                                                        if (freeModels.length > 0) {
                                                                            const customRes = await api.get('/users/settings/api/custom-models');
                                                                            const existingCustomModels = customRes.data.models || [];
                                                                            
                                                                            const newModels = freeModels.map((m: any) => ({
                                                                                id: m.id,
                                                                                name: m.name || m.id,
                                                                                context_window: m.context_length || 128000
                                                                            }));
                                                                            
                                                                            const merged = [...existingCustomModels];
                                                                            const existingIds = new Set(existingCustomModels.map((m: any) => m.id));
                                                                            let addedCount = 0;
                                                                            for (const nm of newModels) {
                                                                                if (!existingIds.has(nm.id)) {
                                                                                    merged.push(nm);
                                                                                    addedCount++;
                                                                                }
                                                                            }
                                                                            
                                                                            if (addedCount > 0) {
                                                                                await api.post('/users/settings/api/custom-models', { models: merged });
                                                                            }
                                                                            
                                                                            const freeIds = freeModels.map((m: any) => m.id);
                                                                            localStorage.setItem('pathrag_openrouter_free_model_ids', JSON.stringify(freeIds));
                                                                            onAddModels(freeIds);
                                                                            setTimeout(() => onRefreshModels(), 500);
                                                                        }
                                                                    }
                                                                } catch (err) {
                                                                    console.error(err);
                                                                } finally {
                                                                    setLocalSyncingFree(false);
                                                                }
                                                            } else {
                                                                if (cachedFreeIds.length > 0 && onRemoveModels) {
                                                                    onRemoveModels(cachedFreeIds);
                                                                    setTimeout(() => onRefreshModels(), 50);
                                                                }
                                                            }
                                                        }}
                                                    />
                                                </div>
                                                <div>
                                                    <div className="text-sm font-medium text-slate-900 dark:text-white group-hover:text-slate-600 dark:group-hover:text-slate-300 transition-colors">
                                                        Always free
                                                    </div>
                                                    <div className="text-xs text-slate-500 dark:text-slate-400">
                                                        Always sync and enable free OpenRouter models
                                                    </div>
                                                </div>
                                            </label>
                                            {localSyncingFree && <Loader2 className="w-5 h-5 animate-spin text-slate-400" />}
                                        </div>
                                    )}
                                </div>
                            );
                        })()}
                    </section>
                </div>
            </div>
            </div>

            {/* Delete Confirmation Modal */}
            <Modal
                isOpen={confirmDeleteId !== null}
                onClose={() => setConfirmDeleteId(null)}
                title="Remove Model"
                className="max-w-sm"
            >
                <div className="text-center">
                    <p className="text-sm text-slate-600 dark:text-slate-300 mb-6">
                        Are you sure you want to remove the template <strong className="break-all">{confirmDeleteId}</strong>?
                    </p>
                    <div className="flex justify-end gap-3 mt-4">
                        <Button type="button" variant="secondary" onClick={() => setConfirmDeleteId(null)}>
                            Cancel
                        </Button>
                        <Button type="button" variant="danger" onClick={async () => {
                            const modelId = confirmDeleteId!;
                            try {
                                const res = await api.get('/users/settings/api/custom-models');
                                const current = res.data.models || [];
                                const normalizeBaseUrl = (value?: string) => (value || '').trim().replace(/\/+$/, '');
                                const updated = current.filter((m: any) => {
                                    if (m.id.toLowerCase() !== modelId.toLowerCase()) return true;
                                    if (providerId !== 'custom') return false;
                                    return normalizeBaseUrl(m.base_url) !== normalizeBaseUrl(activeCustomProfile.base_url);
                                });
                                await api.post('/users/settings/api/custom-models', { models: updated });
                            } catch { }
                            onRemoveModel(modelId);
                            setLocalAddedModels(prev => prev.filter(m => m.id.toLowerCase() !== modelId.toLowerCase()));
                            setConfirmDeleteId(null);
                        }}>
                            Remove
                        </Button>
                    </div>
                </div>
            </Modal>
        </React.Fragment>,
        document.body
    );
}
