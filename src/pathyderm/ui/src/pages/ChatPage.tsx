import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import { saveThreadUUID, getThreadUUID, clearThreadUUID } from '../utils/threadStorage';
import { useParams, useNavigate } from 'react-router-dom';
import SessionTurn from '../components/chat/SessionTurn';
import { ThinkingStep } from '../components/chat/ThinkingSteps';
import ChatInput from '../components/chat/ChatInput';
import { useChat } from '../context/ChatContext';
import { chatAPI, folderAPI, documentAPI, userAPI } from '../services/api';
import streamManager, { StreamMessage } from '../services/streamManager';
import { toast } from 'sonner';
import { isAxiosError } from 'axios';

import Sidebar from '../components/chat/Sidebar';
import { Loader2, Folder, Menu, ChevronDown, Check, Settings, Copy } from 'lucide-react';
import { getCitationRegex } from '../utils/citationConstants';
import { extractCitationSnippet, getSourceDocumentId, getSourceIdentifiers, resolveSourceByCitation } from '../utils/citationUtils';
import DocumentViewer from '../components/documents/DocumentViewer';
import CitationSidebar from '../components/common/CitationSidebar';
import SettingsModal from '../components/settings/SettingsModal';
import { pdfjs } from 'react-pdf';
import 'react-pdf/dist/Page/AnnotationLayer.css';
import 'react-pdf/dist/Page/TextLayer.css';
import AgentTraceSidebar from '../components/chat/AgentTraceSidebar';

// ... (PDF worker config)
pdfjs.GlobalWorkerOptions.workerSrc = `https://unpkg.com/pdfjs-dist@5.4.296/build/pdf.worker.min.mjs`;

// Helper to group messages into turns
const groupMessagesToTurns = (messages: any[]): any[] => {
  const turns: any[] = [];
  let currentTurn: any = null;

  messages.forEach(msg => {
    if (msg.isUser) {
      if (currentTurn) turns.push(currentTurn);
      currentTurn = {
        id: msg.id,
        userMessage: msg.content,
        parts: [],
        isThinking: false,
        modelName: null,
        chatId: msg.chatId,
        sources: msg.sources || [],
        retrievalMeta: msg.retrievalMeta || null,
        isAgentMode: false,
        rawThinkingSteps: []
      };
    } else {
      if (!currentTurn) {
        // Orphan assistant message (e.g. welcome message), treat as response to empty prompt or previous
        // For now, create a dummy turn
        currentTurn = {
          id: msg.id,
          userMessage: "",
          parts: [],
          isThinking: false,
          modelName: msg.modelName,
          chatId: msg.chatId,
          sources: msg.sources || [],
          retrievalMeta: msg.retrievalMeta || null,
          isAgentMode: false,
          rawThinkingSteps: []
        };
      }

      // Detect Agent Mode
      if (msg.retrievalMeta?.mode === 'agent_runtime') {
        currentTurn.isAgentMode = true;
      }

      // Merge metadata
      if (msg.modelName) currentTurn.modelName = msg.modelName;
      if (msg.isThinking) currentTurn.isThinking = true;
      if (msg.sources && msg.sources.length > 0) {
        currentTurn.sources = msg.sources;
      } else if (msg.retrievalMeta?.citations && msg.retrievalMeta.citations.length > 0) {
        currentTurn.sources = msg.retrievalMeta.citations;
      }

      if (msg.retrievalMeta) {
        currentTurn.retrievalMeta = msg.retrievalMeta;
      }

      if (msg.chatId) currentTurn.chatId = msg.chatId; // ALWAYS capture the assistant's ID for Citations!

      // Convert Thinking Steps to Parts
      if (msg.thinkingSteps) {
        currentTurn.rawThinkingSteps = msg.thinkingSteps;

        // Secondary check for Agent Mode
        if (msg.thinkingSteps.some((s: any) => {
          const t = (s.tool || "").toLowerCase();
          return t && !t.includes('thinking') && !t.includes('reasoning');
        })) {
          currentTurn.isAgentMode = true;
        }

        msg.thinkingSteps.forEach((step: ThinkingStep) => {
          // Detect type
          let type: 'tool' | 'reasoning' = 'tool';
          const titleStr = (step.title || "").toLowerCase();
          const toolStr = (step.tool || "").toLowerCase();

          if (
            step.type === 'reasoning'
            || titleStr.includes('thinking')
            || titleStr.includes('reasoning')
            || toolStr.includes('thinking')
            || toolStr.includes('reasoning')
          ) {
            type = 'reasoning';
          }

          // Parse content/args
          const anyStep = step as any;
          let content = "";
          let toolArgs = step.input || {}; // Use raw input if available
          let toolOutput = typeof step.output === 'string' ? step.output : JSON.stringify(step.output, null, 2); // Use raw output if available
          let toolName = step.tool || step.title || 'Unknown Tool'; // Prefer canonical tool name

          if (anyStep.content) {
            content = anyStep.content;
          }

          // Use items for fallback text content or specific visualizations not covered by structured data
          if (step.items && step.items.length > 0) {
            const itemsText = step.items.join("\n");
            content = content ? `${content}\n${itemsText}` : itemsText;

            // Fallback heuristic only if structured data is missing
            if (!toolOutput && !step.output) {
              const outputMatch = content.match(/(?:result|resultado): ([\s\S]*)/i);
              if (outputMatch) toolOutput = outputMatch[1];
            }
          }

          const toolStatus = step.status === 'in_progress'
            ? 'running'
            : step.status === 'completed'
              ? 'completed'
              : step.status === 'error'
                ? 'error'
                : 'completed';

          currentTurn.parts.push({
            id: step.id,
            type,
            content, // For reasoning
            toolName,
            toolArgs,
            toolOutput,
            toolStatus
          });
        });
      }

      // Convert Content to Text Part
      if (msg.content) {
        currentTurn.parts.push({
          id: `text-${msg.id}`,
          type: 'text',
          content: msg.content
        });
      }
    }
  });

  if (currentTurn) turns.push(currentTurn);
  return turns;
};

const ChatPage: React.FC = () => {
  const { threadId } = useParams();
  const navigate = useNavigate();
  const { refreshThreads, createThread, updateThread } = useChat();
  const [currentThreadId, setCurrentThreadId] = useState<string | null>(threadId || null);
  const [messages, setMessages] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [isConfigOpen, setIsConfigOpen] = useState(false);

  // Search Settings
  const [selectedProvider, setSelectedProviderRaw] = useState(() => {
    return localStorage.getItem('pathrag_last_selected_chat_model') || 'default';
  });
  const setSelectedProvider = React.useCallback((val: string) => {
    setSelectedProviderRaw(val);
    if (currentThreadId) {
      localStorage.setItem(`pathrag_chat_${currentThreadId}_provider`, val);
    }
  }, [currentThreadId]);

  const [settingsLoaded, setSettingsLoaded] = useState(false);

  useEffect(() => {
    if (!settingsLoaded || selectedProvider === 'default') return;
    localStorage.setItem('pathrag_last_selected_chat_model', selectedProvider);
  }, [selectedProvider, settingsLoaded]);

  const [historyLimit, setHistoryLimit] = useState(5);
  const [contextTokens, setContextTokensRaw] = useState(12000);
  const defaultContextTokensRef = React.useRef<number>(12000);

  // Wrapper that persists per-chat token override to localStorage
  const setContextTokens = React.useCallback((val: number) => {
    setContextTokensRaw(val);
    if (currentThreadId && typeof val === 'number' && !isNaN(val)) {
      localStorage.setItem(`pathrag_chat_${currentThreadId}_context_tokens`, val.toString());
    }
  }, [currentThreadId]);

  // Folders
  const [folders, setFolders] = useState<any[]>([]);
  const [selectedFolderId, setSelectedFolderId] = useState<string | null>(null);

  // Agent Settings
  const [systemPrompt, setSystemPrompt] = useState('');
  
  const [agentMode, setAgentModeRaw] = useState(false);
  const setAgentMode = React.useCallback((val: boolean) => {
    setAgentModeRaw(val);
    if (currentThreadId) {
      localStorage.setItem(`pathrag_chat_${currentThreadId}_agent`, val.toString());
    }
  }, [currentThreadId]);

  const [vcdMode, setVcdModeRaw] = useState(false);
  const setVcdMode = React.useCallback((val: boolean) => {
    setVcdModeRaw(val);
    if (currentThreadId) {
      localStorage.setItem(`pathrag_chat_${currentThreadId}_vcd`, val.toString());
    }
  }, [currentThreadId]);

  const [longContext, setLongContextRaw] = useState(false);
  const setLongContext = React.useCallback((val: boolean) => {
    setLongContextRaw(val);
    if (currentThreadId) {
      localStorage.setItem(`pathrag_chat_${currentThreadId}_long_context`, val.toString());
    }
  }, [currentThreadId]);

  const [graphMode, setGraphModeRaw] = useState(true);
  const setGraphMode = React.useCallback((val: boolean) => {
    setGraphModeRaw(val);
    if (currentThreadId) {
      localStorage.setItem(`pathrag_chat_${currentThreadId}_graph`, val.toString());
    }
  }, [currentThreadId]);

  // Document Filtering
  const [selectedDocumentIds, setSelectedDocumentIdsRaw] = useState<string[]>([]);
  const setSelectedDocumentIds = React.useCallback((val: string[] | ((prev: string[]) => string[])) => {
    setSelectedDocumentIdsRaw((prev) => {
      const newVal = typeof val === 'function' ? val(prev) : val;
      if (currentThreadId) {
        localStorage.setItem(`pathrag_chat_${currentThreadId}_docs`, JSON.stringify(newVal));
      }
      return newVal;
    });
  }, [currentThreadId]);

  const [availableDocuments, setAvailableDocuments] = useState<{ id: string, filename: string }[]>([]);

  useEffect(() => {
    const fetchAvailableDocs = async () => {
      try {
        const res = await documentAPI.getDocuments(selectedFolderId || null);
        const docs = res.data.documents || [];
        setAvailableDocuments(docs);
        // Only keep selected documents that are still available in the new folder
        setSelectedDocumentIds(prev => {
          if (prev.length === 0 && docs.length > 0) {
            return docs.map((doc: any) => String(doc.id));
          }
          return prev.filter(id => docs.find((doc: any) => String(doc.id) === id));
        });
      } catch (e) {
        console.error("Error fetching documents:", e);
      }
    };
    fetchAvailableDocs();
  }, [selectedFolderId]);

  // Citation Side Panel State
  const [citationModal, setCitationModal] = useState<{
    open: boolean;
    filename: string;
    page: string | number | (string | number)[];
    chatId: string | null;
    citationIndex: number | string | null;
    activeSourceIndex: number | null;
    chunkContent: string;
    loadingChunk: boolean;
    documentId: string | null;
    viewMode: 'text' | 'pdf' | 'graph' | 'sources';
    pdfBlobUrl: string | null;
    lines?: string; // Add lines to state
    instanceId: string | null;
    chatQuery: string | null;
    folderId: string | null;
    retrievalMeta?: any;
    // Answer Snippet around [N] clicked. Used by CitationSidebar
    // as a highlight fallback when `lines` is undefined.
    citedSnippet?: string;
  }>({
    open: false,
    filename: '',
    page: '',
    chatId: null,
    citationIndex: null,
    activeSourceIndex: null,
    chunkContent: '',
    loadingChunk: false,
    documentId: null,
    viewMode: 'text',
    pdfBlobUrl: null,
    lines: undefined,
    instanceId: null,
    chatQuery: null,
    folderId: null,
    retrievalMeta: undefined,
    citedSnippet: undefined,
  });

  // Agent Trace State
  const [agentTraceOpen, setAgentTraceOpen] = useState(false);
  const [activeTraceMessageId, setActiveTraceMessageId] = useState<string | null>(null);

  const activeTraceMessage = useMemo(() => {
    if (!activeTraceMessageId) return null;
    return messages.find(m => m.id === activeTraceMessageId || m.chatId === activeTraceMessageId) || null;
  }, [messages, activeTraceMessageId]);

  // Auto-open trace when a new agent turn starts
  useEffect(() => {
    const lastMsg = messages[messages.length - 1];
    if (sending && lastMsg && !lastMsg.isUser && lastMsg.isThinking && lastMsg.thinkingSteps?.length) {
        if (activeTraceMessageId !== lastMsg.id) {
           setActiveTraceMessageId(lastMsg.id);
        }
        if (!agentTraceOpen) {
           setAgentTraceOpen(true);
        }
    }
  }, [messages, sending, activeTraceMessageId, agentTraceOpen]);

  const handleOpenTrace = useCallback((chatId: string) => {
    setActiveTraceMessageId(chatId);
    setAgentTraceOpen(true);
  }, []);

  const [fullViewerOpen, setFullViewerOpen] = useState(false);
  const [selectedDocumentId, setSelectedDocumentId] = useState<string | null>(null);
  const [projectDropdownOpen, setProjectDropdownOpen] = useState(false);
  const [folderDialogOpen, setFolderDialogOpen] = useState(false);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const isNavigatingToNewThread = useRef(false);

  const scrollContainerRef = useRef<HTMLDivElement>(null);

  const forceScrollRef = useRef(false);

  const scrollToBottom = () => {
    // During LLM streaming, smooth scrolling severely thrashes the layout 
    // because updates happen multiple times per second. 
    // Falling back to 'auto' fixes the CPU spike and UI freeze.
    // Only auto-scroll if user is already near the bottom (within 200px) OR if forced.
    // This prevents the viewport from snapping away when the user scrolls up
    // to click a citation during streaming.
    const container = scrollContainerRef.current;
    if (container && !forceScrollRef.current) {
      const distanceFromBottom = container.scrollHeight - container.scrollTop - container.clientHeight;
      if (distanceFromBottom > 200) return; // User scrolled up — don't snap
    }
    messagesEndRef.current?.scrollIntoView({ behavior: "auto" });
    forceScrollRef.current = false;
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages.length, currentThreadId]);

  // Listen for navbar custom events (mobile)
  useEffect(() => {
    const handleToggleSidebar = () => setSidebarOpen(prev => !prev);
    const handleOpenSettings = () => setIsConfigOpen(true);
    const handleOpenFolder = () => setFolderDialogOpen(true);
    const handleCloseSidebars = () => setSidebarOpen(false);

    window.addEventListener('chat-toggle-sidebar', handleToggleSidebar);
    window.addEventListener('chat-open-settings', handleOpenSettings);
    window.addEventListener('chat-open-folder', handleOpenFolder);
    window.addEventListener('close-sidebars', handleCloseSidebars);

    return () => {
      window.removeEventListener('chat-toggle-sidebar', handleToggleSidebar);
      window.removeEventListener('chat-open-settings', handleOpenSettings);
      window.removeEventListener('chat-open-folder', handleOpenFolder);
      window.removeEventListener('close-sidebars', handleCloseSidebars);
    };
  }, []);

  // Handle thread changes — subscribe to streamManager for live updates
  useEffect(() => {
    if (threadId) {
      setCurrentThreadId(threadId);
      saveThreadUUID(threadId);

      // Load per-chat states from localStorage
      const savedChatTokens = localStorage.getItem(`pathrag_chat_${threadId}_context_tokens`);
      if (savedChatTokens) {
        const parsed = parseInt(savedChatTokens);
        if (!isNaN(parsed) && parsed >= 2000 && parsed <= 32000) {
          setContextTokensRaw(parsed);
        }
      } else {
        // Fall back to API default
        setContextTokensRaw(defaultContextTokensRef.current);
      }

      const savedProvider = localStorage.getItem(`pathrag_chat_${threadId}_provider`);
      if (savedProvider) {
        setSelectedProviderRaw(savedProvider);
      } else {
        setSelectedProviderRaw(localStorage.getItem('pathrag_last_selected_chat_model') || 'default');
      }

      const savedAgent = localStorage.getItem(`pathrag_chat_${threadId}_agent`);
      if (savedAgent !== null) {
        setAgentModeRaw(savedAgent === 'true');
      } else {
        setAgentModeRaw(false);
      }

      const savedVcd = localStorage.getItem(`pathrag_chat_${threadId}_vcd`);
      if (savedVcd !== null) {
        setVcdModeRaw(savedVcd === 'true');
      } else {
        setVcdModeRaw(false);
      }

      const savedLongContext = localStorage.getItem(`pathrag_chat_${threadId}_long_context`);
      if (savedLongContext !== null) {
        setLongContextRaw(savedLongContext === 'true');
      } else {
        setLongContextRaw(false);
      }

      const savedGraph = localStorage.getItem(`pathrag_chat_${threadId}_graph`);
      if (savedGraph !== null) {
        setGraphModeRaw(savedGraph === 'true');
      } else {
        setGraphModeRaw(true); // Default: PathRAG enabled
      }

      const savedDocs = localStorage.getItem(`pathrag_chat_${threadId}_docs`);
      if (savedDocs) {
        try {
          const parsed = JSON.parse(savedDocs);
          if (Array.isArray(parsed)) {
            setSelectedDocumentIdsRaw(parsed);
          }
        } catch (e) {}
      } else {
        // If there's no saved docs when switching to this thread, we shouldn't necessarily
        // clear them here because fetchAvailableDocs handles populating them. 
        // But if we want it isolated, we should wait until folder loads.
      }

      if (isNavigatingToNewThread.current) {
        // We just created this thread — subscribe but don't re-fetch
        isNavigatingToNewThread.current = false;
        const unsubscribe = streamManager.subscribe(threadId, (msgs, isSending) => {
          setMessages(msgs);
          setSending(isSending);
        });
        setLoading(false);
        return unsubscribe;
      }

      // Check if streamManager has live/completed state for this thread
      const existingState = streamManager.getThreadState(threadId);
      if (existingState) {
        // Re-subscribe to existing state (may still be streaming in background)
        setMessages(existingState.messages);
        setSending(existingState.sending);
        setLoading(false);

        // Synchronize folder_id from backend since streamManager does not store it
        chatAPI.getThread(threadId)
          .then(res => {
            if (res.data.folder_id) {
              setSelectedFolderId(String(res.data.folder_id));
            } else {
              setSelectedFolderId(null);
            }
          })
          .catch(err => console.error("Error fetching thread folder:", err));

        const unsubscribe = streamManager.subscribe(threadId, (msgs, isSending) => {
          setMessages(msgs);
          setSending(isSending);
        });
        return unsubscribe;
      }

      // No live state — fetch from API as usual
      fetchMessages(threadId);
      const unsubscribe = streamManager.subscribe(threadId, (msgs, isSending) => {
        setMessages(msgs);
        setSending(isSending);
      });
      return unsubscribe;
    } else {
      const saved = getThreadUUID();
      if (saved) {
        navigate(`/chat/${saved}`);
      } else {
        setMessages([]);
        setLoading(false);
      }
    }
  }, [threadId, navigate]);

  const handleCitationClick = useCallback((filename: string, page: string | number, chatId: string, index: number | string, lines?: string, instanceId?: string, chatQuery?: string, retrievalMeta?: any) => {

    // Sanitize hallucinated line strings to prevent highlighting mechanisms from failing
    let safeLines = lines;
    if (safeLines && safeLines !== '0-0') {
        if (!/^[\d\-\,]+$/.test(safeLines)) {
            safeLines = undefined; // Drop hallucinated strings like "23;E7|ln87"
        }
    } else if (safeLines === '0-0') {
        safeLines = undefined;
    }

    // Extracts snippet from the answer around the clicked [N].
    // Used as a highlight fallback in CitationSidebar when `lines` is
    // undefined (typical case: chunk with range > 10 lines + LLM omitted ln:N).
    // DO NOT use direct `turns` to avoid TS use-before-declaration (turns are
    // later declared in this file; inline recomputation via groupMessagesToTurns).
    let citedSnippet: string | undefined;
    try {
        const computedTurns = groupMessagesToTurns(messages);
        const turn = computedTurns.find((t: any) => String(t.chatId) === String(chatId));
        const textParts = turn?.parts?.filter((p: any) => p.type === 'text') || [];
        let answerText: string = textParts.map((p: any) => p.content || '').join('\n');
        // Fallback: If turn.parts is empty, search directly on the messages list (case
        // Citation Click run before streaming ends and generates parts).
        if (!answerText) {
            const msg = messages.find((m: any) => String(m.chatId) === String(chatId) && !m.isUser);
            answerText = msg?.content || '';
        }
        if (answerText) {
            citedSnippet = extractCitationSnippet(answerText, index, instanceId);
        }
    } catch (err) {
        console.warn('[handleCitationClick] snippet extraction failed:', err);
    }

    setCitationModal(prev => {
      // If it is the same citation, in the same chat and instance, close the sidebar
      if (prev.open && prev.chatId === chatId && prev.citationIndex === index && prev.instanceId === instanceId) {
        if (prev.pdfBlobUrl) URL.revokeObjectURL(prev.pdfBlobUrl);
        return { ...prev, open: false, chunkContent: '', pdfBlobUrl: null, lines: undefined, instanceId: null, chatQuery: null, folderId: null, retrievalMeta: undefined, activeSourceIndex: null, citedSnippet: undefined };
      }

      // If it is a different quote (or the same number in another position), it keeps open and changes the content
      // Repeat the previous blob if it exists when changing quote
      if (prev.pdfBlobUrl) URL.revokeObjectURL(prev.pdfBlobUrl);

      return {
        ...prev, // Preserve viewMode (Texto/PDF) and other settings
        open: true,
        filename,
        page,
        chatId,
        citationIndex: index,
        activeSourceIndex: null,
        instanceId: instanceId || null,
        chunkContent: '',
        loadingChunk: true,
        documentId: null,
        pdfBlobUrl: null,
        lines: safeLines,
        chatQuery: chatQuery || null,
        folderId: selectedFolderId,
        retrievalMeta,
        citedSnippet,
      };
    });
  }, [selectedFolderId, messages]);


  const handleFolderChange = async (folderId: string | null) => {
    setSelectedFolderId(folderId);
    setProjectDropdownOpen(false);

    // If we have an active thread, persist the folder change immediately
    if (currentThreadId) {
      try {
        await chatAPI.updateThread(currentThreadId, undefined, folderId);
      } catch (error) {
        console.error("Error updating thread folder:", error);
      }
    }
  };

  useEffect(() => {
    if (citationModal.open && citationModal.chatId && citationModal.citationIndex !== null) {
      handleViewChunk();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [citationModal.open, citationModal.chatId, citationModal.citationIndex, citationModal.instanceId]);

  const fetchMessages = async (uuid: string) => {
    setLoading(true);
    try {
      const response = await chatAPI.getThread(uuid);
      if (response.data.folder_id) {
        setSelectedFolderId(String(response.data.folder_id));
      } else {
        setSelectedFolderId(null);
      }
      const mappedMessages: StreamMessage[] = (response.data.chats || []).map((c: any) => {
        let meta = null;
        let modelName = null;
        let sources = null;
        if (c.context) {
          try {
            const parsed = JSON.parse(c.context);
            meta = parsed.meta || null;
            modelName = parsed.model || null;
            sources = parsed.sources || null;
          } catch (e) {
            console.error("Error parsing chat context:", e);
          }
        }
        return {
          id: c.id,
          content: c.message,
          isUser: c.role === 'user',
          chatId: c.id,
          retrievalMeta: meta,
          modelName: modelName,
          sources: sources
        };
      });
      // Store in streamManager so it's preserved across navigations
      streamManager.setMessages(uuid, mappedMessages);
      setMessages(mappedMessages);
    } catch (error) {
      console.error('Error fetching messages:', error);
      if (isAxiosError(error) && error.response?.status === 404) {
        toast.error("Conversation not found or excluded.");
        clearThreadUUID();
        navigate('/chat', { replace: true });
      }
    } finally {
      setLoading(false);
    }
  };

  const handleStopGeneration = useCallback(() => {
    if (currentThreadId && streamManager.isSending(currentThreadId)) {
      streamManager.abortStream(currentThreadId);
      toast.info("Generation interrupted.");
    }
  }, [currentThreadId]);

  const handleSendMessage = async (content: string) => {
    if (!content.trim() || sending) return;

    forceScrollRef.current = true;

    let threadUuid = currentThreadId;

    // Parse provider/model
    let provider = selectedProvider;
    let model: string | null = null;
    if (selectedProvider.includes(':')) {
      const idx = selectedProvider.indexOf(':');
      provider = selectedProvider.slice(0, idx);
      model = selectedProvider.slice(idx + 1);
    }

    const userMsgId = Date.now().toString();
    const assistantMsgId = (Date.now() + 1).toString();

    const newUserMsg: StreamMessage = {
      id: userMsgId,
      content: content,
      isUser: true,
      timestamp: new Date().toISOString(),
      chatId: null
    };

    const newAssistantMsg: StreamMessage = {
      id: assistantMsgId,
      content: '',
      isUser: false,
      timestamp: new Date().toISOString(),
      isThinking: true,
      thinkingSteps: [],
      chatId: null
    };

    const isFirstMessage = messages.length === 0;

    try {
      if (!threadUuid) {
        // Create new thread
        const responseData = await createThread(content.substring(0, 50) + "...", selectedFolderId);
        threadUuid = responseData.uuid;
        saveThreadUUID(threadUuid!);
        isNavigatingToNewThread.current = true;
        navigate(`/chat/${threadUuid}`, { replace: true });
      } else if (isFirstMessage) {
        updateThread(threadUuid, content.substring(0, 50) + "...").catch(err => {
          console.warn('Non-critical: Failed to update thread title.', err);
        });
      }

      // Delegate streaming to streamManager — it persists independently
      streamManager.startStream(
        threadUuid!,
        newUserMsg,
        newAssistantMsg,
        {
          content,
          provider,
          model,
          maxTokens: null,
          historyLimit,
          folderId: selectedFolderId,
          contextTokens: contextTokens,
          agentMode,
          vcdMode,
          longContext,
          graphMode,
          documentIds: selectedDocumentIds.length > 0 ? selectedDocumentIds : null,
        }
      ).then(() => {
        refreshThreads();
      });

      // Optimistic UI update (will be overridden by subscription)
      setSending(true);
    } catch (error) {
      console.error("Error in send flow:", error);
      toast.error("Error starting conversation.");
    }
  };


  const formatCitationContent = (item: any): any => {
    let content = item.content
      || item.content_preview
      || item.meta?.description
      || item.meta?.content
      || "No content available";
    const startLine = item.start_line ?? item.meta?.start_line;

    if (startLine !== undefined && startLine !== null) {
      try {
        let currentLineNum = parseInt(startLine, 10);
        const contentLines = content.split("\n");
        const numberedContent = [];
        let inContextBlock = false;

        for (const line of contentLines) {
          if (line.includes("<!-- Context from Page")) {
            inContextBlock = true;
            numberedContent.push(line);
            continue;
          }
          if (line.includes("<!-- End Context -->")) {
            inContextBlock = false;
            numberedContent.push(line);
            continue;
          }

          if (inContextBlock) {
            numberedContent.push(line);
          } else {
            numberedContent.push(`[L${currentLineNum}] ${line}`);
            currentLineNum++;
          }
        }
        content = numberedContent.join("\n");
      } catch (e) {
        // Ignore parsing errors for lines
      }
    }

    return {
      content,
      filename: item.source_filename || item.filename || "Unknown",
      page_number: item.page_number,
      citation_id: item.citation_id || item.id,
      document_id: getSourceDocumentId(item),
    };
  };

  const handleViewChunk = async () => {
    if (!citationModal.chatId || citationModal.citationIndex === null) return;

    setCitationModal(prev => ({ ...prev, loadingChunk: true }));

    // Safety timeout: prevent infinite loading if API hangs (e.g. connection pool exhaustion)
    const safetyTimeout = setTimeout(() => {
      setCitationModal(prev => {
        if (prev.loadingChunk) {
          console.warn('handleViewChunk: safety timeout triggered after 15s');
          return { ...prev, loadingChunk: false, chunkContent: prev.chunkContent || 'Loading the source timed out. Try again.' };
        }
        return prev;
      });
    }, 15000);

    // Try to find citation locally first
    try {
      const targetTurn = turns.find(t => String(t.chatId) === String(citationModal.chatId));
      const localSources: any[] = (targetTurn && targetTurn.sources && targetTurn.sources.length > 0)
        ? targetTurn.sources
        : (messages.find(m => String(m.chatId) === String(citationModal.chatId) && m.sources && m.sources.length > 0)?.sources || []);

      if (localSources && localSources.length > 0) {
        const filename = citationModal.filename;
        const citationIndex = citationModal.citationIndex;
        const resolved = resolveSourceByCitation({
          sources: localSources,
          citationKey: citationIndex,
          filename,
          page: citationModal.page,
          lines: citationModal.lines,
        });
        const foundItem = resolved.source;

        if (foundItem) {
          const formattedData = formatCitationContent(foundItem);
          // If the LLM omitted ln: from the citation, extract start_line/end_line from the source
          // but ONLY use it as lines if it's a reasonably narrow range (≤60 lines)
          // Otherwise the entire chunk gets highlighted which is useless
          let resolvedLines = citationModal.lines;
          if (!resolvedLines || resolvedLines === '0-0') {
            const sStart = foundItem.start_line ?? foundItem.meta?.start_line;
            const sEnd = foundItem.end_line ?? foundItem.meta?.end_line;
            if (sStart !== undefined && sStart !== null && sEnd !== undefined && sEnd !== null) {
              const range = Number(sEnd) - Number(sStart);
              if (range >= 0 && range <= 10) {
                resolvedLines = `${sStart}-${sEnd}`;
              }
              // If range is wide, leave lines undefined → no highlighting, just show content
            }
          }
          setCitationModal(prev => ({
            ...prev,
            chunkContent: formattedData.content,
            filename: formattedData.filename !== "Unknown" ? formattedData.filename : prev.filename,
            page: formattedData.page_number ? formattedData.page_number : prev.page,
            documentId: formattedData.document_id ? String(formattedData.document_id) : null,
            activeSourceIndex: resolved.sourceIndex,
            lines: resolvedLines,
            loadingChunk: false
          }));
          clearTimeout(safetyTimeout);
          return;
        }
      }
    } catch (err) {
      console.error("Local citation resolution failed, falling back to API", err);
    }

    try {
        const citedLine = citationModal.lines?.split(',')[0]?.split('-')[0]?.trim();
        const response = await chatAPI.getCitationContent(
        citationModal.chatId,
        citationModal.citationIndex,
        citationModal.filename,
        Array.isArray(citationModal.page) ? citationModal.page[0] : citationModal.page,
        citedLine && /^\d+$/.test(citedLine) ? Number(citedLine) : undefined
      );
      if (response && response.data) {
        clearTimeout(safetyTimeout);
        const resolvedSourceIndex = currentCitationSources.findIndex((source: any) =>
          getSourceIdentifiers(source).includes(String(response.data.citation_id ?? citationModal.citationIndex ?? ''))
        );
        setCitationModal(prev => ({
          ...prev,
          chunkContent: response.data.content,
          filename: response.data.filename !== "Unknown" ? response.data.filename : prev.filename,
          page: response.data.page_number ? response.data.page_number : prev.page,
          documentId: response.data.document_id ? String(response.data.document_id) : null,
          citationIndex: response.data.citation_id ?? prev.citationIndex,
          activeSourceIndex: resolvedSourceIndex >= 0 ? resolvedSourceIndex : null,
          loadingChunk: false
        }));
      } else {
        clearTimeout(safetyTimeout);
        setCitationModal(prev => ({
          ...prev,
          chunkContent: 'Citation content was not found.',
          loadingChunk: false
        }));
      }
    } catch (error) {
      clearTimeout(safetyTimeout);
      console.error('Error fetching citation content:', error);
      setCitationModal(prev => ({
        ...prev,
        chunkContent: 'Could not load the source. Try again.',
        loadingChunk: false
      }));
    }
  };

  // Resolve a documentId to a numeric DB ID (the backend expects integer IDs)
  const resolveNumericDocId = useCallback(async (docId: string | null): Promise<string | null> => {
    if (!docId) return null;
    // Already numeric → use as-is
    if (/^\d+$/.test(docId)) return docId;
    // Hash-based ID (e.g. "doc-abc123") → lookup by hash
    try {
      const res = await documentAPI.lookupDocument(docId);
      if (res.data?.id) return String(res.data.id);
    } catch { /* ignore lookup failure */ }
    return null;
  }, []);

  const loadPdfContent = useCallback(async () => {
    if (!citationModal.documentId || citationModal.pdfBlobUrl) return;

    try {
      const numericId = await resolveNumericDocId(citationModal.documentId);
      if (!numericId) {
        console.warn("Could not resolve numeric document ID for PDF:", citationModal.documentId);
        return;
      }

      const contentResponse = await documentAPI.getDocumentContent(numericId);

      // Handle blob correctly
      const pdfBlob = contentResponse.data instanceof Blob
        ? contentResponse.data
        : new Blob([contentResponse.data], { type: 'application/pdf' });

      if (pdfBlob.size === 0) {
        throw new Error("Received empty PDF file");
      }

      const pdfUrl = URL.createObjectURL(pdfBlob);
      setCitationModal(prev => ({
        ...prev,
        pdfBlobUrl: pdfUrl,
        documentId: numericId // Update to resolved numeric ID
      }));
    } catch (error) {
      console.error("Error loading PDF:", error);
    }
  }, [citationModal.documentId, citationModal.pdfBlobUrl, resolveNumericDocId]);



  const closeCitationModal = () => {
    if (citationModal.pdfBlobUrl) URL.revokeObjectURL(citationModal.pdfBlobUrl);
    setCitationModal(prev => ({ ...prev, open: false, chunkContent: '', pdfBlobUrl: null, activeSourceIndex: null }));
  };

  const [viewerInitialPage, setViewerInitialPage] = useState<number | undefined>(undefined);
  const [viewerHighlightLines, setViewerHighlightLines] = useState<string | undefined>(undefined);
  const [viewerHighlightText, setViewerHighlightText] = useState<string | undefined>(undefined);
  const [viewerDocumentName, setViewerDocumentName] = useState<string | undefined>(undefined);

  const openFullViewer = async () => {
    if (citationModal.documentId) {
      const numericId = await resolveNumericDocId(citationModal.documentId);
      if (!numericId) {
        console.warn("Could not resolve numeric document ID for viewer:", citationModal.documentId);
        return;
      }
      setSelectedDocumentId(numericId);

      let page = 1;
      if (Array.isArray(citationModal.page)) {
        page = parseInt(String(citationModal.page[0])) || 1;
      } else {
        page = parseInt(String(citationModal.page)) || 1;
      }
      setViewerInitialPage(page);

      // ONLY extract the highlighted text from chunk so that the highlight
      // on DocumentViewer matches exactly what the sidebar shows.
      // If we pass the whole chunk, the text-matching marks everything.
      let highlightOnlyText: string | undefined = undefined;

      if (citationModal.lines && citationModal.chunkContent) {
        // Parse the range of lines (e.g. "524-525")
        const lineSet = new Set<number>();
        citationModal.lines.split(',').forEach((range: string) => {
          const trimmed = range.trim();
          if (trimmed.includes('-')) {
            const [s, e] = trimmed.split('-').map(Number);
            if (!isNaN(s) && !isNaN(e)) {
              for (let i = s; i <= e; i++) lineSet.add(i);
            }
          } else {
            const n = Number(trimmed);
            if (!isNaN(n)) lineSet.add(n);
          }
        });

        if (lineSet.size > 0) {
          // Extract only the lines that the sidebar highlights (via [L:N] marks)
          const chunkLines = citationModal.chunkContent.split('\n');
          const highlightedLines: string[] = [];
          for (const line of chunkLines) {
            const lineMatch = line.match(/\[(?:L|ln:?)?\s*(\d+)\s*\]/i);
            if (lineMatch) {
              const lineNum = parseInt(lineMatch[1], 10);
              if (lineSet.has(lineNum)) {
                highlightedLines.push(line);
              }
            }
          }
          if (highlightedLines.length > 0) {
            highlightOnlyText = highlightedLines.join('\n');
          }
        }
      }

      // Fallback: citedSnippet (answer sense around the quote)
      if (!highlightOnlyText && citationModal.citedSnippet) {
        highlightOnlyText = citationModal.citedSnippet;
      }

      // Last fallback: whole chunk (better than nothing)
      if (!highlightOnlyText) {
        highlightOnlyText = citationModal.chunkContent;
      }

      setViewerHighlightLines(undefined);
      setViewerHighlightText(highlightOnlyText);

      console.log('[openFullViewer] highlight debug:', {
        lines: citationModal.lines,
        citedSnippet: citationModal.citedSnippet?.substring(0, 80),
        highlightOnlyTextLen: highlightOnlyText?.length,
        highlightOnlyTextPreview: highlightOnlyText?.substring(0, 120),
        chunkContentLen: citationModal.chunkContent?.length,
        usedPath: citationModal.lines ? 'lines-extraction' : citationModal.citedSnippet ? 'citedSnippet' : 'full-chunk',
      });

      setViewerDocumentName(citationModal.filename);

      setFullViewerOpen(true);
      closeCitationModal();
    }
  };

  // Fetch Folders
  const lastThreadIdProcessed = useRef<string | undefined | null>(undefined);

  useEffect(() => {
    const fetchFolders = async () => {
      try {
        const response = await folderAPI.getFolders();
        setFolders(response.data.folders || []);
      } catch (error) {
        console.error('Error fetching folders:', error);
      }
    };
    fetchFolders();
  }, []);

  // Auto-select latest folder for new chats
  useEffect(() => {
    if (folders.length > 0 && !threadId) {
      if (lastThreadIdProcessed.current !== threadId) {
         const latestFolder = [...folders].sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())[0];
         if (latestFolder) {
            setSelectedFolderId(String(latestFolder.id));
         }
         lastThreadIdProcessed.current = threadId;
      }
    } else if (threadId) {
      lastThreadIdProcessed.current = threadId;
    }
  }, [threadId, folders]);

  // Fetch User Settings (Defaults)
  useEffect(() => {
    const fetchSettings = async () => {
      try {
        const response = await userAPI.getAPISettings();
        const settings = response.data;

        if (settings) {
          if (settings.max_token_for_text_unit) {
            defaultContextTokensRef.current = settings.max_token_for_text_unit;
            // Only set if no per-chat override exists
            const hasChatOverride = currentThreadId && localStorage.getItem(`pathrag_chat_${currentThreadId}_context_tokens`);
            if (!hasChatOverride) {
              setContextTokensRaw(settings.max_token_for_text_unit);
            }
          }

          // Load graph_mode_default from advanced_config
          const adv = settings.advanced_config || {};
          const hasGraphOverride = currentThreadId && localStorage.getItem(`pathrag_chat_${currentThreadId}_graph`);
          if (!hasGraphOverride) {
            setGraphModeRaw(adv.graph_mode_default !== false); // default true
          }

          const resolvedDefault = settings.default_chat_model || 'default';
          setSelectedProvider(resolvedDefault);
        }
      } catch (error) {
        console.error('Error fetching user settings:', error);
      } finally {
        setSettingsLoaded(true);
      }
    };
    fetchSettings();
  }, []);

  // Compute Turns
  const turns = useMemo(() => groupMessagesToTurns(messages), [messages]);

  // Compute sources for the currently open citation's turn
  const currentCitationSources = useMemo(() => {
    if (!citationModal.open || !citationModal.chatId) return [];
    const turn = turns.find(t => String(t.chatId) === String(citationModal.chatId));
    return turn?.sources || [];
  }, [citationModal.open, citationModal.chatId, turns]);

  // Find which source index is currently selected
  const currentSourceIndex = useMemo(() => {
    if (!citationModal.open || !currentCitationSources.length) return null;
    if (citationModal.activeSourceIndex !== null && citationModal.activeSourceIndex >= 0 && citationModal.activeSourceIndex < currentCitationSources.length) {
      return citationModal.activeSourceIndex;
    }
    return resolveSourceByCitation({
      sources: currentCitationSources,
      citationKey: citationModal.citationIndex,
      filename: citationModal.filename,
      page: citationModal.page,
      lines: citationModal.lines,
    }).sourceIndex;
  }, [citationModal.open, citationModal.filename, citationModal.page, citationModal.citationIndex, citationModal.lines, citationModal.activeSourceIndex, currentCitationSources]);

  // Handle source selection from the Fontes panel
  const handleSourceSelect = useCallback((source: any, index: number) => {
    const formattedData = formatCitationContent(source);
    if (citationModal.pdfBlobUrl) URL.revokeObjectURL(citationModal.pdfBlobUrl);
    setCitationModal(prev => {
      const sStart = source.start_line ?? source.meta?.start_line;
      const sEnd = source.end_line ?? source.meta?.end_line;
      return {
        ...prev,
        chunkContent: formattedData.content,
        filename: formattedData.filename,
        page: formattedData.page_number || prev.page,
        documentId: formattedData.document_id ? String(formattedData.document_id) : null,
        activeSourceIndex: index,
        loadingChunk: false,
        pdfBlobUrl: null,
        lines: (sStart !== undefined && sEnd !== undefined)
          ? `${sStart}-${sEnd}` : undefined
      };
    });
  }, [citationModal.pdfBlobUrl]);

  // Compute citation numbers for each source by parsing the response text
  const sourceCitationNumbers = useMemo(() => {
    if (!citationModal.open || !citationModal.chatId || !currentCitationSources.length) return [];
    const turn = turns.find(t => String(t.chatId) === String(citationModal.chatId));
    if (!turn) return currentCitationSources.map((_: any, i: number) => i + 1);

    const textParts = turn.parts?.filter((p: any) => p.type === 'text') || [];
    let responseText = textParts.map((p: any) => p.content || '').join('\n');
    if (!responseText) return currentCitationSources.map((_: any, i: number) => i + 1);



    // Same regex as formatCitations in MarkdownRenderer
    const citationMap = new Map<string, number>();
    let nextIdx = 1;
    const newFormatRegex = getCitationRegex();
    let match;
    while ((match = newFormatRegex.exec(responseText)) !== null) {
      const id = match[1];
      if (/^\d+$/.test(id) || id.startsWith('doc-')) {
        if (!citationMap.has(id)) {
          citationMap.set(id, nextIdx++);
        }
      }
    }

    if (citationMap.size === 0) return currentCitationSources.map((_: any, i: number) => i + 1);

    return currentCitationSources.map((source: any) => {
      const entries = Array.from(citationMap.entries());
      const ids = getSourceIdentifiers(source);
      const found = entries.find(([rawId]) => ids.includes(String(rawId)));
      return found ? found[1] : null; // Not directly cited
    });
  }, [citationModal.open, citationModal.chatId, turns, currentCitationSources]);

  return (
    <div className="flex-1 flex flex-row min-h-0 bg-slate-100 dark:bg-slate-950 relative justify-center">
      {/* Citation Side Panel */}
      <CitationSidebar
        open={citationModal.open}
        onClose={closeCitationModal}
        filename={citationModal.filename}
        documentId={citationModal.documentId}
        page={citationModal.page}
        chunkContent={citationModal.chunkContent}
        loading={!!citationModal.loadingChunk}
        pdfBlobUrl={citationModal.pdfBlobUrl}
        lines={citationModal.lines}
        citedSnippet={citationModal.citedSnippet}
        onLoadPdf={loadPdfContent}
        onOpenFull={openFullViewer}
        allSources={currentCitationSources}
        onSourceSelect={handleSourceSelect}
        currentCitationIndex={currentSourceIndex}
        sourceCitationNumbers={sourceCitationNumbers}
        chatQuery={citationModal.chatQuery}
        folderId={citationModal.folderId}
        retrievalMeta={citationModal.retrievalMeta}
      />

      {/* Agent Trace Sidebar */}
      <AgentTraceSidebar
        open={agentTraceOpen}
        onClose={() => setAgentTraceOpen(false)}
        message={activeTraceMessage}
      />

      <div className="flex-1 flex flex-col min-h-0 max-w-7xl w-full p-0 md:p-6">
        <div className="flex-1 flex overflow-hidden bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 shadow-sm relative">
          {/* Sidebar */}
          <Sidebar isOpen={sidebarOpen} toggleSidebar={() => setSidebarOpen(!sidebarOpen)} />


          {/* Main Chat Area */}
          <div className="flex-1 flex flex-col h-full min-w-0 bg-white dark:bg-slate-900 transition-all duration-300">
            {/* Header / Context Selection */}
            <div className="h-14 border-b border-slate-200 bg-white hidden md:flex items-center justify-between px-4 shrink-0 dark:bg-slate-800 dark:border-slate-700 relative z-20">
              <div className="flex items-center gap-3">
                <button
                  onClick={() => setSidebarOpen(!sidebarOpen)}
                  className="p-2 hover:bg-slate-100 rounded-lg text-slate-600 dark:text-slate-300 dark:hover:bg-slate-700 hidden md:block"
                >
                  <Menu className="w-5 h-5" />
                </button>

                {/* Folder selector - desktop: inline dropdown, mobile: icon that opens dialog */}
                <div className="hidden md:block relative">
                  <button
                    onClick={() => setProjectDropdownOpen(!projectDropdownOpen)}
                    className="flex items-center gap-2 px-3 py-1.5 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-700 transition-colors border border-transparent hover:border-slate-200 dark:hover:border-slate-600 group"
                  >
                    <div className="p-1 bg-blue-50 dark:bg-blue-900/30 rounded text-blue-600 dark:text-blue-400">
                      <Folder className="w-3.5 h-3.5" />
                    </div>
                    <span className="text-sm font-semibold text-slate-700 dark:text-slate-200 max-w-[200px] truncate">
                      {folders.find(f => String(f.id) === String(selectedFolderId))?.name || 'Select a folder'}
                    </span>
                    <ChevronDown className={`w-4 h-4 text-slate-400 transition-transform duration-200 ${projectDropdownOpen ? 'rotate-180' : ''}`} />
                  </button>

                  {projectDropdownOpen && (
                    <>
                      <div
                        className="fixed inset-0 z-10"
                        onClick={() => setProjectDropdownOpen(false)}
                      />
                      <div className="absolute top-full left-0 mt-1 w-64 bg-white dark:bg-slate-800 rounded-xl shadow-xl border border-slate-200 dark:border-slate-700 py-1 z-[9999] animate-in fade-in zoom-in-95 duration-100">
                        <div className="px-3 py-2 border-b border-slate-100 dark:border-slate-700">
                          <span className="text-xs font-medium text-slate-500 uppercase tracking-wider">Select Project</span>
                        </div>
                        <div className="max-h-[300px] overflow-y-auto py-1">

                          {folders.map(f => (
                            <button
                              key={f.id}
                              onClick={() => handleFolderChange(String(f.id))}
                              className={`w-full flex items-center gap-3 px-3 py-2 text-sm hover:bg-slate-50 dark:hover:bg-slate-700/50 transition-colors ${String(selectedFolderId) === String(f.id) ? 'bg-blue-50/50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400' : 'text-slate-700 dark:text-slate-300'}`}
                            >
                              <div className={`p-1.5 rounded ${String(selectedFolderId) === String(f.id) ? 'bg-blue-100 dark:bg-blue-900/50' : 'bg-slate-100 dark:bg-slate-700'}`}>
                                <Folder className="w-4 h-4" />
                              </div>
                              <span className="flex-1 text-left font-medium truncate">{f.name}</span>
                              {String(selectedFolderId) === String(f.id) && <Check className="w-4 h-4" />}
                            </button>
                          ))}
                        </div>
                      </div>
                    </>
                  )}
                </div>

              </div>

              <div className="flex items-center gap-2 shrink-0">
                {/* Chat UUID — right side, click to copy */}
                {currentThreadId && (
                  <button
                    onClick={() => {
                      navigator.clipboard.writeText(currentThreadId);
                      toast.success('Copy chat ID!');
                    }}
                    className="flex items-center gap-1.5 px-2 py-1 text-[10px] font-mono text-slate-400 dark:text-slate-500 bg-slate-100 dark:bg-slate-700/50 rounded-md hover:bg-blue-50 hover:text-blue-500 dark:hover:bg-blue-900/30 dark:hover:text-blue-400 transition-colors cursor-pointer"
                    title={`ID: ${currentThreadId} — click to copy`}
                  >
                    <Copy className="w-3 h-3" />
                    <span>{currentThreadId.substring(0, 8)}</span>
                  </button>
                )}
                <button
                  onClick={() => setIsConfigOpen(true)}
                  className="p-1.5 text-slate-500 hover:text-slate-800 hover:bg-slate-100 rounded-lg dark:text-slate-400 dark:hover:bg-slate-700 transition-colors"
                  title="Settings"
                >
                  <Settings className="w-5 h-5" />
                </button>
              </div>
            </div>

            {/* Mobile Folder Selection Dialog */}
            {folderDialogOpen && (
              <div className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-900/30 md:hidden" onClick={() => setFolderDialogOpen(false)}>
                <div className="bg-white dark:bg-slate-800 rounded-2xl shadow-2xl border border-slate-200 dark:border-slate-700 w-[90%] max-w-sm mx-auto" onClick={e => e.stopPropagation()}>
                  <div className="px-4 py-3 border-b border-slate-100 dark:border-slate-700 flex items-center justify-between">
                    <span className="text-sm font-semibold text-slate-700 dark:text-slate-200">Select Project</span>
                    <button onClick={() => setFolderDialogOpen(false)} className="p-1 text-slate-400 hover:text-slate-600 dark:hover:text-slate-300">✕</button>
                  </div>
                  <div className="max-h-[60vh] overflow-y-auto py-1">

                    {folders.map(f => (
                      <button
                        key={f.id}
                        onClick={() => { handleFolderChange(String(f.id)); setFolderDialogOpen(false); }}
                        className={`w-full flex items-center gap-3 px-4 py-3 text-sm hover:bg-slate-50 dark:hover:bg-slate-700/50 transition-colors ${String(selectedFolderId) === String(f.id) ? 'bg-blue-50/50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400' : 'text-slate-700 dark:text-slate-300'}`}
                      >
                        <div className={`p-1.5 rounded ${String(selectedFolderId) === String(f.id) ? 'bg-blue-100 dark:bg-blue-900/50' : 'bg-slate-100 dark:bg-slate-700'}`}>
                          <Folder className="w-4 h-4" />
                        </div>
                        <span className="flex-1 text-left font-medium truncate">{f.name}</span>
                        {String(selectedFolderId) === String(f.id) && <Check className="w-4 h-4" />}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            )}

            <div className="flex-1 flex flex-col min-w-0 min-h-0">
              {/* Messages Area */}
              <div ref={scrollContainerRef} className="flex-1 overflow-y-auto p-4 space-y-4 bg-slate-50 dark:bg-slate-900/50">
                {loading ? (
                  <div className="flex justify-center items-center h-full">
                    <Loader2 className="w-8 h-8 animate-spin text-slate-400" />
                  </div>
                ) : turns.length === 0 ? (
                  <div className="flex flex-col items-center justify-center h-full text-slate-400">
                    <p>Start a new conversation!</p>
                  </div>
                ) : (
                  <>
                    {turns.map((turn) => (
                      <SessionTurn
                        key={turn.id}
                        userMessage={turn.userMessage}
                        parts={turn.parts}
                        isThinking={turn.isThinking}
                        modelName={turn.modelName}
                        chatId={turn.chatId}
                        sources={turn.sources}
                        retrievalMeta={turn.retrievalMeta}
                        rawThinkingSteps={turn.rawThinkingSteps}
                        isAgentMode={turn.isAgentMode}
                        onCitationClick={handleCitationClick}
                        onOpenTrace={handleOpenTrace}
                      />
                    ))}

                    <div ref={messagesEndRef} />
                  </>
                )}
              </div>

              {/* Input Area */}
              <ChatInput
                onSendMessage={handleSendMessage}
                onStop={handleStopGeneration}
                isLoading={sending}
                selectedProvider={selectedProvider}
                setSelectedProvider={setSelectedProvider}
                historyLimit={historyLimit}
                setHistoryLimit={setHistoryLimit}
                contextTokens={contextTokens}
                setContextTokens={setContextTokens}
                systemPrompt={systemPrompt}
                setSystemPrompt={setSystemPrompt}
                agentMode={agentMode}
                setAgentMode={setAgentMode}
                vcdMode={vcdMode}
                setVcdMode={setVcdMode}
                longContext={longContext}
                setLongContext={setLongContext}
                graphMode={graphMode}
                setGraphMode={setGraphMode}
                availableDocuments={availableDocuments}
                selectedDocumentIds={selectedDocumentIds}
                setSelectedDocumentIds={setSelectedDocumentIds}
              />
            </div>
          </div>

          {/* Full Document Viewer Modal */}
          {fullViewerOpen && selectedDocumentId && (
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
          )}
        </div>
      </div>
      <SettingsModal
        isOpen={isConfigOpen}
        onClose={() => setIsConfigOpen(false)}
        messages={messages}
        currentThreadId={currentThreadId}
        currentFolderId={selectedFolderId}
      />
    </div>
  );
};

export default ChatPage;
