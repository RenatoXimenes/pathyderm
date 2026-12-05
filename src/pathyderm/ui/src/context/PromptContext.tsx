
import React, { createContext, useState, useContext, useEffect, useCallback, useRef } from 'react';
import { promptAPI, userAPI, folderAPI } from '../services/api';
import { toast } from 'sonner';
import { ThinkingStep } from '../components/chat/ThinkingSteps';

interface Group {
    id: string;
    name: string;
    template_id?: string;
    folder_id?: string | null;
    output_filename?: string;
    output_folder_id?: string;
    system_prompt?: string;
    auto_extract_arrays?: boolean;
}

interface Variable {
    id: string;
    name: string;
    prompt: string;
    retrieval_query?: string;
    value?: string;
    group_id: string;
    folder_id?: number | null;
    provider?: string;
    model?: string;
    isGenerating?: boolean;
    contextData?: any; // Parsed object for UI
    context_data?: string; // JSON string for persistence
    chunk_ids?: string[];
    document_ids?: string[];
    retrievalMeta?: any;
    context_tokens?: number;
    isAgentMode?: boolean;
    thinkingSteps?: ThinkingStep[];
    isThinking?: boolean;
    position?: number;
    extracted_from?: string;
}

interface Template {
    id: string;
    name: string;
    template_id?: string;
}

interface FormContextData {
    id: string;
    name: string;
}

interface FormInstanceContextData {
    id: string;
    form_id?: string;
    created_at: string;
    data?: Record<string, any> | null;
}

interface PromptContextType {
    groups: Group[];
    selectedGroup: Group | null;
    setSelectedGroup: (group: Group | null) => void;
    variables: Variable[];
    setVariables: React.Dispatch<React.SetStateAction<Variable[]>>;
    selectedFormResponseId: string | null;
    setSelectedFormResponseId: (id: string | null) => void;

    // Forms Integration
    forms: FormContextData[];
    formInstances: FormInstanceContextData[];
    loadFormInstances: (formId: string) => Promise<void>;
    setFormInstances: React.Dispatch<React.SetStateAction<FormInstanceContextData[]>>;

    templates: { label: string; value: string }[];
    allTemplates: Template[];
    folders: { label: string; value: string }[];
    loading: boolean;
    loadInitialData: () => Promise<void>;
    createGroup: (name: string) => Promise<boolean>;
    deleteGroup: (id: string) => Promise<boolean>;
    updateGroup: (groupId: string, data: Partial<Group>) => Promise<void>;
    createVariable: (variableData: any) => Promise<Variable>;
    updateVariable: (id: string, data: Partial<Variable>) => Promise<void>;
    deleteVariable: (id: string) => Promise<void>;
    loadVariables: (groupId: string) => Promise<void>;
    activeGenerations: Record<string, Variable>;
    generateVariable: (variable: Variable, systemPrompt: string) => Promise<void>;
    globalWebhookUrl: string;
}

const PromptContext = createContext<PromptContextType | undefined>(undefined);

export const usePrompt = () => {
    const context = useContext(PromptContext);
    if (!context) throw new Error('usePrompt must be used within PromptProvider');
    return context;
};

export const PromptProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
    const [globalWebhookUrl, setGlobalWebhookUrl] = useState<string>('');
    const [groups, setGroups] = useState<Group[]>([]);
    const [selectedGroup, setSelectedGroup] = useState<Group | null>(null);
    const [variables, setVariables] = useState<Variable[]>([]);
    const [templates, setTemplates] = useState<{ label: string; value: string }[]>([]);
    const [allTemplates, setAllTemplates] = useState<Template[]>([]);
    const [folders, setFolders] = useState<{ label: string; value: string }[]>([]);
    const [loading, setLoading] = useState(false);

    // Forms Integration State
    const [forms, setForms] = useState<FormContextData[]>([]);
    const [formInstances, setFormInstances] = useState<FormInstanceContextData[]>([]);
    const [selectedFormResponseId, setSelectedFormResponseId] = useState<string | null>(null);
    const formInstancesRequestSeqRef = useRef(0);

    const [activeGenerations, setActiveGenerations] = useState<Record<string, Variable>>({});
    const activeGenerationsRef = useRef<Record<string, Variable>>({});

    const loadInitialData = useCallback(async () => {
        setLoading(true);
        try {
            // Import formsAPI locally to avoid circular dependencies if it occurs, but we can use the top level if it's there
            const { formsAPI } = require('../services/api');
            const [groupsRes, templatesRes, settingsRes, foldersRes, formsRes] = await Promise.all([
                promptAPI.getGroups(),
                promptAPI.getTemplates(),
                userAPI.getAPISettings(),
                folderAPI.getFolders(),
                formsAPI.getForms()
            ]);

            setGroups(groupsRes.data);
            setAllTemplates(templatesRes.data);
            setTemplates(templatesRes.data.map((t: any) => ({ label: t.name, value: t.id })));
            setFolders(foldersRes.data.folders.map((f: any) => ({ label: f.name, value: f.id })));

            // Populate Forms
            if (formsRes.data) {
                setForms(formsRes.data.map((f: any) => ({ id: f.id, name: f.name })));
            }

            if (settingsRes.data?.app_script_webhook_url) {
                setGlobalWebhookUrl(settingsRes.data.app_script_webhook_url);
            }

            if (groupsRes.data.length > 0 && !selectedGroup) {
                setSelectedGroup(groupsRes.data[0]);
            }
        } catch (error) {
            console.error("Error loading initial data:", error);
            // toast.error("Error when loading initial data");
        } finally {
            setLoading(false);
        }
    }, [selectedGroup]);

    const loadFormInstances = useCallback(async (formId: string) => {
        if (!formId) {
            formInstancesRequestSeqRef.current += 1;
            setFormInstances([]);
            return;
        }

        const requestSeq = ++formInstancesRequestSeqRef.current;
        try {
            const { formsAPI } = require('../services/api');
            let res: any;
            try {
                res = await formsAPI.getResponsesMetadata(formId);
            } catch {
                // Backward compatibility: older API without metadata endpoint
                res = await formsAPI.getResponses(formId);
            }

            if (requestSeq !== formInstancesRequestSeqRef.current) {
                return;
            }

            const instances = Array.isArray(res.data)
                ? res.data.map((item: any) => {
                    const { data, ...rest } = item || {};
                    return {
                        ...rest,
                        form_id: rest?.form_id || formId,
                        data: null,
                    };
                })
                : [];

            setFormInstances(instances);
        } catch (e) {
            console.error("Error loading form instances:", e);

            if (requestSeq !== formInstancesRequestSeqRef.current) {
                return;
            }

            setFormInstances([]);
        }
    }, []);

    const loadVariables = useCallback(async (groupId: string) => {
        if (!groupId) return;
        try {
            const response = await promptAPI.getVariables(groupId);
            // Parse context_data JSON string if present
            const parsedVariables = response.data.map((v: any) => {
                const parsed = {
                    ...v,
                    contextData: v.context_data ? (typeof v.context_data === 'string' ? JSON.parse(v.context_data) : v.context_data) : undefined
                };

                // Overlay active generation state if it exists
                if (activeGenerationsRef.current[v.id]) {
                    return activeGenerationsRef.current[v.id];
                }
                return parsed;
            });
            parsedVariables.sort((a: any, b: any) => (a.position ?? 0) - (b.position ?? 0));
            setVariables(parsedVariables);
        } catch (error) {
            console.error("Error loading variables:", error);
            // toast.error("Error loading variables");
        }
    }, []);

    useEffect(() => {
        if (selectedGroup) {
            loadVariables(selectedGroup.id);
        } else {
            setVariables([]);
        }
    }, [selectedGroup, loadVariables]);

    const createGroup = async (name: string) => {
        try {
            const response = await promptAPI.createGroup({ name });
            setGroups([...groups, response.data]);
            setSelectedGroup(response.data);
            toast.success("Group created!");
            return true;
        } catch (error) {
            console.error(error);
            toast.error("Error creating group");
            return false;
        }
    };

    const deleteGroup = async (id: string) => {
        try {
            await promptAPI.deleteGroup(id);
            const newGroups = groups.filter(g => g.id !== id);
            setGroups(newGroups);
            if (selectedGroup && selectedGroup.id === id) {
                setSelectedGroup(newGroups.length > 0 ? newGroups[0] : null);
            }
            toast.success("Group's out!");
            return true;
        } catch (error) {
            console.error(error);
            toast.error("Error deleting group");
            return false;
        }
    };

    const updateGroup = async (groupId: string, data: Partial<Group>) => {
        try {
            await promptAPI.updateGroup(groupId, data);
            const updatedGroup = { ...selectedGroup, ...data } as Group;
            setGroups(groups.map(g => g.id === groupId ? updatedGroup : g));
            setSelectedGroup(updatedGroup);
            toast.success("Group updated!");
        } catch (error) {
            console.error(error);
            toast.error("Error updating group");
        }
    };

    const createVariable = async (variableData: any) => {
        try {
            const response = await promptAPI.createVariable(variableData);
            setVariables(prev => {
                const newVars = [...prev, response.data];
                return newVars.sort((a, b) => (a.position ?? 0) - (b.position ?? 0));
            });
            return response.data;
        } catch (error) {
            console.error(error);
            toast.error("Error creating variable");
            throw error;
        }
    };

    const updateVariable = async (id: string, data: Partial<Variable>) => {
        try {
            setVariables(vars => vars.map(v => v.id === id ? { ...v, ...data } : v));
            await promptAPI.updateVariable(id, data);
        } catch (error: any) {
            console.error("UpdateVariable failed:", error.response?.data || error.message || error);
            toast.error("Could not save the variable: " + (error.response?.data?.detail || error.message));
            throw error;
        }
    };

    const deleteVariable = async (id: string) => {
        try {
            await promptAPI.deleteVariable(id);
            setVariables(prev => prev.filter(v => v.id !== id));
        } catch (error) {
            console.error(error);
            toast.error("Error deleting variable");
        }
    };

    const generateVariable = async (variable: Variable, systemPrompt: string) => {
        if (!variable.prompt) return;

        const initialVarState = { ...variable, isGenerating: true, isThinking: true, thinkingSteps: [] };

        // Add to active generations
        activeGenerationsRef.current[variable.id] = initialVarState;
        setActiveGenerations(prev => ({ ...prev, [variable.id]: initialVarState }));

        // Also update local variables if we are currently looking at this group
        setVariables(vars => vars.map(v => v.id === variable.id ? initialVarState : v));

        try {
            // Robustly infer provider from model to avoid API errors
            let provider = variable.provider;
            const model = variable.model;

            if (provider === 'function') {
                // Execute JS logic locally
                try {
                    const variableMap = new Map<string, string>();
                    variables.forEach(v => {
                        variableMap.set(String(v.name || '').trim(), String(v.value ?? ''));
                    });

                    const normalizeVariableToken = (token: any): string => {
                        const raw = String(token || '').trim();
                        const match = raw.match(/^\{\{\s*(.*?)\s*\}\}$/);
                        return (match ? match[1] : raw).trim();
                    };

                    const resolveVariableValue = (token: any): string => {
                        const key = normalizeVariableToken(token);
                        if (!key) return '';
                        return variableMap.get(key) ?? '';
                    };

                    const resolveTextWithVariables = (value: any): string => {
                        const text = String(value ?? '');
                        return text.replace(/\{\{\s*([^{}]+?)\s*\}\}/g, (_m, varName) => {
                            return resolveVariableValue(varName);
                        });
                    };

                    const resolveLogicValue = (type: any, value: any): string => {
                        if (type === 'variable') {
                            return resolveVariableValue(value);
                        }
                        return resolveTextWithVariables(value);
                    };

                    let generatedValue = '';
                    let outputVariableName = '';

                    if (model === 'if' || model === 'switch' || model === 'array_extract') {
                        let logic: any = null;
                        try {
                            logic = JSON.parse(variable.prompt || '{}');
                        } catch (e) {
                            generatedValue = 'Invalid JSON structure for the visual editor';
                        }

                        if (logic) {
                            outputVariableName = normalizeVariableToken(logic.outputVariable || '');

                            if (model === 'if') {
                                const leftValue = resolveLogicValue(logic.leftType || 'variable', logic.left);
                                const rightValue = resolveLogicValue(logic.rightType || 'text', logic.right);
                                const operator = logic.operator || '==';

                                let condition = false;
                                switch (operator) {
                                    case '==':
                                        condition = String(leftValue) === String(rightValue);
                                        break;
                                    case '!=':
                                        condition = String(leftValue) !== String(rightValue);
                                        break;
                                    case '>':
                                        condition = parseFloat(String(leftValue)) > parseFloat(String(rightValue));
                                        break;
                                    case '<':
                                        condition = parseFloat(String(leftValue)) < parseFloat(String(rightValue));
                                        break;
                                    case '>=':
                                        condition = parseFloat(String(leftValue)) >= parseFloat(String(rightValue));
                                        break;
                                    case '<=':
                                        condition = parseFloat(String(leftValue)) <= parseFloat(String(rightValue));
                                        break;
                                    case 'contains':
                                        condition = String(leftValue).toLowerCase().includes(String(rightValue).toLowerCase());
                                        break;
                                    case 'not_contains':
                                        condition = !String(leftValue).toLowerCase().includes(String(rightValue).toLowerCase());
                                        break;
                                    case 'empty':
                                        condition = !leftValue || String(leftValue).trim() === '';
                                        break;
                                    case 'not_empty':
                                        condition = !!leftValue && String(leftValue).trim() !== '';
                                        break;
                                }

                                generatedValue = condition
                                    ? resolveLogicValue(logic.trueType || 'text', logic.trueVal)
                                    : resolveLogicValue(logic.falseType || 'text', logic.falseVal);
                            } else if (model === 'switch') {
                                const targetValue = resolveLogicValue(logic.targetType || 'variable', logic.target);
                                const cases = Array.isArray(logic.cases) ? logic.cases : [];

                                const matchedCase = cases.find((c: any) => {
                                    const caseValue = resolveLogicValue(c.valueType || 'text', c.value);
                                    return String(targetValue) === String(caseValue);
                                });

                                if (matchedCase) {
                                    generatedValue = resolveLogicValue(matchedCase.returnType || 'text', matchedCase.returnVal);
                                } else {
                                    generatedValue = resolveLogicValue(logic.defaultType || 'text', logic.defaultVal);
                                }
                            } else if (model === 'array_extract') {
                                const sourceValue = resolveLogicValue(logic.sourceType || 'variable', logic.source);
                                let parsed = [];
                                try {
                                    parsed = JSON.parse(sourceValue);
                                } catch (e) {
                                    const match = sourceValue.match(/\[[\s\S]*\]/);
                                    if (match) {
                                        try { parsed = JSON.parse(match[0]); } catch (e2) { }
                                    }
                                }

                                // The stringified array is assigned to the function itself as fallback (status visibility)
                                generatedValue = Array.isArray(parsed) ? JSON.stringify(parsed) : 'The source value is not a valid JSON array';

                                // We also execute the mapping if both fields are set
                                if (Array.isArray(logic.mappings) && logic.mappings.length > 0 && Array.isArray(parsed)) {
                                    // Make the function's own result visually match the array length that was extracted
                                    generatedValue = `[Mapped ${parsed.length} items from the array]`;

                                    logic.mappings.forEach((mapping: any) => {
                                        if (mapping.targetVariable && typeof mapping.index === 'number') {
                                            const mappedOutputVariable = normalizeVariableToken(mapping.targetVariable);
                                            if (mappedOutputVariable && mappedOutputVariable !== String(variable.name || '').trim()) {
                                                const outVar = variables.find(v => String(v.name || '').trim() === mappedOutputVariable);

                                                if (outVar && parsed[mapping.index] !== undefined) {
                                                    const arrayItem = parsed[mapping.index];
                                                    let valueToAssign = '';

                                                    if (mapping.key && typeof arrayItem === 'object' && arrayItem !== null) {
                                                        valueToAssign = String(arrayItem[mapping.key] || '');
                                                    } else {
                                                        valueToAssign = String(arrayItem || '');
                                                    }

                                                    // Trigger updating the destination variable
                                                    setTimeout(() => {
                                                        updateVariable(outVar.id, { value: valueToAssign });
                                                    }, 100);
                                                }
                                            }
                                        }
                                    });
                                }
                            }
                        }
                    } else {
                        // JavaScript puro
                        const varNames = variables.map(v => v.name);
                        const varValues = variables.map(v => v.value ?? '');
                        let code = variable.prompt || '';

                        // Allows direct return with token: return {{minha_variavel}}
                        code = code.replace(/return\s+\{\{\s*([^{}]+?)\s*\}\}\s*;?/g, (_m, varName) => {
                            return `return ${JSON.stringify(`{{${String(varName).trim()}}}`)};`;
                        });

                        if (!code.includes('return')) {
                            if (/\{\{\s*[^{}]+\s*\}\}/.test(code)) {
                                // Shorthand: user can type only {{nome_variavel}}
                                code = `return ${JSON.stringify(code)};`;
                            } else {
                                code = `return ${code};`;
                            }
                        }

                        const fn = new Function(...varNames, code);
                        const result = fn(...varValues);
                        const rawResult = result !== undefined && result !== null ? String(result) : '';
                        generatedValue = resolveTextWithVariables(rawResult);
                    }

                    if (outputVariableName && outputVariableName !== String(variable.name || '').trim()) {
                        const outputVariable = variables.find(v => String(v.name || '').trim() === outputVariableName);
                        if (outputVariable) {
                            await updateVariable(outputVariable.id, {
                                value: generatedValue,
                            });
                        }
                    }

                    // --- Auto-Extract Arrays Feature ---
                    if (selectedGroup?.auto_extract_arrays) {
                        try {
                            const parsedArray = JSON.parse(generatedValue);
                            if (Array.isArray(parsedArray)) {
                                // Find any variable named `outputVariableName`
                                const baseName = outputVariableName || String(variable.name || '').trim();

                                parsedArray.forEach((item, index) => {
                                    if (typeof item === 'object' && item !== null) {
                                        Object.entries(item).forEach(([key, val]) => {
                                            const newVarName = `${baseName}.[${index}].${key}`;
                                            const existingVar = variables.find(v => v.name === newVarName);
                                            // Handle stringifying nested objects
                                            const valToSave = typeof val === 'object' ? JSON.stringify(val) : String(val);

                                            if (existingVar) {
                                                updateVariable(existingVar.id, { value: valToSave });
                                            } else {
                                                createVariable({
                                                    name: newVarName,
                                                    prompt: '',
                                                    value: valToSave,
                                                    group_id: variable.group_id
                                                });
                                            }
                                        });
                                    } else {
                                        const newVarName = `${baseName}.[${index}]`;
                                        const existingVar = variables.find(v => v.name === newVarName);
                                        const valToSave = String(item);

                                        if (existingVar) {
                                            updateVariable(existingVar.id, { value: valToSave });
                                        } else {
                                            createVariable({
                                                name: newVarName,
                                                prompt: '',
                                                value: valToSave,
                                                group_id: variable.group_id
                                            });
                                        }
                                    }
                                });
                            }
                        } catch (e) {
                            // Silently fail if it's not a valid JSON array or object
                        }
                    }
                    // --- End Auto-Extract ---

                    await updateVariable(variable.id, {
                        value: generatedValue,
                    });

                    const finalVarState = {
                        ...activeGenerationsRef.current[variable.id],
                        value: generatedValue,
                        isGenerating: false,
                        isThinking: false
                    };

                    const newActiveGens = { ...activeGenerationsRef.current };
                    delete newActiveGens[variable.id];
                    activeGenerationsRef.current = newActiveGens;
                    setActiveGenerations(newActiveGens);

                    setVariables(vars => vars.map(v => v.id === variable.id ? finalVarState : v));
                    toast.success("Function performed!");
                    return;
                } catch (err: any) {
                    const errorMsg = `[JS Error]: ${err.message}`;

                    await updateVariable(variable.id, {
                        value: errorMsg,
                    });

                    const errorVarState = {
                        ...activeGenerationsRef.current[variable.id],
                        value: errorMsg,
                        isGenerating: false,
                        isThinking: false
                    };

                    const newActiveGens = { ...activeGenerationsRef.current };
                    delete newActiveGens[variable.id];
                    activeGenerationsRef.current = newActiveGens;
                    setActiveGenerations(newActiveGens);

                    setVariables(vars => vars.map(v => v.id === variable.id ? errorVarState : v));
                    toast.error("Error while performing function!");
                    return;
                }
            }

            if (model) {
                if (model.startsWith('deepseek')) provider = 'deepseek';
                else if (model.startsWith('gemini')) provider = 'gemini';
                else if (model.startsWith('claude')) provider = 'openrouter';
                else if (model.startsWith('gpt') || model.startsWith('o1')) provider = 'openai';
            }

            // Using refs for variables to avoid closure staleness issues if we needed arrays,
            // but we can just use the latest values dynamically if needed. For now we use the ones passed.
            // Wait, we need `variables` to send context. We use the latest `variables` state at invocation time.
            const hasSelectedFormResponse = !!selectedFormResponseId &&
                formInstances.some((instance) => String(instance.id) === String(selectedFormResponseId));

            const payload = {
                prompt: variable.prompt,
                retrieval_query: variable.retrieval_query,
                provider: provider,
                model: model,
                folder_id: selectedGroup?.folder_id ? parseInt(String(selectedGroup.folder_id), 10) : undefined,
                system_prompt: systemPrompt,
                chunk_count: variable.context_tokens,
                max_token_for_text_unit: variable.context_tokens,
                document_ids: variable.document_ids,
                variables: variables.map(v => ({ name: v.name, value: v.value })),
                agentMode: !!variable.isAgentMode,
                form_response_id: hasSelectedFormResponse ? selectedFormResponseId : undefined
            };

            let generatedValue = '';
            let contextData: any = null;
            let streamMeta: any = null;

            await promptAPI.generateValueStream(payload, (event: any) => {
                const updateVar = (prevVar: Variable): Variable => {
                    const updated: any = { ...prevVar };

                    if (event.type === 'thinking') {
                        const step = event.step as ThinkingStep;
                        const steps = [...(updated.thinkingSteps || [])];
                        const idx = steps.findIndex((s: ThinkingStep) => s.id === step.id);
                        if (idx >= 0) steps[idx] = step;
                        else steps.push(step);
                        updated.thinkingSteps = steps;
                    } else if (event.type === 'token') {
                        generatedValue += event.content || '';
                        updated.value = generatedValue;
                    } else if (event.type === 'context') {
                        contextData = event.data;
                    } else if (event.type === 'meta') {
                        streamMeta = event.data;
                    } else if (event.type === 'error') {
                        generatedValue += `\n\n[Error: ${event.content}]`;
                        updated.value = generatedValue;
                    }

                    return updated;
                };

                activeGenerationsRef.current[variable.id] = updateVar(activeGenerationsRef.current[variable.id]);
                setActiveGenerations(prev => ({ ...prev, [variable.id]: activeGenerationsRef.current[variable.id] }));
                setVariables(vars => vars.map(v => v.id === variable.id ? activeGenerationsRef.current[variable.id] : v));
            });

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

            const filteredChunkIds = chunkIds;

            await updateVariable(variable.id, {
                name: variable.name,
                prompt: variable.prompt,
                retrieval_query: variable.retrieval_query,
                folder_id: selectedGroup?.folder_id ? parseInt(String(selectedGroup.folder_id), 10) : null,
                document_ids: variable.document_ids,
                value: generatedValue,
                chunk_ids: filteredChunkIds,
                context_data: JSON.stringify(contextData)
            });

            // --- Auto-Extract Arrays Feature for API Generations ---
            if (selectedGroup?.auto_extract_arrays) {
                try {
                    const finalValue = generatedValue || '';
                    if (finalValue.trim().startsWith('[')) {
                        const parsedArray = JSON.parse(finalValue);
                        if (Array.isArray(parsedArray)) {
                            const baseName = String(variable.name || '').trim();

                            parsedArray.forEach((item, index) => {
                                if (typeof item === 'object' && item !== null) {
                                    Object.entries(item).forEach(([key, val]) => {
                                        const newVarName = `${baseName}.[${index}].${key}`;
                                        const existingVar = variables.find((v: any) => v.name === newVarName);
                                        const valToSave = typeof val === 'object' ? JSON.stringify(val) : String(val);

                                        if (existingVar) {
                                            updateVariable(existingVar.id, { value: valToSave });
                                        } else {
                                            createVariable({
                                                name: newVarName,
                                                prompt: '',
                                                value: valToSave,
                                                group_id: variable.group_id
                                            });
                                        }
                                    });
                                } else {
                                    const newVarName = `${baseName}.[${index}]`;
                                    const existingVar = variables.find((v: any) => v.name === newVarName);
                                    const valToSave = String(item);

                                    if (existingVar) {
                                        updateVariable(existingVar.id, { value: valToSave });
                                    } else {
                                        createVariable({
                                            name: newVarName,
                                            prompt: '',
                                            value: valToSave,
                                            group_id: variable.group_id
                                        });
                                    }
                                }
                            });
                        }
                    }
                } catch (e) {
                    // Silently fail if not final JSON array
                }
            }
            // --- End Auto-Extract ---

            const finalVarState = {
                ...activeGenerationsRef.current[variable.id],
                value: generatedValue,
                isGenerating: false,
                isThinking: false,
                contextData,
                document_ids: variable.document_ids,
                retrievalMeta: { ...(streamMeta || {}), model },
                chunk_ids: filteredChunkIds
            };

            // Remove from active generations
            const newActiveGens = { ...activeGenerationsRef.current };
            delete newActiveGens[variable.id];
            activeGenerationsRef.current = newActiveGens;
            setActiveGenerations(newActiveGens);

            setVariables(vars => vars.map(v => v.id === variable.id ? finalVarState : v));
            toast.success("Variable generated!");
        } catch (error: any) {
            toast.error(`Error: ${error.message}`);

            const errorVarState = {
                ...activeGenerationsRef.current[variable.id],
                isGenerating: false,
                isThinking: false
            };

            const newActiveGens = { ...activeGenerationsRef.current };
            delete newActiveGens[variable.id];
            activeGenerationsRef.current = newActiveGens;
            setActiveGenerations(newActiveGens);

            setVariables(vars => vars.map(v => v.id === variable.id ? errorVarState : v));
        }
    };

    const contextValue = React.useMemo(() => ({
        groups, selectedGroup, setSelectedGroup, variables, setVariables,
        selectedFormResponseId, setSelectedFormResponseId,
        forms, formInstances, loadFormInstances, setFormInstances,
        templates, allTemplates, folders, loading,
        loadInitialData, createGroup, deleteGroup, updateGroup,
        createVariable, updateVariable, deleteVariable, loadVariables,
        activeGenerations, generateVariable, globalWebhookUrl
    }), [
        groups, selectedGroup, variables, selectedFormResponseId,
        forms, formInstances, loadFormInstances,
        templates, allTemplates, folders, loading,
        loadInitialData, loadVariables, activeGenerations, globalWebhookUrl
    ]);

    return (
        <PromptContext.Provider value={contextValue}>
            {children}
        </PromptContext.Provider>
    );
};
