export interface Variable {
    id: string;
    name: string;
    prompt: string;
    retrieval_query?: string;
    group_id: string;
    order_index: number;
    value?: string;
    provider?: string;
    model?: string;
    isGenerating?: boolean;
    isThinking?: boolean;
    thinkingSteps?: any[];
    chunk_ids?: string[];
    document_ids?: string[]; // Arrays of document IDs to restrict search
    contextData?: any;
    retrievalMeta?: any;
    context_tokens?: number;
    isAgentMode?: boolean;
}

export interface PromptGroup {
    id: string;
    folder_id?: string;
    template_id?: string;
    output_filename?: string;
    output_folder_id?: string;
    system_prompt?: string;
    variables?: Variable[];
    // Add other fields as needed based on usePrompt
}

export interface OptionItem {
    label: string;
    value: string | number;
}
