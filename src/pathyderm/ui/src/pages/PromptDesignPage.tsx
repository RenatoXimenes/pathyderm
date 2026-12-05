
import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import Layout from '../components/Layout';
import { usePrompt } from '../context/PromptContext';
import { promptAPI, userAPI, chatAPI, documentAPI } from '../services/api';
import ReactMarkdown from 'react-markdown';
import rehypeRaw from 'rehype-raw';
import remarkGfm from 'remark-gfm';
import { Button, Input, Modal, TextArea, SectionHeader } from '../components/UI/UI';
import { Plus, Play, Trash2, Settings, ExternalLink, Code, Database, RefreshCw, FileInput, Menu, Send, CornerDownLeft, File, Folder, FolderOpen, ChevronDown, ChevronLeft, ChevronRight, Check, Brain, Download, Upload, FileText, PanelLeftOpen, PanelRightClose, PanelRightOpen, Sparkles, Zap, PlusCircle, Undo2 as UndoIcon, Redo2 as RedoIcon } from 'lucide-react';
import { GripVertical } from 'lucide-react';
import { DndContext, closestCenter, KeyboardSensor, PointerSensor, useSensor, useSensors, DragEndEvent } from '@dnd-kit/core';
import { arrayMove, SortableContext, sortableKeyboardCoordinates, verticalListSortingStrategy, useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { HierarchicalModelSelector } from '../components/common/HierarchicalModelSelector';
import { pdfjs } from 'react-pdf';
import PromptSidebar from '../components/prompt/PromptSidebar';
import CitationSidebar from '../components/common/CitationSidebar';
import { FunctionCard } from '../features/prompt-design/components/FunctionCard';
import CitationButton from '../components/common/CitationButton';
// @ts-ignore
import FormRenderer from '../components/forms/FormRenderer';
import MarkdownRenderer from '../components/common/MarkdownRenderer';
import { extractCitations, stripCitations } from '../utils/citationUtils';
import RetrievalInfoTooltip, { ContextViewer } from '../components/common/RetrievalInfoTooltip';
import HoverTooltip from '../components/common/HoverTooltip';
import HelpTooltip from '../components/common/HelpTooltip';
import ThinkingSteps, { ThinkingStep } from '../components/chat/ThinkingSteps';
import { toast } from 'sonner';
import DocumentViewer from '../components/documents/DocumentViewer';
import { GoogleDrivePicker } from '../components/documents/GoogleDrivePicker';

// Configure PDF.js worker
pdfjs.GlobalWorkerOptions.workerSrc = `https://unpkg.com/pdfjs-dist@5.4.296/build/pdf.worker.min.mjs`;

const sanitizeSubVarName = (str: string) => {
    if (!str) return str;
    return str
        .toLowerCase()
        .trim()
        .replace(/ç/g, 'c')
        .replace(/Ç/g, 'C')
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "") // Remove acentos
        .replace(/[^\w\s]/gi, '') // Remove simbolos
        .replace(/\s+/g, '_'); // Replace spaces by underline
};

// Helper types
interface Variable {
    id: string;
    name: string;
    prompt: string;
    group_id: string;
    order_index?: number;
    value?: string;
    provider?: string;
    model?: string;
    isGenerating?: boolean;
    chunk_ids?: string[];
    contextData?: any;
    retrievalMeta?: any;
    context_tokens?: number;
    thinkingSteps?: ThinkingStep[];
    isThinking?: boolean;
    isAgentMode?: boolean;
    position?: number;
}

const FUNCTION_OPERATORS = [
    { value: '==', label: 'It\'s equal to' },
    { value: '!=', label: 'It\'s different from' },
    { value: '>', label: 'Greater than' },
    { value: '<', label: 'Less than' },
    { value: '>=', label: 'Greater than or equal to' },
    { value: '<=', label: 'Less than or equal to' },
    { value: 'contains', label: 'Contains' },
    { value: 'not_contains', label: 'Does not contain' },
    { value: 'empty', label: 'It\'s empty' },
    { value: 'not_empty', label: 'Not empty' }
];

const DebouncedInput = ({ value, onChange, onBlur, onKeyDown, onFocus, className, placeholder }: any) => {
    const [localValue, setLocalValue] = useState(value);

    useEffect(() => {
        setLocalValue(value);
    }, [value]);

    return (
        <input
            type="text"
            onFocus={onFocus}
            value={localValue || ''}
            onChange={(e) => setLocalValue(e.target.value)}
            onBlur={(e) => {
                if (localValue !== value) {
                    if (onChange) onChange(localValue);
                    if (onBlur) onBlur(e);
                }
            }}
            onKeyDown={(e) => {
                if (e.key === 'Enter') {
                    if (localValue !== value) {
                        if (onChange) onChange(localValue);
                        if (onBlur) onBlur(e as any);
                    }
                }
                if (onKeyDown) onKeyDown(e);
            }}
            className={className}
            placeholder={placeholder}
        />
    );
};

const DebouncedTextArea = ({ value, onChange, onBlur, onFocus, className, placeholder, minRows = 3, maxRows = 10 }: any) => {
    const [localValue, setLocalValue] = useState(value);

    useEffect(() => {
        setLocalValue(value);
    }, [value]);

    return (
        <textarea
            onFocus={onFocus}
            value={localValue || ''}
            onChange={(e) => setLocalValue(e.target.value)}
            onBlur={(e) => {
                if (localValue !== value) {
                    if (onChange) onChange(localValue);
                    if (onBlur) onBlur(e);
                }
            }}
            className={className}
            placeholder={placeholder}
        />
    );
};

const SortableVariableItem = ({ id, children }: { id: string, children: (dragProps: any) => React.ReactNode }) => {
    const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
    const style = { transform: CSS.Transform.toString(transform), transition: transition || undefined, zIndex: isDragging ? 50 : 1, position: isDragging ? 'relative' : undefined, opacity: isDragging ? 0.8 : 1 };
    return <div ref={setNodeRef} style={style as React.CSSProperties}>{children({ attributes, listeners, isDragging })}</div>;
};

const VarOrTextInput = React.memo(({ type, val, onTypeChange, onValChange, placeholder, varOptions, onFocus }: any) => {
    // If it's still flagged as 'variable', format it with {{ }} for display.
    const displayVal = type === 'variable' && val && !val.includes('{{') ? `{{${val}}}` : (val || '');

    // As the user types or selects, we coerce the type strictly to text.
    const handleChange = (newVal: string) => {
        if (type === 'variable') {
            onTypeChange('text');
        }
        onValChange(newVal);
    };

    return (
        <div className="flex items-center w-full bg-white dark:bg-slate-900 border border-purple-200 dark:border-purple-800/50 rounded relative group focus-within:ring-1 focus-within:ring-purple-400 focus-within:border-purple-400 transition-all overflow-hidden">
            <DebouncedInput
                onFocus={onFocus}
                value={displayVal}
                onChange={handleChange}
                onBlur={(e: any) => handleChange(e.target.value)}
                placeholder={placeholder}
                className="flex-1 min-w-0 bg-transparent text-[11px] text-slate-700 dark:text-slate-300 border-none outline-none focus:ring-0 py-1.5 px-2 truncate placeholder:text-slate-400/70"
            />
            {varOptions && varOptions.length > 0 && (
                <div className="relative flex items-center pr-1.5 shrink-0">
                    <select
                        onFocus={onFocus}
                        onChange={(e) => {
                            if (e.target.value) {
                                // Insert variable interpolation block at the end
                                const newVal = displayVal ? `${displayVal}{{${e.target.value}}}` : `{{${e.target.value}}}`;
                                handleChange(newVal);
                            }
                            // Reset select to allow selecting same option again
                            e.target.value = "";
                        }}
                        className="opacity-0 absolute inset-0 w-full h-full cursor-pointer z-10"
                        title="Insert Variable"
                    >
                        <option value="">Insert...</option>
                        {varOptions.map((option: any) => (
                            <option key={option.id} value={option.name}>{option.name}</option>
                        ))}
                    </select>
                    <div className="flex items-center justify-center text-[10px] font-semibold text-slate-400 bg-slate-50 dark:bg-slate-800/50 group-hover:bg-purple-50 dark:group-hover:bg-purple-900/40 group-hover:text-purple-500 dark:group-hover:text-purple-400 rounded px-1.5 py-0.5 cursor-pointer pointer-events-none z-0 border border-slate-200 dark:border-slate-700/50 group-hover:border-purple-200 dark:group-hover:border-purple-800/50 transition-colors shadow-sm">
                        {`{X}`}
                    </div>
                </div>
            )}
        </div>
    );
});

const PromptDesignPage: React.FC = () => {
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
        setSelectedGroup,
        generateVariable,
        forms,
        formInstances,
        loadFormInstances,
        selectedFormResponseId,
        setSelectedFormResponseId
    } = usePrompt();

    useEffect(() => {
        loadInitialData();
    }, [loadInitialData]);

    // Listen for navbar custom events
    useEffect(() => {
        const handleToggleSidebar = () => setSidebarOpen(prev => !prev);
        const handleOpenSettings = () => {
            if (selectedGroup) {
                setFileName(selectedGroup.output_filename || '');
                setDestinationFolderId(selectedGroup.output_folder_id || '');
                setSystemPrompt(selectedGroup.system_prompt || '');
                setAutoExtractArrays(selectedGroup.auto_extract_arrays || false);
            }
            setIsConfigOpen(true);
        };
        const handleCloseSidebars = () => setSidebarOpen(false);

        window.addEventListener('prompt-toggle-sidebar', handleToggleSidebar);
        window.addEventListener('prompt-open-settings', handleOpenSettings);
        window.addEventListener('close-sidebars', handleCloseSidebars);

        return () => {
            window.removeEventListener('prompt-toggle-sidebar', handleToggleSidebar);
            window.removeEventListener('prompt-open-settings', handleOpenSettings);
            window.removeEventListener('close-sidebars', handleCloseSidebars);
        };
    }, []);

    const [fileName, setFileName] = useState('New Document');
    const [destinationFolderId, setDestinationFolderId] = useState('');
    const [templateUrl, setTemplateUrl] = useState('');
    const [generatedDocUrl, setGeneratedDocUrl] = useState('');
    const [activeDocTab, setActiveDocTab] = useState<'template' | 'generated'>('template');
    const [isSyncing, setIsSyncing] = useState(false);
    const [isImporting, setIsImporting] = useState(false);

    // Modals
    const [showOnlyUnfilled, setShowOnlyUnfilled] = useState(false);
    const [docRefreshKey, setDocRefreshKey] = useState(0);
    const [isConfigOpen, setIsConfigOpen] = useState(false);
    const [sidebarOpen, setSidebarOpen] = useState(true);
    const [isPreviewVisible, setIsPreviewVisible] = useState(true);
    const [isPreviewExpanded, setIsPreviewExpanded] = useState<boolean>(() => {
        try { return localStorage.getItem('pathrag_preview_expanded') === 'true'; } catch { return false; }
    });
    const [previewHandleHovered, setPreviewHandleHovered] = useState(false);
    const [panelToggleHovered, setPanelToggleHovered] = useState(false);
    const previewPanelRef = useRef<HTMLDivElement>(null);
    const [previewHandleTop, setPreviewHandleTop] = useState<number | null>(null);
    const [previewHandleRight, setPreviewHandleRight] = useState<number | null>(null);
    const [previewHandleLeft, setPreviewHandleLeft] = useState<number | null>(null);
    const [previewHandleHeight, setPreviewHandleHeight] = useState<number | null>(null);
    const togglePreviewExpanded = () => {
        const next = !isPreviewExpanded;
        setIsPreviewExpanded(next);
        try { localStorage.setItem('pathrag_preview_expanded', String(next)); } catch (_) { }
    };
    // Track preview panel position for the fixed expand handle
    useEffect(() => {
        const updateHandlePosition = () => {
            if (previewPanelRef.current) {
                const rect = previewPanelRef.current.getBoundingClientRect();
                setPreviewHandleTop(rect.top);
                setPreviewHandleRight(window.innerWidth - rect.right);
                setPreviewHandleLeft(rect.left);
                setPreviewHandleHeight(rect.height);
            }
        };
        updateHandlePosition();
        const observer = new ResizeObserver(updateHandlePosition);
        if (previewPanelRef.current) observer.observe(previewPanelRef.current);
        window.addEventListener('resize', updateHandlePosition);
        // Re-calc on transition end
        const el = previewPanelRef.current;
        const onTransitionEnd = () => updateHandlePosition();
        el?.addEventListener('transitionend', onTransitionEnd);
        return () => {
            observer.disconnect();
            window.removeEventListener('resize', updateHandlePosition);
            el?.removeEventListener('transitionend', onTransitionEnd);
        };
    }, [isPreviewExpanded, isPreviewVisible, sidebarOpen]);

    const [isSystemPromptOpen, setIsSystemPromptOpen] = useState(false);
    const [systemPrompt, setSystemPrompt] = useState('');
    const [autoExtractArrays, setAutoExtractArrays] = useState(false);
    const [activeVariableId, setActiveVariableId] = useState<string | null>(null);
    const [activeField, setActiveField] = useState<'prompt' | 'value' | null>(null);
    const [debugVariableId, setDebugVariableId] = useState<string | null>(null);
    const [debugActiveTab, setDebugActiveTab] = useState<'History' | 'Context' | 'System Prompt'>('History');
    const [newVariableId, setNewVariableId] = useState<string | null>(null);
    const [configVariableId, setConfigVariableId] = useState<string | null>(null);
    const [documentSelectorVariableId, setDocumentSelectorVariableId] = useState<string | null>(null);
    const [isFunctionGuideOpen, setIsFunctionGuideOpen] = useState(false);
    const [isDrivePickerOpen, setIsDrivePickerOpen] = useState(false);
    const [isTemplatePickerOpen, setIsTemplatePickerOpen] = useState(false);

    // Global Settings State
    const [globalModel, setGlobalModel] = useState<string>(() => {
        return localStorage.getItem('pathrag_last_selected_chat_model') || '';
    });
    const [globalContextTokens, setGlobalContextTokens] = useState<number>(12000);
    const [isApplyingGlobal, setIsApplyingGlobal] = useState(false);

    // Form Selection State (Local to sync with Context)
    const [integrationType, setIntegrationType] = useState<'docs' | 'forms'>('docs');
    const [selectedFormId, setSelectedFormId] = useState<string>('');
    const [isImportingForm, setIsImportingForm] = useState(false);
    const [isExportingForm, setIsExportingForm] = useState(false);

    // Form Schema and Data for Preview
    const [selectedFormSchema, setSelectedFormSchema] = useState<any[] | null>(null);
    const [selectedFormInstanceData, setSelectedFormInstanceData] = useState<any>(null);
    const [isLoadingSelectedFormInstance, setIsLoadingSelectedFormInstance] = useState(false);
    const selectedFormInstanceRequestSeqRef = useRef(0);
    const selectedFormInstanceRawDataRef = useRef<any>(null);

    const compactFormDataForPreview = useCallback((value: any): any => {
        if (Array.isArray(value)) {
            return value.map(compactFormDataForPreview);
        }

        if (value && typeof value === 'object') {
            return Object.entries(value).reduce((acc: Record<string, any>, [key, val]) => {
                acc[key] = compactFormDataForPreview(val);
                return acc;
            }, {});
        }

        if (typeof value === 'string' && value.startsWith('data:') && value.length > 512) {
            return '[attached file]';
        }

        return value;
    }, []);

    const scopedFormInstances = useMemo(
        () => formInstances.filter((instance: any) => !instance?.form_id || String(instance.form_id) === String(selectedFormId)),
        [formInstances, selectedFormId]
    );

    // Form Export Preview State
    const [exportPreviewOpen, setExportPreviewOpen] = useState(false);
    const [exportPreviewData, setExportPreviewData] = useState<{ key: string, label: string, oldValue: string, newValue: string }[]>([]);

    // Extract Options Modal State
    const [extractModalOpen, setExtractModalOpen] = useState(false);
    const [extractAction, setExtractAction] = useState<'docs' | 'forms' | null>(null);

    // New Instance Name Modal State
    const [newInstanceModalOpen, setNewInstanceModalOpen] = useState(false);
    const [newInstanceName, setNewInstanceName] = useState('');
    const [pendingExportData, setPendingExportData] = useState<Record<string, string> | null>(null);

    // Extraction result (New vs Merged)
    const [extractionResultModalOpen, setExtractionResultModalOpen] = useState(false);
    const [extractionResult, setExtractionResult] = useState<{ newVars: string[], mergedVars: string[] }>({ newVars: [], mergedVars: [] });

    const [activeTab, setActiveTab] = useState<'ai' | 'functions'>('ai');

    // Citation Modal State
    const [citationModal, setCitationModal] = useState<{
        open: boolean;
        filename: string;
        page: string | number | (string | number)[];
        chunkContent: string;
        loadingChunk: boolean;
        documentId: string | null; // For PDF
        viewMode: 'text' | 'pdf';
        pdfBlobUrl: string | null;
        lines?: string;
        chatId: string | null;
        citationIndex: number | null;
        instanceId: string | null;
        chatQuery: string | null;
        folderId: string | null;
        retrievalMeta: any;
    }>({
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
        instanceId: null,
        chatQuery: null,
        folderId: null,
        retrievalMeta: null
    });

    const [folderDropdownOpen, setFolderDropdownOpen] = useState(false);

    // Document Selection State
    const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }), useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }));
    const handleDragEnd = useCallback((event: DragEndEvent) => {
        const { active, over } = event;
        if (over && active.id !== over.id) {
            setVariables(prev => {
                const oldIndex = prev.findIndex(v => String(v.id) === String(active.id));
                const newIndex = prev.findIndex(v => String(v.id) === String(over.id));
                if (oldIndex !== -1 && newIndex !== -1) {
                    const newVars = arrayMove(prev, oldIndex, newIndex);
                    let newPos = 0;
                    if (newIndex === 0) newPos = (newVars[1]?.position ?? 0) - 1.0;
                    else if (newIndex === newVars.length - 1) newPos = (newVars[newVars.length - 2]?.position ?? 0) + 1.0;
                    else newPos = ((newVars[newIndex - 1]?.position ?? 0) + (newVars[newIndex + 1]?.position ?? 0)) / 2.0;
                    newVars[newIndex] = { ...newVars[newIndex], position: newPos };

                    pushHistory();

                    // We need to defer the API call since we are inside a setState
                    setTimeout(() => updateVariable(String(active.id), { position: newPos }), 0);
                    return newVars;
                }
                return prev;
            });
        }
    }, [setVariables, updateVariable]);

    const [availableDocuments, setAvailableDocuments] = useState<{ id: string, filename: string }[]>([]);

    useEffect(() => {
        const fetchAvailableDocs = async () => {
            if (selectedGroup) {
                try {
                    const res = await documentAPI.getDocuments(selectedGroup.folder_id || null);
                    setAvailableDocuments(res.data.documents || []);
                } catch (e) {
                    console.error("Error fetching documents for prompt design:", e);
                }
            } else {
                setAvailableDocuments([]);
            }
        };
        fetchAvailableDocs();
    }, [selectedGroup?.id, selectedGroup?.folder_id]);

    // Mobile Tab State
    const [mobileViewTab, setMobileViewTab] = useState<'variables' | 'preview'>('variables');

    // Full Viewer State
    const [fullViewerOpen, setFullViewerOpen] = useState(false);
    const [selectedDocumentId, setSelectedDocumentId] = useState<string | null>(null);
    const [viewerInitialPage, setViewerInitialPage] = useState(1);
    const [viewerHighlightLines, setViewerHighlightLines] = useState<string | undefined>(undefined);
    const [viewerHighlightText, setViewerHighlightText] = useState<string | undefined>(undefined);
    const [viewerDocumentName, setViewerDocumentName] = useState<string | undefined>(undefined);

    // --- History State for Undo/Redo ---
    const [history, setHistory] = useState<{ past: Variable[][], future: Variable[][] }>({ past: [], future: [] });

    const functionPromptPersistTimers = useRef<Record<string, ReturnType<typeof setTimeout>>>({});

    const pushHistory = useCallback(() => {
        setHistory(prev => {
            const currentStr = JSON.stringify(variables);
            const lastPast = prev.past[prev.past.length - 1];
            if (!lastPast || JSON.stringify(lastPast) !== currentStr) {
                return {
                    past: [...prev.past, JSON.parse(currentStr)].slice(-30),
                    future: []
                };
            }
            return prev;
        });
    }, [variables]);

    const handleUndo = useCallback(() => {
        Object.values(functionPromptPersistTimers.current).forEach(clearTimeout);
        functionPromptPersistTimers.current = {};

        setHistory(prev => {
            if (prev.past.length === 0) return prev;
            const newPast = [...prev.past];
            const previousState = newPast.pop()!;
            const currentStr = JSON.stringify(variables);

            // Sync to backend for items that changed
            previousState.forEach(v => {
                const curr = variables.find(cv => String(cv.id) === String(v.id));
                if (!curr || JSON.stringify(curr) !== JSON.stringify(v)) {
                    updateVariable(v.id, {
                        name: v.name,
                        prompt: v.prompt,
                        model: v.model,
                        provider: v.provider,
                        position: v.position
                    });
                }
            });

            setVariables(previousState);

            return {
                past: newPast,
                future: [JSON.parse(currentStr), ...prev.future].slice(-30)
            };
        });
    }, [variables, setVariables, updateVariable]);

    const handleRedo = useCallback(() => {
        Object.values(functionPromptPersistTimers.current).forEach(clearTimeout);
        functionPromptPersistTimers.current = {};

        setHistory(prev => {
            if (prev.future.length === 0) return prev;
            const newFuture = [...prev.future];
            const nextState = newFuture.shift()!;
            const currentStr = JSON.stringify(variables);

            // Sync to backend for items that changed
            nextState.forEach(v => {
                const curr = variables.find(cv => String(cv.id) === String(v.id));
                if (!curr || JSON.stringify(curr) !== JSON.stringify(v)) {
                    updateVariable(v.id, {
                        name: v.name,
                        prompt: v.prompt,
                        model: v.model,
                        provider: v.provider,
                        position: v.position
                    });
                }
            });

            setVariables(nextState);

            return {
                past: [...prev.past, JSON.parse(currentStr)].slice(-30),
                future: newFuture
            };
        });
    }, [variables, setVariables, updateVariable]);
    // -----------------------------------

    const openFullViewer = () => {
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
            setViewerDocumentName(citationModal.filename);

            setFullViewerOpen(true);
            closeCitationModal();
        }
    };



    // Load PDF Content
    const loadPdfContent = React.useCallback(async () => {
        if (!citationModal.documentId || citationModal.pdfBlobUrl) return;
        try {
            const contentResponse = await documentAPI.getDocumentContent(citationModal.documentId);
            const pdfBlob = contentResponse.data instanceof Blob ? contentResponse.data : new Blob([contentResponse.data], { type: 'application/pdf' });
            if (pdfBlob.size === 0) {
                throw new Error("Received empty PDF file");
            }
            const pdfUrl = URL.createObjectURL(pdfBlob);
            setCitationModal(prev => ({ ...prev, pdfBlobUrl: pdfUrl }));
        } catch (error) {
            console.error("Error loading PDF:", error);
        }
    }, [citationModal.documentId, citationModal.pdfBlobUrl]);


    const closeCitationModal = () => {
        if (citationModal.pdfBlobUrl) URL.revokeObjectURL(citationModal.pdfBlobUrl);
        setCitationModal(prev => ({ ...prev, open: false, chunkContent: '', pdfBlobUrl: null, instanceId: null }));
    };

    // Fetch Citation Content when modal opens or parameters change
    useEffect(() => {
        if (citationModal.open) {
            const fetchContent = async () => {
                // NOTE: We intentionally do NOT resolve content from contextData here.
                // contextData items have raw content WITHOUT [L/ln:X] line markers
                // (context_builder.py only adds markers to the XML context string, not to the raw text units).
                // Without markers, getProcessedContent highlights ALL lines.
                // The API endpoint (documentAPI.getCitationContent) reads from rag_documents
                // and correctly injects [L{num}] markers from meta.start_line.
                // This matches the behavior of the Chat page.

                let targetFilename = citationModal.filename;
                let targetPage = citationModal.page;

                // If filename is numeric, it might be an index/ID that wasn't resolved by MarkdownRenderer
                // But PromptDesignPage doesn't easily have access to the *specific* variable context here
                // unless we stored it in citationModal or passed it. 
                // However, MarkdownRenderer usually resolves it. If it's still numeric, we try the API as is.

                try {
                    const folderId = selectedGroup?.folder_id ? String(selectedGroup.folder_id) : undefined;

                    const res = await documentAPI.getCitationContent(
                        targetFilename,
                        typeof targetPage === 'string' ? parseInt(targetPage) : (Array.isArray(targetPage) ? Number(targetPage[0]) : Number(targetPage)),
                        folderId
                    );

                    setCitationModal(prev => {
                        // Only update if still same instance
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
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [citationModal.open, citationModal.filename, citationModal.page, citationModal.instanceId, selectedGroup, citationModal.documentId]);

    // Load Settings
    useEffect(() => {
        const loadSettings = async () => {
            try {
                const response = await userAPI.getAPISettings();
                let defaultFolderId = response.data?.google_docs_folder_id || '';

                if (response.data?.max_token_for_text_unit) {
                    setGlobalContextTokens(response.data.max_token_for_text_unit);
                }
                if (response.data?.default_chat_model && response.data.default_chat_model !== 'default') {
                    // Robustly handle model format (ensure provider:model)
                    let model = response.data.default_chat_model;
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
    }, [selectedGroup?.id]); // Only reload settings when the selected group changes

    // Update Doc URL Preview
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
                setTemplateUrl(url);
                setGeneratedDocUrl('');
                setActiveDocTab('template');
            } else {
                setTemplateUrl('');
                setGeneratedDocUrl('');
                setActiveDocTab('template');
            }
        } else {
            setTemplateUrl('');
            setGeneratedDocUrl('');
            setActiveDocTab('template');
        }
    }, [selectedGroup?.template_id, allTemplates]);

    // Load Integration and Form selection from localStorage when changing groups
    useEffect(() => {
        if (!selectedGroup?.id) return;

        const storedIntegrationType = localStorage.getItem(`pathrag_group_${selectedGroup.id}_integrationType`) as 'docs' | 'forms' | null;
        if (storedIntegrationType === 'docs' || storedIntegrationType === 'forms') {
            setIntegrationType(storedIntegrationType);
        } else {
            setIntegrationType('docs');
        }

        const storedFormId = localStorage.getItem(`pathrag_group_${selectedGroup.id}_selectedFormId`);
        if (storedFormId) {
            setSelectedFormId(storedFormId);
            loadFormInstances(storedFormId);
        } else {
            setSelectedFormId('');
        }

        const storedFormResponseId = localStorage.getItem(`pathrag_group_${selectedGroup.id}_selectedFormResponseId`);
        if (storedFormResponseId) {
            setSelectedFormResponseId(storedFormResponseId);
        } else {
            setSelectedFormResponseId(null);
        }
    }, [selectedGroup?.id, loadFormInstances, setSelectedFormResponseId]);

    const fetchFormSchema = useCallback(async (formId: string) => {
        try {
            const { formsAPI } = await import('../services/api');
            const res = await formsAPI.getForm(formId);
            if (res.data?.schema) {
                let components: any[] = [];
                if (Array.isArray(res.data.schema)) {
                    components = res.data.schema;
                } else if (res.data.schema.components && Array.isArray(res.data.schema.components)) {
                    components = res.data.schema.components;
                }
                setSelectedFormSchema(components.length > 0 ? components : null);
            } else {
                setSelectedFormSchema(null);
            }
        } catch (e) {
            console.error("Could not load the form schema", e);
            setSelectedFormSchema(null);
        }
    }, []);

    // Fetch form schema when selectedFormId changes
    useEffect(() => {
        if (integrationType === 'forms' && selectedFormId) {
            fetchFormSchema(selectedFormId);
        } else {
            setSelectedFormSchema(null);
        }
    }, [selectedFormId, integrationType, fetchFormSchema]);

    const fetchFormInstanceData = useCallback(async () => {
        if (integrationType !== 'forms' || !selectedFormResponseId) {
            selectedFormInstanceRequestSeqRef.current += 1;
            selectedFormInstanceRawDataRef.current = null;
            setIsLoadingSelectedFormInstance(false);
            setSelectedFormInstanceData(null);
            return;
        }

        const requestSeq = ++selectedFormInstanceRequestSeqRef.current;
        setIsLoadingSelectedFormInstance(true);

        try {
            const { default: api } = await import('../services/api');
            const responseRes = await api.get(`/forms/responses/${selectedFormResponseId}?t=${Date.now()}`);

            if (requestSeq !== selectedFormInstanceRequestSeqRef.current) {
                return;
            }

            const response = responseRes?.data;
            if (!response) {
                selectedFormInstanceRawDataRef.current = null;
                setSelectedFormInstanceData(null);
                return;
            }

            if (selectedFormId && response.form_id && String(response.form_id) !== String(selectedFormId)) {
                selectedFormInstanceRawDataRef.current = null;
                setSelectedFormInstanceData(null);
                return;
            }

            const rawData = response.data || null;
            selectedFormInstanceRawDataRef.current = rawData;
            setSelectedFormInstanceData(compactFormDataForPreview(rawData));
        } catch (error) {
            if (requestSeq !== selectedFormInstanceRequestSeqRef.current) {
                return;
            }
            console.error("Erro ao carregar instância selecionada", error);
            selectedFormInstanceRawDataRef.current = null;
            setSelectedFormInstanceData(null);
        } finally {
            if (requestSeq === selectedFormInstanceRequestSeqRef.current) {
                setIsLoadingSelectedFormInstance(false);
            }
        }
    }, [integrationType, selectedFormResponseId, selectedFormId, compactFormDataForPreview]);

    // Load selected form instance data on demand (avoid keeping all responses in memory)
    useEffect(() => {
        fetchFormInstanceData();
    }, [fetchFormInstanceData]);

    const getSelectedFormResponseData = useCallback(async () => {
        if (!selectedFormResponseId) {
            return null;
        }

        // Always fetch fresh data from the API to avoid stale cache
        const { default: api } = await import('../services/api');
        const responseRes = await api.get(`/forms/responses/${selectedFormResponseId}?t=${Date.now()}`);
        const response = responseRes?.data;

        if (!response) {
            return null;
        }

        if (selectedFormId && response.form_id && String(response.form_id) !== String(selectedFormId)) {
            return null;
        }

        const rawData = response.data || null;
        selectedFormInstanceRawDataRef.current = rawData;
        setSelectedFormInstanceData(compactFormDataForPreview(rawData));
        return rawData;
    }, [compactFormDataForPreview, selectedFormResponseId, selectedFormId]);


    const handleAddVariable = async (type: 'ai' | 'function' = 'ai') => {
        if (!selectedGroup) return;
        try {
            pushHistory();
            const minPos = variables.length > 0 ? Math.min(...variables.map(v => v.position ?? Number.MAX_SAFE_INTEGER)) : 0;
            const newPos = variables.length > 0 ? minPos - 1.0 : 0;

            if (type === 'function') {
                const createdVar = await createVariable({
                    name: `funcao_${variables.length + 1}`,
                    prompt: JSON.stringify({ outputVariable: '', operator: '==', leftType: 'variable', left: '', rightType: 'text', right: '', trueType: 'text', trueVal: '', falseType: 'text', falseVal: '' }),
                    group_id: selectedGroup.id,
                    provider: 'function',
                    model: 'if',
                    context_tokens: 0,
                    position: newPos
                });
                if (createdVar?.id) {
                    setNewVariableId(String(createdVar.id));
                    setTimeout(() => setNewVariableId(null), 4500);
                }
            } else {
                const [provider, model] = globalModel.includes(':') ? [globalModel.slice(0, globalModel.indexOf(':')), globalModel.slice(globalModel.indexOf(':') + 1)] : ['openai', globalModel];
                const createdVar = await createVariable({
                    name: `var_${variables.length + 1}`,
                    prompt: '',
                    group_id: selectedGroup.id,
                    provider: provider,
                    model: model,
                    context_tokens: globalContextTokens,
                    position: newPos
                });
                if (createdVar?.id) {
                    setNewVariableId(String(createdVar.id));
                    setTimeout(() => setNewVariableId(null), 4500);
                }
            }
        } catch (e) { /* Error toasted in context */ }
    };

    const handleAddVariableAtPosition = async (position: number) => {
        if (!selectedGroup) return;
        try {
            pushHistory();
            const type = activeTab === 'ai' ? 'ai' : 'function';
            if (type === 'function') {
                const createdVar = await createVariable({
                    name: `funcao_${variables.length + 1}`,
                    prompt: JSON.stringify({ outputVariable: '', operator: '==', leftType: 'variable', left: '', rightType: 'text', right: '', trueType: 'text', trueVal: '', falseType: 'text', falseVal: '' }),
                    group_id: selectedGroup.id,
                    provider: 'function',
                    model: 'if',
                    context_tokens: 0,
                    position
                });
                if (createdVar?.id) {
                    setNewVariableId(String(createdVar.id));
                    setTimeout(() => setNewVariableId(null), 4500);
                }
            } else {
                const [provider, model] = globalModel.includes(':') ? [globalModel.slice(0, globalModel.indexOf(':')), globalModel.slice(globalModel.indexOf(':') + 1)] : ['openai', globalModel];
                const createdVar = await createVariable({
                    name: `var_${variables.length + 1}`,
                    prompt: '',
                    group_id: selectedGroup.id,
                    provider,
                    model,
                    context_tokens: globalContextTokens,
                    position
                });
                if (createdVar?.id) {
                    setNewVariableId(String(createdVar.id));
                    setTimeout(() => setNewVariableId(null), 4500);
                }
            }
        } catch (e) { /* Error toasted in context */ }
    };

    const handleImportVariables = async () => {
        if (!selectedGroup) {
            toast.warning("Select a project first.");
            return;
        }

        if (integrationType === 'docs') {
            if (!selectedGroup.template_id) {
                toast.warning("Select a Google Docs template first.");
                return;
            }
            setIsImporting(true);
            try {
                const template = allTemplates.find(t => String(t.id) === String(selectedGroup.template_id));
                if (!template) {
                    toast.error("Template not found.");
                    return;
                }

                const res = await promptAPI.importVariables({
                    templateId: template.template_id, // This is the Google Docs ID
                    groupId: selectedGroup.id
                });
                if (res.data.success) {
                    toast.success(res.data.message);
                    setExtractionResult({
                        newVars: res.data.new_variables || [],
                        mergedVars: res.data.merged_variables || []
                    });
                    setExtractionResultModalOpen(true);
                    loadVariables(selectedGroup.id);
                } else {
                    toast.error(res.data.message || "Unknown error while importing");
                }
            } catch (error: any) {
                toast.error(`Import failed: ${error.message}`);
            } finally {
                setIsImporting(false);
            }
        } else if (integrationType === 'forms') {
            if (!selectedFormId) {
                toast.warning("Select a form first.");
                return;
            }

            setIsImporting(true);
            try {
                const existingVars = [...variables];
                const [provider, model] = globalModel.includes(':') ? [globalModel.slice(0, globalModel.indexOf(':')), globalModel.slice(globalModel.indexOf(':') + 1)] : ['openai', globalModel];

                // Import from Form Schema (Variables only, empty prompts)
                const { formsAPI } = await import('../services/api');
                const formRes = await formsAPI.getForm(selectedFormId);
                const formConfig = formRes.data;

                // The schema might be an array directly or inside a components object
                let components: any[] = [];
                if (formConfig && Array.isArray(formConfig.schema)) {
                    components = formConfig.schema;
                } else if (formConfig && formConfig.schema && Array.isArray(formConfig.schema.components)) {
                    components = formConfig.schema.components;
                }

                if (components.length === 0) {
                    toast.error("Form does not have configured fields or could not be loaded.");
                    setIsImporting(false);
                    return;
                }

                let importedCount = 0;
                const varsToCreate: { name: string, value?: string }[] = [];
                const mergedVars: string[] = [];

                // Recursive function to extract keys from schema, ignoring layout components
                const extractKeys = async (comps: any[]) => {
                    for (const comp of comps) {
                        // Check component raw content for conditionals like [[IF:var]]
                        const compStr = JSON.stringify(comp);
                        const foundIfs = compStr.match(/\[\[IF:\s*(.*?)\s*\]\]/gi);
                        if (foundIfs) {
                            for (const matchStr of foundIfs) {
                                const varNameMatch = matchStr.match(/\[\[IF:\s*(.*?)\s*\]\]/i);
                                if (varNameMatch && varNameMatch[1]) {
                                    const parsedName = varNameMatch[1].trim();
                                    if (parsedName) {
                                        const existing = existingVars.find(v => v.name === parsedName);
                                        if (!existing && !varsToCreate.find(v => v.name === parsedName)) {
                                            varsToCreate.push({ name: parsedName });
                                        } else if (existing && !mergedVars.includes(parsedName)) {
                                            mergedVars.push(parsedName);
                                        }
                                    }
                                }
                            }
                        }

                        if (comp.type === 'columns') {
                            for (const col of comp.columns || []) {
                                await extractKeys(col.components || []);
                            }
                        } else if (comp.type === 'panel' || comp.type === 'fieldset' || comp.type === 'well' || comp.type === 'section') {
                            await extractKeys(comp.components || []);
                        } else {
                            // Prefer name over key based on the JSON structure
                            const varName = comp.name || comp.key;
                            if (varName && comp.type !== 'button' && comp.type !== 'htmlelement' && comp.type !== 'content') {
                                const addVar = (vName: string, defaultVal?: string) => {
                                    const existing = existingVars.find(v => v.name === vName);
                                    if (!existing && !varsToCreate.find(v => v.name === vName)) {
                                        varsToCreate.push({ name: vName, value: defaultVal });
                                    } else if (existing && !mergedVars.includes(vName)) {
                                        mergedVars.push(vName);
                                    }
                                };

                                addVar(varName);

                                // If it is checkbox, it also adds the options as subvariables,
                                // e.g. "meu_checkbox.opcao_1", with default value "false" if newly created.
                                if (comp.type === 'checkbox' && Array.isArray(comp.options)) {
                                    comp.options.forEach((opt: string) => {
                                        addVar(`${varName}.${sanitizeSubVarName(opt)}`, "false");
                                    });
                                }

                                // Se for entity_list (FormBuilder PathRAG)
                                if (comp.type === 'entity_list' && Array.isArray(comp.schema)) {
                                    comp.schema.forEach((subComp: any) => {
                                        const subName = subComp.name || subComp.key;
                                        if (subName) {
                                            addVar(`${varName}.[0].${sanitizeSubVarName(subName)}`);
                                        }
                                    });
                                }

                                // Se for Form.io datagrid ou editgrid
                                if ((comp.type === 'datagrid' || comp.type === 'editgrid') && Array.isArray(comp.components)) {
                                    comp.components.forEach((subComp: any) => {
                                        const subName = subComp.name || subComp.key;
                                        if (subName) {
                                            addVar(`${varName}.[0].${sanitizeSubVarName(subName)}`);
                                        }
                                    });
                                }

                                // If it is dynamic_list (string array in FormBuilder PathRAG)
                                if (comp.type === 'dynamic_list') {
                                    addVar(`${varName}.[0]`);
                                }
                            }
                        }
                    }
                };

                await extractKeys(components);

                const minPos = variables.length > 0 ? Math.min(...variables.map(v => v.position ?? Number.MAX_SAFE_INTEGER)) : 0;
                let currentPos = variables.length > 0 ? minPos - 1.0 : 0;

                // Process in reverse so the first variables end up at the top
                for (const varItem of varsToCreate.reverse()) {
                    await createVariable({
                        name: varItem.name,
                        prompt: '',
                        value: varItem.value || '',
                        group_id: selectedGroup.id,
                        provider: provider,
                        model: model,
                        context_tokens: globalContextTokens,
                        position: currentPos,
                        extracted_from: 'form'
                    });
                    currentPos -= 1.0;
                    importedCount++;
                }
                toast.success(`${importedCount} form variables imported`);
                setExtractionResult({ newVars: varsToCreate.map(v => v.name), mergedVars: mergedVars });
                setExtractionResultModalOpen(true);

                loadVariables(selectedGroup.id);
            } catch (e: any) {
                toast.error(`Could not import from the form: ${e.message}`);
            } finally {
                setIsImporting(false);
            }
        }
    };

    const visibleVariables = useMemo(
        () => variables
            .filter(v => activeTab === 'ai' ? v.provider !== 'function' : v.provider === 'function')
            .sort((a, b) => (a.position ?? 0) - (b.position ?? 0)),
        [variables, activeTab]
    );

    // --- Sub-variable grouping for auto-extracted arrays ---
    const subVariableMap = useMemo(() => {
        const map: Record<string, typeof variables> = {};
        const subVarIds = new Set<string>();
        const subVarRegex = /^([^.]+)\.(.+)$/;

        for (const v of visibleVariables) {
            const match = v.name?.match(subVarRegex);
            if (match) {
                const parentName = match[1];
                // Only group if a parent variable with that exact name exists
                const parentExists = visibleVariables.some(p => p.name === parentName);
                if (parentExists) {
                    if (!map[parentName]) map[parentName] = [];
                    map[parentName].push(v);
                    subVarIds.add(v.id);
                }
            }
        }
        return { map, subVarIds };
    }, [visibleVariables]);

    const filteredVisibleVariables = useMemo(
        () => visibleVariables.filter(v => !subVariableMap.subVarIds.has(v.id)),
        [visibleVariables, subVariableMap]
    );

    const [expandedSubVars, setExpandedSubVars] = useState<Record<string, boolean>>({});

    const handleGenerateAll = useCallback(async () => {
        const variablesToGenerate = visibleVariables.filter(
            v => v.prompt && String(v.prompt).trim() !== '' && !v.isGenerating
        );

        if (variablesToGenerate.length === 0) {
            toast.info(`No ${activeTab === 'ai' ? 'AI variables' : 'functions'} have prompts to run.`);
            return;
        }

        toast.info(`Running ${variablesToGenerate.length} items…`);

        try {
            await Promise.allSettled(
                variablesToGenerate.map(v => generateVariable(v, systemPrompt))
            );
        } catch (error) {
            console.error("Error executing all variables:", error);
        }
    }, [visibleVariables, systemPrompt, generateVariable, activeTab]);

    const handleClearVariables = async () => {
        if (!selectedGroup) return;

        const variablesToDelete = variables.filter(v => activeTab === 'ai' ? v.provider !== 'function' : v.provider === 'function');

        if (variablesToDelete.length === 0) {
            toast.info(`No ${activeTab === 'ai' ? 'AI variables' : 'functions'} to delete.`);
            return;
        }

        const confirmClear = window.confirm(`Permanently delete all ${activeTab === 'ai' ? 'AI variables' : 'functions'} in this project?`);
        if (!confirmClear) return;

        try {
            // Delete variables individually (promise.all for parallelism)
            await Promise.all(variablesToDelete.map(v => deleteVariable(v.id)));
            toast.success(`Deleted all ${activeTab === 'ai' ? 'AI variables' : 'functions'}.`);
        } catch (error: any) {
            toast.error(`Could not delete ${activeTab === 'ai' ? 'variables' : 'functions'}: ${error.message}`);
        }
    };

    const handleGenerateDocument = async () => {
        const template = allTemplates.find(t => t.id === selectedGroup?.template_id);
        if (!template?.template_id) return toast.warning("Invalid template.");

        // Fetch variable names that actually exist in the destination document
        let docVarNames: Set<string> | null = null;
        try {
            let cleanTemplateId = template.template_id;
            const match = cleanTemplateId.match(/\/d\/([a-zA-Z0-9-_]+)/);
            if (match) cleanTemplateId = match[1];
            const res = await promptAPI.getTemplateVariables(cleanTemplateId);
            if (res.data?.variables) {
                docVarNames = new Set((res.data.variables as string[]).map(v => v.toLowerCase()));
            }
        } catch (e) {
            console.warn("Could not fetch template variables, showing all:", e);
        }

        const changes = variables
            .filter(v => v.provider !== 'function' && !v.name.startsWith('exclua_') && !v.name.startsWith('funcao_'))
            .filter(v => !docVarNames || docVarNames.has(v.name.toLowerCase())) // Only show vars present in the doc
            .map(v => ({
                key: v.name,
                label: v.name,
                oldValue: "Tag in Document ( {{" + v.name + "}} )",
                newValue: stripCitations(v.value || "")
            }));

        const hasConditionals = variables.some(v => v.name.startsWith('exclua_') || v.name.startsWith('funcao_'));

        if (changes.length === 0 && !hasConditionals) {
            toast.warning("There are no variables with value to send.");
            return;
        }

        setExportPreviewData(changes);
        setExportPreviewOpen(true);
    };

    const confirmGenerateDocument = async () => {
        const template = allTemplates.find(t => t.id === selectedGroup?.template_id);
        if (!template?.template_id) return toast.warning("Invalid template.");

        setIsSyncing(true);
        try {
            const data: any = {};
            variables.forEach(v => data[v.name] = stripCitations(v.value || ''));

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
                setGeneratedDocUrl(newUrl);
                setActiveDocTab('generated');
                setExportPreviewOpen(false);
            } else {
                throw new Error(res.data.message || 'Unknown error');
            }
        } catch (error: any) {
            toast.error(`Failed to generate doc: ${error.message}`);
        } finally {
            setIsSyncing(false);
        }
    };

    const handleImportFromForm = async () => {
        if (!selectedGroup) {
            toast.warning("Select a project first.");
            return;
        }

        if (!selectedFormId) {
            toast.warning("Select a form first.");
            return;
        }

        setIsImportingForm(true);
        try {
            // Always extract variables from the schema of the selected form. This already arrow checkboxes with "false".
            await handleImportVariables();

            // If there is no chosen instance, it ends here, it has already extracted everything from schema.
            if (!selectedFormResponseId) {
                toast.info("Variables extracted based on the form schema. Select an instance to fill in the values.");
                selectedFormInstanceRawDataRef.current = null;
                setSelectedFormInstanceData(null);
                return;
            }

            const instanceData = await getSelectedFormResponseData();
            if (!instanceData) {
                toast.warning("No valid data found.");
                return;
            }

            const latestVariablesRes = await promptAPI.getVariables(selectedGroup.id);
            const existingVars = Array.isArray(latestVariablesRes.data) ? latestVariablesRes.data : [];
            let updateCount = 0;

            const { formsAPI } = await import('../services/api');
            const formRes = await formsAPI.getForm(selectedFormId);
            const formConfig = formRes.data;

            // The schema might be an array directly or inside a components object
            let components: any[] = [];
            if (formConfig && Array.isArray(formConfig.schema)) {
                components = formConfig.schema;
            } else if (formConfig && formConfig.schema && Array.isArray(formConfig.schema.components)) {
                components = formConfig.schema.components;
            }

            // Find if it's a checkbox from the general schema available
            const findCompByKey = (comps: any[], targetKey: string): any => {
                for (const c of comps) {
                    if ((c.name || c.key) === targetKey) return c;
                    if (c.components) {
                        const found = findCompByKey(c.components, targetKey);
                        if (found) return found;
                    }
                    if (c.columns) {
                        for (const col of c.columns) {
                            if (col.components) {
                                const found = findCompByKey(col.components, targetKey);
                                if (found) return found;
                            }
                        }
                    }
                }
                return null;
            };

            for (const [key, value] of Object.entries(instanceData)) {
                if (value === undefined || value === null) continue;

                const compSchema = findCompByKey(components, key);
                const existing = existingVars.find(v => v.name === key);

                if (existing) {
                    const formValue = typeof value === 'string' ? value : JSON.stringify(value);
                    await updateVariable(existing.id, { value: formValue });
                    updateCount++;

                    if (compSchema && compSchema.type === 'checkbox' && Array.isArray(compSchema.options)) {
                        // Parse values from form instance data
                        let selectedOptions: string[] = [];
                        if (Array.isArray(value)) {
                            selectedOptions = value;
                        } else if (typeof value === 'string' && value.trim().startsWith('[')) {
                            try {
                                const parsed = JSON.parse(value);
                                if (Array.isArray(parsed)) selectedOptions = parsed;
                            } catch (e) { }
                        }

                        for (const opt of compSchema.options) {
                            const subVarName = `${key}.${sanitizeSubVarName(opt)}`;
                            const existingSub = existingVars.find(v => v.name === subVarName);
                            const isCheckedStr = selectedOptions.includes(opt) ? "true" : "false";

                            if (existingSub) {
                                await updateVariable(existingSub.id, { value: isCheckedStr });
                            } else {
                                await createVariable({
                                    name: subVarName,
                                    prompt: '',
                                    value: isCheckedStr,
                                    group_id: selectedGroup.id
                                });
                            }
                        }
                    } else if (selectedGroup.auto_extract_arrays) {
                        let arrayData: any[] | null = null;
                        if (Array.isArray(value)) {
                            arrayData = value;
                        } else if (typeof value === 'string' && value.trim().startsWith('[')) {
                            try { const parsed = JSON.parse(value); if (Array.isArray(parsed)) arrayData = parsed; } catch (e) { }
                        }

                        if (arrayData !== null) {
                            // Find all existing vars that start with `${key}.[`
                            const varsToDelete = new Map<string, any>();
                            for (const v of existingVars) {
                                if (v.name.startsWith(`${key}.[`)) {
                                    varsToDelete.set(v.id, v);
                                }
                            }

                            for (let idx = 0; idx < arrayData.length; idx++) {
                                const item = arrayData[idx];
                                if (typeof item === 'object' && item !== null) {
                                    for (const [attrKey, attrVal] of Object.entries(item)) {
                                        const newVarName = `${key}.[${idx}].${attrKey}`;
                                        const existingSub = existingVars.find(v => v.name === newVarName);
                                        const valToSave = typeof attrVal === 'object' ? JSON.stringify(attrVal) : String(attrVal);
                                        if (existingSub) {
                                            await updateVariable(existingSub.id, { value: valToSave });
                                            varsToDelete.delete(existingSub.id); // Valid, keep it
                                        } else {
                                            await createVariable({
                                                name: newVarName,
                                                prompt: '',
                                                value: valToSave,
                                                group_id: selectedGroup.id
                                            });
                                        }
                                    }
                                } else {
                                    const newVarName = `${key}.[${idx}]`;
                                    const existingSub = existingVars.find(v => v.name === newVarName);
                                    const valToSave = String(item);
                                    if (existingSub) {
                                        await updateVariable(existingSub.id, { value: valToSave });
                                        varsToDelete.delete(existingSub.id); // Valid, keep it
                                    } else {
                                        await createVariable({
                                            name: newVarName,
                                            prompt: '',
                                            value: valToSave,
                                            group_id: selectedGroup.id
                                        });
                                    }
                                }
                            }

                            // Delete the remaining obsolete variables
                            for (const v of Array.from(varsToDelete.values())) {
                                await deleteVariable(v.id);
                            }
                        }
                    } // end auto-extract or checkbox logic
                    // --- End Auto-Extract ---
                }
            }

            if (updateCount > 0) {
                toast.success(`${updateCount} variables populated from the form`);
            } else {
                toast.info("No filled variable. Check that the form fields match the variable names.");
            }

            selectedFormInstanceRawDataRef.current = instanceData;
            setSelectedFormInstanceData(compactFormDataForPreview(instanceData));
            await loadVariables(selectedGroup.id);
        } catch (e: any) {
            toast.error(`Extraction failed: ${e.message}`);
        } finally {
            setIsImportingForm(false);
        }
    };

    const handleExtractClick = (type: 'docs' | 'forms') => {
        if (!selectedGroup) {
            toast.warning("Select a project first.");
            return;
        }

        if (type === 'docs' && !selectedGroup.template_id) {
            toast.warning("Select a Google Docs template first.");
            return;
        }

        if (type === 'forms' && !selectedFormId) {
            toast.warning("Select a form first.");
            return;
        }

        const hasExistingVariables = variables.filter(v => v.provider !== 'function').length > 0;

        if (!hasExistingVariables) {
            if (type === 'docs') {
                handleImportVariables();
            } else if (type === 'forms') {
                handleImportFromForm();
            }
            return;
        }

        setExtractAction(type);
        setExtractModalOpen(true);
    };

    const confirmExtract = async (overwrite: boolean) => {
        setExtractModalOpen(false);
        if (overwrite) {
            const variablesToDelete = variables.filter(v => v.provider !== 'function');
            if (variablesToDelete.length > 0) {
                try {
                    await Promise.all(variablesToDelete.map(v => deleteVariable(v.id)));
                } catch (e: any) {
                    toast.error(`Could not delete existing variables: ${e.message}`);
                    return;
                }
            }
        }

        if (extractAction === 'docs') {
            await handleImportVariables();
        } else if (extractAction === 'forms') {
            await handleImportFromForm();
        }
    };

    // Reassemble sub-variable flat keys (e.g. parent.[0].nome) back into nested array structures
    const reassembleSubVariables = useCallback((flatData: Record<string, any>): Record<string, any> => {
        const result: Record<string, any> = {};
        const subVarRegex = /^(.+?)\.\[(\d+)\](?:\.(.+))?$/;
        const arrayParents = new Set<string>();

        // First pass: identify array parents and collect sub-var data
        const subVarEntries: { parent: string; idx: number; key?: string; value: any }[] = [];
        for (const [name, value] of Object.entries(flatData)) {
            const match = name.match(subVarRegex);
            if (match) {
                const parentName = match[1];
                const idx = parseInt(match[2]);
                const attrKey = match[3] || undefined;
                arrayParents.add(parentName);
                subVarEntries.push({ parent: parentName, idx, key: attrKey, value });
            } else {
                result[name] = value;
            }
        }

        // Second pass: rebuild arrays from sub-var entries
        for (const parentName of Array.from(arrayParents)) {
            const entries = subVarEntries.filter(e => e.parent === parentName);
            const maxIdx = Math.max(...entries.map(e => e.idx));
            const arr: any[] = [];

            // Check if sub-vars use attribute keys (objects) or are simple values
            const hasKeys = entries.some(e => e.key !== undefined);

            for (let i = 0; i <= maxIdx; i++) {
                const itemEntries = entries.filter(e => e.idx === i);
                if (itemEntries.length === 0) {
                    arr.push(hasKeys ? {} : '');
                    continue;
                }

                if (hasKeys) {
                    const obj: Record<string, any> = {};
                    for (const entry of itemEntries) {
                        if (entry.key) {
                            obj[entry.key] = entry.value;
                        } else {
                            // Sub-var without key at this index — treat as a plain value
                            obj['_value'] = entry.value;
                        }
                    }
                    arr.push(obj);
                } else {
                    // Simple array element
                    arr.push(itemEntries[0]?.value || '');
                }
            }

            // If the parent key already exists (the parent variable value), replace it with the rebuilt array
            // The parent's own value is typically the stringified version; the array takes priority
            result[parentName] = arr;
        }

        return result;
    }, []);

    const handleExportToForm = async () => {
        if (!selectedFormId) {
            toast.warning("Select a form to export.");
            return;
        }

        // Build the data from variable values (flat) — include all variables, empty ones clear form fields
        const flatExportData: Record<string, string> = {};
        for (const v of variables) {
            flatExportData[v.name] = v.value ? stripCitations(v.value) : '';
        }

        if (variables.length === 0) {
            toast.info("No variables to export.");
            return;
        }

        // Reassemble sub-variables into nested structures
        const exportData = reassembleSubVariables(flatExportData);

        // If no instance selected, show name modal
        if (!selectedFormResponseId) {
            const selectedForm = forms.find(f => String(f.id) === String(selectedFormId));
            const formName = selectedForm?.name || 'Instance';
            const now = new Date();
            const dateStr = `${now.getDate().toString().padStart(2, '0')}/${(now.getMonth() + 1).toString().padStart(2, '0')} ${now.getHours().toString().padStart(2, '0')}:${now.getMinutes().toString().padStart(2, '0')}`;
            setNewInstanceName(`${formName} - ${dateStr}`);
            setPendingExportData(exportData);
            setNewInstanceModalOpen(true);
            return;
        }

        // Existing instance selected — show preview diff
        let instanceData: any = null;
        try {
            instanceData = await getSelectedFormResponseData();
        } catch (error: any) {
            toast.error(`Failed to load instance: ${error?.message || error}`);
            return;
        }

        if (!instanceData) {
            toast.error("Selected instance does not have data to update.");
            return;
        }

        // Compute changes for preview — use the reassembled data keys (which are the parent-level keys)
        const changes: { key: string, label: string, oldValue: string, newValue: string }[] = [];

        const getFieldLabel = (key: string) => {
            if (!selectedFormSchema) return key;
            const findLabel = (schemaPart: any[]): string | null => {
                for (const item of schemaPart) {
                    if (item.name === key) return item.label || item.title || key;
                    if (item.components && Array.isArray(item.components)) {
                        const found = findLabel(item.components);
                        if (found) return found;
                    }
                }
                return null;
            }
            return findLabel(selectedFormSchema) || key;
        };

        for (const [key, newRaw] of Object.entries(exportData)) {
            const newValue = typeof newRaw === 'string' ? newRaw : JSON.stringify(newRaw);
            const oldRaw = instanceData[key];
            const oldValue = oldRaw !== undefined ? (typeof oldRaw === 'string' ? oldRaw : JSON.stringify(oldRaw)) : '(empty)';
            if (oldValue !== newValue) {
                changes.push({
                    key,
                    label: getFieldLabel(key),
                    oldValue,
                    newValue
                });
            }
        }

        if (changes.length === 0) {
            toast.info("No changes detected. The values generated are equal to the current values of the form.");
            return;
        }

        setExportPreviewData(changes);
        setExportPreviewOpen(true);
    };

    const confirmExportToForm = async () => {
        if (!selectedFormResponseId) return;

        let instanceData: any = null;
        try {
            instanceData = await getSelectedFormResponseData();
        } catch (error: any) {
            toast.error(`Failed to load instance: ${error?.message || error}`);
            return;
        }

        if (!instanceData) return;

        setIsExportingForm(true);
        try {
            const updatedData = { ...instanceData };
            for (const change of exportPreviewData) {
                // Try to parse JSON values (arrays/objects) back from stringified form
                let parsedValue: any = change.newValue;
                try {
                    const maybeJson = JSON.parse(change.newValue);
                    if (typeof maybeJson === 'object' && maybeJson !== null) {
                        parsedValue = maybeJson;
                    }
                } catch (e) { /* keep as string */ }
                updatedData[change.key] = parsedValue;
            }

            const { formsAPI } = await import('../services/api');
            await formsAPI.updateResponse(selectedFormResponseId, { data: updatedData });

            toast.success("Results injected back into the Form successfully!");
            selectedFormInstanceRawDataRef.current = updatedData;
            setSelectedFormInstanceData(compactFormDataForPreview(updatedData));
            if (selectedFormId) {
                loadFormInstances(selectedFormId);
            }
            setExportPreviewOpen(false);
        } catch (e: any) {
            toast.error(`Export failed: ${e.message}`);
        } finally {
            setIsExportingForm(false);
        }
    };

    const confirmCreateNewInstance = async () => {
        if (!selectedFormId || !pendingExportData) return;

        setNewInstanceModalOpen(false);
        setIsExportingForm(true);
        try {
            const { formsAPI } = await import('../services/api');
            const res = await formsAPI.createResponseAsOwner(selectedFormId, {
                data: pendingExportData,
                responder_name: newInstanceName.trim() || 'Prompt Design',
                status: 'partial'
            });
            const newId = res.data?.id;
            if (newId) {
                toast.success("New instance created successfully!");
                setSelectedFormResponseId(newId);
                selectedFormInstanceRawDataRef.current = pendingExportData;
                setSelectedFormInstanceData(compactFormDataForPreview(pendingExportData));
                if (selectedGroup) {
                    localStorage.setItem(`pathrag_group_${selectedGroup.id}_selectedFormResponseId`, newId);
                }
                loadFormInstances(selectedFormId);
            } else {
                toast.error("Error creating instance.");
            }
        } catch (e: any) {
            toast.error(`Failed to create instance: ${e.message}`);
        } finally {
            setIsExportingForm(false);
            setPendingExportData(null);
        }
    };

    const handleCitationClick = useCallback((filename: string, page: string | number, chatId: string, index: number, lines?: string, instanceId?: string) => {
        console.log("FORCE API CALL: handleCitationClick called", { citation: { filename, page, index, instanceId, lines } });

        // Resolve variable retrieval data for graph/sources
        let varRetrievalMeta: any = null;
        let varChatQuery: string | null = null;
        if (chatId && chatId.startsWith('prompt-')) {
            const varId = chatId.replace('prompt-', '');
            const variable = variables.find(v => String(v.id) === varId);
            if (variable) {
                varRetrievalMeta = variable.retrievalMeta || null;
                varChatQuery = variable.prompt || null;
            }
        }
        const varFolderId = selectedGroup?.folder_id ? String(selectedGroup.folder_id) : null;

        setCitationModal(prev => {
            // Toggle logic: If same instance, close it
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

            // Otherwise open new one
            if (prev.pdfBlobUrl) URL.revokeObjectURL(prev.pdfBlobUrl);

            return {
                ...prev,
                open: true,
                filename,
                page,
                chatId, // We use variable ID or static string as chatId for prompts
                citationIndex: index,
                chunkContent: '',
                loadingChunk: true,
                lines: lines,
                instanceId: instanceId || null,
                pdfBlobUrl: null,
                viewMode: 'text',
                chatQuery: varChatQuery,
                folderId: varFolderId,
                retrievalMeta: varRetrievalMeta
            };
        });
    }, [variables, selectedGroup]);

    // functionPromptPersistTimers is declared above with other refs

    const cancelFunctionPromptPersist = useCallback((id: string) => {
        const timer = functionPromptPersistTimers.current[id];
        if (timer) {
            clearTimeout(timer);
            delete functionPromptPersistTimers.current[id];
        }
    }, []);

    const scheduleFunctionPromptPersist = useCallback((id: string, prompt: string) => {
        cancelFunctionPromptPersist(id);

        functionPromptPersistTimers.current[id] = setTimeout(async () => {
            delete functionPromptPersistTimers.current[id];
            try {
                await promptAPI.updateVariable(id, { prompt });
            } catch (error: any) {
                console.error("Could not save the function:", error?.response?.data || error?.message || error);
                toast.error("Error saving logical function");
            }
        }, 180);
    }, [cancelFunctionPromptPersist]);

    useEffect(() => {
        return () => {
            Object.values(functionPromptPersistTimers.current).forEach(clearTimeout);
            functionPromptPersistTimers.current = {};
        };
    }, []);

    const handleAddSubVariable = async (parentName: string, e?: React.MouseEvent) => {
        if (e) e.stopPropagation();
        if (!selectedGroup) return;

        const existingSubs = subVariableMap.map[parentName] || [];
        let maxIdx = -1;
        const subVarRegex = /^.+?\.\[(\d+)\](?:\.(.+))?$/;
        const columnKeys = new Set<string>();

        existingSubs.forEach(sv => {
            const m = sv.name.match(subVarRegex);
            if (m) {
                const idx = parseInt(m[1]);
                if (idx > maxIdx) maxIdx = idx;
                if (m[2]) columnKeys.add(m[2]);
            }
        });

        const newIdx = maxIdx + 1;
        const parentVar = visibleVariables.find(v => v.name === parentName);
        const baseProps = {
            prompt: '',
            group_id: selectedGroup.id,
            provider: parentVar?.provider || 'openai',
            model: parentVar?.model || globalModel || '',
            context_tokens: parentVar?.context_tokens || 12000,
            position: (parentVar?.position || 0) + 0.001
        };

        try {
            if (columnKeys.size > 0) {
                // Table-type: create one sub-variable per column for the new row
                const cols = Array.from(columnKeys);
                for (const col of cols) {
                    await createVariable({
                        ...baseProps,
                        name: `${parentName}.[${newIdx}].${col}`,
                    });
                }
                setExpandedSubVars(prev => ({ ...prev, [parentName]: true }));
                toast.success(`Row ${newIdx} added with ${cols.length} columns!`);
            } else {
                // Simple array: create single entry
                await createVariable({
                    ...baseProps,
                    name: `${parentName}.[${newIdx}]`,
                });
                setExpandedSubVars(prev => ({ ...prev, [parentName]: true }));
                toast.success(`Created subvariable ${parentName}.[${newIdx}].`);
            }
        } catch (error) {
            toast.error("Error creating subvariable");
        }
    };

    const variableNameOptions = useMemo(
        () => variables.map(v => ({ id: v.id, name: v.name })),
        [variables]
    );

    // ── CitationSidebar computed props (same logic as ChatPage) ──────
    const currentPromptSources = useMemo(() => {
        if (!citationModal.open || !citationModal.chatId) return [];
        if (citationModal.chatId.startsWith('prompt-')) {
            const varId = citationModal.chatId.replace('prompt-', '');
            const variable = variables.find(v => String(v.id) === varId);
            if (variable && Array.isArray(variable.contextData)) {
                return variable.contextData;
            }
        }
        return [];
    }, [citationModal.open, citationModal.chatId, variables]);

    const currentSourceIndex = useMemo(() => {
        if (!citationModal.open || !currentPromptSources.length) return null;
        const fname = citationModal.filename;
        const targetPage = String(Array.isArray(citationModal.page) ? citationModal.page[0] : citationModal.page).trim();
        for (let i = 0; i < currentPromptSources.length; i++) {
            const s = currentPromptSources[i];
            const sFilename = s.source_filename || s.filename || '';
            if (sFilename === fname) {
                const sPage = s.page_number;
                if (Array.isArray(sPage)) {
                    if (sPage.some((p: any) => String(p).trim() === targetPage)) return i;
                } else if (String(sPage).trim() === targetPage) {
                    return i;
                }
            }
        }
        if (citationModal.citationIndex !== null && citationModal.citationIndex >= 0 && citationModal.citationIndex < currentPromptSources.length) {
            return citationModal.citationIndex;
        }
        return null;
    }, [citationModal.open, citationModal.filename, citationModal.page, citationModal.citationIndex, currentPromptSources]);

    const handleSourceSelect = useCallback((source: any, index: number) => {
        const content = source.content || source.text || '';
        const fname = source.source_filename || source.filename || citationModal.filename;
        const docId = source.document_id ? String(source.document_id) : null;
        const sStart = source.start_line ?? source.meta?.start_line;
        const sEnd = source.end_line ?? source.meta?.end_line;
        if (citationModal.pdfBlobUrl) URL.revokeObjectURL(citationModal.pdfBlobUrl);
        setCitationModal(prev => ({
            ...prev,
            chunkContent: content,
            filename: fname,
            page: source.page_number || prev.page,
            documentId: docId,
            citationIndex: index,
            loadingChunk: false,
            pdfBlobUrl: null,
            lines: (sStart !== undefined && sEnd !== undefined) ? `${sStart}-${sEnd}` : undefined
        }));
    }, [citationModal.pdfBlobUrl, citationModal.filename]);

    const promptSourceCitationNumbers = useMemo(() => {
        // For prompt design, use simple 1-based numbering since each source maps directly
        return currentPromptSources.map((_: any, i: number) => i + 1);
    }, [currentPromptSources]);

    return (
        <div className={`flex-1 flex flex-row min-h-0 relative ${isPreviewExpanded ? 'justify-start' : 'justify-center'} w-full overflow-hidden`}>
            {/* Citation Side Panel (Overlay - Fixed) */}
            <CitationSidebar
                open={citationModal.open}
                onClose={() => setCitationModal(prev => ({ ...prev, open: false }))}
                filename={citationModal.filename}
                documentId={citationModal.documentId}
                page={citationModal.page}
                chunkContent={citationModal.chunkContent}
                loading={citationModal.loadingChunk}
                pdfBlobUrl={citationModal.pdfBlobUrl}
                lines={citationModal.lines}
                onLoadPdf={loadPdfContent}
                onOpenFull={openFullViewer}
                allSources={currentPromptSources}
                onSourceSelect={handleSourceSelect}
                currentCitationIndex={currentSourceIndex}
                sourceCitationNumbers={promptSourceCitationNumbers}
                chatQuery={citationModal.chatQuery}
                folderId={citationModal.folderId}
                retrievalMeta={citationModal.retrievalMeta}
            />

            {/* Fixed expand handle for Preview Panel — rendered outside overflow-hidden containers */}
            {isPreviewVisible && previewHandleTop !== null && previewHandleHeight !== null && previewHandleRight !== null && (
                <div
                    onMouseEnter={() => setPreviewHandleHovered(true)}
                    onMouseLeave={() => setPreviewHandleHovered(false)}
                    onClick={togglePreviewExpanded}
                    className="fixed w-8 z-[60] hidden lg:flex items-center justify-center cursor-pointer"
                    style={{
                        top: previewHandleTop,
                        right: Math.max(previewHandleRight - 16, 0),
                        height: previewHandleHeight,
                    }}
                    title={isPreviewExpanded ? 'Collapse Viewer' : 'Expand Viewer'}
                >
                    {/* Subtle line background indicator on hover */}
                    <div className={`absolute top-0 bottom-0 left-1/2 w-0.5 bg-indigo-500/20 transition-opacity duration-300 ${previewHandleHovered ? 'opacity-100' : 'opacity-0'}`} />

                    {/* Modern pill indicator */}
                    <div className={`
                        relative z-10 flex items-center justify-center h-14 w-4 rounded-full shadow-sm border transition-all duration-300
                        ${previewHandleHovered
                            ? 'bg-indigo-500 scale-110 shadow-md border-indigo-600 text-white'
                            : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 text-slate-400 dark:text-slate-500'
                        }
                    `}>
                        {isPreviewExpanded ? (
                            <ChevronLeft className="w-3 h-3" strokeWidth={3} />
                        ) : (
                            <ChevronRight className="w-3 h-3" strokeWidth={3} />
                        )}
                    </div>
                </div>
            )}

            {/* Left float handle for Toggling Panel Visibility */}
            {previewHandleTop !== null && previewHandleHeight !== null && previewHandleLeft !== null && (
                <div
                    onMouseEnter={() => setPanelToggleHovered(true)}
                    onMouseLeave={() => setPanelToggleHovered(false)}
                    onClick={() => setIsPreviewVisible(!isPreviewVisible)}
                    className="fixed w-8 z-[60] hidden lg:flex items-center justify-center cursor-pointer"
                    style={{
                        top: previewHandleTop,
                        left: Math.max(previewHandleLeft - 16, 0),
                        height: previewHandleHeight,
                    }}
                    title={isPreviewVisible ? "Collapse Side Panel" : "Expand Side Panel"}
                >
                    {/* Subtle line background indicator on hover */}
                    <div className={`absolute top-0 bottom-0 right-1/2 w-0.5 bg-indigo-500/20 transition-opacity duration-300 ${panelToggleHovered ? 'opacity-100' : 'opacity-0'}`} />

                    {/* Modern pill indicator */}
                    <div className={`
                        relative z-10 flex items-center justify-center h-14 w-4 rounded-full shadow-sm border transition-all duration-300
                        ${panelToggleHovered
                            ? 'bg-indigo-500 scale-110 shadow-md border-indigo-600 text-white'
                            : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 text-slate-400 dark:text-slate-500'
                        }
                    `}>
                        {isPreviewVisible ? (
                            <ChevronRight className="w-3 h-3" strokeWidth={3} />
                        ) : (
                            <ChevronLeft className="w-3 h-3" strokeWidth={3} />
                        )}
                    </div>
                </div>
            )}

            <div className={`flex-1 flex flex-col min-h-0 ${isPreviewExpanded ? 'max-w-none pl-0 md:pl-[calc(max(0px,(100vw-80rem)/2)+1.5rem)] pr-0 md:py-6' : 'max-w-7xl p-0 md:p-6'} w-full relative transition-all duration-300`}>
                <div className={`flex-1 flex overflow-hidden bg-white dark:bg-slate-900 md:rounded-l-2xl ${isPreviewExpanded ? 'md:rounded-r-none md:border-r-0' : 'md:rounded-r-2xl md:border-r'} md:border-t md:border-b md:border-l md:border-slate-200 md:dark:border-slate-700 md:shadow-sm relative transition-all duration-300`}>
                    <PromptSidebar isOpen={sidebarOpen} toggleSidebar={() => setSidebarOpen(!sidebarOpen)} />
                    {/* Main Content Area */}
                    <div className="flex-1 flex flex-col h-full min-w-0 bg-white dark:bg-slate-900 transition-all duration-300">
                        {/* Header / Toolbar - 3 Refactored Zones */}
                        {selectedGroup && (
                            <div className="hidden md:flex min-h-[56px] py-2 md:py-0 md:h-14 border-b border-slate-200 dark:border-slate-700 items-center justify-between px-3 md:px-4 shrink-0 bg-white dark:bg-slate-800 z-10 gap-2 md:gap-4 flex-wrap md:flex-nowrap">

                                {/* Zone 1 (Left): Navigation and History */}
                                <div className="flex items-center gap-2 shrink-0">
                                    <button
                                        onClick={() => setSidebarOpen(!sidebarOpen)}
                                        className="p-2 hover:bg-slate-100 dark:hover:bg-slate-700 rounded-lg text-slate-500 dark:text-slate-400 transition-colors shrink-0"
                                        title="Collapse / Expand Projects"
                                    >
                                        <Menu className="w-5 h-5" />
                                    </button>

                                    <div className="hidden xl:flex items-center gap-0.5" title="Edit History">
                                        <button onClick={handleUndo} disabled={history.past.length === 0} className="p-1.5 rounded text-slate-500 hover:text-slate-800 hover:bg-slate-100 dark:hover:text-slate-200 dark:hover:bg-slate-700 disabled:opacity-30 disabled:hover:bg-transparent disabled:hover:text-slate-500 transition-colors">
                                            <UndoIcon className="w-4 h-4" />
                                        </button>
                                        <button onClick={handleRedo} disabled={history.future.length === 0} className="p-1.5 rounded text-slate-500 hover:text-slate-800 hover:bg-slate-100 dark:hover:text-slate-200 dark:hover:bg-slate-700 disabled:opacity-30 disabled:hover:bg-transparent disabled:hover:text-slate-500 transition-colors">
                                            <RedoIcon className="w-4 h-4" />
                                        </button>
                                    </div>
                                    <div className="h-6 w-px bg-slate-200 dark:bg-slate-700 shrink-0 mx-1 hidden xl:block"></div>
                                </div>

                                {/* Zone 2 (Esquerda/Centro): Data Source (Integration) */}
                                <div className="flex items-center flex-1 max-w-xl space-x-2 bg-slate-50/50 dark:bg-slate-900/50 rounded-lg p-1 mr-auto">
                                    {/* Segmented Control */}
                                    <div className="flex items-center bg-slate-200/50 dark:bg-slate-800 p-0.5 rounded-lg border border-slate-200 dark:border-slate-700/50 shrink-0">
                                        <button
                                            onClick={() => {
                                                setIntegrationType('docs');
                                                localStorage.setItem(`pathrag_group_${selectedGroup.id}_integrationType`, 'docs');
                                            }}
                                            className={`px-3 py-1.5 text-xs font-medium rounded-md transition-all flex items-center gap-1.5
                                                ${integrationType === 'docs' ? 'bg-white dark:bg-slate-700 text-blue-600 dark:text-blue-400 shadow-sm' : 'text-slate-500 dark:text-slate-400 hover:text-slate-700 hover:bg-slate-100/50 dark:hover:bg-slate-700/50 dark:hover:text-slate-200'}
                                            `}
                                        >
                                            <FileText className="w-3.5 h-3.5" /> Docs
                                        </button>
                                        <button
                                            onClick={() => {
                                                setIntegrationType('forms');
                                                localStorage.setItem(`pathrag_group_${selectedGroup.id}_integrationType`, 'forms');
                                            }}
                                            className={`px-3 py-1.5 text-xs font-medium rounded-md transition-all flex items-center gap-1.5
                                                ${integrationType === 'forms' ? 'bg-white dark:bg-slate-700 text-blue-600 dark:text-blue-400 shadow-sm' : 'text-slate-500 dark:text-slate-400 hover:text-slate-700 hover:bg-slate-100/50 dark:hover:bg-slate-700/50 dark:hover:text-slate-200'}
                                            `}
                                        >
                                            <FileInput className="w-3.5 h-3.5" /> Form
                                        </button>
                                    </div>

                                    {/* Data Source Selectors */}
                                    <div className="flex-1 min-w-0 max-w-[200px] flex items-center">
                                        {integrationType === 'docs' && (
                                            <div title="Doc base for generation. This is the default template from which the final versions will be derived (with replaced variables), keeping the original file intact." className="w-full">
                                                <button
                                                    className="w-full flex items-center gap-2 text-xs font-medium py-1.5 px-2 rounded-lg border border-transparent hover:bg-slate-100 dark:hover:bg-slate-800 focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 transition-colors text-slate-700 dark:text-slate-300 truncate cursor-pointer"
                                                    onClick={() => setIsTemplatePickerOpen(true)}
                                                >
                                                    <img src="/drive.ico" className="w-3.5 h-3.5 shrink-0" alt="Drive" />
                                                    <span className="truncate">
                                                        {selectedGroup.template_id ?
                                                            (templates.find(t => String(t.value) === String(selectedGroup.template_id))?.label || 'Selected Template')
                                                            : 'Template'}
                                                    </span>
                                                </button>
                                            </div>
                                        )}

                                        {integrationType === 'forms' && (
                                            <div className="flex items-center gap-1 w-full">
                                                <div className="flex-1 min-w-0">
                                                    <select
                                                        className="w-full text-xs font-medium py-1.5 px-1 rounded-lg border-transparent bg-transparent hover:bg-slate-100 dark:hover:bg-slate-800 focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 transition-colors text-slate-700 dark:text-slate-300 truncate cursor-pointer"
                                                        value={selectedFormId}
                                                        onChange={(e) => {
                                                            const fId = e.target.value;
                                                            setSelectedFormId(fId);
                                                            setSelectedFormResponseId(null);
                                                            selectedFormInstanceRawDataRef.current = null;
                                                            setSelectedFormInstanceData(null);
                                                            setIsLoadingSelectedFormInstance(false);
                                                            localStorage.setItem(`pathrag_group_${selectedGroup.id}_selectedFormId`, fId);
                                                            localStorage.removeItem(`pathrag_group_${selectedGroup.id}_selectedFormResponseId`);
                                                            loadFormInstances(fId);
                                                        }}
                                                    >
                                                        <option value="" disabled>Target form...</option>
                                                        {forms.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}
                                                    </select>
                                                </div>
                                                {selectedFormId && (
                                                    <>
                                                        <div className="text-slate-300 dark:text-slate-600 px-0.5">/</div>
                                                        <div className="flex-[0.6] min-w-0 md:min-w-[70px]">
                                                            <select
                                                                className="w-full text-xs py-1.5 px-1 rounded-lg border-transparent bg-transparent hover:bg-slate-100 dark:hover:bg-slate-800 focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 transition-colors text-slate-500 dark:text-slate-400 truncate cursor-pointer"
                                                                value={selectedFormResponseId || ''}
                                                                onChange={(e) => {
                                                                    const val = e.target.value;
                                                                    const resolvedId = val || null;
                                                                    setSelectedFormResponseId(resolvedId);
                                                                    selectedFormInstanceRawDataRef.current = null;
                                                                    setSelectedFormInstanceData(null);
                                                                    setIsLoadingSelectedFormInstance(!!resolvedId);
                                                                    if (resolvedId) {
                                                                        localStorage.setItem(`pathrag_group_${selectedGroup.id}_selectedFormResponseId`, resolvedId);
                                                                    } else {
                                                                        localStorage.removeItem(`pathrag_group_${selectedGroup.id}_selectedFormResponseId`);
                                                                    }
                                                                }}
                                                            >
                                                                <option value="">Instances...</option>
                                                                {scopedFormInstances.map((fi, idx) => {
                                                                    const selectedForm = forms.find(f => String(f.id) === String(selectedFormId));
                                                                    const formName = selectedForm?.name || 'Instance';
                                                                    return (
                                                                        <option key={fi.id} value={fi.id}>
                                                                            {`${formName} - ${String(scopedFormInstances.length - idx).padStart(4, '0')}`}
                                                                        </option>
                                                                    );
                                                                })}
                                                            </select>
                                                        </div>
                                                    </>
                                                )}
                                            </div>
                                        )}
                                    </div>
                                </div>

                                {/* Zone 3 (Right): Final Actions and Vision */}
                                <div className="flex items-center gap-2 justify-end lg:w-1/3 xl:w-1/4 shrink-0">
                                    {/* Action Buttons */}
                                    <div className="flex shrink-0">
                                        <Button
                                            onClick={handleGenerateAll}
                                            disabled={visibleVariables.filter(v => v.prompt && String(v.prompt).trim() !== '' && !v.isGenerating).length === 0}
                                            className="px-3 py-1.5 h-8 text-xs font-semibold rounded-lg bg-green-600 hover:bg-green-700 text-white border-none flex items-center shadow-sm transition-colors"
                                            title="Run all visible variable prompts"
                                        >
                                            <Play className="w-3.5 h-3.5 mr-1 fill-current" /> Generate All
                                        </Button>
                                    </div>
                                    <div className="h-4 w-px bg-slate-200 dark:bg-slate-700 mx-0.5 hidden sm:block"></div>

                                    {integrationType === 'docs' && (
                                        <div className="flex gap-1.5 shrink-0">
                                            <Button
                                                onClick={() => handleExtractClick('docs')}
                                                loading={isImporting}
                                                disabled={!selectedGroup.template_id}
                                                variant="secondary"
                                                className="px-3 py-1.5 h-8 text-xs font-semibold rounded-lg w-24 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-sm text-slate-700 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-700"
                                            >
                                                <Download className="w-3.5 h-3.5 mr-1" /> Extract
                                            </Button>
                                            <Button
                                                onClick={handleGenerateDocument}
                                                loading={isSyncing}
                                                disabled={!selectedGroup.template_id}
                                                variant="primary"
                                                className="px-3 py-1.5 h-8 text-xs font-semibold rounded-lg w-24 shadow-sm"
                                            >
                                                <Send className="w-3.5 h-3.5 mr-1" /> Send
                                            </Button>
                                        </div>
                                    )}

                                    {integrationType === 'forms' && (
                                        <div className="flex gap-1.5 shrink-0">
                                            <Button
                                                onClick={() => handleExtractClick('forms')}
                                                loading={isImportingForm || isImporting}
                                                disabled={!selectedFormId}
                                                variant="secondary"
                                                className="px-3 py-1.5 h-8 text-xs font-semibold rounded-lg w-24 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-sm text-slate-700 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-700"
                                            >
                                                <Download className="w-3.5 h-3.5 mr-1" /> Extract
                                            </Button>
                                            <Button
                                                onClick={handleExportToForm}
                                                loading={isExportingForm}
                                                disabled={!selectedFormId}
                                                variant="primary"
                                                className="px-3 py-1.5 h-8 text-xs font-semibold rounded-lg w-24 shadow-sm"
                                            >
                                                <Upload className="w-3.5 h-3.5 mr-1" /> Send
                                            </Button>
                                        </div>
                                    )}

                                    <div className="h-6 w-px bg-slate-200 dark:bg-slate-700 shrink-0 mx-1"></div>

                                    {/* View Controls */}
                                    <div className="flex items-center gap-1 shrink-0">
                                        <button
                                            onClick={() => {
                                                if (selectedGroup) {
                                                    setFileName(selectedGroup.output_filename || '');
                                                    setDestinationFolderId(selectedGroup.output_folder_id || '');
                                                    setSystemPrompt(selectedGroup.system_prompt || '');
                                                    setAutoExtractArrays(selectedGroup.auto_extract_arrays || false);
                                                }
                                                setIsConfigOpen(true);
                                            }}
                                            className="p-1.5 text-slate-500 hover:text-slate-800 hover:bg-slate-100 rounded-lg dark:text-slate-400 dark:hover:bg-slate-700 transition-colors"
                                            title="AI Settings and Parameters"
                                        >
                                            <Settings className="w-5 h-5" />
                                        </button>
                                    </div>
                                </div>
                            </div>
                        )}

                        {/* Mobile View Toggle */}
                        {selectedGroup && (
                            <div className="flex lg:hidden bg-slate-100 dark:bg-slate-800 p-1 mx-0 mt-2 sm:mx-4 shrink-0 rounded-lg border border-slate-200 dark:border-slate-700">
                                <button
                                    onClick={() => setMobileViewTab('variables')}
                                    className={`flex-1 py-1.5 flex items-center justify-center gap-2 text-sm font-medium rounded-md transition-all ${mobileViewTab === 'variables' ? 'bg-white dark:bg-slate-700 shadow text-slate-800 dark:text-slate-100' : 'text-slate-500 hover:text-slate-700 dark:text-slate-400'}`}
                                >
                                    <Database className="w-4 h-4" /> Variables
                                </button>
                                <button
                                    onClick={() => setMobileViewTab('preview')}
                                    className={`flex-1 py-1.5 flex items-center justify-center gap-2 text-sm font-medium rounded-md transition-all ${mobileViewTab === 'preview' ? 'bg-white dark:bg-slate-700 shadow text-slate-800 dark:text-slate-100' : 'text-slate-500 hover:text-slate-700 dark:text-slate-400'}`}
                                >
                                    <FileText className="w-4 h-4" /> Document
                                </button>
                            </div>
                        )}

                        {/* Main Content Split */}
                        <div className="flex flex-col lg:flex-row flex-1 overflow-hidden relative">
                            {/* Variables Panel */}
                            <div className={`w-full ${isPreviewVisible ? (isPreviewExpanded ? 'lg:w-[40%] lg:flex-none lg:border-r' : 'lg:w-[50%] lg:flex-none lg:border-r') : 'lg:w-full max-w-6xl mx-auto'} flex-1 p-2 sm:p-4 md:p-6 overflow-y-auto border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/50 transition-[width] duration-300 ease-in-out ${mobileViewTab !== 'variables' ? 'hidden lg:block' : ''}`}>
                                {!selectedGroup ? (
                                    <div className="flex flex-col items-center justify-center h-full text-slate-400">
                                        <Code className="w-16 h-16 mb-4 opacity-50" />
                                        <p>Select a project to start.</p>
                                    </div>
                                ) : (
                                    <div className="space-y-6">
                                        <div className="flex flex-col gap-4">
                                            {/* Header Options */}
                                            <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3 bg-white dark:bg-slate-800 p-2 sm:p-3 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700">

                                                {/* Tabs Area */}
                                                <div className="flex bg-slate-100 dark:bg-slate-900/50 p-1 rounded-lg border border-slate-200 dark:border-slate-700/50 w-full sm:w-auto">
                                                    <button
                                                        onClick={() => setActiveTab('ai')}
                                                        className={`flex-1 sm:flex-none py-1.5 px-3 flex items-center justify-center gap-2 text-xs font-semibold rounded-md transition-all ${activeTab === 'ai' ? 'bg-white dark:bg-slate-700 shadow text-blue-600 dark:text-blue-400' : 'text-slate-500 hover:text-slate-700 dark:text-slate-400 hover:bg-slate-200/50 dark:hover:bg-slate-800'}`}
                                                    >
                                                        <Sparkles className="w-3.5 h-3.5" /> IA
                                                    </button>
                                                    <button
                                                        onClick={() => setActiveTab('functions')}
                                                        className={`flex-1 sm:flex-none py-1.5 px-3 flex items-center justify-center gap-2 text-xs font-semibold rounded-md transition-all ${activeTab === 'functions' ? 'bg-white dark:bg-slate-700 shadow text-purple-600 dark:text-purple-400' : 'text-slate-500 hover:text-slate-700 dark:text-slate-400 hover:bg-slate-200/50 dark:hover:bg-slate-800'}`}
                                                    >
                                                        <Zap className="w-3.5 h-3.5" /> Functions
                                                    </button>
                                                </div>

                                                {/* Actions Area */}
                                                <div className="flex gap-2 items-center w-full sm:w-auto justify-end">
                                                    {visibleVariables.length > 0 && (
                                                        <Button
                                                            variant="danger"
                                                            onClick={handleClearVariables}
                                                            className="text-xs py-1 px-2 h-auto min-h-0"
                                                            title={`Delete all ${activeTab === 'ai' ? 'AI variables' : 'functions'}`}
                                                        >
                                                            <Trash2 className="w-3.5 h-3.5 sm:mr-1" />
                                                            <span className="hidden sm:inline">Clear</span>
                                                        </Button>
                                                    )}

                                                    <div className={`flex p-0.5 rounded-lg border shadow-sm ${activeTab === 'ai' ? 'bg-slate-100 dark:bg-slate-700 border-slate-200 dark:border-slate-600' : 'bg-purple-50 dark:bg-purple-900/30 border-purple-200 dark:border-purple-800/50'}`}>
                                                        <Button
                                                            variant="secondary"
                                                            onClick={() => handleAddVariable(activeTab === 'ai' ? 'ai' : 'function')}
                                                            className={`text-xs py-1 px-2.5 h-auto min-h-0 border-none flex items-center gap-1.5 ${activeTab === 'ai' ? '!bg-white hover:!bg-slate-50 !text-slate-700 dark:!bg-slate-800 dark:hover:!bg-slate-700 dark:!text-slate-200' : '!bg-white hover:!bg-purple-50 !text-purple-700 dark:!bg-slate-800 dark:hover:!bg-slate-700 dark:!text-purple-300'}`}
                                                            title={activeTab === 'ai' ? "Add AI Variable" : "Add Logic Function"}
                                                        >
                                                            {activeTab === 'ai' ? <Sparkles className="w-3.5 h-3.5 text-blue-500" /> : <Zap className="w-3.5 h-3.5 text-purple-600 dark:text-purple-400" />}
                                                            <span className="hidden xl:inline font-medium text-[11px]">{activeTab === 'ai' ? 'Variable' : 'Function'}</span>
                                                        </Button>
                                                    </div>
                                                </div>
                                            </div>
                                        </div>

                                        <div className="flex flex-col gap-1">
                                            <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}><SortableContext items={filteredVisibleVariables.map(v => String(v.id))} strategy={verticalListSortingStrategy}>{filteredVisibleVariables.map((v, _vi) => (<React.Fragment key={v.id}>
                                                {/* Insert zone ABOVE this card */}
                                                {(() => {
                                                    const prevVar = filteredVisibleVariables[_vi - 1];
                                                    const curPos = v.position ?? _vi;
                                                    const prevPos = prevVar ? (prevVar.position ?? (_vi - 1)) : curPos - 2;
                                                    const insertPos = _vi === 0 ? curPos - 1 : (prevPos + curPos) / 2;
                                                    return (
                                                        <div className="group/insert relative h-2 -my-0.5 flex items-center justify-center z-10 cursor-pointer" onClick={() => handleAddVariableAtPosition(insertPos)}>
                                                            <div className="absolute inset-x-0 top-1/2 -translate-y-1/2 h-0.5 bg-blue-400 dark:bg-blue-500 rounded-full opacity-0 group-hover/insert:opacity-100 transition-opacity" />
                                                            <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-5 h-5 bg-blue-500 dark:bg-blue-400 rounded-full flex items-center justify-center opacity-0 group-hover/insert:opacity-100 transition-opacity shadow-md">
                                                                <Plus className="w-3.5 h-3.5 text-white dark:text-slate-900" />
                                                            </div>
                                                        </div>
                                                    );
                                                })()}
                                                <SortableVariableItem id={String(v.id)}>{({ attributes, listeners, isDragging }: any) => {
                                                    if (v.provider === 'function') {
                                                        return (
                                                            <div className={newVariableId === String(v.id) ? 'animate-subtle-shimmer rounded-xl' : ''}>
                                                                <FunctionCard
                                                                    key={v.id}
                                                                    variable={v}
                                                                    variables={variables}
                                                                    setVariables={setVariables}
                                                                    updateVariable={updateVariable}
                                                                    deleteVariable={deleteVariable}
                                                                    pushHistory={pushHistory}
                                                                    setActiveVariableId={setActiveVariableId}
                                                                    setActiveField={setActiveField}
                                                                    scheduleFunctionPromptPersist={scheduleFunctionPromptPersist}
                                                                    cancelFunctionPromptPersist={cancelFunctionPromptPersist}
                                                                    setIsFunctionGuideOpen={setIsFunctionGuideOpen}
                                                                    generateVariable={generateVariable}
                                                                    systemPrompt={systemPrompt}
                                                                    dragAttributes={attributes}
                                                                    dragListeners={listeners}
                                                                />
                                                            </div>
                                                        );
                                                    }

                                                    return (
                                                        <div key={v.id} className={`bg-white dark:bg-slate-800 rounded-md border border-slate-200 dark:border-slate-700 shadow-sm p-2 hover:shadow-md transition-shadow group/card relative ${newVariableId === String(v.id) ? 'animate-subtle-shimmer' : ''}`}>
                                                            {/* Header: Name + Top Controls */}
                                                            <div className="flex items-center justify-between gap-2 mb-2">
                                                                <div className="flex items-center gap-1.5 w-full sm:w-auto overflow-hidden">
                                                                    <div {...attributes} {...listeners} className="cursor-grab text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-0.5 bg-slate-100 dark:bg-slate-800 rounded shrink-0">
                                                                        <GripVertical className="w-3.5 h-3.5" />
                                                                    </div>
                                                                    <div className="flex items-center text-blue-600 font-mono font-semibold text-xs bg-blue-50/50 dark:bg-blue-900/10 px-1.5 py-0.5 rounded shadow-sm border border-blue-100/30 dark:border-blue-800/30 truncate">
                                                                        <span className="text-slate-400 select-none mr-0.5">{`{{`}</span>
                                                                        <input
                                                                            type="text"
                                                                            value={v.name}
                                                                            onChange={(e) => {
                                                                                const sanitizedVal = e.target.value.replace(/\s+/g, '');
                                                                                setVariables(vars => vars.map(va => va.id === v.id ? { ...va, name: sanitizedVal } : va));
                                                                            }}
                                                                            onBlur={(e) => {
                                                                                const sanitizedVal = e.target.value.replace(/\s+/g, '');
                                                                                updateVariable(v.id, { name: sanitizedVal });
                                                                            }}
                                                                            className="bg-transparent border-none focus:ring-0 p-0 flex-1 min-w-[80px] text-blue-700 dark:text-blue-300 placeholder:text-blue-300 text-xs truncate outline-none cursor-text"
                                                                            placeholder="variable_name"
                                                                        />
                                                                        <span className="text-slate-400 select-none ml-0.5">{`}}`}</span>
                                                                    </div>
                                                                </div>

                                                                {/* Actions: Always visible Generate, Hover-visible Secondary */}
                                                                <div className="flex items-center gap-1 shrink-0">
                                                                    <div className="flex items-center gap-1 opacity-0 group-hover/card:opacity-100 transition-opacity">
                                                                        <button
                                                                            onClick={() => handleAddSubVariable(v.name)}
                                                                            className="relative p-1 text-slate-400 hover:text-blue-500 hover:bg-slate-100 rounded dark:hover:bg-slate-700 transition-colors"
                                                                            title="Create New Subvariable"
                                                                        >
                                                                            <PlusCircle className="w-3.5 h-3.5" />
                                                                        </button>
                                                                        <button
                                                                            onClick={() => setDocumentSelectorVariableId(v.id)}
                                                                            className="relative p-1.5 text-slate-400 hover:text-blue-500 hover:bg-slate-100 rounded dark:hover:bg-slate-700 transition-colors"
                                                                            title="Context Documents"
                                                                        >
                                                                            <FileText className="w-3.5 h-3.5" />
                                                                            {v.document_ids && v.document_ids.length > 0 && (
                                                                                <span className="absolute -top-0.5 -right-0.5 w-1.5 h-1.5 bg-blue-500 rounded-full border border-white dark:border-slate-800"></span>
                                                                            )}
                                                                        </button>
                                                                        <button
                                                                            onClick={() => setConfigVariableId(v.id)}
                                                                            className="p-1 text-slate-400 hover:text-blue-500 hover:bg-slate-100 rounded dark:hover:bg-slate-700 transition-colors"
                                                                            title="Variable Settings"
                                                                        >
                                                                            <Settings className="w-3.5 h-3.5" />
                                                                        </button>
                                                                    </div>

                                                                    <button
                                                                        onClick={() => generateVariable(v, systemPrompt)}
                                                                        disabled={v.isGenerating}
                                                                        className={`p-1 flex items-center justify-center rounded transition-colors ${v.isGenerating ? 'text-blue-400 opacity-50 bg-blue-50/50' : 'bg-green-50 text-green-700 hover:bg-green-100 dark:bg-green-900/20 dark:text-green-400 dark:hover:bg-green-900/40 border border-green-200/50 dark:border-green-800/50'}`}
                                                                        title="Generate"
                                                                    >
                                                                        {v.isGenerating ? (
                                                                            <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                                                                        ) : (
                                                                            <Play className="w-3.5 h-3.5 fill-current" />
                                                                        )}
                                                                    </button>
                                                                </div>
                                                            </div>

                                                            {/* Compact Inputs Grid */}
                                                            <div className="flex flex-col xl:flex-row gap-1 xl:items-center w-full">
                                                                {/* Prompt Input */}
                                                                <div className="relative group/input flex-1 min-w-0">
                                                                    <DebouncedInput
                                                                        value={v.prompt}
                                                                        onFocus={pushHistory}
                                                                        onChange={(newVal: string) => setVariables(vars => vars.map(va => va.id === v.id ? { ...va, prompt: newVal } : va))}
                                                                        onBlur={(e: any) => updateVariable(v.id, { prompt: e.target.value })}
                                                                        onKeyDown={(e: any) => {
                                                                            if (e.key === 'Enter') {
                                                                                generateVariable({ ...v, prompt: e.target.value }, systemPrompt);
                                                                            }
                                                                        }}
                                                                        className="w-full text-[11px] py-1 pl-2 pr-6 rounded border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-900/50 focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500 placeholder:text-slate-400 truncate"
                                                                        placeholder="Prompt"
                                                                    />
                                                                    <button
                                                                        onClick={() => { setActiveVariableId(v.id); setActiveField('prompt'); }}
                                                                        className="absolute right-1 top-1 p-0.5 text-slate-300 hover:text-blue-500 opacity-0 group-hover/input:opacity-100 transition-opacity bg-white dark:bg-slate-800 rounded"
                                                                        title="Expand Prompt"
                                                                    >
                                                                        <ExternalLink className="w-3 h-3" />
                                                                    </button>
                                                                </div>

                                                                {/* Separator icon in horizontal mode */}
                                                                <div className="hidden xl:flex text-slate-300 dark:text-slate-600 shrink-0 px-1">
                                                                    <Play className="w-2.5 h-2.5" />
                                                                </div>

                                                                {/* Result Input */}
                                                                <div className="flex items-center gap-1 flex-1 min-w-0">
                                                                    <HoverTooltip
                                                                        content={v.value}
                                                                        className="relative group/input w-full min-w-0"
                                                                        enableMarkdown={true}
                                                                        sources={Array.isArray(v.contextData) ? v.contextData : []}
                                                                        onCitationClick={(citation) => handleCitationClick(
                                                                            citation.source,
                                                                            citation.page,
                                                                            `prompt-${v.id}`,
                                                                            citation.index || 0,
                                                                            citation.lines
                                                                        )}
                                                                    >
                                                                        <input
                                                                            type="text"
                                                                            value={v.value || ''}
                                                                            readOnly
                                                                            className="w-full text-[11px] py-1 pl-2 pr-6 rounded border border-slate-200 dark:border-slate-700 bg-blue-50/30 dark:bg-blue-900/10 text-slate-700 dark:text-slate-300 placeholder:text-slate-400/70 cursor-default truncate"
                                                                            placeholder="Result"
                                                                        />
                                                                        <button
                                                                            onClick={() => { setActiveVariableId(v.id); setActiveField('value'); }}
                                                                            className="absolute right-1 top-1 p-0.5 text-slate-300 hover:text-blue-500 opacity-0 group-hover/input:opacity-100 transition-opacity bg-blue-50 dark:bg-blue-900/20 rounded"
                                                                            title="Expand Result"
                                                                        >
                                                                            <ExternalLink className="w-3 h-3" />
                                                                        </button>
                                                                    </HoverTooltip>

                                                                    {v.retrievalMeta && (
                                                                        <div className="shrink-0 flex items-center">
                                                                            <RetrievalInfoTooltip
                                                                                retrievalMeta={v.retrievalMeta}
                                                                                message={v.value}
                                                                            />
                                                                        </div>
                                                                    )}
                                                                </div>
                                                            </div>

                                                            {((v as any).thinkingSteps && (v as any).thinkingSteps.length > 0 && v.isThinking) && (
                                                                <div className="mt-2">
                                                                    <ThinkingSteps steps={(v as any).thinkingSteps || []} isThinking={!!(v as any).isThinking} />
                                                                </div>
                                                            )}

                                                            {/* Citations Footer (Conditional) */}
                                                            {/* Footer: Citations and Delete */}
                                                            <div className="flex items-center justify-between mt-2 pt-1 border-t border-slate-100 dark:border-slate-800">
                                                                <div className="flex flex-wrap gap-1">
                                                                    {extractCitations(v.value || '').length > 0 && extractCitations(v.value || '').map((c, i) => {
                                                                        let finalFilename = c.filename || c.sourceId || '';
                                                                        let finalLines = c.lines; // Initialize with text-based lines if available

                                                                        // NEW RESOLUTION LOGIC:
                                                                        // We must resolve the document source primarily by "sourceId" (if numeric, it maps to contextData index).
                                                                        // We should NOT use c.index (citation count 1..N) to map to contextData, because [1] could refer to Doc 10.

                                                                        let contextDoc = null;
                                                                        if (v.contextData && Array.isArray(v.contextData)) {
                                                                            // 1. Try resolving by matching ID against contextData contents
                                                                            // The 'id_doc' usually corresponds to the chunk's id or distinct identifier in the context
                                                                            if (c.sourceId) {
                                                                                contextDoc = v.contextData.find((doc: any) =>
                                                                                    String(doc.id) === String(c.sourceId) ||
                                                                                    String(doc.document_id) === String(c.sourceId) ||
                                                                                    String(doc.index) === String(c.sourceId) // If using index mapping in prompt
                                                                                );
                                                                            }

                                                                            // 2. Fallback: If not found, and sourceId looks like an array index (0-based) < contextData length
                                                                            if (!contextDoc && c.sourceId && /^\d+$/.test(c.sourceId)) {
                                                                                const idx = parseInt(c.sourceId);
                                                                                if (idx >= 0 && idx < v.contextData.length) {
                                                                                    // Check if the prompt actually used indices. This is a heuristic.
                                                                                    // If doc.id exists and is totally different, this might be risky, but better than nothing.
                                                                                    contextDoc = v.contextData[idx];
                                                                                }
                                                                            }

                                                                            // 3. Last fallback: visual index (legacy or implicit ordering)
                                                                            if (!contextDoc && finalFilename === 'Unknown' && c.index && v.contextData[Number(c.index) - 1]) {
                                                                                contextDoc = v.contextData[Number(c.index) - 1];
                                                                            }
                                                                        }

                                                                        // Apply resolved context doc
                                                                        if (contextDoc) {
                                                                            finalFilename = contextDoc.filename || 'Unknown';

                                                                            // Fix missing lines from context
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
                                                                                onClick={() => handleCitationClick(
                                                                                    finalFilename,
                                                                                    c.page || '1',
                                                                                    `prompt-${v.id}`,
                                                                                    Number(c.index),
                                                                                    finalLines,
                                                                                    `footer-${v.id}-${i}`
                                                                                )}
                                                                            />
                                                                        );
                                                                    })}
                                                                </div>

                                                                {v.extracted_from === 'doc' && (
                                                                    <span className="ml-auto mr-2 px-1.5 py-0.5 rounded text-[9px] font-semibold uppercase tracking-wider bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400 border border-blue-200 dark:border-blue-800">
                                                                        Doc
                                                                    </span>
                                                                )}
                                                                {v.extracted_from === 'form' && (
                                                                    <span className="ml-auto mr-2 px-1.5 py-0.5 rounded text-[9px] font-semibold uppercase tracking-wider bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400 border border-green-200 dark:border-green-800">
                                                                        Form
                                                                    </span>
                                                                )}
                                                                <button
                                                                    onClick={() => { if (window.confirm("Delete?")) deleteVariable(v.id) }}
                                                                    className={`p-1 text-slate-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 rounded transition-colors ${!v.extracted_from ? 'ml-auto' : ''}`}
                                                                    title="Delete"
                                                                >
                                                                    <Trash2 className="w-3.5 h-3.5" />
                                                                </button>
                                                            </div>

                                                            {/* Sub-Variables Section */}
                                                            {subVariableMap.map[v.name] && subVariableMap.map[v.name].length > 0 && (
                                                                <div className="mt-3 border-t border-blue-100 dark:border-blue-900/30 pt-2">
                                                                    <div className="flex items-center justify-between w-full mb-1">
                                                                        <button
                                                                            onClick={() => setExpandedSubVars(prev => ({ ...prev, [v.name]: !prev[v.name] }))}
                                                                            className="flex items-center gap-1 text-[10px] font-semibold text-blue-600 dark:text-blue-400 hover:text-blue-800 dark:hover:text-blue-300 transition-colors"
                                                                        >
                                                                            <ChevronDown className={`w-3 h-3 transition-transform ${expandedSubVars[v.name] ? '' : '-rotate-90'}`} />
                                                                            <span>{subVariableMap.map[v.name].length} subvariables</span>
                                                                        </button>
                                                                        <button
                                                                            onClick={(e) => handleAddSubVariable(v.name, e)}
                                                                            className="text-[10px] text-blue-500 hover:text-blue-700 dark:text-blue-400 dark:hover:text-blue-300 flex items-center gap-1 font-medium bg-blue-50/50 hover:bg-blue-100 dark:bg-blue-900/20 px-1.5 py-0.5 rounded transition-colors"
                                                                            title="Add another subvariable"
                                                                        >
                                                                            <PlusCircle className="w-3 h-3" /> New
                                                                        </button>
                                                                    </div>
                                                                    {expandedSubVars[v.name] && (
                                                                        <div className="mt-2 max-h-80 overflow-y-auto space-y-1.5 pr-1 pb-1">
                                                                            {(() => {
                                                                                // Group sub-vars by index or just list them
                                                                                const byIndex: Record<string, { key?: string; value?: string; varId: string; fullName: string; sv: any }[]> = {};
                                                                                const subVarRegex = /^.+?\.\[(\d+)\](?:\.(.+))?$/;
                                                                                const nonArraySubVarRegex = /^.+?\.(.+)$/;
                                                                                for (const sv of subVariableMap.map[v.name]) {
                                                                                    const m = sv.name?.match(subVarRegex);
                                                                                    if (m) {
                                                                                        const idx = m[1];
                                                                                        if (!byIndex[idx]) byIndex[idx] = [];
                                                                                        byIndex[idx].push({ key: m[2] || undefined, value: sv.value, varId: sv.id, fullName: sv.name, sv });
                                                                                    } else {
                                                                                        const nm = sv.name?.match(nonArraySubVarRegex);
                                                                                        if (nm) {
                                                                                            const idx = "group_options";
                                                                                            if (!byIndex[idx]) byIndex[idx] = [];
                                                                                            byIndex[idx].push({ key: nm[1], value: sv.value, varId: sv.id, fullName: sv.name, sv });
                                                                                        }
                                                                                    }
                                                                                }
                                                                                return Object.entries(byIndex).sort((a, b) => {
                                                                                    if (a[0] === "group_options") return 1;
                                                                                    if (b[0] === "group_options") return -1;
                                                                                    return Number(a[0]) - Number(b[0]);
                                                                                }).map(([idx, attrs]) => (
                                                                                    <div key={idx} className="bg-slate-50 dark:bg-slate-900/60 rounded-md border border-slate-100 dark:border-slate-800 p-2 relative">
                                                                                        {idx !== "group_options" && (
                                                                                            <div className="text-[9px] font-semibold text-slate-400 dark:text-slate-500 uppercase tracking-wider mb-1.5 flex items-center gap-1">
                                                                                                <span>[{idx}]</span>
                                                                                            </div>
                                                                                        )}
                                                                                        <div className="grid gap-2">
                                                                                            {attrs.map((attr, ai) => {
                                                                                                const sv = attr.sv;
                                                                                                return (
                                                                                                    <div key={ai} className="flex flex-col gap-1.5 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded p-1.5 group/subvar shadow-sm transition-all hover:border-blue-200 dark:hover:border-blue-800/50 relative">
                                                                                                        <div className="flex items-center justify-between gap-1 w-full">
                                                                                                            <div className="flex items-center text-blue-600 font-mono text-[10px] bg-blue-50/50 dark:bg-blue-900/10 px-1 py-0.5 rounded border border-blue-100/30 dark:border-blue-800/30 flex-1 min-w-0" title={`Click and drag or copy by clicking below`}>
                                                                                                                <span className="text-slate-400 select-none mr-0.5 font-semibold">{`{{`}</span>
                                                                                                                <input
                                                                                                                    type="text"
                                                                                                                    value={sv.name}
                                                                                                                    onChange={(e) => {
                                                                                                                        const val = e.target.value.replace(/\s+/g, '');
                                                                                                                        setVariables(vars => vars.map(va => va.id === sv.id ? { ...va, name: val } : va));
                                                                                                                    }}
                                                                                                                    onBlur={(e) => {
                                                                                                                        const val = e.target.value.replace(/\s+/g, '');
                                                                                                                        updateVariable(sv.id, { name: val });
                                                                                                                    }}
                                                                                                                    className="bg-transparent border-none focus:ring-0 p-0 flex-1 min-w-0 font-semibold text-blue-700 dark:text-blue-400 outline-none truncate"
                                                                                                                    title={`Variable name: ${sv.name}`}
                                                                                                                />
                                                                                                                <span className="text-slate-400 select-none ml-0.5 font-semibold">{`}}`}</span>
                                                                                                            </div>
                                                                                                            <button
                                                                                                                onClick={() => { if (window.confirm("Delete subvariable?")) deleteVariable(sv.id); }}
                                                                                                                className="p-1 text-slate-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 rounded transition-colors"
                                                                                                                title="Delete Subvariable"
                                                                                                            >
                                                                                                                <Trash2 className="w-3.5 h-3.5" />
                                                                                                            </button>
                                                                                                        </div>

                                                                                                        <div className="flex flex-col gap-1 xl:flex-row xl:items-center w-full">
                                                                                                            <div className="relative group/input flex-1 min-w-0">
                                                                                                                <DebouncedInput
                                                                                                                    value={sv.prompt}
                                                                                                                    onFocus={pushHistory}
                                                                                                                    onChange={(newVal: string) => setVariables(vars => vars.map(va => va.id === sv.id ? { ...va, prompt: newVal } : va))}
                                                                                                                    onBlur={(e: any) => updateVariable(sv.id, { prompt: e.target.value })}
                                                                                                                    onKeyDown={(e: any) => {
                                                                                                                        if (e.key === 'Enter') generateVariable({ ...sv, prompt: e.target.value }, systemPrompt);
                                                                                                                    }}
                                                                                                                    className="w-full text-[10px] py-1 pl-2 pr-6 rounded border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-900/50 focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500 placeholder:text-slate-400 truncate"
                                                                                                                    placeholder="Prompt (optional)"
                                                                                                                />
                                                                                                                <button
                                                                                                                    onClick={() => { setActiveVariableId(sv.id); setActiveField('prompt'); }}
                                                                                                                    className="absolute right-1 top-1 p-0.5 text-slate-300 hover:text-blue-500 opacity-0 group-hover/input:opacity-100 transition-opacity bg-white dark:bg-slate-800 rounded"
                                                                                                                    title="Expand Prompt"
                                                                                                                >
                                                                                                                    <ExternalLink className="w-3 h-3" />
                                                                                                                </button>
                                                                                                            </div>

                                                                                                            <div className="hidden xl:flex text-slate-300 dark:text-slate-600 shrink-0 px-0.5">
                                                                                                                <Play className="w-2 h-2" />
                                                                                                            </div>

                                                                                                            <div className="flex items-center gap-1 flex-1 min-w-0">
                                                                                                                <button
                                                                                                                    onClick={() => generateVariable(sv, systemPrompt)}
                                                                                                                    disabled={sv.isGenerating}
                                                                                                                    className={`p-1 flex items-center justify-center rounded transition-colors shrink-0 ${sv.isGenerating ? 'text-blue-400 opacity-50 bg-blue-50/50' : 'bg-green-50 text-green-700 hover:bg-green-100 dark:bg-green-900/20 dark:text-green-400 border border-green-200/50 dark:border-green-800/50'}`}
                                                                                                                    title="Generate Subvariable"
                                                                                                                >
                                                                                                                    {sv.isGenerating ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5 fill-current" />}
                                                                                                                </button>
                                                                                                                <HoverTooltip
                                                                                                                    content={sv.value}
                                                                                                                    className="relative group/input w-full min-w-0"
                                                                                                                    enableMarkdown={true}
                                                                                                                    sources={Array.isArray(sv.contextData) ? sv.contextData : []}
                                                                                                                    onCitationClick={(citation) => handleCitationClick(
                                                                                                                        citation.source,
                                                                                                                        citation.page,
                                                                                                                        `prompt-${sv.id}`,
                                                                                                                        citation.index || 0,
                                                                                                                        citation.lines
                                                                                                                    )}
                                                                                                                >
                                                                                                                    <input
                                                                                                                        type="text"
                                                                                                                        value={sv.value || ''}
                                                                                                                        readOnly
                                                                                                                        className="w-full text-[10px] py-1 pl-2 pr-6 rounded border border-slate-200 dark:border-slate-700 bg-blue-50/30 dark:bg-blue-900/10 text-slate-700 dark:text-slate-300 placeholder:text-slate-400/70 truncate cursor-default"
                                                                                                                        placeholder="Result"
                                                                                                                    />
                                                                                                                    <button
                                                                                                                        onClick={() => { setActiveVariableId(sv.id); setActiveField('value'); }}
                                                                                                                        className="absolute right-1 top-1 p-0.5 text-slate-300 hover:text-blue-500 opacity-0 group-hover/input:opacity-100 transition-opacity bg-blue-50 dark:bg-blue-900/20 rounded"
                                                                                                                        title="Expand Result"
                                                                                                                    >
                                                                                                                        <ExternalLink className="w-3 h-3" />
                                                                                                                    </button>
                                                                                                                </HoverTooltip>
                                                                                                            </div>
                                                                                                        </div>
                                                                                                    </div>
                                                                                                );
                                                                                            })}
                                                                                        </div>
                                                                                    </div>
                                                                                ));
                                                                            })()}
                                                                        </div>
                                                                    )}
                                                                </div>
                                                            )}
                                                        </div>
                                                    );
                                                }}</SortableVariableItem>
                                                {/* Insert zone BELOW last card */}
                                                {_vi === filteredVisibleVariables.length - 1 && (() => {
                                                    const curPos = v.position ?? _vi;
                                                    const insertPos = curPos + 1;
                                                    return (
                                                        <div className="group/insert relative h-2 -mt-0.5 flex items-center justify-center z-10 cursor-pointer" onClick={() => handleAddVariableAtPosition(insertPos)}>
                                                            <div className="absolute inset-x-0 top-1/2 -translate-y-1/2 h-0.5 bg-blue-400 dark:bg-blue-500 rounded-full opacity-0 group-hover/insert:opacity-100 transition-opacity" />
                                                            <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-5 h-5 bg-blue-500 dark:bg-blue-400 rounded-full flex items-center justify-center opacity-0 group-hover/insert:opacity-100 transition-opacity shadow-md">
                                                                <Plus className="w-3.5 h-3.5 text-white dark:text-slate-900" />
                                                            </div>
                                                        </div>
                                                    );
                                                })()}
                                            </React.Fragment>))}
                                            </SortableContext>
                                            </DndContext>
                                        </div>
                                    </div>
                                )}
                            </div>

                            {/* Preview Panel */}
                            <div ref={previewPanelRef} className={`relative w-full flex-1 h-full bg-slate-100 dark:bg-slate-950 flex flex-col border-t lg:border-t-0 border-slate-200 dark:border-slate-700 transition-all duration-300 ease-in-out ${mobileViewTab !== 'preview' ? 'hidden' : 'flex'} ${isPreviewVisible ? (isPreviewExpanded ? 'lg:w-[60%] lg:flex-none lg:border-l lg:flex' : 'lg:w-[50%] lg:flex-none lg:border-l lg:flex') : 'lg:w-0 lg:flex-none lg:border-none lg:opacity-0 lg:overflow-hidden lg:flex'}`}>

                                {integrationType === 'docs' ? (
                                    templateUrl ? (
                                        <div className="w-full h-full flex flex-col bg-slate-100 dark:bg-slate-900">
                                            {/* Browser-like Tabs Header */}
                                            <div className="flex items-end bg-slate-200/50 dark:bg-slate-800/50 pt-2 px-2 gap-1 border-b border-slate-200 dark:border-slate-700">
                                                <button
                                                    onClick={() => setActiveDocTab('template')}
                                                    className={`px-4 py-1.5 min-w-[120px] max-w-[200px] truncate text-xs font-medium rounded-t-lg transition-colors border border-b-0 relative group flex items-center gap-2 ${activeDocTab === 'template'
                                                        ? 'bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 z-10 before:absolute before:bottom-[-1px] before:left-0 before:right-0 before:h-[1px] before:bg-white dark:before:bg-slate-900'
                                                        : 'bg-slate-100/50 dark:bg-slate-800/20 border-transparent text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-slate-700 dark:hover:text-slate-300'
                                                        }`}
                                                >
                                                    <FileText className="w-3.5 h-3.5 opacity-70 shrink-0" />
                                                    <span className="truncate">Template</span>
                                                </button>

                                                {generatedDocUrl && (
                                                    <button
                                                        onClick={() => setActiveDocTab('generated')}
                                                        className={`px-4 py-1.5 min-w-[120px] max-w-[200px] truncate text-xs font-medium rounded-t-lg transition-colors border border-b-0 relative group flex items-center gap-2 ${activeDocTab === 'generated'
                                                            ? 'bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 z-10 before:absolute before:bottom-[-1px] before:left-0 before:right-0 before:h-[1px] before:bg-white dark:before:bg-slate-900'
                                                            : 'bg-slate-100/50 dark:bg-slate-800/20 border-transparent text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-slate-700 dark:hover:text-slate-300'
                                                            }`}
                                                    >
                                                        <FileText className="w-3.5 h-3.5 opacity-70 shrink-0 text-green-500" />
                                                        <span className="truncate">Generated</span>
                                                        <span className="w-1.5 h-1.5 rounded-full bg-green-500 absolute top-1.5 right-1.5"></span>
                                                    </button>
                                                )}

                                                <button
                                                    onClick={() => setDocRefreshKey(prev => prev + 1)}
                                                    className="flex items-center text-xs text-slate-500 hover:text-blue-600 dark:text-slate-400 dark:hover:text-blue-400 bg-white/50 dark:bg-slate-800/50 hover:bg-white dark:hover:bg-slate-800 px-2 py-1 rounded transition-colors border border-slate-200 dark:border-slate-700 shadow-sm ml-2"
                                                    title="Reload Document"
                                                >
                                                    <RefreshCw className="w-3.5 h-3.5" />
                                                </button>

                                                <div className="flex-1 flex justify-end pb-1.5 pr-1">
                                                    <a
                                                        href={activeDocTab === 'template' ? templateUrl : generatedDocUrl}
                                                        target="_blank"
                                                        rel="noopener noreferrer"
                                                        className="flex items-center text-xs text-slate-500 hover:text-blue-600 dark:text-slate-400 dark:hover:text-blue-400 bg-white/50 dark:bg-slate-800/50 hover:bg-white dark:hover:bg-slate-800 px-2 py-1 rounded transition-colors border border-slate-200 dark:border-slate-700 shadow-sm"
                                                    >
                                                        New Tab <ExternalLink className="w-3 h-3 ml-1" />
                                                    </a>
                                                </div>
                                            </div>
                                            <div className="flex-1 bg-white relative">
                                                {/* We render both iframes but hide the inactive one so they don't reload when switching tabs */}
                                                <iframe
                                                    key={`template-${docRefreshKey}`}
                                                    src={templateUrl}
                                                    className={`absolute inset-0 w-full h-full border-none bg-white ${activeDocTab === 'template' ? 'block' : 'hidden'}`}
                                                    title="Template Preview"
                                                />
                                                {generatedDocUrl && (
                                                    <iframe
                                                        key={`generated-${docRefreshKey}`}
                                                        src={generatedDocUrl}
                                                        className={`absolute inset-0 w-full h-full border-none bg-white ${activeDocTab === 'generated' ? 'block' : 'hidden'}`}
                                                        title="Generated Document Preview"
                                                    />
                                                )}
                                            </div>
                                        </div>
                                    ) : (
                                        <div className="flex flex-col items-center justify-center h-full text-center text-slate-400 max-w-xs mx-auto">
                                            <File className="w-16 h-16 mb-4 opacity-30" />
                                            <h3 className="text-lg font-medium text-slate-500 mb-2">No document</h3>
                                            <p className="text-sm">Select and manage a document to preview the preview here.</p>
                                        </div>
                                    )
                                ) : (
                                    selectedFormSchema ? (
                                        <div className="flex flex-col w-full h-full bg-white dark:bg-slate-900 overflow-hidden">
                                            <div className="flex items-end bg-slate-200/50 dark:bg-slate-800/50 pt-2 px-2 gap-1 border-b border-slate-200 dark:border-slate-700">
                                                <button
                                                    className="px-4 py-1.5 min-w-[120px] max-w-[200px] truncate text-xs font-medium rounded-t-lg transition-colors border border-b-0 relative group flex items-center gap-2 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 z-10 before:absolute before:bottom-[-1px] before:left-0 before:right-0 before:h-[1px] before:bg-white dark:before:bg-slate-900"
                                                >
                                                    <FileInput className="w-3.5 h-3.5 opacity-70 shrink-0" />
                                                    <span className="truncate">Form</span>
                                                </button>
                                                <button
                                                    onClick={() => {
                                                        if (selectedFormId) {
                                                            fetchFormSchema(selectedFormId);
                                                            loadFormInstances(selectedFormId);
                                                            fetchFormInstanceData();
                                                        }
                                                    }}
                                                    disabled={!selectedFormId || isLoadingSelectedFormInstance}
                                                    className="flex items-center text-xs text-slate-500 hover:text-blue-600 dark:text-slate-400 dark:hover:text-blue-400 bg-white/50 dark:bg-slate-800/50 hover:bg-white dark:hover:bg-slate-800 px-2 py-1 rounded transition-colors border border-slate-200 dark:border-slate-700 shadow-sm ml-2"
                                                    title="Update Form"
                                                >
                                                    <RefreshCw className={`w-3.5 h-3.5 ${isLoadingSelectedFormInstance ? 'animate-spin' : ''}`} />
                                                </button>
                                                <div className="flex-1 flex justify-end pb-1.5 pr-1">
                                                    {isLoadingSelectedFormInstance ? (
                                                        <span className="text-[10px] bg-slate-200 text-slate-700 px-2 py-0.5 rounded font-semibold dark:bg-slate-700 dark:text-slate-200">Loading instance...</span>
                                                    ) : (
                                                        selectedFormInstanceData && <span className="text-[10px] bg-blue-100 text-blue-700 px-2 py-0.5 rounded font-semibold dark:bg-blue-900 dark:text-blue-300">Instance Loaded</span>
                                                    )}
                                                </div>
                                            </div>
                                            <div className="flex-1 overflow-y-auto w-full">
                                                <div className="p-4 sm:p-6 max-w-3xl mx-auto w-full">
                                                    {isLoadingSelectedFormInstance ? (
                                                        <div className="text-sm text-slate-500 dark:text-slate-400">Loading selected instance data...</div>
                                                    ) : (
                                                        <FormRenderer
                                                            schema={selectedFormSchema}
                                                            initialData={selectedFormInstanceData || {}}
                                                            onSubmit={() => { }}
                                                            readOnly={true}
                                                        />
                                                    )}
                                                </div>
                                            </div>
                                        </div>
                                    ) : (
                                        <div className="flex flex-col items-center justify-center h-full text-center text-slate-400 max-w-xs mx-auto">
                                            <FileInput className="w-16 h-16 mb-4 opacity-30" />
                                            <h3 className="text-lg font-medium text-slate-500 mb-2">No form</h3>
                                            <p className="text-sm">Select a form to view the preview here.</p>
                                        </div>
                                    )
                                )}
                            </div>
                        </div>

                    </div >
                </div >

                {/* Full Document Viewer Modal */}
                {
                    fullViewerOpen && selectedDocumentId && (
                        <div className="fixed inset-0 z-[110] bg-white dark:bg-slate-900">
                            <div className="h-full w-full">
                                <DocumentViewer
                                    documentId={selectedDocumentId}
                                    documentName={viewerDocumentName}
                                    onClose={() => setFullViewerOpen(false)}
                                    initialPage={viewerInitialPage}
                                    highlightLines={viewerHighlightLines}
                                    highlightText={viewerHighlightText}
                                />
                            </div>
                        </div>
                    )
                }


                {/* Modals */}

                {/* Variable Config Modal */}
                <Modal
                    isOpen={!!configVariableId}
                    onClose={() => setConfigVariableId(null)}
                    title="Variable Settings"
                    className="max-w-lg max-h-[90vh] overflow-visible"
                    contentClassName="p-6 overflow-visible"
                >
                    <div className="space-y-4 p-2">
                        {configVariableId && (() => {
                            const v = variables.find(va => va.id === configVariableId);
                            if (!v) return null;
                            return (
                                <div className="space-y-4">
                                    <div>
                                        <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-1">Type / Model LLM</label>
                                        <div className="space-y-2">
                                            {v.provider === 'function' ? (
                                                <button
                                                    onClick={() => updateVariable(v.id, { provider: 'openai', model: '' })}
                                                    className="w-full h-9 flex items-center justify-between px-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/50 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors text-sm"
                                                >
                                                    <span className="flex items-center gap-2"><Code className="w-4 h-4 text-purple-500" /> Function JavaScript (Local)</span>
                                                    <span className="text-xs text-slate-400">Change</span>
                                                </button>
                                            ) : (
                                                <div className="flex items-center gap-2">
                                                    <HierarchicalModelSelector
                                                        className="flex-1"
                                                        value={v.model === 'default' ? '' : `${v.provider}:${v.model}`}
                                                        onChange={(val) => {
                                                            if (val === 'default') {
                                                                updateVariable(v.id, { model: 'default', provider: 'openai' }); // fallback provider
                                                            } else {
                                                                const idx = val.indexOf(':');
                                                                const [provider, model] = [val.slice(0, idx), val.slice(idx + 1)];
                                                                updateVariable(v.id, { provider, model });
                                                            }
                                                        }}
                                                    />
                                                    <button
                                                        onClick={() => updateVariable(v.id, { provider: 'function', model: 'javascript' })}
                                                        className="h-9 px-3 rounded-lg border border-purple-200 dark:border-purple-800 bg-purple-50 dark:bg-purple-900/20 text-purple-700 dark:text-purple-300 hover:bg-purple-100 dark:hover:bg-purple-900/40 transition-colors flex items-center gap-2 text-sm shrink-0"
                                                        title="Switch to Logic Function Javascript"
                                                    >
                                                        <Code className="w-4 h-4" /> JS
                                                    </button>
                                                </div>
                                            )}
                                        </div>
                                    </div>

                                    {v.provider !== 'function' && (
                                        <>
                                            <div>
                                                <div className="flex justify-between items-center mb-1">
                                                    <label className="block text-sm font-medium text-slate-700 dark:text-slate-300">Tokens de contexto ({v.context_tokens || globalContextTokens})</label>
                                                </div>
                                                <input
                                                    type="range"
                                                    min="0"
                                                    max="32000"
                                                    step="1000"
                                                    value={v.context_tokens || globalContextTokens}
                                                    onChange={(e) => updateVariable(v.id, { context_tokens: parseInt(e.target.value) })}
                                                    className="w-full h-2 bg-slate-200 rounded-lg appearance-none cursor-pointer dark:bg-slate-700"
                                                />
                                                <div className="flex justify-between text-xs text-slate-400 mt-1">
                                                    <span>0 (No Context)</span>
                                                    <span>32000 (Max)</span>
                                                </div>
                                            </div>
                                            <div>
                                                <div className="flex items-center gap-1 mb-1">
                                                    <label className="block text-sm font-medium text-slate-700 dark:text-slate-300">Advanced Reasoning</label>
                                                    <HelpTooltip content="Activates structured thinking (Agentic RAG) for more accurate and validated responses." />
                                                </div>
                                                <button
                                                    onClick={() => updateVariable(v.id, { isAgentMode: !v.isAgentMode })}
                                                    className={`w-full h-8 flex items-center justify-center gap-1.5 px-3 rounded-lg border transition-all ${v.isAgentMode
                                                        ? 'border-blue-500 bg-blue-50 dark:border-blue-500/50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400 shadow-sm'
                                                        : 'border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/50 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800'
                                                        }`}
                                                >
                                                    <Brain className={`w-3.5 h-3.5`} />
                                                    <span className="text-xs font-medium">{v.isAgentMode ? 'On' : 'Off'}</span>
                                                </button>
                                            </div>

                                        </>
                                    )}
                                    <div className="pt-2 flex justify-end">
                                        <Button onClick={() => setConfigVariableId(null)}>Done</Button>
                                    </div>
                                </div>
                            );
                        })()}
                    </div>
                </Modal>

                <Modal
                    isOpen={isFunctionGuideOpen}
                    onClose={() => setIsFunctionGuideOpen(false)}
                    title="Function Guide in JavaScript"
                    className="max-w-4xl"
                >
                    <div className="space-y-4 p-4 text-sm text-slate-700 dark:text-slate-300">
                        <div className="bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800/50 rounded-lg p-3">
                            <p className="font-medium">In JS Code mode, use pure JavaScript (without JSX) and always return a value with <code>return</code>.</p>
                            <p className="text-xs mt-1 text-slate-600 dark:text-slate-400">Project variables can be used directly by name within code and also in return with tokens <code>{'{{variable_name}}'}</code>.</p>
                        </div>

                        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                            <div className="border border-slate-200 dark:border-slate-700 rounded-lg p-3 bg-slate-50 dark:bg-slate-900/40">
                                <h4 className="font-semibold text-slate-800 dark:text-slate-200 mb-2">Model IF (Condition)</h4>
                                <pre className="text-xs bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded p-2 overflow-x-auto">{`if (parseFloat(total_value) > 1000) {
  return "APPROVE";
}
return "REVIEW";`}</pre>
                            </div>

                            <div className="border border-slate-200 dark:border-slate-700 rounded-lg p-3 bg-slate-50 dark:bg-slate-900/40">
                                <h4 className="font-semibold text-slate-800 dark:text-slate-200 mb-2">Model SWITCH (Cases)</h4>
                                <pre className="text-xs bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded p-2 overflow-x-auto">{`switch (String(status).toLowerCase()) {
  case "approved":
    return "OK";
  case "pending":
    return "WAITING";
  default:
    return "NO STATUS";
}`}</pre>
                            </div>

                            <div className="border border-slate-200 dark:border-slate-700 rounded-lg p-3 bg-slate-50 dark:bg-slate-900/40">
                                <h4 className="font-semibold text-slate-800 dark:text-slate-200 mb-2">Looping (for / for...of)</h4>
                                <pre className="text-xs bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded p-2 overflow-x-auto">{`const itens = String(lista_valores || "").split(",");
let soma = 0;
for (const item of itens) {
  const n = parseFloat(item.trim());
  if (!Number.isNaN(n)) soma += n;
}
return String(soma);`}</pre>
                            </div>

                            <div className="border border-slate-200 dark:border-slate-700 rounded-lg p-3 bg-slate-50 dark:bg-slate-900/40">
                                <h4 className="font-semibold text-slate-800 dark:text-slate-200 mb-2">While (with safety limit)</h4>
                                <pre className="text-xs bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded p-2 overflow-x-auto">{`let i = 0;
let total = 0;
while (i < 5) {
  total += i;
  i += 1;
}
return String(total);`}</pre>
                            </div>
                        </div>

                        <div className="flex justify-end pt-2 border-t border-slate-200 dark:border-slate-700">
                            <Button onClick={() => setIsFunctionGuideOpen(false)}>Close</Button>
                        </div>
                    </div>
                </Modal>

                {/* Config Modal */}
                <Modal
                    isOpen={isConfigOpen}
                    onClose={() => setIsConfigOpen(false)}
                    title="Group Settings"
                >
                    <div className="space-y-4 p-2 pb-6">
                        {/* Pasta Raiz (Folder selector) - mobile only */}
                        {selectedGroup && (
                            <div className="md:hidden">
                                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">Root Folder (Context)</label>
                                <select
                                    className="w-full text-sm p-2 rounded-lg border border-slate-200 dark:border-slate-600 bg-white dark:bg-slate-800 focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500"
                                    value={selectedGroup.folder_id || ''}
                                    onChange={(e) => updateGroup(selectedGroup.id, { folder_id: e.target.value || null })}
                                >
                                    <option value="">Root Folder (General)</option>
                                    {folders.map(f => <option key={f.value} value={f.value}>{f.label}</option>)}
                                </select>
                            </div>
                        )}

                        {/* Integration: Google Docs / Forms - mobile only */}
                        {selectedGroup && (
                            <div className="md:hidden space-y-3">
                                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300">Integration</label>
                                <div className="flex items-center gap-1.5 bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 p-1 rounded-lg shadow-sm w-full">
                                    <div className="w-[110px] shrink-0">
                                        <select
                                            className="w-full text-xs font-semibold p-1.5 rounded border-transparent bg-transparent focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500 hover:bg-slate-200 dark:hover:bg-slate-800 transition-colors text-slate-700 dark:text-slate-300"
                                            value={integrationType}
                                            onChange={(e) => {
                                                const val = e.target.value as 'docs' | 'forms';
                                                setIntegrationType(val);
                                                if (selectedGroup?.id) {
                                                    localStorage.setItem(`pathrag_group_${selectedGroup.id}_integrationType`, val);
                                                }
                                            }}
                                        >
                                            <option value="docs">Google Docs</option>
                                            <option value="forms">Form</option>
                                        </select>
                                    </div>

                                    <div className="h-6 w-px bg-slate-200 dark:bg-slate-700 shrink-0 mx-1"></div>

                                    <div className="flex-1 flex items-center gap-1 min-w-0 pr-1">
                                        {integrationType === 'docs' && (
                                            <>
                                                <div className="flex items-center px-1 text-slate-400 shrink-0">
                                                    <FileText className="w-4 h-4" />
                                                </div>
                                                <select
                                                    className="flex-1 w-full text-xs p-1.5 rounded border-transparent bg-transparent focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500 hover:bg-slate-200 dark:hover:bg-slate-800 transition-colors truncate"
                                                    value={selectedGroup.template_id || ''}
                                                    onChange={(e) => updateGroup(selectedGroup.id, { template_id: e.target.value })}
                                                >
                                                    <option value="">Docs Template...</option>
                                                    {templates.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
                                                </select>
                                            </>
                                        )}

                                        {integrationType === 'forms' && (
                                            <>
                                                <div className="flex items-center px-1 text-blue-500 shrink-0">
                                                    <FileInput className="w-4 h-4" />
                                                </div>

                                                <div className="flex-1 max-w-[50%]">
                                                    <select
                                                        className="w-full text-xs p-1.5 rounded border-transparent bg-transparent focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500 hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-300 transition-colors truncate"
                                                        value={selectedFormId}
                                                        onChange={(e) => {
                                                            const fId = e.target.value;
                                                            setSelectedFormId(fId);
                                                            setSelectedFormResponseId(null);
                                                            selectedFormInstanceRawDataRef.current = null;
                                                            setSelectedFormInstanceData(null);
                                                            setIsLoadingSelectedFormInstance(false);
                                                            if (selectedGroup?.id) {
                                                                localStorage.setItem(`pathrag_group_${selectedGroup.id}_selectedFormId`, fId);
                                                                localStorage.removeItem(`pathrag_group_${selectedGroup.id}_selectedFormResponseId`);
                                                            }
                                                            loadFormInstances(fId);
                                                        }}
                                                    >
                                                        <option value="">Select...</option>
                                                        {forms.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}
                                                    </select>
                                                </div>

                                                <div className="flex-1 max-w-[50%]">
                                                    <select
                                                        className="w-full text-xs p-1.5 rounded border-transparent bg-transparent focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500 hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-300 transition-colors truncate"
                                                        value={selectedFormResponseId || ''}
                                                        onChange={(e) => {
                                                            const val = e.target.value;
                                                            const resolvedId = val || null;
                                                            setSelectedFormResponseId(resolvedId);
                                                            selectedFormInstanceRawDataRef.current = null;
                                                            setSelectedFormInstanceData(null);
                                                            setIsLoadingSelectedFormInstance(!!resolvedId);
                                                            if (selectedGroup?.id) {
                                                                if (resolvedId) {
                                                                    localStorage.setItem(`pathrag_group_${selectedGroup.id}_selectedFormResponseId`, resolvedId);
                                                                } else {
                                                                    localStorage.removeItem(`pathrag_group_${selectedGroup.id}_selectedFormResponseId`);
                                                                }
                                                            }
                                                        }}
                                                        disabled={!selectedFormId}
                                                    >
                                                        <option value="">None</option>
                                                        {scopedFormInstances.map((fi, idx) => {
                                                            const num = scopedFormInstances.length - idx;
                                                            const selectedForm = forms.find(f => String(f.id) === String(selectedFormId));
                                                            const formName = selectedForm?.name || 'Instance';
                                                            return (
                                                                <option key={fi.id} value={fi.id}>
                                                                    {`${formName} - ${String(num).padStart(4, '0')}`}
                                                                </option>
                                                            );
                                                        })}
                                                    </select>
                                                </div>
                                            </>
                                        )}
                                    </div>
                                </div>

                                {/* Integration Action Buttons */}
                                <div className="flex items-center gap-2">
                                    {integrationType === 'docs' && (
                                        <Button
                                            onClick={handleGenerateDocument}
                                            loading={isSyncing}
                                            disabled={!selectedGroup.template_id}
                                            variant="secondary"
                                            className="px-3 h-8 flex items-center justify-center bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 shadow-sm text-xs"
                                            title="Send Docs Document"
                                        >
                                            <Send className="w-4 h-4 mr-1" /> Send Document
                                        </Button>
                                    )}

                                    {integrationType === 'forms' && selectedFormId && (
                                        <>
                                            <button
                                                onClick={handleImportFromForm}
                                                disabled={!selectedFormId || isImportingForm || isImporting}
                                                className={`p-1.5 flex items-center gap-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 shadow-sm bg-white dark:bg-slate-800 transition-colors ${!selectedFormId || isImportingForm || isImporting ? 'opacity-50 cursor-not-allowed' : 'hover:bg-blue-50 dark:hover:bg-slate-700'}`}
                                                title="Extract from Forms (values only with selected instance)"
                                            >
                                                {isImportingForm || isImporting ? <RefreshCw className="w-4 h-4 text-blue-600 animate-spin" /> : <Download className="w-4 h-4 text-blue-600 dark:text-blue-400" />}
                                                <span>Extract</span>
                                            </button>
                                            <button
                                                onClick={handleExportToForm}
                                                disabled={!selectedFormId || isExportingForm}
                                                className={`p-1.5 flex items-center gap-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 shadow-sm bg-white dark:bg-slate-800 transition-colors ${!selectedFormId ? 'opacity-50 cursor-not-allowed' : 'hover:bg-blue-50 dark:hover:bg-slate-700'}`}
                                                title="Export to Forms"
                                            >
                                                {isExportingForm ? <RefreshCw className="w-4 h-4 text-blue-600 animate-spin" /> : <Upload className="w-4 h-4 text-blue-600 dark:text-blue-400" />}
                                                <span>Export</span>
                                            </button>
                                        </>
                                    )}
                                </div>
                            </div>
                        )}

                        <div className="border-t border-slate-200 dark:border-slate-700 pt-4">
                            <Input label="System Prompt" value={systemPrompt} onChange={(e) => setSystemPrompt(e.target.value)} placeholder="Define global behavior..." />
                        </div>
                        <Input label="Output File Name" value={fileName} onChange={(e) => setFileName(e.target.value)} />

                        <div className="flex flex-col mb-4 w-full">
                            <label className="mb-1 text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">Destination Folder ID (Optional)</label>
                            <div className="flex items-center gap-2">
                                <div className="flex-1">
                                    <Input
                                        value={destinationFolderId}
                                        onChange={(e) => setDestinationFolderId(e.target.value)}
                                        placeholder="Leave blank to use default"
                                    />
                                </div>
                                <Button
                                    variant="secondary"
                                    className="px-3 h-10 border-slate-200 dark:border-slate-600 mb-4"
                                    onClick={() => setIsDrivePickerOpen(true)}
                                    title="Select from Google Drive"
                                >
                                    <img
                                        src="/drive.ico"
                                        alt="Drive"
                                        className="w-4 h-4 opacity-70 group-hover:opacity-100 transition-opacity"
                                    />
                                </Button>
                            </div>
                        </div>

                        <div className="pt-4 border-t border-slate-200 dark:border-slate-700">
                            <label className="flex items-center gap-2 cursor-pointer mb-2">
                                <input
                                    type="checkbox"
                                    checked={autoExtractArrays}
                                    onChange={(e) => setAutoExtractArrays(e.target.checked)}
                                    className="rounded border-slate-200 text-blue-600 shadow-sm focus:border-blue-300 focus:ring focus:ring-blue-200 focus:ring-opacity-50"
                                />
                                <span className="text-sm font-medium text-slate-700 dark:text-slate-300">
                                    Automatic Array Extraction
                                </span>
                            </label>
                            <p className="text-xs text-slate-500 dark:text-slate-400 mb-4 pl-6">
                                If a variable generates a JSON array (e.g. list of items), it will automatically be dismembered into new variables for each index (e.g <code>myvar.[0].name</code>).
                            </p>
                        </div>


                        <div className="pt-4 border-t border-slate-200 dark:border-slate-700">
                            <SectionHeader title="Global Variable Settings" />
                            <div className="space-y-4 mt-2 bg-slate-50 dark:bg-slate-800 p-3 rounded-lg border border-slate-100 dark:border-slate-700">
                                <div>
                                    <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">Model for ALL variables</label>
                                    <HierarchicalModelSelector
                                        className="w-full"
                                        value={globalModel}
                                        onChange={setGlobalModel}
                                    />
                                </div>
                                <div>
                                    <div className="flex justify-between items-center mb-1">
                                        <label className="block text-xs font-medium text-slate-700 dark:text-slate-300">Tokens de Contexto ({globalContextTokens})</label>
                                    </div>
                                    <input
                                        type="range"
                                        min="0"
                                        max="32000"
                                        step="1000"
                                        value={globalContextTokens}
                                        onChange={(e) => setGlobalContextTokens(parseInt(e.target.value))}
                                        className="w-full h-2 bg-slate-200 rounded-lg appearance-none cursor-pointer dark:bg-slate-700"
                                    />
                                </div>
                                <Button
                                    onClick={async () => {
                                        if (!window.confirm("This will overwrite the settings of ALL variables in this group. Continue?")) return;
                                        setIsApplyingGlobal(true);
                                        try {
                                            // Update state locally first for responsiveness
                                            setVariables(vars => {
                                                const [p, m] = globalModel.includes(':') ? [globalModel.slice(0, globalModel.indexOf(':')), globalModel.slice(globalModel.indexOf(':') + 1)] : ['openai', globalModel];
                                                return vars.map(v => ({ ...v, model: m, provider: p, context_tokens: globalContextTokens }));
                                            });

                                            // Update backend in parallel
                                            const [gProvider, gModel] = globalModel.includes(':') ? [globalModel.slice(0, globalModel.indexOf(':')), globalModel.slice(globalModel.indexOf(':') + 1)] : ['openai', globalModel];
                                            await Promise.all(variables.map(v => updateVariable(v.id, { model: gModel, provider: gProvider, context_tokens: globalContextTokens })));
                                            toast.success("Settings applied to all variables!");
                                        } catch (e) {
                                            toast.error("Error applying settings.");
                                        } finally {
                                            setIsApplyingGlobal(false);
                                        }
                                    }}
                                    loading={isApplyingGlobal}
                                    className="w-full text-xs"
                                    variant="secondary"
                                >
                                    Apply to All
                                </Button>
                            </div>
                        </div>

                        <div className="flex justify-end gap-2 mt-4">
                            <Button variant="secondary" onClick={() => setIsConfigOpen(false)}>Cancel</Button>
                            <Button onClick={() => {
                                if (selectedGroup) {
                                    updateGroup(selectedGroup.id, {
                                        output_filename: fileName,
                                        output_folder_id: destinationFolderId,
                                        system_prompt: systemPrompt,
                                        auto_extract_arrays: autoExtractArrays
                                    }).then(() => {
                                        toast.success("Saved!");
                                        setIsConfigOpen(false);
                                    });
                                }
                            }}>Save</Button>
                        </div>
                    </div>
                </Modal>

                {/* Expanded Editor Modal */}
                <Modal isOpen={!!activeVariableId && !!activeField} onClose={() => { setActiveVariableId(null); setActiveField(null); }} title={`Edit ${activeField === 'prompt' ? 'Prompt' : 'Result'}`}>
                    <div className="p-1 h-[60vh] flex flex-col">
                        {activeVariableId && activeField && (() => {
                            const v = variables.find(va => va.id === activeVariableId);
                            if (!v) return null;
                            return (
                                <>
                                    <DebouncedTextArea
                                        className="flex-1 w-full p-4 border border-slate-200 rounded-lg focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 outline-none resize-none font-mono text-sm dark:bg-slate-800 dark:border-slate-600 dark:text-slate-200"
                                        value={activeField === 'value' ? (v?.value || '') : (v?.prompt || '')}
                                        onChange={(val: string) => {
                                            if (!activeField || !v) return;
                                            setVariables(vars => vars.map(va => va.id === v.id ? { ...va, [activeField]: val } : va));
                                        }}
                                    />
                                    <div className="flex justify-end mt-4 gap-2">
                                        <Button variant="secondary" onClick={() => { setActiveVariableId(null); setActiveField(null); }}>Cancel</Button>
                                        <Button onClick={() => {
                                            if (v && activeField) {
                                                const finalVal = activeField === 'value' && typeof v[activeField] === 'string' ? v[activeField].trimEnd() : v[activeField];
                                                updateVariable(v.id, { [activeField]: finalVal });
                                                setVariables(vars => vars.map(va => va.id === v.id ? { ...va, [activeField]: finalVal } : va));
                                            }
                                            setActiveVariableId(null);
                                            setActiveField(null);
                                        }}>Save and Close</Button>
                                    </div>
                                </>
                            )
                        })()}
                    </div>
                </Modal>

                {/* Debug Modal */}
                {
                    debugVariableId && (() => {
                        const v = variables.find(va => va.id === debugVariableId);
                        if (!v || !v.retrievalMeta) return null;
                        return (
                            <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-slate-900/30 p-4">
                                <div className="bg-white dark:bg-slate-900 rounded-xl shadow-2xl w-full max-w-5xl max-h-[92vh] flex flex-col overflow-hidden border border-slate-200 dark:border-slate-700 animate-in zoom-in-95 duration-200">
                                    <div className="flex justify-between items-center p-3 border-b border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800">
                                        <h3 className="font-semibold text-slate-700 dark:text-slate-200 text-sm">
                                            Debug: Prompt Enviado ({v.name})
                                        </h3>
                                        <button onClick={() => setDebugVariableId(null)} className="p-1 hover:bg-slate-200 dark:hover:bg-slate-700 rounded text-slate-500">
                                            <Menu className="w-5 h-5 rotate-45" />
                                        </button>
                                    </div>

                                    {/* Content */}
                                    <div className="flex-1 flex flex-col min-h-0 bg-slate-100 dark:bg-slate-950">
                                        <div className="flex items-center gap-2 px-4 border-b border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 pt-2">
                                            {(['History', 'Context', 'System Prompt'] as const).map(tab => (
                                                <button
                                                    key={tab}
                                                    onClick={() => setDebugActiveTab(tab)}
                                                    className={`px-4 py-2 text-xs uppercase tracking-wider font-semibold rounded-t-lg border-b-2 transition-colors ${
                                                        debugActiveTab === tab
                                                            ? 'border-blue-500 text-blue-600 dark:text-blue-400 bg-slate-100 dark:bg-slate-950'
                                                            : 'border-transparent text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'
                                                    }`}
                                                >
                                                    {tab}
                                                </button>
                                            ))}
                                        </div>
                                        <div className="flex-1 overflow-auto">
                                            {debugActiveTab === 'History' && (
                                                <div className="p-4 h-full">
                                                    <pre className="h-full text-xs font-mono whitespace-pre-wrap break-words text-slate-700 dark:text-slate-300 bg-white dark:bg-slate-900 p-3 rounded-lg border border-slate-200 dark:border-slate-700 overflow-auto">
                                                        {(v.retrievalMeta?.history_messages && v.retrievalMeta.history_messages.length > 0)
                                                            ? JSON.stringify(v.retrievalMeta.history_messages, null, 2)
                                                            : "No history."
                                                        }
                                                    </pre>
                                                </div>
                                            )}

                                            {debugActiveTab === 'Context' && (
                                                <ContextViewer contextStr={v.retrievalMeta?.context || ""} />
                                            )}

                                            {debugActiveTab === 'System Prompt' && (
                                                <div className="p-4 h-full">
                                                    <pre className="h-full text-xs font-mono whitespace-pre-wrap break-words text-slate-700 dark:text-slate-300 bg-white dark:bg-slate-900 p-3 rounded-lg border border-slate-200 dark:border-slate-700 overflow-auto">
                                                        {v.retrievalMeta?.system_prompt 
                                                            ? (v.retrievalMeta.context ? v.retrievalMeta.system_prompt.replace(v.retrievalMeta.context, '\n\n[...CONTEXT INJECTED HERE...]\n\n') : v.retrievalMeta.system_prompt)
                                                            : "No System Prompt provided."}
                                                    </pre>
                                                </div>
                                            )}
                                        </div>
                                    </div>

                                    {/* Footer with Fixed Prompt and Response */}
                                    <div className="border-t border-slate-200 dark:border-slate-700 flex flex-col sm:flex-row bg-slate-50 dark:bg-slate-800 divide-y sm:divide-y-0 sm:divide-x divide-slate-100 dark:divide-slate-700">
                                        {/* Prompt Enviado */}
                                        <div className="flex-1 p-3">
                                            <h4 className="font-semibold text-slate-700 dark:text-slate-200 text-[11px] uppercase tracking-wider mb-2">
                                                ✨ Prompt Enviado (User):
                                            </h4>
                                            <div className="max-h-32 overflow-y-auto p-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded text-xs font-mono text-slate-700 dark:text-slate-300">
                                                {v.retrievalMeta?.user_query || v.retrievalMeta?.userQuery || "Prompt not available."}
                                            </div>
                                        </div>
                                        
                                        {/* LLM response */}
                                        {v.value && (
                                            <div className="flex-1 p-3">
                                                <h4 className="font-semibold text-slate-700 dark:text-slate-200 text-[11px] uppercase tracking-wider mb-2">
                                                    LLM response {v.retrievalMeta?.model && <span className="text-blue-500 font-normal normal-case">({v.retrievalMeta.model})</span>}:
                                                </h4>
                                                <div className="max-h-32 overflow-y-auto p-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded text-xs font-mono text-slate-700 dark:text-slate-300">
                                                    {v.value}
                                                </div>
                                            </div>
                                        )}
                                    </div>
                                </div>
                            </div>
                        );
                    })()
                }

                {/* Export Preview Modal */}
                <Modal
                    isOpen={exportPreviewOpen}
                    onClose={() => setExportPreviewOpen(false)}
                    title={integrationType === 'docs' ? "Confirm Send to Document" : "Confirm Upload to Form"}
                    className="max-w-3xl"
                >
                    <div className="space-y-4 p-4">
                        <div className="bg-yellow-50 dark:bg-yellow-900/30 border border-yellow-200 dark:border-yellow-700/50 p-3 rounded-lg flex items-start gap-3 text-sm text-yellow-800 dark:text-yellow-200">
                            <Send className="w-5 h-5 shrink-0 mt-0.5" />
                            <div>
                                <p className="font-semibold mb-1">Warning: The values below will be sent to the {integrationType === 'docs' ? 'Document' : 'form'}.</p>
                                <p>This will replace the {integrationType === 'docs' ? 'tags in document' : 'Current responses in selected instance'} for the corresponding fields.</p>
                            </div>
                        </div>

                        <div className="border border-slate-200 dark:border-slate-700 rounded-lg overflow-hidden">
                            <div className="max-h-[50vh] overflow-y-auto">
                                <table className="w-full text-sm text-left">
                                    <thead className="bg-slate-50 dark:bg-slate-800/50 text-slate-600 dark:text-slate-300 sticky top-0 border-b border-slate-200 dark:border-slate-700">
                                        <tr>
                                            <th className="px-4 py-3 font-semibold w-1/4">Field</th>
                                            <th className="px-4 py-3 font-semibold w-1/4">Current Value</th>
                                            <th className="px-4 py-3 font-semibold w-2/4">New Value (AI)</th>
                                        </tr>
                                    </thead>
                                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                                        {exportPreviewData.map((item, idx) => (
                                            <tr key={idx} className="hover:bg-slate-50 dark:hover:bg-slate-800/20">
                                                <td className="px-4 py-3 align-top font-medium text-slate-700 dark:text-slate-300">
                                                    {item.label}
                                                    <div className="text-[10px] text-slate-400 font-mono mt-0.5">{item.key}</div>
                                                </td>
                                                <td className="px-4 py-3 align-top text-slate-500 dark:text-slate-400">
                                                    <div className="max-h-24 overflow-y-auto w-full text-xs bg-slate-50 dark:bg-slate-800/50 p-1.5 rounded border border-slate-100 dark:border-slate-800">
                                                        {item.oldValue}
                                                    </div>
                                                </td>
                                                <td className="px-4 py-3 align-top text-green-600 dark:text-green-400">
                                                    <div className="max-h-24 overflow-y-auto w-full text-xs font-medium bg-green-50 dark:bg-green-900/10 p-1.5 rounded border border-green-100 dark:border-green-900/30">
                                                        {item.newValue}
                                                    </div>
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        </div>

                        <div className="flex justify-end gap-3 pt-4 border-t border-slate-100 dark:border-slate-800">
                            <Button
                                variant="secondary"
                                onClick={() => setExportPreviewOpen(false)}
                                disabled={integrationType === 'docs' ? isSyncing : isExportingForm}
                            >
                                Cancel
                            </Button>
                            <Button
                                onClick={integrationType === 'docs' ? confirmGenerateDocument : confirmExportToForm}
                                loading={integrationType === 'docs' ? isSyncing : isExportingForm}
                                className="bg-blue-600 hover:bg-blue-700 text-white"
                            >
                                Confirm and Send
                            </Button>
                        </div>
                    </div>
                </Modal>

                {/* New Instance Name Modal */}
                {newInstanceModalOpen && (
                    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/30">
                        <div className="bg-white dark:bg-slate-800 rounded-2xl shadow-xl w-full max-w-sm overflow-hidden border border-slate-200 dark:border-slate-700">
                            <div className="p-5 space-y-4">
                                <h3 className="font-semibold text-slate-800 dark:text-slate-200 text-base">
                                    New Instance
                                </h3>
                                <p className="text-sm text-slate-500 dark:text-slate-400">
                                    Choose a name to identify this instance in the form.
                                </p>
                                <div>
                                    <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1.5">Name of the Office</label>
                                    <input
                                        type="text"
                                        value={newInstanceName}
                                        onChange={(e) => setNewInstanceName(e.target.value)}
                                        onKeyDown={(e) => { if (e.key === 'Enter') confirmCreateNewInstance(); }}
                                        autoFocus
                                        className="w-full bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-700 rounded-lg px-3 py-2.5 text-sm font-medium focus:ring-2 focus:ring-blue-500/20 outline-none transition-all"
                                    />
                                </div>
                            </div>
                            <div className="p-4 border-t border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50 flex justify-end gap-2">
                                <Button
                                    variant="secondary"
                                    onClick={() => { setNewInstanceModalOpen(false); setPendingExportData(null); }}
                                >
                                    Cancel
                                </Button>
                                <Button
                                    onClick={confirmCreateNewInstance}
                                    className="bg-blue-600 hover:bg-blue-700 text-white"
                                >
                                    Create Instance
                                </Button>
                            </div>
                        </div>
                    </div>
                )}

                {/* Google Drive Folder Picker */}
                <GoogleDrivePicker
                    isOpen={isDrivePickerOpen}
                    onClose={() => setIsDrivePickerOpen(false)}
                    onSelect={(items) => {
                        if (items.length > 0) {
                            setDestinationFolderId(items[0].id);
                        }
                    }}
                    mode="folder"
                />

                {/* Google Drive Template Picker */}
                <GoogleDrivePicker
                    isOpen={isTemplatePickerOpen}
                    onClose={() => setIsTemplatePickerOpen(false)}
                    onSelect={async (items) => {
                        if (items.length > 0 && selectedGroup) {
                            const newTemplateId = items[0].id;
                            try {
                                const res = await promptAPI.createTemplate({
                                    name: items[0].name,
                                    template_id: newTemplateId
                                });
                                await loadInitialData();
                                // the prompt context might reload templates or we optimistically update the group
                                updateGroup(selectedGroup.id, { template_id: res.data.id });
                            } catch (e) {
                                console.error('Error saving new template:', e);
                                toast.error('Error saving template');
                            }
                        }
                    }}
                    mode="file"
                />

                {/* Document Selector Modal */}
                <Modal
                    isOpen={!!documentSelectorVariableId}
                    onClose={() => setDocumentSelectorVariableId(null)}
                    title="Context Documents"
                    className="max-w-md w-full"
                    contentClassName="p-4"
                >
                    {(() => {
                        const targetVar = variables.find(v => v.id === documentSelectorVariableId);
                        if (!targetVar) return null;

                        const selectedCount = targetVar.document_ids?.length || 0;
                        const totalCount = availableDocuments.length;
                        const allSelected = availableDocuments.length > 0 && selectedCount === totalCount;

                        const handleToggleAll = () => {
                            if (allSelected) {
                                updateVariable(targetVar.id, { document_ids: [] });
                            } else {
                                updateVariable(targetVar.id, { document_ids: availableDocuments.map(d => String(d.id)) });
                            }
                        };

                        const handleClearAll = () => {
                            updateVariable(targetVar.id, { document_ids: [] });
                        };

                        return (
                            <div className="flex flex-col gap-3 h-full max-h-[70vh]">
                                <div className="flex items-center justify-between">
                                    <div className="text-xs text-slate-500 dark:text-slate-400">
                                        Filter which documents the AI will use.
                                        Leaving it empty uses them all.
                                    </div>
                                    <span className="text-xs font-semibold bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300 px-2 py-0.5 rounded-full">
                                        {selectedCount} / {totalCount}
                                    </span>
                                </div>

                                <div className="flex items-center gap-2 mb-1 border-b border-slate-100 dark:border-slate-800 pb-2">
                                    <Button
                                        variant="secondary"
                                        onClick={handleToggleAll}
                                        className="text-[10px] h-6 px-2"
                                        disabled={totalCount === 0}
                                    >
                                        <Check className="w-3 h-3 mr-1" />
                                        Select All
                                    </Button>
                                    <Button
                                        variant="secondary"
                                        onClick={handleClearAll}
                                        className="text-[10px] h-6 px-2 text-red-600 hover:text-red-700 hover:bg-red-50 dark:hover:bg-red-900/20 border-transparent bg-transparent shadow-none"
                                        disabled={selectedCount === 0}
                                    >
                                        Clear
                                    </Button>
                                </div>

                                <div className="flex-1 overflow-y-auto min-h-[200px] border border-slate-200 dark:border-slate-700 rounded-lg p-2 bg-slate-50/50 dark:bg-slate-900/30">
                                    {availableDocuments.length === 0 ? (
                                        <div className="flex flex-col items-center justify-center h-full text-slate-400 gap-2">
                                            <FileText className="w-8 h-8 opacity-20" />
                                            <span className="text-sm">No document available</span>
                                        </div>
                                    ) : (
                                        <div className="space-y-1">
                                            {availableDocuments.map(doc => {
                                                const docIdStr = String(doc.id);
                                                const isSelected = targetVar.document_ids?.includes(docIdStr) || false;

                                                return (
                                                    <label
                                                        key={docIdStr}
                                                        className={`flex items-center gap-3 p-2 rounded-lg cursor-pointer transition-colors border ${isSelected
                                                            ? 'bg-blue-50/50 border-blue-200 dark:bg-blue-900/20 dark:border-blue-800/50'
                                                            : 'bg-white border-transparent hover:bg-slate-100 dark:bg-slate-800 dark:hover:bg-slate-700/50'
                                                            }`}
                                                    >
                                                        <div className="flex items-center justify-center w-5 shrink-0">
                                                            <input
                                                                type="checkbox"
                                                                checked={isSelected}
                                                                onChange={(e) => {
                                                                    const currentIds = (targetVar.document_ids || []).map(String);
                                                                    if (e.target.checked) {
                                                                        updateVariable(targetVar.id, { document_ids: [...currentIds, docIdStr] });
                                                                    } else {
                                                                        updateVariable(targetVar.id, { document_ids: currentIds.filter(id => id !== docIdStr) });
                                                                    }
                                                                }}
                                                                className="w-4 h-4 rounded border-slate-200 text-blue-600 focus:ring-accent-500/20 focus:border-accent-500 dark:border-slate-600 dark:bg-slate-700 dark:checked:bg-blue-500 cursor-pointer"
                                                            />
                                                        </div>
                                                        <div className="flex items-center gap-2 flex-1 min-w-0">
                                                            <FileText className={`w-4 h-4 shrink-0 px-0.5 ${isSelected ? 'text-blue-500' : 'text-slate-400 dark:text-slate-500'}`} />
                                                            <span className={`text-sm truncate select-none ${isSelected ? 'font-medium text-blue-900 dark:text-blue-100' : 'text-slate-700 dark:text-slate-300'}`} title={doc.filename}>
                                                                {doc.filename}
                                                            </span>
                                                        </div>
                                                    </label>
                                                );
                                            })}
                                        </div>
                                    )}
                                </div>
                            </div>
                        );
                    })()}
                </Modal>

                <Modal
                    isOpen={extractModalOpen}
                    onClose={() => setExtractModalOpen(false)}
                    title="Extract Variables"
                >
                    <div className="space-y-4">
                        <p className="text-sm text-slate-600 dark:text-slate-400">
                            How do you want to import the extracted variables?
                        </p>

                        <div className="flex flex-col gap-3">
                            <button
                                onClick={() => confirmExtract(true)}
                                className="flex flex-col items-start p-4 border border-red-200 dark:border-red-900/50 bg-red-50/50 dark:bg-red-900/10 hover:bg-red-50 dark:hover:bg-red-900/30 rounded-lg transition-colors text-left"
                            >
                                <span className="font-medium text-red-700 dark:text-red-400">Rewrite (Replace All)</span>
                                <span className="text-xs text-red-600/70 dark:text-red-400/70 mt-1">
                                    Deletes ALL current AI variables and extracts only the new ones.
                                </span>
                            </button>

                            <button
                                onClick={() => confirmExtract(false)}
                                className="flex flex-col items-start p-4 border border-blue-200 dark:border-blue-900/50 bg-blue-50/50 dark:bg-blue-900/10 hover:bg-blue-50 dark:hover:bg-blue-900/30 rounded-lg transition-colors text-left"
                            >
                                <span className="font-medium text-blue-700 dark:text-blue-400">Include (Merge)</span>
                                <span className="text-xs text-blue-600/70 dark:text-blue-400/70 mt-1">
                                    Keeps the current variables (with their values) and adds only the new variables found.
                                </span>
                            </button>
                        </div>
                    </div>
                </Modal>

                {/* Extraction Result Modal */}
                <Modal
                    isOpen={extractionResultModalOpen}
                    onClose={() => setExtractionResultModalOpen(false)}
                    title="Extraction Summary"
                >
                    <div className="space-y-4 max-h-[70vh] overflow-y-auto">
                        {extractionResult.newVars.length === 0 && extractionResult.mergedVars.length === 0 && (
                            <p className="text-sm text-slate-500">No variable tag was found in this extraction.</p>
                        )}

                        {(() => {
                            // Build hierarchical tree from flat variable names
                            const buildHierarchy = (vars: string[]) => {
                                const roots: string[] = [];
                                const childrenMap: Record<string, string[]> = {};
                                const varSet = new Set(vars);

                                for (const v of vars) {
                                    const dotIdx = v.indexOf('.');
                                    if (dotIdx !== -1) {
                                        const parent = v.substring(0, dotIdx);
                                        if (!childrenMap[parent]) childrenMap[parent] = [];
                                        childrenMap[parent].push(v);
                                        // Only add parent to roots if it's in the list and not already added
                                        if (varSet.has(parent) && !roots.includes(parent)) {
                                            roots.push(parent);
                                        }
                                    } else {
                                        if (!roots.includes(v)) roots.push(v);
                                    }
                                }
                                // Add orphan parents (sub-vars whose parent is not in the list)
                                for (const parent of Object.keys(childrenMap)) {
                                    if (!roots.includes(parent)) roots.push(parent);
                                }
                                return { roots, childrenMap };
                            };

                            const renderVarList = (vars: string[], color: 'green' | 'blue') => {
                                const { roots, childrenMap } = buildHierarchy(vars);
                                const dotColor = color === 'green' ? 'bg-green-500' : 'bg-blue-500';
                                const subDotColor = color === 'green' ? 'bg-green-300 dark:bg-green-600' : 'bg-blue-300 dark:bg-blue-600';
                                const borderColor = color === 'green' ? 'border-green-200 dark:border-green-700/50' : 'border-blue-200 dark:border-blue-700/50';
                                const subBorderColor = color === 'green' ? 'border-green-100 dark:border-green-800/40' : 'border-blue-100 dark:border-blue-800/40';

                                return (
                                    <ul className="flex flex-col gap-2">
                                        {roots.map(root => {
                                            const children = childrenMap[root] || [];
                                            const isInList = vars.includes(root);
                                            return (
                                                <li key={root} className="flex flex-col gap-1.5">
                                                    {isInList && (
                                                        <div className="flex items-center text-sm">
                                                            <span className={`w-1.5 h-1.5 rounded-full ${dotColor} mr-2 shrink-0`}></span>
                                                            <span className={`font-mono text-slate-800 dark:text-slate-200 px-2 py-1 rounded bg-white dark:bg-slate-800 border ${borderColor} w-full shadow-sm`}>
                                                                {root}
                                                            </span>
                                                        </div>
                                                    )}
                                                    {!isInList && (
                                                        <div className="flex items-center text-sm">
                                                            <span className={`w-1.5 h-1.5 rounded-full ${dotColor} mr-2 shrink-0 opacity-40`}></span>
                                                            <span className="font-mono text-slate-500 dark:text-slate-400 px-2 py-1 text-xs italic">
                                                                {root}
                                                            </span>
                                                        </div>
                                                    )}
                                                    {children.length > 0 && (
                                                        <ul className="flex flex-col gap-1 ml-5 pl-3 border-l-2 border-slate-200 dark:border-slate-700">
                                                            {children.map(child => (
                                                                <li key={child} className="flex items-center text-xs">
                                                                    <span className={`w-1 h-1 rounded-full ${subDotColor} mr-2 shrink-0`}></span>
                                                                    <span className={`font-mono text-slate-600 dark:text-slate-300 px-2 py-0.5 rounded bg-white/80 dark:bg-slate-800/60 border ${subBorderColor} w-full shadow-sm`}>
                                                                        {child.substring(root.length + 1)}
                                                                    </span>
                                                                </li>
                                                            ))}
                                                        </ul>
                                                    )}
                                                </li>
                                            );
                                        })}
                                    </ul>
                                );
                            };

                            return (
                                <>
                                    {extractionResult.newVars.length > 0 && (
                                        <div className="bg-green-50/50 dark:bg-green-900/10 border border-green-200 dark:border-green-800/50 rounded-lg p-4">
                                            <h3 className="text-sm font-semibold text-green-800 dark:text-green-400 flex items-center mb-3">
                                                <PlusCircle className="w-4 h-4 mr-2" />
                                                New Variables ({extractionResult.newVars.length})
                                            </h3>
                                            {renderVarList(extractionResult.newVars, 'green')}
                                        </div>
                                    )}

                                    {extractionResult.mergedVars.length > 0 && (
                                        <div className="bg-blue-50/50 dark:bg-blue-900/10 border border-blue-200 dark:border-blue-800/50 rounded-lg p-4">
                                            <h3 className="text-sm font-semibold text-blue-800 dark:text-blue-400 flex items-center mb-2">
                                                <RefreshCw className="w-4 h-4 mr-2" />
                                                Mapped Variables / Merge ({extractionResult.mergedVars.length})
                                            </h3>
                                            <p className="text-xs text-blue-600/80 dark:text-blue-400/80 mb-3 px-1">
                                                These variables already existed in the project and were not overwritten (maintained their prompts and data).
                                            </p>
                                            {renderVarList(extractionResult.mergedVars, 'blue')}
                                        </div>
                                    )}
                                </>
                            );
                        })()}
                    </div>
                </Modal>

                {/* Citation Viewer Modal REPLACED by Side Panel */}
            </div >
        </div >
    );
};

export default PromptDesignPage;
