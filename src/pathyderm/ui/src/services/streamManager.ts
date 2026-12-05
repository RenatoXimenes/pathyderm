/**
 * Stream Manager — Singleton that persists SSE chat streams outside of React lifecycle.
 *
 * When a user switches threads mid-stream, the stream keeps running in the background.
 * The UI subscribes/unsubscribes as the active threadId changes.
 */

import { chatAPI } from './api';
import { ThinkingStep } from '../components/chat/ThinkingSteps';

export interface StreamMessage {
    id: string;
    content: string;
    isUser: boolean;
    timestamp: string;
    chatId?: string | null;
    isThinking?: boolean;
    thinkingSteps?: ThinkingStep[];
    sources?: any[];
    retrievalMeta?: any;
    modelName?: string | null;
    /** Set to true after citation_fix injects the corrected answer.
     *  When true, subsequent token events are ignored to prevent duplication. */
    _citationFixApplied?: boolean;
}

interface StreamState {
    messages: StreamMessage[];
    sending: boolean;
    abortController: AbortController | null;
}

type Listener = (messages: StreamMessage[], sending: boolean) => void;

class StreamManager {
    private streams: Map<string, StreamState> = new Map();
    private listeners: Map<string, Set<Listener>> = new Map();

    /** Get current state for a thread, or null if none tracked */
    getThreadState(threadUuid: string): StreamState | null {
        return this.streams.get(threadUuid) || null;
    }

    /** Check if a thread has an active (sending) stream */
    isSending(threadUuid: string): boolean {
        return this.streams.get(threadUuid)?.sending ?? false;
    }

    /** Subscribe to updates for a specific thread */
    subscribe(threadUuid: string, listener: Listener): () => void {
        if (!this.listeners.has(threadUuid)) {
            this.listeners.set(threadUuid, new Set());
        }
        this.listeners.get(threadUuid)!.add(listener);

        // Immediately emit current state
        const state = this.streams.get(threadUuid);
        if (state) {
            listener(state.messages, state.sending);
        }

        // Return unsubscribe function
        return () => {
            this.listeners.get(threadUuid)?.delete(listener);
        };
    }

    private notify(threadUuid: string) {
        const state = this.streams.get(threadUuid);
        if (!state) return;
        const listeners = this.listeners.get(threadUuid);
        if (listeners) {
            Array.from(listeners).forEach(listener => {
                listener(state.messages, state.sending);
            });
        }
    }

    /** Set initial messages for a thread (e.g., from fetchMessages) */
    setMessages(threadUuid: string, messages: StreamMessage[]) {
        const existing = this.streams.get(threadUuid);
        if (existing && existing.sending) {
            // Don't overwrite if a stream is active — would lose in-flight data
            return;
        }
        this.streams.set(threadUuid, {
            messages,
            sending: false,
            abortController: null,
        });
        this.notify(threadUuid);
    }

    /** Clear stored state for a thread */
    clearThread(threadUuid: string) {
        const state = this.streams.get(threadUuid);
        if (state?.abortController) {
            state.abortController.abort();
        }
        this.streams.delete(threadUuid);
        this.listeners.delete(threadUuid);
    }

    /** Abort the active stream for a thread */
    abortStream(threadUuid: string) {
        const state = this.streams.get(threadUuid);
        if (state?.abortController) {
            state.abortController.abort();
            state.abortController = null;
        }
    }

    /** Start a streaming request for a thread. Persists independently of React. */
    async startStream(
        threadUuid: string,
        userMessage: StreamMessage,
        assistantMessage: StreamMessage,
        params: {
            content: string;
            provider: string | null;
            model: string | null;
            maxTokens: number | null;
            historyLimit: number | null;
            folderId: string | null;
            contextTokens: number | null;
            agentMode: boolean;
            vcdMode: boolean;
            documentIds: string[] | null;
            longContext: boolean;
            graphMode: boolean;
        }
    ): Promise<void> {
        // Initialize state
        const abortController = new AbortController();
        const existingState = this.streams.get(threadUuid);
        const existingMessages = existingState?.messages || [];

        const state: StreamState = {
            messages: [...existingMessages, userMessage, assistantMessage],
            sending: true,
            abortController,
        };
        this.streams.set(threadUuid, state);
        this.notify(threadUuid);

        const assistantMsgId = assistantMessage.id;

        const updateAssistantMsg = (updater: (msg: StreamMessage) => StreamMessage) => {
            const currentState = this.streams.get(threadUuid);
            if (!currentState) return;
            currentState.messages = currentState.messages.map(msg =>
                msg.id === assistantMsgId ? updater({ ...msg }) : msg
            );
            this.notify(threadUuid);
        };

        try {
            await chatAPI.streamChatToThread(
                threadUuid,
                params.content,
                (event) => {
                    updateAssistantMsg(msg => {
                        if (event.type === 'thinking') {
                            const step = event.step;
                            const existingStepIndex = msg.thinkingSteps?.findIndex(
                                (s: ThinkingStep) => s.id === step.id
                            );
                            msg.isThinking = true;

                            if (existingStepIndex !== undefined && existingStepIndex !== -1) {
                                const newSteps = [...(msg.thinkingSteps || [])];
                                const prevStep = newSteps[existingStepIndex];

                                if (step.type === 'reasoning' && step.type !== 'llm_call') {
                                    newSteps[existingStepIndex] = { ...prevStep, ...step };
                                } else {
                                    const previousItems = Array.isArray(prevStep.items) ? prevStep.items : [];
                                    const incomingItems = Array.isArray(step.items) ? step.items : [];
                                    // Only use merged items if incoming has content; don't let empty arrays overwrite
                                    const mergedItems = incomingItems.length > 0
                                        ? [...previousItems, ...incomingItems].filter(
                                            (item: any, index: number, arr: any[]) => index === 0 || item !== arr[index - 1]
                                        )
                                        : previousItems;
                                    // Filter out undefined/null values from incoming step to avoid
                                    // overwriting prevStep's input/tool with undefined
                                    const cleanStep: any = {};
                                    for (const [k, v] of Object.entries(step)) {
                                        if (v !== undefined && v !== null) cleanStep[k] = v;
                                    }
                                    // Deep merge metadata objects
                                    const mergedMetadata = (prevStep.metadata || cleanStep.metadata)
                                        ? { ...(prevStep.metadata || {}), ...(cleanStep.metadata || {}) }
                                        : undefined;
                                    newSteps[existingStepIndex] = {
                                        ...prevStep,
                                        ...cleanStep,
                                        // Preserve hierarchy and identity from original step if not in update
                                        input: cleanStep.input ?? prevStep.input,
                                        tool: cleanStep.tool ?? prevStep.tool,
                                        agent: cleanStep.agent ?? prevStep.agent,
                                        depth: cleanStep.depth ?? prevStep.depth,
                                        metadata: mergedMetadata,
                                        items: mergedItems,
                                    };
                                }
                                msg.thinkingSteps = newSteps;
                            } else {
                                msg.thinkingSteps = [...(msg.thinkingSteps || []), step];
                            }
                        } else if (event.type === 'token') {
                            // Skip tokens if citation_fix already injected the definitive answer
                            if (!msg._citationFixApplied) {
                                msg.content += event.content;
                            }
                            const hasRunningSteps = (msg.thinkingSteps || []).some(
                                (step: ThinkingStep) => step.status === 'in_progress'
                            );
                            msg.isThinking = hasRunningSteps;
                        } else if (event.type === 'context') {
                            msg.sources = event.data;
                        } else if (event.type === 'meta') {
                            const currentMeta = msg.retrievalMeta || {};
                            msg.retrievalMeta = { ...currentMeta, ...event.data, model: params.model || params.provider };
                        } else if (event.type === 'error') {
                            msg.content += `\n\n[Error: ${event.content}]`;
                            msg.isThinking = false;
                        } else if (event.type === 'citation_fix') {
                            // CiteFix: Backend emits `fixed_text` with the corrected answer.
                            // Reset content and inject the fixed text directly so the user
                            // sees the clean version instead of stale token accumulation.
                            // Also close any lingering in_progress thinking steps.
                            const fixedText = event.fixed_text || event.text;
                            if (fixedText) {
                                msg.content = fixedText;
                                msg._citationFixApplied = true;
                                msg.isThinking = false;
                                msg.thinkingSteps = (msg.thinkingSteps || []).map(
                                    (step: ThinkingStep) =>
                                        step.status === 'in_progress'
                                            ? { ...step, status: 'completed' as const }
                                            : step
                                );
                            }
                        } else if (event.type === 'message_id') {
                            msg.chatId = event.id;
                        } else if (event.type === 'suggestion') {
                            // Backend suggestion (e.g. "use agent mode for counting")
                            // Render as a special thinking step so it appears inline.
                            const suggestionStep: ThinkingStep = {
                                id: `suggestion_${Date.now()}`,
                                type: 'reasoning',
                                title: event.content || 'Suggestion',
                                status: 'completed',
                                items: [],
                            };
                            msg.thinkingSteps = [...(msg.thinkingSteps || []), suggestionStep];
                        }

                        return msg;
                    });
                },
                params.provider === 'default' ? null : params.provider,
                params.model,
                params.maxTokens,
                params.historyLimit,
                params.folderId,
                params.contextTokens,
                abortController.signal,
                params.agentMode,
                params.vcdMode,
                params.documentIds,
                params.longContext,
                params.graphMode
            );

            // Stream completed — mark all steps as completed
            updateAssistantMsg(msg => {
                msg.isThinking = false;
                msg.thinkingSteps = (msg.thinkingSteps || []).map((step: ThinkingStep) =>
                    step.status === 'in_progress' ? { ...step, status: 'completed' as const } : step
                );
                return msg;
            });
        } catch (error: any) {
            if (error.name === 'AbortError') {
                updateAssistantMsg(msg => {
                    msg.thinkingSteps = (msg.thinkingSteps || []).map((step: ThinkingStep) =>
                        step.status === 'in_progress'
                            ? { ...step, status: 'error' as const, output: 'Aborted' }
                            : step
                    );
                    msg.content += '\n\n[Generation interrupted]';
                    msg.isThinking = false;
                    return msg;
                });
            } else {
                console.error('StreamManager: error in stream', error);
                updateAssistantMsg(msg => {
                    msg.content += '\n\nSorry, an error occurred while processing your message.';
                    msg.isThinking = false;
                    return msg;
                });
            }
        } finally {
            const currentState = this.streams.get(threadUuid);
            if (currentState) {
                currentState.sending = false;
                currentState.abortController = null;
                this.notify(threadUuid);
            }
        }
    }
}

// Singleton export
const streamManager = new StreamManager();
export default streamManager;
