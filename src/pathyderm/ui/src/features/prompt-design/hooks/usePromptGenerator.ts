import { useState, useEffect, useCallback } from 'react';
import { usePrompt } from '../../../context/PromptContext';
import { promptAPI, userAPI, documentAPI } from '../../../services/api';
import { toast } from 'sonner';

// Helper types (copied from original)
export interface Variable {
    id: string;
    name: string;
    prompt: string;
    retrieval_query?: string;
    value?: string;
    provider?: string;
    model?: string;
    isGenerating?: boolean;
    chunk_ids?: string[];
    contextData?: any;
    retrievalMeta?: any;
    context_tokens?: number;
}

export interface CitationModalState {
    open: boolean;
    filename: string;
    page: string | number | (string | number)[];
    chunkContent: string;
    loadingChunk: boolean;
    documentId: string | null;
    viewMode: 'text' | 'pdf';
    pdfBlobUrl: string | null;
    lines?: string;
    chatId: string | null;
    citationIndex: number | null;
    instanceId: string | null;
}

export const usePromptGenerator = () => {
    // Context
    const {
        selectedGroup,
        variables,
        setVariables,
        templates,
        allTemplates,
        folders,
        updateGroup,
        createVariable,
        updateVariable,
        deleteVariable,
        loadVariables,
        loadInitialData,
        groups,
        createGroup,
        deleteGroup,
        setSelectedGroup
    } = usePrompt();

    // Local State
    const [fileName, setFileName] = useState('New Document');
    const [destinationFolderId, setDestinationFolderId] = useState('');
    const [docUrl, setDocUrl] = useState('');
    const [isSyncing, setIsSyncing] = useState(false);
    const [isImporting, setIsImporting] = useState(false);

    // UI/Modal States
    const [isConfigOpen, setIsConfigOpen] = useState(false);
    const [sidebarOpen, setSidebarOpen] = useState(true);
    const [isSystemPromptOpen, setIsSystemPromptOpen] = useState(false);
    const [systemPrompt, setSystemPrompt] = useState('');
    const [activeVariableId, setActiveVariableId] = useState<string | null>(null);
    const [activeField, setActiveField] = useState<'prompt' | 'retrieval_query' | 'value' | null>(null);
    const [debugVariableId, setDebugVariableId] = useState<string | null>(null);
    const [configVariableId, setConfigVariableId] = useState<string | null>(null);
    const [folderDropdownOpen, setFolderDropdownOpen] = useState(false);

    // Global Settings State
    const [globalModel, setGlobalModel] = useState<string>('');
    const [globalContextTokens, setGlobalContextTokens] = useState<number>(12000);
    const [isApplyingGlobal, setIsApplyingGlobal] = useState(false);

    // Citation Modal State
    const [citationModal, setCitationModal] = useState<CitationModalState>({
        open: false,
        filename: '',
        page: '',
        chunkContent: '',
        loadingChunk: false,
        documentId: null,
        viewMode: 'text',
        pdfBlobUrl: null,
        lines: undefined,
        chatId: null,
        citationIndex: null,
        instanceId: null
    });

    // Full Viewer State
    const [fullViewerOpen, setFullViewerOpen] = useState(false);
    const [selectedDocumentId, setSelectedDocumentId] = useState<string | null>(null);
    const [viewerInitialPage, setViewerInitialPage] = useState(1);
    const [viewerHighlightLines, setViewerHighlightLines] = useState<string | undefined>(undefined);
    const [viewerHighlightText, setViewerHighlightText] = useState<string | undefined>(undefined);

    // Initialization Effect
    useEffect(() => {
        loadInitialData();
    }, [loadInitialData]);

    // Load Settings Effect
    useEffect(() => {
        const loadSettings = async () => {
            try {
                const response = await userAPI.getAPISettings();
                let defaultFolderId = response.data?.google_docs_folder_id || '';

                if (response.data?.max_token_for_text_unit) {
                    setGlobalContextTokens(response.data.max_token_for_text_unit);
                }
                if (response.data?.default_prompt_model && response.data.default_prompt_model !== 'default') {
                    let model = response.data.default_prompt_model;
                    if (!model.includes(':')) {
                        if (model.startsWith('claude')) model = `openrouter:${model}`;
                        else if (model.startsWith('gemini')) model = `gemini:${model}`;
                        else if (model.startsWith('deepseek')) model = `deepseek:${model}`;
                        else model = `openai:${model}`;
                    }
                    setGlobalModel(model);
                }

                if (selectedGroup) {
                    setFileName(selectedGroup.output_filename || 'New Document');
                    setDestinationFolderId(selectedGroup.output_folder_id || defaultFolderId);
                    setSystemPrompt(selectedGroup.system_prompt || '');
                } else {
                    setFileName('New Document');
                    setDestinationFolderId(defaultFolderId);
                    setSystemPrompt('');
                }
            } catch (error) {
                console.error('Error loading settings:', error);
            }
        };
        loadSettings();
    }, [selectedGroup]);

    // Update Doc URL Effect
    useEffect(() => {
        if (selectedGroup && selectedGroup.template_id) {
            const template = allTemplates.find(t => String(t.id) === String(selectedGroup.template_id));
            if (template && template.template_id) {
                let url = template.template_id;
                if (!url.startsWith('http')) {
                    url = `https://docs.google.com/document/d/${url}/preview`;
                } else if (url.includes('/edit')) {
                    url = url.replace(/\/edit.*$/, '/preview');
                }
                setDocUrl(url);
            } else {
                setDocUrl('');
            }
        } else {
            setDocUrl('');
        }
    }, [selectedGroup, allTemplates]);

    // Handlers
    const closeCitationModal = useCallback(() => {
        if (citationModal.pdfBlobUrl) URL.revokeObjectURL(citationModal.pdfBlobUrl);
        setCitationModal(prev => ({ ...prev, open: false, chunkContent: '', pdfBlobUrl: null, instanceId: null }));
    }, [citationModal.pdfBlobUrl]);

    const openFullViewer = useCallback(() => {
        if (citationModal.documentId) {
            setSelectedDocumentId(citationModal.documentId);

            let page = 1;
            if (Array.isArray(citationModal.page)) {
                page = parseInt(String(citationModal.page[0])) || 1;
            } else {
                page = parseInt(String(citationModal.page)) || 1;
            }
            setViewerInitialPage(page);
            setViewerHighlightLines(citationModal.lines);
            setViewerHighlightText(citationModal.chunkContent);

            setFullViewerOpen(true);
            closeCitationModal();
        }
    }, [citationModal, closeCitationModal]);

    const loadPdfContent = useCallback(async () => {
        if (!citationModal.documentId || citationModal.pdfBlobUrl) return;
        try {
            const contentResponse = await documentAPI.getDocumentContent(citationModal.documentId);
            const pdfBlob = contentResponse.data instanceof Blob ? contentResponse.data : new Blob([contentResponse.data], { type: 'application/pdf' });
            if (pdfBlob.size > 0) {
                setCitationModal(prev => ({ ...prev, pdfBlobUrl: URL.createObjectURL(pdfBlob) }));
            }
        } catch (error) {
            console.error("Error loading PDF:", error);
        }
    }, [citationModal.documentId, citationModal.pdfBlobUrl]);

    // Fetch Citation Content Effect
    useEffect(() => {
        if (citationModal.open) {
            const fetchContent = async () => {
                let targetFilename = citationModal.filename;
                let targetPage = citationModal.page;

                try {
                    const folderId = selectedGroup?.folder_id ? String(selectedGroup.folder_id) : undefined;

                    const res = await documentAPI.getCitationContent(
                        targetFilename,
                        typeof targetPage === 'string' ? parseInt(targetPage) : (Array.isArray(targetPage) ? Number(targetPage[0]) : Number(targetPage)),
                        folderId
                    );

                    setCitationModal(prev => {
                        if (prev.instanceId !== citationModal.instanceId) return prev;
                        return {
                            ...prev,
                            chunkContent: res.data.content,
                            documentId: res.data.document_id ? String(res.data.document_id) : citationModal.documentId,
                            loadingChunk: false,
                        };
                    });
                } catch (error) {
                    console.error("Error fetching citation content:", error);
                    setCitationModal(prev => {
                        if (prev.instanceId !== citationModal.instanceId) return prev;
                        return {
                            ...prev,
                            chunkContent: "Could not load the citation. Check that the source document still exists.",
                            loadingChunk: false
                        };
                    });
                }
            };

            fetchContent();
        }
    }, [citationModal.open, citationModal.filename, citationModal.page, citationModal.instanceId, selectedGroup, citationModal.documentId]);

    const handleAddVariable = async () => {
        if (!selectedGroup) return;
        const [provider, model] = globalModel.includes(':') ? [globalModel.slice(0, globalModel.indexOf(':')), globalModel.slice(globalModel.indexOf(':') + 1)] : ['openai', globalModel];
        try {
            await createVariable({
                name: `var_${variables.length + 1}`,
                prompt: '',
                retrieval_query: '',
                group_id: selectedGroup.id,
                provider: provider,
                model: model,
                chunk_count: globalContextTokens
            });
        } catch (e) { /* Error toasted in context */ }
    };

    const handleImportVariables = async () => {
        if (!selectedGroup || !selectedGroup.template_id) {
            toast.warning("Select a group and a template first.");
            return;
        }
        setIsImporting(true);
        try {
            const template = allTemplates.find(t => t.id === selectedGroup.template_id);
            if (!template) throw new Error("Template not found");

            const res = await promptAPI.importVariables({
                templateId: template.template_id,
                groupId: selectedGroup.id
            });
            if (res.data.success) {
                toast.success(res.data.message);
                loadVariables(selectedGroup.id);
            }
        } catch (error: any) {
            toast.error(`Import failed: ${error.message}`);
        } finally {
            setIsImporting(false);
        }
    };

    const handleGenerateVariable = async (variable: Variable) => {
        if (!variable.prompt) return;
        setVariables(vars => vars.map(v => v.id === variable.id ? { ...v, isGenerating: true } : v));

        try {
            let provider = variable.provider;
            const model = variable.model;

            if (model) {
                if (model.startsWith('deepseek')) provider = 'deepseek';
                else if (model.startsWith('gemini')) provider = 'gemini';
                else if (model.startsWith('claude')) provider = 'openrouter';
                else if (model.startsWith('gpt') || model.startsWith('o1')) provider = 'openai';
            }

            const response = await promptAPI.generateValue({
                prompt: variable.prompt,
                retrieval_query: variable.retrieval_query,
                provider: provider,
                model: model,
                folder_id: selectedGroup?.folder_id ? Number(selectedGroup.folder_id) : undefined,
                system_prompt: systemPrompt,
                chunk_count: variable.context_tokens,
                max_token_for_text_unit: variable.context_tokens,
                variables: variables.map(v => ({ name: v.name, value: v.value }))
            });

            const generatedValue = response.data.value;
            const contextData = response.data.context_data;

            let chunkIds: string[] = [];
            if (contextData && Array.isArray(contextData)) {
                chunkIds = contextData.map((c: any) => c.id || c.doc_hash_id ? String(c.id || c.doc_hash_id) : null).filter(Boolean) as string[];
            } else if (contextData && typeof contextData === 'object') {
                Object.values(contextData).forEach((chunks: any) => {
                    if (Array.isArray(chunks)) {
                        chunks.forEach((c: any) => {
                            if (c.id || c.doc_hash_id) chunkIds.push(String(c.id || c.doc_hash_id));
                        });
                    }
                });
            }
            chunkIds = Array.from(new Set(chunkIds));

            const trimmedValue = typeof generatedValue === 'string' ? generatedValue.trimEnd() : generatedValue;

            await updateVariable(variable.id, {
                folder_id: selectedGroup?.folder_id ? Number(selectedGroup.folder_id) : null,
                value: trimmedValue,
                chunk_ids: chunkIds,
                context_data: JSON.stringify(contextData)
            });

            setVariables(vars => vars.map(v => v.id === variable.id ? {
                ...v,
                value: trimmedValue,
                isGenerating: false,
                contextData,
                retrievalMeta: { ...response.data.meta, model: variable.model },
                chunk_ids: chunkIds
            } : v));
            toast.success("Variable generated!");
        } catch (error: any) {
            toast.error(`Error: ${error.message}`);
            setVariables(vars => vars.map(v => v.id === variable.id ? { ...v, isGenerating: false } : v));
        }
    };

    const handleGenerateDocument = async () => {
        const template = allTemplates.find(t => t.id === selectedGroup?.template_id);
        if (!template?.template_id) return toast.warning("Invalid template.");

        setIsSyncing(true);
        try {
            const data: any = {};
            variables.forEach(v => data[v.name] = v.value);

            let cleanTemplateId = template.template_id;
            const match = cleanTemplateId.match(/\/d\/([a-zA-Z0-9-_]+)/);
            if (match) cleanTemplateId = match[1];

            let finalFolderId = destinationFolderId;
            const folderMatch = finalFolderId.match(/\/folders\/([a-zA-Z0-9-_]+)/);
            if (folderMatch) finalFolderId = folderMatch[1];

            const res = await promptAPI.generateDocument({
                templateId: cleanTemplateId,
                fileName,
                folderId: finalFolderId,
                data
            });

            if (res.data.success || res.data.status === 'success') {
                toast.success("Document created!");
                let newUrl = res.data.docUrl;
                if (newUrl && !newUrl.includes('/preview')) {
                    newUrl = newUrl.replace(/\/edit.*$/, '') + '/preview';
                }
                setDocUrl(newUrl);
            } else {
                throw new Error(res.data.message || 'Unknown error');
            }
        } catch (error: any) {
            toast.error(`Failed to generate doc: ${error.message}`);
        } finally {
            setIsSyncing(false);
        }
    };

    const handleCitationClick = useCallback((filename: string, page: string | number, chatId: string, index: number, lines?: string, instanceId?: string) => {
        setCitationModal(prev => {
            if (prev.open && prev.citationIndex === index && prev.instanceId === instanceId) {
                if (prev.pdfBlobUrl) URL.revokeObjectURL(prev.pdfBlobUrl);
                return {
                    ...prev,
                    open: false,
                    chunkContent: '',
                    loadingChunk: false,
                    pdfBlobUrl: null,
                    lines: undefined,
                    instanceId: null
                };
            }

            if (prev.pdfBlobUrl) URL.revokeObjectURL(prev.pdfBlobUrl);

            return {
                ...prev,
                open: true,
                filename,
                page,
                chatId,
                citationIndex: index,
                chunkContent: '',
                loadingChunk: true,
                lines: lines,
                instanceId: instanceId || null,
                pdfBlobUrl: null,
                viewMode: 'text'
            };
        });
    }, []);

    return {
        // Data from Context
        variables,
        groups,
        selectedGroup,
        templates,
        allTemplates,
        folders,

        // Context Handlers
        updateGroup,
        createVariable,
        updateVariable,
        deleteVariable,
        setVariables,
        createGroup,
        deleteGroup,
        setSelectedGroup,

        // Local State
        fileName, setFileName,
        destinationFolderId, setDestinationFolderId,
        docUrl, setDocUrl,
        isSyncing,
        isImporting,
        isConfigOpen, setIsConfigOpen,
        sidebarOpen, setSidebarOpen,
        isSystemPromptOpen, setIsSystemPromptOpen,
        systemPrompt, setSystemPrompt,
        activeVariableId, setActiveVariableId,
        activeField, setActiveField,
        debugVariableId, setDebugVariableId,
        configVariableId, setConfigVariableId,
        folderDropdownOpen, setFolderDropdownOpen,

        // Global Settings State
        globalModel, setGlobalModel,
        globalContextTokens, setGlobalContextTokens,
        isApplyingGlobal, setIsApplyingGlobal,

        // Citation Modal State
        citationModal, setCitationModal,

        // Full Viewer State
        fullViewerOpen, setFullViewerOpen,
        selectedDocumentId, setSelectedDocumentId,
        viewerInitialPage, setViewerInitialPage,
        viewerHighlightLines, setViewerHighlightLines,
        viewerHighlightText, setViewerHighlightText,

        // Generated Handlers
        handleAddVariable,
        handleImportVariables,
        handleGenerateVariable,
        handleGenerateDocument,
        handleCitationClick,
        closeCitationModal,
        openFullViewer,
        loadPdfContent
    };
};
