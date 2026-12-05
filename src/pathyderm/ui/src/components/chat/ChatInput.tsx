
import React, { useState, useMemo, useEffect } from 'react';
import { Send, Paperclip, Mic, Settings2, Brain, Square, FileText, Search, X, BookOpen, Loader2, ShieldCheck, GitBranch } from 'lucide-react';
import { toast } from 'sonner';
import { HierarchicalModelSelector } from '../common/HierarchicalModelSelector';
import HelpTooltip from '../common/HelpTooltip';
import { chatAPI, userAPI } from '../../services/api';

interface ChatInputProps {
  onSendMessage: (message: string) => void;
  onStop?: () => void;
  isLoading: boolean;
  selectedProvider: string;
  setSelectedProvider: (val: string) => void;

  historyLimit: number;
  setHistoryLimit: (val: number) => void;
  contextTokens: number;
  setContextTokens: (val: number) => void;

  systemPrompt: string;
  setSystemPrompt: (val: string) => void;

  agentMode: boolean;
  setAgentMode: (val: boolean) => void;

  vcdMode: boolean;
  setVcdMode: (val: boolean) => void;

  longContext: boolean;
  setLongContext: (val: boolean) => void;

  graphMode: boolean;
  setGraphMode: (val: boolean) => void;

  availableDocuments?: { id: string, filename: string }[];
  selectedDocumentIds?: string[];
  setSelectedDocumentIds?: (val: string[]) => void;
}

const ChatInput: React.FC<ChatInputProps> = ({
  onSendMessage, isLoading, onStop,
  selectedProvider, setSelectedProvider,

  historyLimit, setHistoryLimit,
  contextTokens, setContextTokens,

  systemPrompt, setSystemPrompt,
  agentMode, setAgentMode,
  vcdMode, setVcdMode,
  longContext, setLongContext,
  graphMode, setGraphMode,
  availableDocuments = [],
  selectedDocumentIds = [],
  setSelectedDocumentIds
}) => {
  const [message, setMessage] = useState('');
  const [showSettings, setShowSettings] = useState(false);
  const [showDocuments, setShowDocuments] = useState(false);
  const [docSearch, setDocSearch] = useState('');
  const [isRecording, setIsRecording] = useState(false);
  const [isTranscribing, setIsTranscribing] = useState(false);
  const [agentCapable, setAgentCapable] = useState(true);
  const [agentCapableParams, setAgentCapableParams] = useState<number | null>(null);
  const textareaRef = React.useRef<HTMLTextAreaElement>(null);
  const mediaRecorderRef = React.useRef<MediaRecorder | null>(null);
  const audioChunksRef = React.useRef<Blob[]>([]);

  // Check model capability when provider/model changes
  useEffect(() => {
    if (!selectedProvider || selectedProvider === 'default') {
      setAgentCapable(true);
      return;
    }
    const idx = selectedProvider.indexOf(':');
    const provider = idx >= 0 ? selectedProvider.slice(0, idx) : selectedProvider;
    const model = idx >= 0 ? selectedProvider.slice(idx + 1) : '';

    // Cloud models (OpenAI, Anthropic, Gemini, etc.) are always capable
    const alwaysCapable = ['openai', 'anthropic', 'gemini', 'deepseek', 'openrouter', 'groq', 'together', 'fireworks', 'perplexity', 'mistral', 'cohere', 'xai'];
    if (alwaysCapable.includes(provider)) {
      setAgentCapable(true);
      setAgentCapableParams(null);
      return;
    }

    // For custom/ollama: consult the backend
    userAPI.getModelCapability(provider, model)
      .then(res => {
        setAgentCapable(res.data.agent_capable);
        setAgentCapableParams(res.data.est_params_b);
        // If the model is not capable and the agent was activated, disables
        if (!res.data.agent_capable && agentMode) {
          setAgentMode(false);
        }
      })
      .catch(() => {
        // In case of error, allows (fail-open)
        setAgentCapable(true);
      });
  }, [selectedProvider]);

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      const scrollHeight = textareaRef.current.scrollHeight;
      const maxHeight = 150; // Aproximadamente 6 linhas
      textareaRef.current.style.height = `${Math.min(scrollHeight, maxHeight)}px`;
    }
  }, [message]);

  const handleSend = (e?: React.FormEvent) => {
    e?.preventDefault();
    if (message.trim() && !isLoading) {
      onSendMessage(message);
      setMessage('');
      if (textareaRef.current) {
        textareaRef.current.style.height = 'auto';
      }
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const toggleRecording = async () => {
    if (isRecording) {
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
        mediaRecorderRef.current.stop();
      }
      setIsRecording(false);
    } else {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const mediaRecorder = new MediaRecorder(stream);
        mediaRecorderRef.current = mediaRecorder;
        audioChunksRef.current = [];

        mediaRecorder.ondataavailable = (e) => {
          if (e.data.size > 0) {
            audioChunksRef.current.push(e.data);
          }
        };

        mediaRecorder.onstop = async () => {
          setIsTranscribing(true);
          const audioBlob = new Blob(audioChunksRef.current, { type: 'audio/webm' });
          const formData = new FormData();
          formData.append('file', audioBlob, 'recording.webm');
          
          try {
            const res = await chatAPI.transcribeAudio(formData);
            if (res.data?.text) {
              setMessage((prev) => prev ? prev + ' ' + res.data.text : res.data.text);
            }
          } catch (e) {
            console.error('Error transcribing audio:', e);
            alert("Error transcribing audio.");
          } finally {
            setIsTranscribing(false);
          }
          
          // release microphone
          stream.getTracks().forEach(track => track.stop());
        };

        mediaRecorder.start();
        setIsRecording(true);
      } catch (err) {
        console.error("Error accessing microphone:", err);
        alert("Unable to access microphone.");
      }
    }
  };

  return (
    <div className="border-t border-slate-200 dark:border-slate-800 p-4 bg-white dark:bg-slate-900">
      {showSettings && (
        <div className="flex flex-wrap items-end gap-3 mb-3 p-3 bg-white dark:bg-slate-800/80 rounded-xl border border-slate-200 dark:border-slate-700 animate-in slide-in-from-bottom-2 fade-in duration-200">
          <div className="flex flex-col gap-1 flex-1 min-w-[200px] max-w-[300px]">
            <div className="flex items-center gap-1">
              <label className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 ml-1">Model</label>
              <HelpTooltip content="Defines the artificial intelligence model that will be used to process your questions and generate the answers." />
            </div>
            <HierarchicalModelSelector
              value={selectedProvider}
              onChange={setSelectedProvider}
              className="w-full h-8 px-2.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/50 text-xs focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500 transition-all outline-none"
            />
          </div>
          <div className="flex flex-col gap-1 w-28">
            <div className="flex items-center gap-1">
              <label className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 ml-1">Tokens</label>
              <HelpTooltip content="Limit of context tokens recovered for the query. More tokens = more information, but higher cost." />
            </div>
            <input
              type="number"
              min="2000"
              max="32000"
              step="1000"
              value={contextTokens}
              disabled={longContext}
              onChange={(e) => {
                const val = e.target.value;
                if (val === '') {
                  setContextTokens('' as any);
                } else {
                  setContextTokens(parseInt(val));
                }
              }}
              onBlur={() => {
                const parsed = parseInt(String(contextTokens));
                if (isNaN(parsed) || parsed < 2000) setContextTokens(2000);
                else if (parsed > 32000) setContextTokens(32000);
              }}
              className="w-full h-8 px-2.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/50 text-xs focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500 transition-all outline-none disabled:opacity-50 disabled:cursor-not-allowed"
            />
          </div>
          <div className="flex flex-col gap-1">
            <div className="flex items-center gap-1">
              <label className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 ml-1">Agent</label>
              <HelpTooltip content={
                agentCapable
                  ? "Enables structured reasoning (Agentic RAG) for more precise, validated answers."
                  : `Agent mode requires at least 3B parameters for reliable tool calling. This model has ${agentCapableParams ?? '?'}B.`
              } />
            </div>
            <button
              onClick={() => agentCapable && setAgentMode(!agentMode)}
              disabled={!agentCapable}
              className={`h-8 flex items-center justify-center gap-1.5 px-3 rounded-lg border transition-all ${
                !agentCapable
                  ? 'border-slate-200 bg-slate-50 text-slate-400 cursor-not-allowed opacity-60'
                  : agentMode
                    ? 'border-accent-200 bg-accent-50 text-accent-700 dark:border-accent-500/40 dark:bg-accent-900/20 dark:text-accent-300'
                    : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900/50 text-slate-500 hover:text-slate-900 dark:hover:bg-slate-800'
              }`}
              title={!agentCapable ? `Unavailable with ${agentCapableParams ?? '?'}B parameters (minimum: 3B)` : ''}
            >
              <Brain className={`w-3.5 h-3.5`} />
              <span className="text-xs font-medium">
                {!agentCapable ? 'Unavailable' : agentMode ? 'On' : 'Off'}
              </span>
            </button>
          </div>
          <div className="flex flex-col gap-1">
            <div className="flex items-center gap-1">
              <label className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 ml-1">ProofRAG</label>
              <HelpTooltip content="High precision mode with adverse verification. Decomposes the question in clans, seeks support and contradictions, verifies sufficiency and only generates response with evidence." />
            </div>
            <button
              onClick={() => setVcdMode(!vcdMode)}
              className={`h-8 flex items-center justify-center gap-1.5 px-3 rounded-lg border transition-all ${vcdMode
                ? 'border-accent-200 bg-accent-50 text-accent-700 dark:border-accent-500/40 dark:bg-accent-900/20 dark:text-accent-300'
                : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900/50 text-slate-500 hover:text-slate-900 dark:hover:bg-slate-800'
                }`}
            >
              <ShieldCheck className={`w-3.5 h-3.5`} />
              <span className="text-xs font-medium">{vcdMode ? 'On' : 'Off'}</span>
            </button>
          </div>
          <div className="flex flex-col gap-1">
            <div className="flex items-center gap-1">
              <label className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 ml-1">Long Context</label>
              <HelpTooltip content="Sends all documents as direct context to the template without using RAG. Ideal for long context models like Gemini Flash." />
            </div>
            <button
              onClick={() => {
                const newVal = !longContext;
                setLongContext(newVal);
                if (newVal) {
                  toast.warning("Warning: This mode focuses on the context of all your files, and can consume many tokens. It is advised to disable the irrelevant files on the 'Context Documents' button.", { duration: 8000 });
                }
              }}
              className={`h-8 flex items-center justify-center gap-1.5 px-3 rounded-lg border transition-all ${longContext
                ? 'border-accent-200 bg-accent-50 text-accent-700 dark:border-accent-500/40 dark:bg-accent-900/20 dark:text-accent-300'
                : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900/50 text-slate-500 hover:text-slate-900 dark:hover:bg-slate-800'
                }`}
            >
              <BookOpen className={`w-3.5 h-3.5`} />
              <span className="text-xs font-medium">{longContext ? 'On' : 'Off'}</span>
            </button>
          </div>
          <div className="flex flex-col gap-1">
            <div className="flex items-center gap-1">
              <label className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 ml-1">Graph</label>
              <HelpTooltip content="Activate Knowledge Graph search (PathRAG). When disabled, use only vector search + BM25 (Simple RAG)." />
            </div>
            <button
              onClick={() => setGraphMode(!graphMode)}
              className={`h-8 flex items-center justify-center gap-1.5 px-3 rounded-lg border transition-all ${graphMode
                ? 'border-accent-200 bg-accent-50 text-accent-700 dark:border-accent-500/40 dark:bg-accent-900/20 dark:text-accent-300'
                : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900/50 text-slate-500 hover:text-slate-900 dark:hover:bg-slate-800'
                }`}
            >
              <GitBranch className={`w-3.5 h-3.5`} />
              <span className="text-xs font-medium">{graphMode ? 'On' : 'Off'}</span>
            </button>
          </div>
        </div>
      )}

      {/* Documents Dropdown */}
      {showDocuments && setSelectedDocumentIds && availableDocuments.length > 0 && (
        <div className="flex flex-wrap items-end gap-3 mb-3 p-3 bg-white dark:bg-slate-800/80 rounded-xl border border-slate-200 dark:border-slate-700 animate-in slide-in-from-bottom-2 fade-in duration-200">
          <div className="flex flex-col gap-1 w-full">
            <div className="flex items-center gap-1 mb-1">
              <label className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 ml-1">Context Documents</label>
              <HelpTooltip content="Filter the documents. Leave empty to use all of the selected folder." />
              <span className="ml-auto text-[10px] font-semibold bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300 px-1.5 py-0.5 rounded-full">
                {selectedDocumentIds.length} / {availableDocuments.length}
              </span>
            </div>
            {/* Search field */}
            <div className="relative mb-1">
              <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-slate-400 pointer-events-none" />
              <input
                type="text"
                value={docSearch}
                onChange={(e) => setDocSearch(e.target.value)}
                placeholder="Search documents..."
                className="w-full h-7 pl-8 pr-7 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/50 text-xs text-slate-700 dark:text-slate-300 placeholder-slate-400 focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500 transition-all outline-none"
              />
              {docSearch && (
                <button
                  onClick={() => setDocSearch('')}
                  className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-300 transition-colors"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
            <div className="max-h-40 overflow-y-auto border border-slate-200 dark:border-slate-700 rounded-lg p-1.5 bg-slate-50 dark:bg-slate-900/50">
              <div className="space-y-0.5">
                {(() => {
                  const filtered = availableDocuments.filter(doc =>
                    !docSearch || doc.filename.toLowerCase().includes(docSearch.toLowerCase())
                  );
                  if (filtered.length === 0) {
                    return (
                      <div className="text-xs text-slate-400 dark:text-slate-500 text-center py-3">
                        No document found
                      </div>
                    );
                  }
                  return filtered.map(doc => {
                    const docIdStr = String(doc.id);
                    const isSelected = selectedDocumentIds.includes(docIdStr);
                    return (
                      <label key={docIdStr} className={`flex items-center gap-2.5 text-xs cursor-pointer p-1.5 rounded-lg transition-colors border ${isSelected
                        ? 'bg-blue-50/50 border-blue-200 dark:bg-blue-900/20 dark:border-blue-800/50 text-blue-900 dark:text-blue-100'
                        : 'bg-white border-transparent hover:bg-slate-100 dark:bg-slate-800 dark:hover:bg-slate-700/50 text-slate-700 dark:text-slate-300'
                        }`}>
                        <input
                          type="checkbox"
                          checked={isSelected}
                          onChange={(e) => {
                            if (e.target.checked) {
                              setSelectedDocumentIds([...selectedDocumentIds, docIdStr]);
                            } else {
                              setSelectedDocumentIds(selectedDocumentIds.filter(id => id !== docIdStr));
                            }
                          }}
                          className="rounded border-slate-200 text-blue-600 focus:ring-accent-500/20 focus:border-accent-500 w-3.5 h-3.5 dark:border-slate-600 dark:bg-slate-700 dark:checked:bg-blue-500 cursor-pointer"
                        />
                        <FileText className={`w-3.5 h-3.5 shrink-0 ${isSelected ? 'text-blue-500' : 'text-slate-400'}`} />
                        <span className="truncate flex-1" title={doc.filename}>{doc.filename}</span>
                      </label>
                    );
                  });
                })()}
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="relative flex items-end bg-slate-100/50 dark:bg-slate-700/50 backdrop-blur-sm rounded-xl border border-slate-200/50 dark:border-slate-600/50 transition-all focus-within:ring-2 focus-within:ring-blue-500/20 focus-within:border-blue-500/50">
        <button
          onClick={() => { setShowSettings(!showSettings); if (showDocuments) setShowDocuments(false); }}
          className={`p-3 self-center transition-colors rounded-xl outline-none ${showSettings
            ? 'text-blue-600 dark:text-blue-400'
            : 'text-slate-400 hover:text-slate-600 dark:hover:text-slate-200'
            }`}
          title="Settings"
        >
          <Settings2 className="w-5 h-5" />
        </button>

        {setSelectedDocumentIds && availableDocuments.length > 0 && (
          <button
            onClick={() => { setShowDocuments(!showDocuments); if (showSettings) setShowSettings(false); }}
            className={`relative p-3 self-center transition-colors rounded-xl outline-none ${showDocuments
              ? 'text-blue-600 dark:text-blue-400'
              : 'text-slate-400 hover:text-slate-600 dark:hover:text-slate-200'
              }`}
            title="Context Documents"
          >
            <FileText className="w-5 h-5" />
            {selectedDocumentIds.length > 0 && (
              <span className="absolute top-1.5 right-1.5 w-2 h-2 bg-blue-500 rounded-full border border-white dark:border-slate-700"></span>
            )}
          </button>
        )}

        {/* <button className="p-3 py-3 pl-1 pr-3 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 self-center">
          <Paperclip className="w-5 h-5" />
        </button> */}

        <textarea
          ref={textareaRef}
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={isTranscribing ? "Transscribing audio..." : isRecording ? "Writing audio... click to stop." : "Enter your message..."}
          disabled={isTranscribing}
          rows={1}
          className="flex-1 bg-transparent border-none focus:ring-0 outline-none p-3 text-sm resize-none text-slate-900 dark:text-slate-100 placeholder-slate-500 overflow-y-auto"
          style={{ minHeight: '48px' }}
        />

        <button 
          onClick={toggleRecording}
          disabled={isTranscribing}
          className={`p-3 self-center transition-colors rounded-xl outline-none ${
            isTranscribing ? 'text-slate-300 dark:text-slate-600' :
            isRecording ? 'text-red-500 hover:text-red-600 animate-pulse' : 
            'text-slate-400 hover:text-blue-600 dark:hover:text-blue-400'
          }`}
          title={isRecording ? "Stop Save" : "Send Audio (STT)"}
        >
          {isTranscribing ? <Loader2 className="w-5 h-5 animate-spin" /> : <Mic className="w-5 h-5" />}
        </button>

        {isLoading && onStop ? (
          <button
            onClick={onStop}
            className="p-2 mr-2 mb-2 bg-red-500 text-white rounded-lg hover:bg-red-600 transition-colors self-end"
            title="Stop Generation"
          >
            <Square className="w-4 h-4 fill-current" />
          </button>
        ) : (
          <button
            onClick={() => handleSend()}
            disabled={isLoading || !message.trim()}
            className="p-2 mr-2 mb-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors self-end"
          >
            <Send className="w-4 h-4" />
          </button>
        )}
      </div>
    </div >
  );
};

export default ChatInput;
