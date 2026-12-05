
import axios, { AxiosInstance, InternalAxiosRequestConfig, AxiosResponse, AxiosError } from 'axios';

// Get API URL from environment variable or use default
const API_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

// Create axios instance with base URL
const api: AxiosInstance = axios.create({
  baseURL: API_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Add request interceptor to add auth token to requests
api.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const token = localStorage.getItem('token');
    if (token) {
      if (config.headers) {
        config.headers.Authorization = `Bearer ${token}`;
      }
    }
    return config;
  },
  (error: AxiosError) => {
    return Promise.reject(error);
  }
);

// Add response interceptor to handle errors
api.interceptors.response.use(
  (response: AxiosResponse) => {
    return response;
  },
  (error: AxiosError) => {
    // Handle 401 Unauthorized errors
    if (error.response && error.response.status === 401) {
      localStorage.removeItem('token');
      window.location.href = '/login';
    }
    return Promise.reject(error);
  }
);

// Silent axios instance: same auth headers but does NOT logout on 401
// Used for optional integrations like Google Drive where missing token is expected.
const apiSilent: AxiosInstance = axios.create({
  baseURL: API_URL,
  headers: { 'Content-Type': 'application/json' },
});
apiSilent.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = localStorage.getItem('token');
  if (token && config.headers) config.headers.Authorization = `Bearer ${token}`;
  return config;
});
apiSilent.interceptors.response.use(
  (response: AxiosResponse) => response,
  (error: AxiosError) => Promise.reject(error)
);

// Auth API
export const authAPI = {
  login: (username: string, password: string) => {
    const params = new URLSearchParams();
    params.append('username', username);
    params.append('password', password);
    // Use a separate axios instance to avoid default JSON Content-Type
    return axios.post(`${API_URL}/token`, params.toString(), {
      headers: {
        'Content-Type': 'application/x-www-form-urlencoded',
      },
    });
  },
  register: (userData: any) => api.post('/register', userData),
  getCurrentUser: () => api.get('/users/me'),
};

// User API
export const userAPI = {
  updateTheme: (theme: string) => api.post('/users/theme', { theme }),
  getSettings: () => api.get('/users/settings'),
  updateSettings: (settings: any) => api.put('/users/settings', settings),
  getAPISettings: () => api.get('/users/settings/api'),
  updateAPISettings: (settings: any) => api.post('/users/settings/api', settings),
  testAPIConnection: (testData: any) => api.post('/users/settings/api/test', testData),
  getOpenRouterModels: () => api.get('/users/settings/api/openrouter-models'),
  getModels: (provider: string, apiKey?: string, baseUrl?: string, modelType: string = 'chat') => api.get('/users/settings/api/models', { params: { provider, api_key: apiKey, base_url: baseUrl, model_type: modelType } }),
  getRerankerModels: () => api.get('/users/settings/reranker-models'),
  getPrompts: () => api.get('/users/settings/prompts'),
  updatePrompt: (name: string, content: string) => api.put(`/users/settings/prompts/${name}`, { content }),
  deletePrompt: (name: string) => api.delete(`/users/settings/prompts/${name}`),
  getModelCapability: (provider: string, model: string) =>
    api.get('/users/model-capability', { params: { provider, model } }),
};

// Chat API
export const chatAPI = {
  // Thread endpoints
  getThreads: () => api.get('/chats/threads'),
  getRecentThreads: () => api.get('/chats/recent'),
  createThread: (title?: string, folderId?: string | null) => api.post('/chats/threads', { title, folder_id: folderId }),
  getThread: (uuid: string) => api.get(`/chats/threads/${uuid}`),
  updateThread: (uuid: string, title?: string, folderId?: string | null) => api.put(`/chats/threads/${uuid}`, { title, folder_id: folderId }),
  deleteThread: (uuid: string) => api.delete(`/chats/threads/${uuid}`),

  // Chat endpoints
  getChats: () => api.get('/chats'),
  createChat: (data: string | any) => {
    // Handle both string and object formats
    if (typeof data === 'string') {
      return api.post('/chats', { message: data });
    }
    return api.post('/chats', data);
  },
  sendChatToThread: (threadUuid: string, message: string, llmProvider: string | null = null, model: string | null = null, maxTokens: number | null = null, historyLimit: number | null = null, folderId: string | null = null, contextTokens: number | null = null, agentMode: boolean = false, documentIds: string[] | null = null, longContext: boolean = false, vcdMode: boolean = false) => {
    const payload: any = {
      message,
      thread_uuid: threadUuid,
      agent_mode: agentMode,
      long_context: longContext,
      vcd_mode: vcdMode
    };

    if (llmProvider) payload.llm_provider = llmProvider;
    if (model) payload.model = model;
    if (maxTokens) payload.max_tokens = maxTokens;
    if (historyLimit !== null) payload.history_limit = historyLimit;
    if (folderId) payload.folder_id = folderId;
    if (contextTokens) payload.max_token_for_text_unit = contextTokens;
    if (documentIds && documentIds.length > 0) payload.document_ids = documentIds;

    return api.post(`/chats/chat/${threadUuid}`, payload);
  },
  streamChatToThread: async (
    threadUuid: string,
    message: string,
    onEvent: (event: any) => void,
    llmProvider: string | null = null,
    model: string | null = null,
    maxTokens: number | null = null,
    historyLimit: number | null = null,
    folderId: string | null = null,
    contextTokens: number | null = null,
    signal?: AbortSignal,
    agentMode: boolean = false,
    vcdMode: boolean = false,
    documentIds: string[] | null = null,
    longContext: boolean = false,
    graphMode: boolean = true
  ) => {
    const payload: any = {
      message,
      thread_uuid: threadUuid,
      agent_mode: agentMode,
      vcd_mode: vcdMode,
      long_context: longContext,
      graph_mode: graphMode
    };

    if (llmProvider) payload.llm_provider = llmProvider;
    if (model) payload.model = model;
    if (maxTokens) payload.max_tokens = maxTokens;
    if (historyLimit !== null) payload.history_limit = historyLimit;
    if (folderId) payload.folder_id = folderId;
    if (contextTokens) payload.max_token_for_text_unit = contextTokens;
    if (documentIds && documentIds.length > 0) payload.document_ids = documentIds;

    const token = localStorage.getItem('token');
    const response = await fetch(`${API_URL}/chats/chat/${threadUuid}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': token ? `Bearer ${token}` : ''
      },
      body: JSON.stringify(payload),
      signal
    });

    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }

    const reader = response.body?.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    if (reader) {
      try {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          const chunk = decoder.decode(value, { stream: true });
          buffer += chunk;

          const lines = buffer.split('\n');
          buffer = lines.pop() || ''; // Keep the last incomplete line in buffer

          for (const line of lines) {
            if (line.trim()) {
              try {
                const event = JSON.parse(line);
                onEvent(event);

                // Check for termination events
                if (event.type === 'session.idle' || event.type === 'session.error' || event.type === 'error' || event.type === 'done') {
                  console.log('Stream termination event received:', event.type);
                  await reader.cancel();
                  return;
                }
              } catch (e) {
                console.error('Error parsing JSON event:', e);
              }
            }
          }
        }

        if (buffer.trim()) {
          try {
            const event = JSON.parse(buffer);
            onEvent(event);
          } catch (e) {
            console.error('Error parsing trailing JSON event:', e);
          }
        }
      } catch (error: any) {
        if (error.name === 'AbortError') {
          console.log('Stream aborted by user');
          throw error; // Re-throw to be caught by caller
        }
        console.error('Error reading stream:', error);
        throw error;
      } finally {
        try {
          await reader.cancel();
        } catch (e) {
          // Ignore cancel errors
        }
      }
    }
  },
  getChat: (id: string) => api.get(`/chats/${id}`),
  getCitationContent: (chatId: string, citationIndex: number | string, filename?: string, page?: string | number, line?: number) => {
    const params: any = {};
    if (filename) params.filename = filename;
    if (page) params.page = page;
    if (line !== undefined) params.line = line;
    return api.get(`/chats/citation-content/${chatId}/${citationIndex}`, { params });
  },
  transcribeAudio: (formData: FormData) => {
    return api.post('/chats/transcribe', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    });
  },
  getNamespaceMemory: (namespace: string) => api.get(`/chats/namespace-memory/${namespace}`),
  updateNamespaceMemory: (namespace: string, facts: string[], validIds: string[]) => 
    api.put(`/chats/namespace-memory/${namespace}`, { facts, valid_ids: validIds }),
};

// Document API
export const documentAPI = {
  getDocuments: (folderId: string | null = null) => {
    const params: any = {};
    if (folderId) params.folder_id = folderId;
    return api.get('/documents', { params });
  },
  uploadDocument: (formData: FormData, onUploadProgress: (progressEvent: any) => void) => {
    // For backward compatibility, handle both the new /upload endpoint and the old endpoint
    return api.post('/documents/upload', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      onUploadProgress,
    }).catch(error => {
      // If the old endpoint fails, try the new one
      throw error;
    });
  },
  suggestEntityTypes: (formData: FormData) => {
    return api.post('/documents/suggest-entity-types', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    });
  },
  getDocument: (id: string) => api.get(`/documents/${id}`),
  getDocumentStatus: (id: string) => api.get(`/documents/${id}/status`),
  getDocumentContent: (id: string) => {
    const token = localStorage.getItem('token');
    return api.get(`/documents/${id}/content?t=${Date.now()}`, {
      responseType: 'blob',
      headers: token ? { 'Authorization': `Bearer ${token}` } : {}
    });
  },

  getDocumentExtractedText: (id: string) => api.get(`/documents/${id}/extracted`),
  lookupDocument: (hashId: string) => api.get(`/documents/lookup/${hashId}`),
  downloadDocument: (id: string, name: string) => 
    api.get(`/documents/${id}/download`, { responseType: 'blob' }),
  reprocessDocument: (id: string, params?: { max_pages_limit?: number | string }) => 
    api.post(`/documents/${id}/reprocess`, null, { params }),
  getDocumentHashStatus: (docHashId: string) => api.get(`/documents/hash/${docHashId}/status`),
  deleteDocument: (id: string) => api.delete(`/documents/${id}`),
  deleteAllDocuments: (folderId: string | null = null) => {
    const params: any = {};
    if (folderId) params.folder_id = folderId;
    return api.delete('/documents/all', { params });
  },
  getCitationContent: (filename: string, page: string | number, folderId?: string) => {
    return api.get('/documents/citation-content', {
      params: { filename, page, folder_id: folderId }
    });
  },
  searchDocuments: (query: string, options?: {
    case_sensitive?: boolean;
    whole_word?: boolean;
    regex?: boolean;
    folder_id?: string | null;
    document_ids?: string[];
  }) => api.post('/documents/search', {
    query,
    case_sensitive: options?.case_sensitive || false,
    whole_word: options?.whole_word || false,
    regex: options?.regex || false,
    folder_id: options?.folder_id || null,
    document_ids: options?.document_ids || null,
  }),
};

// Knowledge Graph API
export const knowledgeGraphAPI = {
  getGraph: (folderId: string | null = null) => {
    const params: any = {};
    if (folderId) params.folder_id = folderId;
    return api.get('/knowledge-graph', { params });
  },
  queryGraph: (query: string, folderId: string | null = null, topK: number = 20) => {
    const params: any = {};
    if (folderId) params.folder_id = folderId;
    return api.post('/knowledge-graph/query', { query, top_k: topK }, { params });
  },
  deduplicate: (threshold = 0.9) => api.post('/knowledge-graph/deduplicate', null, { params: { threshold } }), // Deprecated/Legacy
  analyzeDeduplication: (threshold: number = 0.9, mode: string = "hybrid", llmModel: string = "", folderId: string | null = null) => {
    const params: any = { threshold, mode };
    if (folderId) params.folder_id = folderId;
    if (llmModel) {
      const idx = llmModel.indexOf(':');
      const [provider, model] = idx >= 0 ? [llmModel.slice(0, idx), llmModel.slice(idx + 1)] : [llmModel, ''];
      params.llm_provider = provider;
      params.llm_model = model;
    }
    return api.post('/knowledge-graph/deduplicate/analyze', null, { params });
  },
  applyDeduplication: (merges: any, folderId: string | null = null) => {
    const params: any = {};
    if (folderId) params.folder_id = folderId;
    return api.post('/knowledge-graph/deduplicate/apply', merges, { params });
  },
};

// Folder API
export const folderAPI = {
  createFolder: (name: string) => api.post('/folders/', { name }),
  getFolders: () => api.get('/folders/'),
  deleteFolder: (id: string) => api.delete(`/folders/${id}`),
  updateFolder: (
    id: string | number,
    patch: { name?: string; fact_triples_enabled?: boolean | null }
  ) => api.patch(`/folders/${id}`, patch),
};

// Prompt API
export const promptAPI = {
  getVariables: (groupId: string) => api.get('/prompts/variables', { params: { group_id: groupId } }),
  createVariable: (data: any) => api.post('/prompts/variables', data),
  updateVariable: (id: string, data: any) => api.put(`/prompts/variables/${id}`, data),
  deleteVariable: (id: string) => api.delete(`/prompts/variables/${id}`),
  generateValue: (data: {
    prompt: string,
    retrieval_query?: string,
    folder_id?: number | null,
    provider?: string,
    model?: string,
    chunk_count?: number,
    max_token_for_text_unit?: number,
    document_ids?: string[],
    system_prompt?: string,
    variables?: any[],
    agentMode?: boolean,
    form_response_id?: string
  }) => api.post('/prompts/generate', data),

  generateValueStream: async (data: {
    prompt: string,
    retrieval_query?: string,
    folder_id?: number | null,
    provider?: string,
    model?: string,
    chunk_count?: number,
    max_token_for_text_unit?: number,
    document_ids?: string[],
    system_prompt?: string,
    variables?: any[],
    agentMode?: boolean,
    form_response_id?: string
  }, onEvent: (event: any) => void) => {
    const token = localStorage.getItem('token');
    const response = await fetch(`${API_URL}/prompts/generate/stream`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': token ? `Bearer ${token}` : ''
      },
      body: JSON.stringify(data)
    });

    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }

    const reader = response.body?.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    if (reader) {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        const chunk = decoder.decode(value, { stream: true });
        buffer += chunk;

        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        for (const line of lines) {
          if (!line.trim()) continue;
          try {
            const event = JSON.parse(line);
            onEvent(event);
          } catch (e) {
            console.error('Error parsing prompt stream event:', e);
          }
        }
      }

      if (buffer.trim()) {
        try {
          const event = JSON.parse(buffer);
          onEvent(event);
        } catch (e) {
          console.error('Error parsing trailing prompt stream event:', e);
        }
      }
    }
  },

  // Groups
  getGroups: () => api.get('/prompts/groups'),
  createGroup: (data: any) => api.post('/prompts/groups', data),
  updateGroup: (id: string, data: any) => api.put(`/prompts/groups/${id}`, data),
  deleteGroup: (id: string) => api.delete(`/prompts/groups/${id}`),

  // Templates
  getTemplates: () => api.get('/prompts/templates'),
  createTemplate: (data: any) => api.post('/prompts/templates', data),
  deleteTemplate: (id: string) => api.delete(`/prompts/templates/${id}`),
  generateDocument: (data: any) => api.post('/prompts/generate-document', data),
  importVariables: (data: any) => api.post('/prompts/import-variables', data),
  getTemplateVariables: (templateId: string) => api.get(`/prompts/template-variables/${templateId}`),
};

// Admin API
export const adminAPI = {
  clearDatabase: (target = 'all') => api.delete('/admin/database', { params: { target } }),

  // Benchmark
  listBenchmarkReports: (limit = 50) => api.get('/admin/benchmark/reports', { params: { limit } }),
  listBenchmarkDatasets: () => api.get('/admin/benchmark/datasets'),
  getBenchmarkPublicSources: () => api.get('/admin/benchmark/public-sources'),
  listBenchmarkAdapters: () => api.get('/admin/benchmark/adapters'),
  getLatestBenchmarkSuite: () => api.get('/admin/benchmark/suite/latest'),
  getLatestBenchmarkRagas: () => api.get('/admin/benchmark/ragas/latest'),
  listBenchmarkRagasReports: (limit = 30) => api.get('/admin/benchmark/ragas/reports', { params: { limit } }),
  runBenchmarkSuite: (data: any) => api.post('/admin/benchmark/suite/run', data),
  runBenchmarkRagas: (data: any) => api.post('/admin/benchmark/ragas/run', data),
  uploadBenchmarkDataset: (name: string, file: File) => {
    const formData = new FormData();
    formData.append('file', file);
    return api.post(`/admin/benchmark/datasets/${name}`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' }
    });
  },
};

export const evalAPI = {
  runComprehensive: (systems: string[], limit: number) =>
    api.post('/eval/comprehensive', { systems, limit }),
};

// Forms API
export const formsAPI = {
  createForm: (data: any) => api.post('/forms', data),
  getForms: (folderId: string | null = null) => {
    const params: any = {};
    if (folderId) params.folder_id = folderId;
    return api.get('/forms', { params });
  },
  getForm: (id: string) => api.get(`/forms/${id}`),
  updateForm: (id: string, data: any) => api.put(`/forms/${id}`, data),
  deleteForm: (id: string) => api.delete(`/forms/${id}`),

  // Responses
  submitResponse: (formId: string, data: any) => api.post(`/forms/${formId}/responses`, data),
  createResponseAsOwner: (formId: string, data: any) => api.post(`/forms/${formId}/responses/owner`, data),
  updateResponse: (responseId: string, data: any) => api.put(`/forms/responses/${responseId}`, data),
  getPublicForms: () => api.get('/forms/public'),
  getPublicForm: (formId: string) => api.get(`/forms/public/${formId}`),
  getPublicResponses: (formId: string) => api.get(`/forms/public/${formId}/responses`),
  getResponses: (formId: string) => api.get(`/forms/${formId}/responses`),
  getResponsesMetadata: (formId: string) => api.get(`/forms/${formId}/responses/metadata`),
  getAllResponses: () => api.get('/forms/responses/all'),
  getResponse: (responseId: string) => api.get(`/forms/responses/${responseId}`),
  deleteResponse: (responseId: string) => api.delete(`/forms/responses/${responseId}`),
  generateSchema: (data: any) => api.post('/forms/generate-schema', data)
};

// Drive API
export const driveAPI = {
  list: (folderId: string | null) =>
    apiSilent.get(`/drive/list${folderId ? `?folder_id=${folderId}` : ''}`),
  importFiles: (fileIds: string[], folderId: string | null) =>
    apiSilent.post(`/drive/import${folderId ? `?folder_id=${folderId}` : ''}`, fileIds),
  listFolders: () => apiSilent.get('/drive/folders'),
  createFolder: (name: string, parentId?: string | null) => apiSilent.post('/drive/folders', { name, parent_id: parentId })
};

export default api;
