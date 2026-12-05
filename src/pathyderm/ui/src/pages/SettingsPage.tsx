
import React, { useState, useEffect, useRef } from 'react';
import { Button, Input, Modal, TextArea } from '../components/UI/UI';
import { userAPI, adminAPI, promptAPI } from '../services/api';
import { ProvidersTab } from '../components/settings/ProvidersTab';
import { EngineLimitsTab } from '../components/settings/EngineLimitsTab';
import { SystemPromptsStudio } from '../components/settings/SystemPromptsStudio';
import { ToolRegistryTab } from '../components/settings/ToolRegistryTab';
import { ExtractionTab } from '../components/settings/ExtractionTab';
import { IntegrationsTab } from '../components/settings/IntegrationsTab';
import { AdminTab } from '../components/settings/AdminTab';
// Icons
import { Loader2, Save, RefreshCw, Key, Sliders, Plug, Settings as Settings2, Trash2, Menu, X, ChevronRight, AlertTriangle, Cpu, Wrench, MessageSquareCode, Database } from 'lucide-react';
import { toast, Toaster } from 'sonner';

// Settings Page Component

const SettingsPage: React.FC = () => {
    type SettingsTabId = 'providers' | 'models_limits' | 'tool_registry' | 'system_prompts' | 'extraction' | 'integrations' | 'admin';

    const [loading, setLoading] = useState(true);
    const [saving, setSaving] = useState(false);

    const [chatProvider, setChatProvider] = useState<string>('openai'); // Still needed for auth panels? Maybe derives from selection now.

    const [initialFormValue, setInitialFormValue] = useState<any>(null);
    const [formValue, setFormValue] = useState({
        provider: 'openai',
        embedding_provider: 'openai',
        openai_api_key: '',
        deepinfra_api_key: '',
        deepseek_api_key: '',
        gemini_api_key: '',
        openrouter_api_key: '',
        custom_api_key: '',
        custom_api_base_url: '',
        custom_api_model: '',
        mimo_api_key: '',
        mimo_model: '',
        moonshot_api_key: '',
        anthropic_api_key: '',
        zai_api_key: '',
        jina_api_key: '',
        model: '',
        embedding_model: '',
        chunk_token_size: 600,
        chunk_overlap_token_size: 80,
        chunk_min_token_size: 100,
        max_token_for_text_unit: 4000,
        max_concurrent_docs: 5,
        extraction_engine: 'docling',
        entity_types: [] as (string | { name: string; description?: string })[],
        extraction_instructions: '',
        concurrent_requests: 16,
        concurrent_requests_llm: 8,
        concurrent_requests_embedding: 24,
        concurrent_requests_rerank: 4,
        olmocr_safety_enabled: true,
        olmocr_max_pages: 10,
        exclude_headers_footers: false,
        app_script_webhook_url: '',
        google_docs_folder_id: '',
        // Google OAuth status (read-only, from API)
        google_oauth_connected: false,
        google_oauth_email: '' as string | null,
        // Chat Defaults
        default_chat_model: 'default',
        default_chat_tokens: 4000,
        default_chat_chunks: 20,
        allowed_models: null as string[] | null,
        // Prompt Defaults
        default_prompt_model: 'default',
        default_prompt_chunks: 20,
        keyword_extraction_model: null as string | null,
        agent_max_iterations: 0,
    });

    const [templates, setTemplates] = useState<any[]>([]);
    const [newTemplate, setNewTemplate] = useState({ name: '', template_id: '', entity_type: '' });
    const [activeTab, setActiveTab] = useState<SettingsTabId>('providers');
    const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
    const originalChunksRef = useRef<{ chat: number; prompt: number }>({ chat: 20, prompt: 20 });
    const [chunkPropagateModal, setChunkPropagateModal] = useState<{ open: boolean; oldTokens: number; newTokens: number; pendingSubmitData: any }>({ open: false, oldTokens: 12000, newTokens: 12000, pendingSubmitData: null });

    useEffect(() => {
        loadSettings();
        loadTemplates();

        const handleCloseSidebars = () => setIsMobileMenuOpen(false);
        window.addEventListener('close-sidebars', handleCloseSidebars);
        return () => window.removeEventListener('close-sidebars', handleCloseSidebars);
    }, []);

    const loadSettings = async () => {
        try {
            setLoading(true);
            const response = await userAPI.getAPISettings();
            const settings = response.data;
            setFormValue(prev => {
                const newForm = {
                    ...prev,
                    ...settings,
                    entity_types: settings.entity_types || [],
                    openai_api_key: settings.has_openai_key ? '••••••••' : '',
                    deepinfra_api_key: settings.has_deepinfra_key ? '••••••••' : '',
                    deepseek_api_key: settings.has_deepseek_key ? '••••••••' : '',
                    gemini_api_key: settings.has_gemini_key ? '••••••••' : '',
                    openrouter_api_key: settings.has_openrouter_key ? '••••••••' : '',
                    custom_api_key: settings.has_custom_key ? '••••••••' : '',
                    mimo_api_key: settings.has_mimo_key ? '••••••••' : '',
                    moonshot_api_key: settings.has_moonshot_key ? '••••••••' : '',
                    anthropic_api_key: settings.has_anthropic_key ? '••••••••' : '',
                    zai_api_key: settings.has_zai_key ? '••••••••' : '',
                    jina_api_key: settings.has_jina_key ? '••••••••' : '',
                    allowed_models: settings.allowed_models,
                };
                
                // Sort tools to keep stable stringify
                if (newForm.advanced_config?.disabled_tools) {
                    newForm.advanced_config.disabled_tools = [...newForm.advanced_config.disabled_tools].sort();
                }
                
                setInitialFormValue(newForm);
                return newForm;
            });
            // Track original chunk values for propagation detection
            originalChunksRef.current = {
                chat: settings.max_token_for_text_unit || 12000,
                prompt: settings.default_prompt_chunks || 20
            };
        } catch (error) {
            console.error("Error loading settings", error);
        } finally {
            setLoading(false);
        }
    };

    const loadTemplates = async () => {
        try {
            const response = await promptAPI.getTemplates();
            setTemplates(response.data);
        } catch (error) { console.error(error); }
    };

    const handleAddTemplate = async () => {
        if (!newTemplate.name || !newTemplate.template_id) return;
        try {
            const response = await promptAPI.createTemplate(newTemplate);
            setTemplates([...templates, response.data]);
            setNewTemplate({ name: '', template_id: '', entity_type: '' });
        } catch (e) { console.error(e); }
    };

    const handleDeleteTemplate = async (id: string) => {
        try {
            await promptAPI.deleteTemplate(id);
            setTemplates(templates.filter(t => t.id !== id));
        } catch (e) { console.error(e); }
    };


    const getProviderCredentials = (provider: string) => {
        let api_key = '';
        let base_url = '';

        if (provider === 'openai') api_key = formValue.openai_api_key;
        else if (provider === 'deepseek') api_key = formValue.deepseek_api_key;
        else if (provider === 'gemini') api_key = formValue.gemini_api_key;
        else if (provider === 'openrouter') api_key = formValue.openrouter_api_key;
        else if (provider === 'custom') {
            api_key = formValue.custom_api_key;
            base_url = formValue.custom_api_base_url;
        } else if (provider === 'mimo') api_key = formValue.mimo_api_key;

        if (api_key.includes('••••')) api_key = '';
        return { api_key, base_url };
    };





    const [entityModal, setEntityModal] = useState<{ open: boolean; index: number | null; name: string; description: string }>({
        open: false,
        index: null,
        name: '',
        description: ''
    });

    const [entityBulkText, setEntityBulkText] = useState('');

    const handleOpenEntityModal = (index: number | null = null) => {
        if (index !== null) {
            const entity = formValue.entity_types[index];
            if (typeof entity === 'string') {
                setEntityModal({ open: true, index, name: entity, description: '' });
            } else {
                setEntityModal({ open: true, index, name: entity.name, description: entity.description || '' });
            }
        } else {
            setEntityModal({ open: true, index: null, name: '', description: '' });
        }
    };

    const handleSaveEntity = () => {
        if (!entityModal.name) return;

        const newEntity = { name: entityModal.name, description: entityModal.description };

        setFormValue(prev => {
            const newTypes = [...prev.entity_types];
            if (entityModal.index !== null) {
                newTypes[entityModal.index] = newEntity;
            } else {
                newTypes.push(newEntity);
            }
            return { ...prev, entity_types: newTypes };
        });
        setEntityModal(prev => ({ ...prev, open: false }));
    };

    const handleRemoveEntityType = (index: number) => {
        setFormValue(prev => ({
            ...prev,
            entity_types: prev.entity_types.filter((_, i) => i !== index)
        }));
    };

    const parseEntityBulkText = (value: string) => {
        const lines = value.split('\n');
        const result: { name: string; description?: string }[] = [];
        const seen = new Set<string>();

        for (const rawLine of lines) {
            const line = rawLine.trim();
            if (!line) continue;

            const parts = line.split(':');
            const name = parts[0].trim();
            if (!name) continue;

            const key = name.toLowerCase();
            if (seen.has(key)) continue;
            seen.add(key);

            const description = parts.length > 1 ? parts.slice(1).join(':').trim() : '';
            if (description) {
                result.push({ name, description });
            } else {
                result.push({ name });
            }
        }
        return result;
    };

    const handleApplyEntityBulk = () => {
        const parsed = parseEntityBulkText(entityBulkText);
        setFormValue(prev => ({
            ...prev,
            entity_types: parsed
        }));
    };

    const handleChange = (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => {
        const { name, value, type } = e.target;
        setFormValue(prev => ({
            ...prev,
            [name]: type === 'number' ? Number(value) : value
        }));
    };

    const handleCheckboxChange = (name: string, checked: boolean) => {
        setFormValue(prev => ({ ...prev, [name]: checked }));
    };

    const handleAllowedModelsChange = async (newAllowed: string[] | null) => {
        const newData = { ...formValue, allowed_models: newAllowed };
        setFormValue(newData);
        try {
            const submitData: any = { ...newData };
            if (submitData.openai_api_key?.startsWith('••••')) delete submitData.openai_api_key;
            if (submitData.deepinfra_api_key?.startsWith('••••')) delete submitData.deepinfra_api_key;
            if (submitData.deepseek_api_key?.startsWith('••••')) delete submitData.deepseek_api_key;
            if (submitData.gemini_api_key?.startsWith('••••')) delete submitData.gemini_api_key;
            if (submitData.openrouter_api_key?.startsWith('••••')) delete submitData.openrouter_api_key;
            if (submitData.custom_api_key?.startsWith('••••')) delete submitData.custom_api_key;
            if (submitData.mimo_api_key?.startsWith('••••')) delete submitData.mimo_api_key;
            if (submitData.moonshot_api_key?.startsWith('••••')) delete submitData.moonshot_api_key;
            if (submitData.anthropic_api_key?.startsWith('••••')) delete submitData.anthropic_api_key;
            if (submitData.zai_api_key?.startsWith('••••')) delete submitData.zai_api_key;

            if (!submitData.provider) submitData.provider = 'openai';

            await userAPI.updateAPISettings(submitData);
            await loadSettings();
        } catch (error) {
            console.error(error);
            toast.error("Error saving the removed/added template to the cloud.");
        }
    };

    // Programmatic save (called by ProviderDetailModal on close when keys were changed)
    const saveSettings = async () => {
        try {
            const submitData: any = { ...formValue };
            // Don't send masked keys
            if (submitData.openai_api_key?.startsWith('••••')) delete submitData.openai_api_key;
            if (submitData.deepinfra_api_key?.startsWith('••••')) delete submitData.deepinfra_api_key;
            if (submitData.deepseek_api_key?.startsWith('••••')) delete submitData.deepseek_api_key;
            if (submitData.gemini_api_key?.startsWith('••••')) delete submitData.gemini_api_key;
            if (submitData.openrouter_api_key?.startsWith('••••')) delete submitData.openrouter_api_key;
            if (submitData.custom_api_key?.startsWith('••••')) delete submitData.custom_api_key;
            if (submitData.mimo_api_key?.startsWith('••••')) delete submitData.mimo_api_key;
            if (submitData.moonshot_api_key?.startsWith('••••')) delete submitData.moonshot_api_key;
            if (submitData.anthropic_api_key?.startsWith('••••')) delete submitData.anthropic_api_key;
            if (submitData.zai_api_key?.startsWith('••••')) delete submitData.zai_api_key;

            if (!submitData.provider) submitData.provider = 'openai';

            await userAPI.updateAPISettings(submitData);
            toast.success('Key saved successfully!');
            await loadSettings();
        } catch (error) {
            console.error(error);
            toast.error('Error saving API key.');
        }
    };

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setSaving(true);
        try {
            // Logic similar to original file for preparing data...
            const submitData: any = { ...formValue };
            // Don't send masked keys
            if (submitData.openai_api_key.startsWith('••••')) delete submitData.openai_api_key;
            if (submitData.deepinfra_api_key.startsWith('••••')) delete submitData.deepinfra_api_key;
            if (submitData.deepseek_api_key.startsWith('••••')) delete submitData.deepseek_api_key;
            if (submitData.gemini_api_key.startsWith('••••')) delete submitData.gemini_api_key;
            if (submitData.openrouter_api_key.startsWith('••••')) delete submitData.openrouter_api_key;
            if (submitData.custom_api_key.startsWith('••••')) delete submitData.custom_api_key;
            if (submitData.mimo_api_key.startsWith('••••')) delete submitData.mimo_api_key;
            if (submitData.moonshot_api_key?.startsWith('••••')) delete submitData.moonshot_api_key;
            if (submitData.anthropic_api_key?.startsWith('••••')) delete submitData.anthropic_api_key;
            if (submitData.zai_api_key?.startsWith('••••')) delete submitData.zai_api_key;

            // Ensure provider is never null/undefined (backend requires a valid string)
            if (!submitData.provider) submitData.provider = 'openai';

            await userAPI.updateAPISettings(submitData);

            // Check if token budget changed
            const tokensChanged = submitData.max_token_for_text_unit !== undefined && submitData.max_token_for_text_unit !== originalChunksRef.current.chat;

            if (tokensChanged) {
                // Show propagation modal
                const oldTokens = originalChunksRef.current.chat;
                setChunkPropagateModal({
                    open: true,
                    oldTokens: oldTokens,
                    newTokens: submitData.max_token_for_text_unit,
                    pendingSubmitData: submitData
                });
            } else {
                toast.success("Successfully saved settings!");
                await loadSettings();
            }

            // Update localStorage cache
            if (submitData.max_token_for_text_unit !== undefined) {
                localStorage.setItem('pathrag_settings_context_tokens', submitData.max_token_for_text_unit.toString());
            }
        } catch (error) {
            console.error(error);
            alert("Error saving settings.");
        } finally {
            setSaving(false);
        }
    };

    const [cleanupModal, setCleanupModal] = useState<{ open: boolean; target: 'chats' | 'documents' | 'all' | null; loading: boolean }>({
        open: false,
        target: null,
        loading: false
    });

    const activeTabMeta: Record<SettingsTabId, { title: string; icon: React.ReactNode }> = {
        providers: { title: 'API Providers', icon: <Key className="w-6 h-6" /> },
        models_limits: { title: 'Engine & Limits', icon: <Cpu className="w-6 h-6" /> },
        tool_registry: { title: 'Tool Registry', icon: <Wrench className="w-6 h-6" /> },
        system_prompts: { title: 'Prompts Studio', icon: <MessageSquareCode className="w-6 h-6" /> },
        extraction: { title: 'Extraction and RAG', icon: <Database className="w-6 h-6" /> },
        integrations: { title: 'Integrations', icon: <Plug className="w-6 h-6" /> },
        admin: { title: 'Advanced', icon: <Trash2 className="w-6 h-6" /> },
    };

    const handleCleanup = (target: 'chats' | 'documents' | 'all') => {
        setCleanupModal({ open: true, target, loading: false });
    };

    const confirmCleanup = async () => {
        if (!cleanupModal.target) return;
        setCleanupModal(prev => ({ ...prev, loading: true }));
        try {
            await adminAPI.clearDatabase(cleanupModal.target);
            toast.success("Cleaning performed successfully!");
            setCleanupModal(prev => ({ ...prev, open: false }));
        } catch (error) {
            console.error(error);
            toast.error("Error while cleaning.");
        } finally {
            setCleanupModal(prev => ({ ...prev, loading: false }));
        }
    };

    const handleChunkPropagate = async (propagateToExisting: boolean) => {
        if (propagateToExisting) {
            const newVal = chunkPropagateModal.newTokens;
            const keysToUpdate: string[] = [];
            for (let i = 0; i < localStorage.length; i++) {
                const key = localStorage.key(i);
                if (key && key.startsWith('pathrag_chat_') && key.endsWith('_context_tokens')) {
                    keysToUpdate.push(key);
                }
            }
            keysToUpdate.forEach(key => {
                localStorage.setItem(key, newVal.toString());
            });
            toast.success(`Settings saved. Applied the ${newVal}-token limit to ${keysToUpdate.length} existing chats.`);
        } else {
            toast.success("Saved Settings! Value applied only to new chats.");
        }
        setChunkPropagateModal(prev => ({ ...prev, open: false }));
        await loadSettings();
    };

    const isDirty = initialFormValue !== null && JSON.stringify(formValue) !== JSON.stringify(initialFormValue);



    if (loading) return <div className="flex justify-center p-10"><Loader2 className="animate-spin" /></div>;

    return (
        <div className="flex flex-col h-full w-full bg-slate-100 dark:bg-slate-900">
            <Toaster position="top-right" richColors />
            {/* Mobile Sidebar Overlay */}
            {isMobileMenuOpen && (
                <div className="fixed inset-0 z-[100] flex md:hidden">
                    {/* Overlay fundo escuro */}
                    <div
                        className="fixed inset-0 bg-slate-900/30"
                        onClick={() => setIsMobileMenuOpen(false)}
                    />

                    {/* Sidebar */}
                    <div className="relative flex w-72 max-w-[80vw] flex-col bg-white dark:bg-slate-900 shadow-2xl h-full animate-in slide-in-from-left duration-200 border-r border-slate-200 dark:border-slate-800">
                        <div className="flex items-center justify-between p-4 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-900/50 shrink-0">
                            <h2 className=" font-semibold text-lg text-slate-800 dark:text-slate-100">Navigation</h2>
                            <button
                                type="button"
                                onClick={() => setIsMobileMenuOpen(false)}
                                className="p-2 text-slate-500 hover:text-slate-700 hover:bg-slate-100 dark:hover:text-slate-300 dark:hover:bg-slate-800 rounded-full transition-colors"
                            >
                                <X className="w-5 h-5" />
                            </button>
                        </div>
                        <div className="flex-1 overflow-y-auto p-4 space-y-2">
                            {(Object.keys(activeTabMeta) as SettingsTabId[]).map(tab => (
                                <button
                                    key={tab}
                                    type="button"
                                    onClick={() => {
                                        setActiveTab(tab);
                                        setIsMobileMenuOpen(false);
                                    }}
                                    className={`w-full flex items-center gap-3 px-4 py-3 rounded-lg text-sm font-medium transition-colors ${activeTab === tab
                                        ? tab === 'admin'
                                            ? 'bg-red-50 text-red-600 dark:bg-red-900/20 dark:text-red-400'
                                            : 'bg-blue-50 text-blue-600 dark:bg-blue-900/20 dark:text-blue-400'
                                        : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
                                        }`}
                                >
                                    <span className={`[&>svg]:w-5 [&>svg]:h-5 ${activeTab === tab ? (tab === 'admin' ? 'text-red-600 dark:text-red-400' : 'text-blue-600 dark:text-blue-400') : 'text-slate-500 dark:text-slate-400'}`}>
                                        {activeTabMeta[tab].icon}
                                    </span>
                                    {activeTabMeta[tab].title}
                                </button>
                            ))}
                        </div>
                    </div>
                </div>
            )}

            <form onSubmit={handleSubmit} className="flex flex-col h-full w-full min-h-0">

                <div className="shrink-0 z-20 bg-slate-100 dark:bg-slate-900 border-b border-slate-200 dark:border-slate-800 px-2 pt-2 md:pt-4 pb-2">
                    <div className="max-w-6xl mx-auto w-full">
                    {/* Mobile: discrete pill button to open settings sidebar */}
                    <div className="md:hidden flex items-center">
                        <button
                            type="button"
                            onClick={() => setIsMobileMenuOpen(true)}
                            className="inline-flex items-center gap-2 px-3 py-2 text-sm font-medium rounded-full bg-white/80 dark:bg-slate-800/80 backdrop-blur-sm border border-slate-200/60 dark:border-slate-700/60 shadow-sm hover:shadow-md hover:bg-white dark:hover:bg-slate-800 text-slate-700 dark:text-slate-300 transition-all duration-200 "
                        >
                            <span className="[&>svg]:w-4 [&>svg]:h-4 text-slate-500 dark:text-slate-400">
                                {activeTabMeta[activeTab].icon}
                            </span>
                            <span className="max-w-[140px] truncate">{activeTabMeta[activeTab].title}</span>
                            <ChevronRight className="w-3.5 h-3.5 text-slate-400 dark:text-slate-500" />
                        </button>
                    </div>

                    {/* Desktop Tabs */}
                    <div className="hidden md:flex p-1 space-x-1 bg-slate-200/50 dark:bg-slate-800/50 rounded-xl">
                        {(Object.keys(activeTabMeta) as SettingsTabId[]).map(tab => (
                            <button
                                key={tab}
                                type="button"
                                onClick={() => setActiveTab(tab)}
                                className={`flex items-center justify-center gap-2 px-4 py-2.5 text-sm font-medium rounded-lg transition-all duration-200 flex-1 whitespace-nowrap ${activeTab === tab
                                    ? tab === 'admin'
                                        ? 'bg-white dark:bg-slate-700 text-red-600 dark:text-red-400 shadow-sm ring-1 ring-slate-900/5 dark:ring-slate-100/5'
                                        : 'bg-white dark:bg-slate-700 text-blue-600 dark:text-blue-400 shadow-sm ring-1 ring-slate-900/5 dark:ring-slate-100/5'
                                    : tab === 'admin'
                                        ? 'text-slate-600 dark:text-slate-400 hover:bg-white/50 dark:hover:bg-slate-700/50 hover:text-red-600 dark:hover:text-red-400'
                                        : 'text-slate-600 dark:text-slate-400 hover:bg-white/50 dark:hover:bg-slate-700/50 hover:text-slate-900 dark:hover:text-slate-200'}`}
                            >
                                <span className="[&>svg]:w-4 [&>svg]:h-4">{activeTabMeta[tab].icon}</span>
                                {activeTabMeta[tab].title}
                            </button>
                        ))}
                    </div>
                    </div>
                </div>

                <div className="flex-1 overflow-y-auto px-2 py-4 sm:p-6 lg:p-8">
                    <div className="max-w-6xl mx-auto w-full space-y-8 [&_input]:h-9 [&_input]:py-1 [&_select]:h-9 pb-24">

                {activeTab === 'providers' && (
                    <ProvidersTab formValue={formValue} handleChange={handleChange} setFormValue={setFormValue} onAllowedModelsChange={handleAllowedModelsChange} onSave={saveSettings} />
                )}

                {activeTab === 'models_limits' && (
                    <EngineLimitsTab
                        formValue={formValue}
                        handleChange={handleChange}
                        setFormValue={setFormValue}
                    />
                )}
                
                {activeTab === 'tool_registry' && (
                    <ToolRegistryTab
                        formValue={formValue}
                        setFormValue={setFormValue}
                    />
                )}
                
                {activeTab === 'system_prompts' && (
                    <SystemPromptsStudio />
                )}
                
                {activeTab === 'extraction' && (
                    <ExtractionTab
                        formValue={formValue}
                        handleChange={handleChange}
                        setFormValue={setFormValue}
                        handleOpenEntityModal={handleOpenEntityModal}
                        handleRemoveEntityType={handleRemoveEntityType}
                        entityBulkText={entityBulkText}
                        setEntityBulkText={setEntityBulkText}
                        handleApplyEntityBulk={handleApplyEntityBulk}
                    />
                )}

                {activeTab === 'integrations' && (
                    <IntegrationsTab
                        formValue={formValue}
                        handleChange={handleChange}
                        templates={templates}
                        newTemplate={newTemplate}
                        setNewTemplate={setNewTemplate}
                        handleAddTemplate={handleAddTemplate}
                        handleDeleteTemplate={handleDeleteTemplate}
                    />
                )}

                {activeTab === 'admin' && (
                    <AdminTab handleCleanup={handleCleanup} formValue={formValue} setFormValue={setFormValue} />
                )}

                <Modal
                    isOpen={entityModal.open}
                    onClose={() => setEntityModal(prev => ({ ...prev, open: false }))}
                    title={entityModal.index !== null ? "Edit Category" : "New Category"}
                >
                    <div className="space-y-4">
                        <Input
                            label="Entity Name"
                            placeholder="Ex: PERSON, ORGANIZATION..."
                            value={entityModal.name}
                            onChange={(e) => setEntityModal(prev => ({ ...prev, name: e.target.value.toUpperCase() }))}
                            fullWidth
                        />
                        <TextArea
                            label="Description / Definition"
                            placeholder="Describe what this entity represents to help the AI..."
                            value={entityModal.description}
                            onChange={(e) => setEntityModal(prev => ({ ...prev, description: e.target.value }))}
                            className="h-32"
                        />
                        <div className="flex justify-end gap-2 pt-2">
                            <Button type="button" variant="secondary" onClick={() => setEntityModal(prev => ({ ...prev, open: false }))}>
                                Cancel
                            </Button>
                            <Button type="button" onClick={handleSaveEntity} disabled={!entityModal.name}>
                                Save Category
                            </Button>
                        </div>
                    </div>
                </Modal>

                <Modal
                    isOpen={cleanupModal.open}
                    onClose={() => setCleanupModal(prev => ({ ...prev, open: false }))}
                    title="Confirm Exclusion"
                >
                    <div className="text-center p-4">
                        <div className="text-6xl mb-4">🗑️</div>
                        <p className="text-lg mb-2">
                            Are you sure you want to delete <strong>{
                                cleanupModal.target === 'chats' ? 'all chats' :
                                    cleanupModal.target === 'documents' ? 'all documents' :
                                        'Everything (chats and documents)'
                            }</strong>?
                        </p>
                        <p className="text-slate-500 text-sm mb-6">
                            This action is irreversible and all selected data will be lost permanently.
                        </p>
                        <div className="flex justify-center gap-4">
                            <Button type="button" variant="secondary" onClick={() => setCleanupModal(prev => ({ ...prev, open: false }))}>
                                Cancel
                            </Button>
                            <Button type="button" variant="danger" onClick={confirmCleanup} loading={cleanupModal.loading}>
                                Yes, Delete All
                            </Button>
                        </div>
                    </div>
                </Modal>
                <div className="fixed bottom-0 left-0 right-0 p-4 bg-white/80 backdrop-blur border-t border-slate-200 flex justify-end gap-4 z-[90] dark:bg-slate-900/80 dark:border-slate-800">
                    <Button type="button" variant="secondary" onClick={loadSettings} disabled={!isDirty || saving}>
                        <RefreshCw className="w-4 h-4 mr-2" /> Discard
                    </Button>
                    <Button type="submit" disabled={!isDirty || saving} className={!isDirty ? "opacity-50 cursor-not-allowed" : ""}>
                        {saving ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Save className="w-4 h-4 mr-2" />}
                        {isDirty ? 'Save Changes' : 'Saved'}
                    </Button>
                </div>
                    </div>
                </div>
            </form >

            {/* Chunk Propagation Modal */}
            {chunkPropagateModal.open && (
                <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-slate-900/30">
                    <div className="bg-white dark:bg-slate-900 rounded-xl shadow-2xl w-full max-w-sm border border-slate-200 dark:border-slate-700 p-6">
                        <div className="flex items-center gap-3 mb-4">
                            <div className="p-2 bg-amber-100 dark:bg-amber-900/30 rounded-lg">
                                <AlertTriangle className="w-5 h-5 text-amber-600 dark:text-amber-400" />
                            </div>
                            <h3 className="text-base font-semibold text-slate-800 dark:text-slate-100">
                            Apply context token change
                        </h3>
                        </div>
                        <p className="text-sm text-slate-600 dark:text-slate-400 mb-1">
                            Context tokens changed from <strong>{chunkPropagateModal.oldTokens}</strong> to <strong>{chunkPropagateModal.newTokens}</strong>.
                        </p>
                        <p className="text-sm text-slate-600 dark:text-slate-400 mb-5">
                            Do you want to apply to all existing chats or just to the next ones?
                        </p>
                        <div className="flex flex-col gap-2">
                            <button
                                type="button"
                                onClick={() => handleChunkPropagate(true)}
                                className="w-full px-4 py-2.5 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition-colors"
                            >
                                Apply to all existing chats
                            </button>
                            <button
                                type="button"
                                onClick={() => handleChunkPropagate(false)}
                                className="w-full px-4 py-2.5 text-sm font-medium text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 rounded-lg transition-colors border border-slate-200 dark:border-slate-600"
                            >
                                New chats only
                            </button>
                        </div>
                    </div>
                </div>
            )}
        </div >
    );
};



export default SettingsPage;
