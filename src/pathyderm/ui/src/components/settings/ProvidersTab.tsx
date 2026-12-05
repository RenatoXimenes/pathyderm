import React, { useState, useEffect } from 'react';
import ReactDOM from 'react-dom';
import { ProviderCard } from './ProviderCard';
import { ProviderDetailModal, PROVIDER_META } from './ProviderDetailModal';
import { Globe, Cpu, Database, Key, Zap, X, Loader2 } from 'lucide-react';
import { useModels } from '../../hooks/useModels';
import api from '../../services/api';

interface ProvidersTabProps {
    formValue: any;
    handleChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => void;
    setFormValue: React.Dispatch<React.SetStateAction<any>>;
    onAllowedModelsChange?: (models: string[] | null) => Promise<void>;
    onSave?: () => void;
}

const PROVIDER_ICONS: Record<string, any> = {
    openai: Cpu,
    gemini: Database,
    deepseek: Cpu,
    deepinfra: Key,
    openrouter: Globe,
    moonshot: Cpu,
    anthropic: Cpu,
    custom: Globe,
    mimo: Cpu,
    mistral: Cpu,
    cohere: Cpu,
    xai: Cpu,
    perplexity: Globe,
    groq: Zap,
    sambanova: Zap,
    together: Globe,
    fireworks: Zap,
    siliconflow: Globe,
    huggingface: Cpu,
    aws: Database,
    azure: Database,
    ollama: Cpu,
};

const PROVIDER_ORDER = [
    { id: 'openai', label: 'OpenAI' },
    { id: 'gemini', label: 'Google' },
    { id: 'deepseek', label: 'DeepSeek' },
    { id: 'mistral', label: 'Mistral AI' },
    { id: 'cohere', label: 'Cohere' },
    { id: 'xai', label: 'xAI' },
    { id: 'perplexity', label: 'Perplexity AI' },
    { id: 'groq', label: 'Groq' },
    { id: 'sambanova', label: 'SambaNova' },
    { id: 'together', label: 'Together AI' },
    { id: 'fireworks', label: 'Fireworks AI' },
    { id: 'siliconflow', label: 'SiliconFlow' },
    { id: 'huggingface', label: 'Hugging Face' },
    { id: 'aws', label: 'AWS Bedrock' },
    { id: 'azure', label: 'Azure AI' },
    { id: 'deepinfra', label: 'DeepInfra' },
    { id: 'openrouter', label: 'OpenRouter' },
    { id: 'moonshot', label: 'Moonshot AI' },
    { id: 'anthropic', label: 'Anthropic' },
    { id: 'mimo', label: 'MiMo / Xiaomi' },
    { id: 'zai', label: 'Z.AI (GLM-OCR)' },
    { id: 'jina', label: 'Jina AI' },
    { id: 'ollama', label: 'Ollama (Local)' },
    { id: 'custom', label: 'Custom Protocol' },
];

export const ProvidersTab: React.FC<ProvidersTabProps> = ({ formValue, handleChange, setFormValue, onAllowedModelsChange, onSave }) => {

    const [authLoading, setAuthLoading] = useState<string | null>(null);
    const [errorMessage, setErrorMessage] = useState('');
    const [selectedProvider, setSelectedProvider] = useState<string | null>(null);
    const [deviceFlow, setDeviceFlow] = useState<{user_code: string, device_auth_id: string, interval: number, verification_url: string} | null>(null);
    const pollRef = React.useRef(false);

    // Full provider data (include_all=true) for allowed_models management
    const [allProvidersData, setAllProvidersData] = useState<any[]>([]);

    const { providers: modelProviders, refresh: refreshModels } = useModels('chat');

    useEffect(() => {
        fetchAllProvidersData();
        return () => { pollRef.current = false; };
    }, []);

    const fetchAllProvidersData = async () => {
        try {
            const token = localStorage.getItem('token');
            const apiUrl = process.env.REACT_APP_API_URL || 'http://localhost:8000';
            const res = await fetch(`${apiUrl}/users/settings/api/providers?model_type=chat&include_all=true`, {
                headers: { 'Authorization': token ? `Bearer ${token}` : '' }
            });
            if (res.ok) {
                const data = await res.json();
                setAllProvidersData(data.providers || []);
            }
        } catch { }
    };

    const getAllModelIds = (): string[] => {
        const ids: string[] = [];
        allProvidersData.forEach(p => {
            p.models?.forEach((m: any) => ids.push(m.id));
        });
        return ids;
    };

    const handleRemoveModel = async (modelId: string) => {
        let currentAllowed = formValue.allowed_models;
        if (currentAllowed === null) {
            // First removal: must build explicit list from all known model IDs
            const allIds = getAllModelIds();
            if (allIds.length === 0) {
                // Provider data not yet loaded — refresh then keep allowed_models null (model removed from custom-models store)
                await fetchAllProvidersData();
                await refreshModels();
                return;
            }
            currentAllowed = allIds;
        }
        const lowerModelId = modelId.toLowerCase();
        const newAllowed = currentAllowed.filter((id: string) => id.toLowerCase() !== lowerModelId);
        // If removing brought us back to all models, restore null (no filter)
        const allIds = getAllModelIds();
        const isEffectivelyAll = allIds.length > 0 && newAllowed.length >= allIds.length &&
            allIds.every((id: string) => newAllowed.some((a: string) => a.toLowerCase() === id.toLowerCase()));

        if (onAllowedModelsChange) {
            await onAllowedModelsChange(isEffectivelyAll ? null : newAllowed);
        } else {
            setFormValue((prev: any) => ({ ...prev, allowed_models: isEffectivelyAll ? null : newAllowed }));
        }
    };

    const handleRemoveModels = async (modelIds: string[]) => {
        let currentAllowed = formValue.allowed_models;
        if (currentAllowed === null) {
            currentAllowed = getAllModelIds();
        }
        const idsToRemoveLower = modelIds.map(id => id.toLowerCase());
        const newAllowed = currentAllowed.filter((id: string) => !idsToRemoveLower.includes(id.toLowerCase()));
        
        if (onAllowedModelsChange) {
            await onAllowedModelsChange(newAllowed);
        } else {
            setFormValue((prev: any) => ({ ...prev, allowed_models: newAllowed }));
        }
    };

    const handleAddModels = async (modelIds: string[]) => {
        let currentAllowed = formValue.allowed_models;
        if (currentAllowed === null) {
            // null = all allowed; adding a model that's already included keeps it null
            const allKnown = getAllModelIds();
            const allKnownLower = allKnown.map((id: string) => id.toLowerCase());
            const hasNew = modelIds.some(id => !allKnownLower.includes(id.toLowerCase()));
            if (!hasNew) {
                // All added models are already in the known set; nothing to change
                return;
            }
            if (allKnown.length === 0) {
                // Providers not loaded yet — can't build safe list; add to store and refresh
                await fetchAllProvidersData();
                currentAllowed = getAllModelIds();
                if (currentAllowed.length === 0) {
                    // Still empty; skip allowed_models change
                    await refreshModels();
                    return;
                }
            } else {
                currentAllowed = allKnown;
            }
        }
        const currentAllowedLower = currentAllowed.map((id: string) => id.toLowerCase());
        const newAllowed = [...currentAllowed, ...modelIds.filter((id: string) => !currentAllowedLower.includes(id.toLowerCase()))];

        const allKnown = getAllModelIds();
        const allKnownLower = allKnown.map((id: string) => id.toLowerCase());
        const hasExternal = newAllowed.some((id: string) => !allKnownLower.includes(id.toLowerCase()));
        const isAll = allKnown.length > 0 && newAllowed.length >= allKnown.length && !hasExternal;

        const targetVal = isAll ? null : newAllowed;

        if (onAllowedModelsChange) {
            await onAllowedModelsChange(targetVal);
        } else {
            setFormValue((prev: any) => ({ ...prev, allowed_models: targetVal }));
        }
    };


    const pollDeviceAuth = async (deviceAuthId: string, userCode: string, interval_ms: number) => {
        pollRef.current = true;
        const apiUrl = process.env.REACT_APP_API_URL || 'http://localhost:8000';
        const token = localStorage.getItem('token');
        
        while (pollRef.current) {
            await new Promise(r => setTimeout(r, interval_ms));
            if (!pollRef.current) break;
            
            try {
                const res = await fetch(`${apiUrl}/auth/oauth/openai/device/poll`, {
                    method: 'POST',
                    headers: { 
                        'Authorization': token ? `Bearer ${token}` : '', 
                        'Content-Type': 'application/json' 
                    },
                    body: JSON.stringify({ device_auth_id: deviceAuthId, user_code: userCode })
                });
                
                if (res.ok) {
                    const data = await res.json();
                    if (data.status === 'success') {
                        pollRef.current = false;
                        setDeviceFlow(null);
                        setAuthLoading(null);
                        window.location.reload();
                        return;
                    }
                } else if (res.status !== 403 && res.status !== 404) {
                    pollRef.current = false;
                    setDeviceFlow(null);
                    setAuthLoading(null);
                    setErrorMessage('Authorization failed');
                    return;
                }
            } catch (e) {
                // Ignore network errors and continue polling
            }
        }
    };

    const handleOAuth = async (providerId: string) => {
        setAuthLoading(providerId);
        setErrorMessage('');
        
        if (providerId === 'openai') {
            try {
                const apiUrl = process.env.REACT_APP_API_URL || 'http://localhost:8000';
                const token = localStorage.getItem('token');
                const res = await fetch(`${apiUrl}/auth/oauth/openai/device/init`, {
                    method: 'POST',
                    headers: { 'Authorization': token ? `Bearer ${token}` : '' }
                });
                if (res.ok) {
                    const data = await res.json();
                    setDeviceFlow(data);
                    window.open(data.verification_url, '_blank', 'noopener');
                    
                    const pollInterval = (data.interval || 5) * 1000;
                    pollDeviceAuth(data.device_auth_id, data.user_code, pollInterval);
                } else {
                    setErrorMessage(`Failed to initialize device auth for ${providerId}`);
                    setAuthLoading(null);
                }
            } catch (err: any) {
                setErrorMessage(err.message || 'Failed to connect');
                setAuthLoading(null);
            }
            return;
        }

        if (providerId === 'gemini') {
            const token = localStorage.getItem('token');
            const apiUrl = process.env.REACT_APP_API_URL || 'http://localhost:8000';
            const qs = token ? `?link_token=${token}` : '';
            window.location.href = `${apiUrl}/auth/gemini/login${qs}`;
            return;
        }

        if (providerId === 'google') {
            const token = localStorage.getItem('token');
            const apiUrl = process.env.REACT_APP_API_URL || 'http://localhost:8000';
            const qs = token ? `?link_token=${token}` : '';
            window.location.href = `${apiUrl}/auth/google/login${qs}`;
            return;
        }
    };

    const handleDisconnectOAuth = async (providerId: string) => {
        setAuthLoading(`${providerId}-disconnect`);
        setErrorMessage('');
        
        if (providerId === 'openai') {
            try {
                const token = localStorage.getItem('token');
                const apiUrl = process.env.REACT_APP_API_URL || 'http://localhost:8000';
                await fetch(`${apiUrl}/auth/oauth/openai/disconnect`, {
                    method: 'POST',
                    headers: { 'Authorization': token ? `Bearer ${token}` : '' }
                });
                window.location.reload();
            } catch (error: any) {
                setErrorMessage(error.message || `Failed to disconnect OAuth for ${providerId}`);
                setAuthLoading(null);
            }
            return;
        }

        if (providerId === 'gemini') {
            try {
                const apiUrl = process.env.REACT_APP_API_URL || 'http://localhost:8000';
                const token = localStorage.getItem('token');
                await fetch(`${apiUrl}/auth/gemini/logout`, {
                    method: 'POST',
                    headers: { 'Authorization': token ? `Bearer ${token}` : '' }
                });
                window.location.reload();
            } catch (error: any) {
                setErrorMessage(error.message || `Failed to disconnect Google Gemini OAuth`);
                setAuthLoading(null);
            }
            return;
        }

        if (providerId === 'google') {
            try {
                const apiUrl = process.env.REACT_APP_API_URL || 'http://localhost:8000';
                const token = localStorage.getItem('token');
                await fetch(`${apiUrl}/auth/google/logout`, {
                    method: 'POST',
                    headers: { 'Authorization': token ? `Bearer ${token}` : '' }
                });
                window.location.reload();
            } catch (error: any) {
                setErrorMessage(error.message || `Failed to disconnect Google OAuth`);
                setAuthLoading(null);
            }
            return;
        }
    };
    const getProviderStatus = (id: string): 'connected' | 'key-only' | 'disconnected' => {
        const meta = PROVIDER_META[id];
        if (!meta) return 'disconnected';
        if (id === 'openai' && formValue.openai_oauth_connected) return 'connected';
        if (id === 'gemini' && formValue.gemini_oauth_connected) return 'connected';

        const keyBoolMap: Record<string, string> = {
            openai: 'has_openai_key', gemini: 'has_gemini_key', deepseek: 'has_deepseek_key',
            deepinfra: 'has_deepinfra_key', openrouter: 'has_openrouter_key', custom: 'has_custom_key',
            mimo: 'has_mimo_key', moonshot: 'has_moonshot_key', anthropic: 'has_anthropic_key', zai: 'has_zai_key',
            jina: 'has_jina_key', mistral: 'has_mistral_key', cohere: 'has_cohere_key',
            xai: 'has_xai_key', perplexity: 'has_perplexity_key', groq: 'has_groq_key',
            sambanova: 'has_sambanova_key', together: 'has_together_key', fireworks: 'has_fireworks_key',
            siliconflow: 'has_siliconflow_key', huggingface: 'has_huggingface_key', aws: 'has_aws_key',
            azure: 'has_azure_key', ollama: 'has_ollama_base_url'
        };
        if (keyBoolMap[id] && formValue[keyBoolMap[id]]) return 'key-only';
        return 'disconnected';
    };

    const getModelCount = (id: string): number => {
        const p = modelProviders.find(p => p.id === id);
        return p?.models.length || 0;
    };

    const selectedMeta = selectedProvider ? PROVIDER_ORDER.find(p => p.id === selectedProvider) : null;

    return (
        <div className="w-full max-w-none space-y-6 min-h-[68vh]" role="tabpanel" aria-label="Providers and keys">
            {errorMessage && (
                <div className="p-3 bg-red-100 dark:bg-red-900/30 text-red-700 dark:text-red-300 text-sm rounded-lg">
                    Error: {errorMessage}
                </div>
            )}

{/* Provider Cards Grid */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {PROVIDER_ORDER.map(p => (
                    <ProviderCard
                        key={p.id}
                        title={p.label}
                        icon={PROVIDER_ICONS[p.id] || Cpu}
                        onClick={() => setSelectedProvider(p.id)}
                        status={getProviderStatus(p.id)}
                        modelCount={getModelCount(p.id)}
                    />
                ))}
            </div>

            {/* Provider Detail Modal */}
            <ProviderDetailModal
                isOpen={!!selectedProvider}
                onClose={() => setSelectedProvider(null)}
                providerId={selectedProvider || ''}
                providerName={selectedMeta?.label || ''}
                formValue={formValue}
                handleChange={handleChange}
                setFormValue={setFormValue}

                onOAuth={handleOAuth}
                onDisconnectOAuth={handleDisconnectOAuth}
                authLoading={authLoading}
                onRemoveModel={handleRemoveModel}
                onRemoveModels={handleRemoveModels}
                onAddModels={handleAddModels}
                onRefreshModels={async () => { await refreshModels(); await fetchAllProvidersData(); }}
                onGoogleDriveConnect={() => {
                    const apiUrl = process.env.REACT_APP_API_URL || 'http://localhost:8000';
                    const token = localStorage.getItem('token');
                    const qs = token ? `?link_token=${token}` : '';
                    window.location.href = `${apiUrl}/auth/google/login${qs}`;
                }}
                onGoogleDriveDisconnect={async () => {
                    try {
                        await api.post(`/auth/google/logout`);
                        window.location.reload();
                    } catch (e) {
                        console.error('Failed to disconnect Google Drive', e);
                    }
                }}
                onSave={onSave}
            />

            {/* Device Code Modal */}
            {deviceFlow && ReactDOM.createPortal(
                <div className="fixed inset-0 z-[200] flex items-center justify-center p-4 bg-slate-900/30 animate-in fade-in duration-200">
                    <div className="bg-white dark:bg-slate-900 p-8 rounded-3xl shadow-2xl max-w-sm w-full border border-slate-200 dark:border-white/5 text-center relative animate-in zoom-in-95 duration-200">
                        <button 
                            type="button"
                            onClick={() => { pollRef.current = false; setDeviceFlow(null); setAuthLoading(null); }} 
                            className="absolute top-5 right-5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 transition-colors p-1"
                        >
                            <X className="w-5 h-5" />
                        </button>
                        <h3 className="text-xl font-semibold text-slate-900 dark:text-white mb-2">Connect Codex</h3>
                        <p className="text-sm text-slate-500 dark:text-slate-400 mb-6 px-2">
                            Enter the code below in the window that has just been opened, or access <a href={deviceFlow.verification_url} target="_blank" rel="noopener noreferrer" className="text-blue-500 hover:underline">{deviceFlow.verification_url}</a>
                        </p>
                        <div className="text-4xl font-mono font-semibold tracking-widest text-slate-900 dark:text-white bg-slate-100 dark:bg-slate-800/80 p-5 rounded-2xl mb-8 select-all border border-slate-200 dark:border-white/5">
                            {deviceFlow.user_code}
                        </div>
                        <div className="flex flex-col items-center gap-3">
                            <Loader2 className="w-6 h-6 animate-spin text-slate-400" />
                            <p className="text-sm font-medium text-slate-500 dark:text-slate-400">Awaiting authorization...</p>
                        </div>
                    </div>
                </div>,
                document.body
            )}
        </div>
    );
};
