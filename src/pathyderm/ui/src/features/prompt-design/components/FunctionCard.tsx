import React from 'react';
import { GripVertical, Zap, Trash2, Plus, ExternalLink, Code, Play, RefreshCw } from 'lucide-react';
import { Variable } from '../types';

export const FUNCTION_OPERATORS = [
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
    const [localValue, setLocalValue] = React.useState(value);

    React.useEffect(() => {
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
    const [localValue, setLocalValue] = React.useState(value);

    React.useEffect(() => {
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
            rows={minRows}
        />
    );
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
        <div className="flex items-center w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700/50 rounded-md p-0.5 focus-within:ring-1 focus-within:ring-purple-500 focus-within:border-purple-500 transition-all relative group overflow-hidden">
            <DebouncedInput
                onFocus={onFocus}
                value={displayVal}
                onChange={handleChange}
                onBlur={(e: any) => handleChange(e.target.value)}
                placeholder={placeholder}
                className="flex-1 min-w-0 bg-transparent text-xs text-slate-800 dark:text-slate-200 border-none outline-none focus:ring-0 p-1 truncate placeholder:text-slate-400"
            />
            {varOptions && varOptions.length > 0 && (
                <div className="relative flex items-center pr-1 shrink-0">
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
                    <div className="flex items-center justify-center text-[10px] font-semibold text-slate-400 bg-slate-200/50 dark:bg-slate-800 group-hover:bg-purple-100 dark:group-hover:bg-purple-900/50 group-hover:text-purple-600 dark:group-hover:text-purple-400 rounded px-1.5 py-0.5 cursor-pointer pointer-events-none z-0 border border-slate-200/50 dark:border-slate-700 group-hover:border-purple-200 dark:group-hover:border-purple-800/50 transition-colors shadow-sm">
                        {`{X}`}
                    </div>
                </div>
            )}
        </div>
    );
});

interface FunctionCardProps {
    variable: any;
    variables: any[];
    setVariables: React.Dispatch<React.SetStateAction<any[]>>; // Type issue between local and external Variable type
    updateVariable: (id: string, updates: Partial<Variable>) => void;
    deleteVariable: (id: string) => void;
    pushHistory: () => void;
    setActiveVariableId: (id: string | null) => void;
    setActiveField: (field: 'prompt' | 'value' | null) => void;
    scheduleFunctionPromptPersist: (id: string, prompt: string) => void;
    cancelFunctionPromptPersist: (id: string) => void;
    setIsFunctionGuideOpen: (isOpen: boolean) => void;
    generateVariable: (variable: any, systemPrompt: string) => void;
    systemPrompt: string;
    dragAttributes: any;
    dragListeners: any;
}

export const FunctionCard: React.FC<FunctionCardProps> = ({
    variable: v,
    variables,
    setVariables,
    updateVariable,
    deleteVariable,
    pushHistory,
    setActiveVariableId,
    setActiveField,
    scheduleFunctionPromptPersist,
    cancelFunctionPromptPersist,
    setIsFunctionGuideOpen,
    generateVariable,
    systemPrompt,
    dragAttributes,
    dragListeners
}) => {
    let logic: any = {};
    try { logic = JSON.parse(v.prompt || '{}'); } catch (e) { }

    const setLogic = (newLogic: any) => {
        const p = JSON.stringify(newLogic);
        setVariables(vars => vars.map(va => va.id === v.id ? { ...va, prompt: p } : va));
        scheduleFunctionPromptPersist(v.id, p);
    };

    const changeModel = (newModel: string) => {
        pushHistory();
        cancelFunctionPromptPersist(v.id);
        let initLogic = logic;
        if (newModel === 'if' && Object.keys(logic).length === 0) {
            initLogic = { outputVariable: '', operator: '==', leftType: 'variable', left: '', rightType: 'text', right: '', trueType: 'text', trueVal: '', falseType: 'text', falseVal: '' };
        } else if (newModel === 'switch' && Object.keys(logic).length === 0) {
            initLogic = { outputVariable: '', targetType: 'variable', target: '', cases: [], defaultType: 'text', defaultVal: '' };
        } else if (newModel === 'array_extract' && Object.keys(logic).length === 0) {
            initLogic = { sourceType: 'variable', source: '', mappings: [] };
        }
        const p = newModel === 'javascript' ? (v.prompt || '') : JSON.stringify(initLogic);
        updateVariable(v.id, { model: newModel, prompt: p });
    };

    const varOptions = variables.filter(va => va.id !== v.id).map(va => ({ id: va.id, name: va.name }));
    const assignableVarOptions = variables
        .filter(va => va.id !== v.id && va.provider !== 'function')
        .map(va => ({ id: va.id, name: va.name }));

    return (
        <div className="relative bg-white dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700/80 shadow-sm hover:shadow-md transition-all group/card overflow-hidden">
            {/* Left Accent Column */}
            <div className="absolute top-0 left-0 bottom-0 w-1.5 bg-purple-500" />

            <div className="p-2.5 pl-4 overflow-hidden">
                {/* Header: Drag, Icon, Name, Modes, Action */}
                <div className="flex items-center justify-between gap-1.5 mb-3 flex-wrap">
                    <div className="flex items-center gap-1.5 min-w-0">
                        <div {...dragAttributes} {...dragListeners} className="cursor-grab text-slate-400 hover:text-slate-600 dark:hover:text-slate-300 p-0.5 bg-slate-50 dark:bg-slate-700/50 rounded transition-colors shrink-0">
                            <GripVertical className="w-3.5 h-3.5" />
                        </div>

                        <div className="flex items-center text-purple-700 dark:text-purple-300 font-mono font-semibold text-xs bg-purple-50 dark:bg-purple-900/20 px-1.5 py-0.5 rounded border border-purple-100 dark:border-purple-800/50 min-w-0 truncate">
                            <Zap className="w-3 h-3 mr-1 text-purple-500 shrink-0" />
                            <span className="text-purple-400 select-none mr-0.5 shrink-0">{`{{`}</span>
                            <input
                                type="text"
                                onFocus={pushHistory}
                                value={v.name}
                                onChange={(e) => {
                                    const sanitizedVal = e.target.value.replace(/\s+/g, '');
                                    setVariables(vars => vars.map(va => va.id === v.id ? { ...va, name: sanitizedVal } : va));
                                }}
                                onBlur={(e) => {
                                    const sanitizedVal = e.target.value.replace(/\s+/g, '');
                                    updateVariable(v.id, { name: sanitizedVal });
                                }}
                                className="bg-transparent border-none focus:ring-0 p-0 flex-1 min-w-[80px] text-purple-700 dark:text-purple-300 placeholder:text-purple-300/50 text-xs truncate outline-none cursor-text"
                                placeholder="function_name"
                            />
                            <span className="text-purple-400 select-none ml-0.5 shrink-0">{`}}`}</span>
                        </div>

                        <div className="flex bg-slate-100 dark:bg-slate-900 p-0.5 rounded border border-slate-200 dark:border-slate-700/50 shrink-0">
                            {(['if', 'switch', 'javascript', 'array_extract'] as const).map(mode => (
                                <button
                                    key={mode}
                                    onClick={() => changeModel(mode)}
                                    className={`px-1.5 py-0.5 text-[10px] font-medium rounded transition-all ${(v.model === mode || (!v.model && mode === 'if'))
                                        ? 'bg-white dark:bg-slate-700 text-purple-600 dark:text-purple-400 shadow-sm'
                                        : 'text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200'
                                        }`}
                                >
                                    {mode === 'if' ? 'IF' : mode === 'switch' ? 'Cases' : mode === 'javascript' ? 'JS' : 'Array'}
                                </button>
                            ))}
                        </div>
                    </div>

                    <div className="flex items-center gap-1 shrink-0 ml-auto">
                        <button
                            onClick={() => generateVariable(v, systemPrompt)}
                            disabled={v.isGenerating}
                            className={`p-1.5 rounded transition-colors ${v.isGenerating ? 'text-purple-400 opacity-50' : 'text-green-600 hover:text-green-700 hover:bg-green-50 dark:text-green-500 dark:hover:bg-green-900/20'}`}
                            title="Run Function"
                        >
                            {v.isGenerating ? (
                                <RefreshCw className="w-4 h-4 animate-spin" />
                            ) : (
                                <Play className="w-4 h-4 fill-current" />
                            )}
                        </button>
                    </div>
                </div>

                {/* Body Area */}
                <div className="ml-2 space-y-3 overflow-hidden">
                    {/* Logic: IF mode */}
                    {(v.model === 'if' || !v.model) && (
                        <div className="bg-slate-50 dark:bg-slate-800/80 rounded-lg p-3 sm:p-4 border border-slate-100 dark:border-slate-700 shadow-sm space-y-3 overflow-hidden">
                            {/* Condition Layer */}
                            <div className="flex flex-col gap-1.5 mb-4 relative z-10 w-full">
                                <span className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider">Se</span>
                                <div className="flex flex-col sm:flex-row items-stretch gap-1.5 w-full">
                                    <div className="flex-1 w-full min-w-0">
                                        <VarOrTextInput varOptions={varOptions} onFocus={pushHistory} type={logic.leftType || 'variable'} val={logic.left} onTypeChange={(t: any) => setLogic({ ...logic, leftType: t, left: '' })} onValChange={(v: any) => setLogic({ ...logic, left: v })} placeholder="Left Value" />
                                    </div>
                                    <select
                                        onFocus={pushHistory}
                                        value={logic.operator || '=='}
                                        onChange={e => setLogic({ ...logic, operator: e.target.value })}
                                        className="w-full sm:w-auto sm:max-w-[100px] bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-300 text-[10px] font-semibold border border-slate-200 dark:border-slate-600 rounded-md py-1 px-1.5 focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500 cursor-pointer shadow-sm text-center"
                                    >
                                        {FUNCTION_OPERATORS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                                    </select>
                                    {logic.operator !== 'empty' && logic.operator !== 'not_empty' && (
                                        <div className="flex-1 w-full min-w-0">
                                            <VarOrTextInput varOptions={varOptions} onFocus={pushHistory} type={logic.rightType || 'text'} val={logic.right} onTypeChange={(t: any) => setLogic({ ...logic, rightType: t, right: '' })} onValChange={(v: any) => setLogic({ ...logic, right: v })} placeholder="Right Value" />
                                        </div>
                                    )}
                                </div>
                            </div>

                            {/* Outcomes Layer */}
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 relative z-0 w-full">
                                {/* Success Route */}
                                <div className="flex flex-col gap-1.5 min-w-0">
                                    <div className="flex items-center gap-1.5 text-green-600 dark:text-green-500">
                                        <div className="h-4 w-4 rounded-full bg-green-100 dark:bg-green-900/30 flex items-center justify-center">
                                            <div className="h-1.5 w-1.5 rounded-full bg-green-500"></div>
                                        </div>
                                        <span className="text-xs font-semibold">Then he returns:</span>
                                    </div>
                                    <VarOrTextInput varOptions={varOptions} onFocus={pushHistory} type={logic.trueType || 'text'} val={logic.trueVal} onTypeChange={(t: any) => setLogic({ ...logic, trueType: t, trueVal: '' })} onValChange={(v: any) => setLogic({ ...logic, trueVal: v })} placeholder="True Value" />
                                </div>

                                {/* Failure Route */}
                                <div className="flex flex-col gap-1.5 min-w-0">
                                    <div className="flex items-center gap-1.5 text-slate-500 dark:text-slate-400">
                                        <div className="h-4 w-4 rounded-full bg-slate-200 dark:bg-slate-700 flex items-center justify-center">
                                            <div className="h-1.5 w-1.5 rounded-full bg-slate-400"></div>
                                        </div>
                                        <span className="text-xs font-semibold">Otherwise, it returns:</span>
                                    </div>
                                    <VarOrTextInput varOptions={varOptions} onFocus={pushHistory} type={logic.falseType || 'text'} val={logic.falseVal} onTypeChange={(t: any) => setLogic({ ...logic, falseType: t, falseVal: '' })} onValChange={(v: any) => setLogic({ ...logic, falseVal: v })} placeholder="False Value" />
                                </div>
                            </div>
                        </div>
                    )}

                    {/* Logic: SWITCH mode */}
                    {v.model === 'switch' && (
                        <div className="bg-slate-50 dark:bg-slate-800/80 rounded-lg p-3 sm:p-4 border border-slate-100 dark:border-slate-700 shadow-sm space-y-4 overflow-hidden">
                            <div className="flex flex-col sm:flex-row sm:items-center gap-2 mb-3">
                                <span className="text-xs font-semibold text-slate-500 w-full sm:w-auto text-left">Evaluate the value of:</span>
                                <div className="flex-1 w-full sm:w-auto min-w-0">
                                    <VarOrTextInput varOptions={varOptions} onFocus={pushHistory} type={logic.targetType || 'variable'} val={logic.target} onTypeChange={(t: any) => setLogic({ ...logic, targetType: t, target: '' })} onValChange={(v: any) => setLogic({ ...logic, target: v })} placeholder="Target Variable" />
                                </div>
                            </div>

                            <div className="space-y-2 pl-2 border-l-2 border-slate-200 dark:border-slate-700">
                                {(logic.cases || []).map((c: any, index: number) => (
                                    <div key={index} className="flex flex-col sm:flex-row sm:items-center gap-2 relative bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 p-2 rounded-md group/case overflow-hidden">
                                        <div className="flex-1 flex flex-col sm:flex-row sm:items-center gap-2 w-full min-w-0">
                                            <span className="text-xs font-medium text-slate-500 shrink-0">If equals</span>
                                            <div className="flex-1 min-w-0">
                                                <VarOrTextInput varOptions={varOptions} onFocus={pushHistory} type={c.valueType || 'text'} val={c.value} onTypeChange={(t: any) => { const newCases = [...logic.cases]; newCases[index] = { ...c, valueType: t, value: '' }; setLogic({ ...logic, cases: newCases }); }} onValChange={(v: any) => { const newCases = [...logic.cases]; newCases[index] = { ...c, value: v }; setLogic({ ...logic, cases: newCases }); }} placeholder="Expected Value" />
                                            </div>
                                            <span className="text-xs font-medium text-purple-500 shrink-0 hidden sm:block">➜</span>
                                            <span className="text-xs font-medium text-purple-500 shrink-0 sm:hidden">will return:</span>
                                            <div className="flex-1 min-w-0">
                                                <VarOrTextInput varOptions={varOptions} onFocus={pushHistory} type={c.returnType || 'text'} val={c.returnVal} onTypeChange={(t: any) => { const newCases = [...logic.cases]; newCases[index] = { ...c, returnType: t, returnVal: '' }; setLogic({ ...logic, cases: newCases }); }} onValChange={(v: any) => { const newCases = [...logic.cases]; newCases[index] = { ...c, returnVal: v }; setLogic({ ...logic, cases: newCases }); }} placeholder="Returned Value" />
                                            </div>
                                        </div>
                                        <button
                                            onClick={() => { pushHistory(); const newCases = logic.cases.filter((_: any, i: number) => i !== index); setLogic({ ...logic, cases: newCases }); }}
                                            className="absolute -right-2 -top-2 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-600 rounded-full p-1 text-slate-400 hover:text-red-500 shadow-sm opacity-0 group-hover/case:opacity-100 transition-opacity"
                                        >
                                            <Trash2 className="w-3.5 h-3.5" />
                                        </button>
                                    </div>
                                ))}
                                <div className="pt-1">
                                    <button
                                        onClick={() => { pushHistory(); setLogic({ ...logic, cases: [...(logic.cases || []), { valueType: 'text', value: '', returnType: 'text', returnVal: '' }] }) }}
                                        className="text-xs font-medium text-purple-600 dark:text-purple-400 hover:text-purple-700 bg-white dark:bg-slate-800 border border-dashed border-purple-300 dark:border-purple-700/50 hover:border-purple-400 dark:hover:border-purple-600 px-3 py-1.5 rounded-md flex items-center gap-1.5 transition-colors shadow-sm"
                                    >
                                        <Plus className="w-3.5 h-3.5" /> Add Case
                                    </button>
                                </div>
                            </div>

                            <div className="flex flex-col sm:flex-row sm:items-center gap-2 pt-2">
                                <span className="text-xs font-semibold text-slate-500 w-full sm:w-auto text-left">No case:</span>
                                <div className="flex-1 w-full sm:w-auto min-w-0">
                                    <VarOrTextInput varOptions={varOptions} onFocus={pushHistory} type={logic.defaultType || 'text'} val={logic.defaultVal} onTypeChange={(t: any) => setLogic({ ...logic, defaultType: t, defaultVal: '' })} onValChange={(v: any) => setLogic({ ...logic, defaultVal: v })} placeholder="Default Return" />
                                </div>
                            </div>
                        </div>
                    )}

                    {/* Logic: JAVASCRIPT mode */}
                    {v.model === 'javascript' && (
                        <div className="relative group/js">
                            <div className="flex justify-between items-center mb-2">
                                <span className="text-xs font-semibold text-slate-500">Function Body:</span>
                                <button
                                    onClick={() => setIsFunctionGuideOpen(true)}
                                    className="px-2 py-1 text-xs font-medium rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-700 transition-colors shadow-sm"
                                >
                                    Open JS Guide
                                </button>
                            </div>
                            <div className="relative">
                                <DebouncedTextArea
                                    onFocus={pushHistory}
                                    value={v.prompt}
                                    onChange={(newVal: string) => setVariables(vars => vars.map(va => va.id === v.id ? { ...va, prompt: newVal } : va))}
                                    onBlur={(e: any) => updateVariable(v.id, { prompt: e.target.value })}
                                    className="w-full text-sm py-3 px-4 rounded-lg border border-slate-200 dark:border-slate-600 bg-slate-50 dark:bg-slate-900/80 focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 placeholder:text-slate-400 font-mono leading-relaxed"
                                    placeholder="// e.g. return {{variable_name}};"
                                    minRows={4}
                                    maxRows={12}
                                />
                                <button
                                    onClick={() => { setActiveVariableId(v.id); setActiveField('prompt'); }}
                                    className="absolute right-2 top-2 p-1.5 text-slate-400 hover:text-purple-600 dark:hover:text-purple-400 bg-white dark:bg-slate-800 rounded-md shadow-sm border border-slate-200 dark:border-slate-700 opacity-0 group-hover/js:opacity-100 transition-opacity"
                                    title="Expand Code"
                                >
                                    <ExternalLink className="w-4 h-4" />
                                </button>
                            </div>
                        </div>
                    )}

                    {/* Logic: ARRAY EXTRACT mode */}
                    {v.model === 'array_extract' && (
                        <div className="bg-slate-50 dark:bg-slate-800/80 rounded-lg p-3 sm:p-4 border border-slate-100 dark:border-slate-700 shadow-sm space-y-4 overflow-hidden">
                            <div className="flex flex-col sm:flex-row sm:items-center gap-2 mb-3">
                                <span className="text-xs font-semibold text-slate-500 w-full sm:w-auto text-left">Extract Array from:</span>
                                <div className="flex-1 w-full sm:w-auto min-w-0">
                                    <VarOrTextInput varOptions={varOptions} onFocus={pushHistory} type={logic.sourceType || 'variable'} val={logic.source} onTypeChange={(t: any) => setLogic({ ...logic, sourceType: t, source: '' })} onValChange={(val: any) => setLogic({ ...logic, source: val })} placeholder="Font Variable" />
                                </div>
                            </div>

                            {/* Render Tags if value is valid array */}
                            <div className="pt-2 border-t border-slate-200 dark:border-slate-700">
                                <span className="text-xs font-semibold text-slate-500 mb-2 block">Extracted Tags (Draw to a field):</span>
                                <div className="flex flex-wrap gap-2">
                                    {(() => {
                                        let rawValue = '';
                                        // Try to pull value directly from source variable first for reactivity
                                        const sourceVarName = (logic.source || '').replace(/\{/g, '').replace(/\}/g, '').trim();
                                        if (sourceVarName) {
                                            const sourceVar = variables.find(va => va.name === sourceVarName);
                                            if (sourceVar && sourceVar.value) {
                                                rawValue = sourceVar.value;
                                            }
                                        }

                                        // Fallback to function's generated value if direct variable wasn't found or has no value
                                        if (!rawValue) {
                                            if (!logic.source && !v.value) {
                                                return <span className="text-xs text-slate-400">Select a Font Variable to start with.</span>;
                                            }
                                            rawValue = v.value || logic.source || '';
                                        }

                                        if (!rawValue || rawValue.startsWith('Erro') || rawValue.startsWith('Error')) {
                                            return <span className="text-xs text-slate-400">No valid or processed arrays.</span>;
                                        }

                                        try {
                                            let parsed = [];
                                            try {
                                                parsed = JSON.parse(rawValue);
                                            } catch (e) {
                                                const match = rawValue.match(/\[[\s\S]*\]/);
                                                if (match) {
                                                    parsed = JSON.parse(match[0]);
                                                } else {
                                                    throw e;
                                                }
                                            }

                                            if (!Array.isArray(parsed)) return <span className="text-xs text-slate-400">The resulting value is not a valid array.</span>;
                                            if (parsed.length === 0) return <span className="text-xs text-slate-400">Empty array.</span>;

                                            const tags: { label: string, dragValue: string }[] = [];
                                            parsed.forEach((item, idx) => {
                                                if (typeof item === 'object' && item !== null) {
                                                    Object.entries(item).forEach(([k, val]) => {
                                                        const strVal = String(val);
                                                        // Encode the structure (index and key) into the drag payload
                                                        const payload = JSON.stringify({ index: idx, key: k, preview: strVal });
                                                        tags.push({ label: `[${idx}] "${k}":"${strVal}"`, dragValue: payload });
                                                    });
                                                } else {
                                                    const strItem = String(item);
                                                    const payload = JSON.stringify({ index: idx, key: null, preview: strItem });
                                                    tags.push({ label: `[${idx}] ${strItem}`, dragValue: payload });
                                                }
                                            });

                                            return tags.map((t, i) => (
                                                <div
                                                    key={i}
                                                    draggable
                                                    onDragStart={(e) => {
                                                        e.dataTransfer.setData('text/plain', t.dragValue);
                                                        e.dataTransfer.effectAllowed = 'copy';
                                                    }}
                                                    className="px-2 py-1 bg-purple-100 dark:bg-purple-900/30 text-purple-700 dark:text-purple-300 text-[10px] font-mono rounded cursor-grab active:cursor-grabbing border border-purple-200 dark:border-purple-800 hover:shadow-sm transition-all"
                                                    title={`Drag to insert: ${t.dragValue}`}
                                                >
                                                    {t.label}
                                                </div>
                                            ));
                                        } catch (e) {
                                            return <span className="text-xs text-slate-400">Waiting valid array...</span>;
                                        }
                                    })()}
                                </div>
                            </div>

                            {/* Drop Zone for mapping extracted value to variable */}
                            <div className="pt-3 border-t border-slate-200 dark:border-slate-700">
                                <span className="text-xs font-semibold text-slate-500 mb-2 block">Map tags for variables:</span>

                                <div className="space-y-2">
                                    {(logic.mappings || []).map((mapping: any, mIdx: number) => (
                                        <div key={mIdx} className="flex flex-col sm:flex-row sm:items-center gap-2 group/case relative border border-transparent hover:border-slate-200 dark:hover:border-slate-700 rounded p-1 transition-colors">
                                            <div
                                                className="flex-1 min-w-0 flex items-center bg-slate-100 dark:bg-slate-900 border border-dashed border-slate-200 dark:border-slate-600 rounded-md p-1 group/drop transition-colors focus-within:border-purple-500 focus-within:ring-1 focus-within:ring-purple-500"
                                                onDragOver={(e) => {
                                                    e.preventDefault();
                                                    e.currentTarget.classList.add('border-purple-400', 'bg-purple-50', 'dark:bg-purple-900/20');
                                                }}
                                                onDragLeave={(e) => {
                                                    e.currentTarget.classList.remove('border-purple-400', 'bg-purple-50', 'dark:bg-purple-900/20');
                                                }}
                                                onDrop={(e) => {
                                                    e.preventDefault();
                                                    e.currentTarget.classList.remove('border-purple-400', 'bg-purple-50', 'dark:bg-purple-900/20');
                                                    const val = e.dataTransfer.getData('text/plain');
                                                    if (val) {
                                                        try {
                                                            const payload = JSON.parse(val);
                                                            const newMappings = [...(logic.mappings || [])];
                                                            const inputStr = payload.key ? `[${payload.index}].${payload.key}` : `[${payload.index}]`;
                                                            newMappings[mIdx] = { ...mapping, index: payload.index, key: payload.key, preview: payload.preview, inputLabel: inputStr };
                                                            setLogic({ ...logic, mappings: newMappings });
                                                        } catch (err) {
                                                            // Legacy drag without structured payload
                                                            const newMappings = [...(logic.mappings || [])];
                                                            newMappings[mIdx] = { ...mapping, index: 0, key: null, preview: val, inputLabel: val };
                                                            setLogic({ ...logic, mappings: newMappings });
                                                        }
                                                    }
                                                }}
                                            >
                                                <div className="text-[10px] font-semibold text-slate-400 px-2 shrink-0 border-r border-slate-200 dark:border-slate-700 whitespace-nowrap">
                                                    Target
                                                </div>
                                                <div className="w-full bg-transparent p-0 flex items-center relative min-w-[120px]">
                                                    <input
                                                        type="text"
                                                        value={mapping.inputLabel !== undefined ? mapping.inputLabel : (mapping.key ? `[${mapping.index}].${mapping.key}` : (mapping.index !== null && mapping.index !== undefined ? `[${mapping.index}]` : ''))}
                                                        onChange={(e) => {
                                                            const rawVal = e.target.value;
                                                            let newIdx = mapping.index;
                                                            let newKey = mapping.key;

                                                            const matchIndex = rawVal.match(/\[(\d+)\]/) || rawVal.match(/^(\d+)/);
                                                            if (matchIndex) {
                                                                newIdx = parseInt(matchIndex[1], 10);
                                                            }

                                                            const matchKey = rawVal.match(/\.([a-zA-Z0-9_-]+)/) || rawVal.match(/\["([^"]+)"\]/) || rawVal.match(/\['([^']+)'\]/);
                                                            if (matchKey) {
                                                                newKey = matchKey[1];
                                                            } else if (!rawVal.includes('.')) {
                                                                newKey = null;
                                                            }

                                                            const newMappings = [...(logic.mappings || [])];
                                                            newMappings[mIdx] = { ...mapping, index: isNaN(newIdx) ? null : newIdx, key: newKey, inputLabel: rawVal, preview: '' };
                                                            setLogic({ ...logic, mappings: newMappings });
                                                        }}
                                                        onFocus={pushHistory}
                                                        className="w-full bg-transparent text-xs text-slate-700 dark:text-slate-300 border-none outline-none focus:ring-0 p-1.5 truncate font-mono placeholder:text-slate-400"
                                                        placeholder="Drag or type [3] or [3].prop..."
                                                    />
                                                    {(mapping.preview && mapping.inputLabel) && (
                                                        <span className="absolute right-2 text-[9px] text-slate-400 bg-slate-200 dark:bg-slate-700 px-1 rounded truncate max-w-[80px]" title={mapping.preview}>
                                                            = {mapping.preview}
                                                        </span>
                                                    )}
                                                </div>
                                            </div>

                                            <div className="flex items-center shrink-0">
                                                <span className="text-xs font-medium text-slate-400 mx-1">➜</span>
                                            </div>

                                            <div className="flex-1 bg-slate-50 dark:bg-slate-900/50 rounded-md border border-slate-200 dark:border-slate-700 p-1 flex items-center">
                                                <div className="text-[10px] font-semibold text-slate-400 px-2 shrink-0 border-r border-slate-200 dark:border-slate-700 whitespace-nowrap">
                                                    Destination
                                                </div>
                                                <select
                                                    onFocus={pushHistory}
                                                    value={mapping.targetVariable || ''}
                                                    onChange={e => {
                                                        const newMappings = [...(logic.mappings || [])];
                                                        newMappings[mIdx] = { ...mapping, targetVariable: e.target.value };
                                                        setLogic({ ...logic, mappings: newMappings });
                                                    }}
                                                    className="w-full text-xs py-1.5 px-2 bg-transparent text-slate-700 dark:text-slate-300 border-none outline-none focus:ring-0 truncate cursor-pointer appearance-none"
                                                >
                                                    <option value="">Select Variable...</option>
                                                    {assignableVarOptions.map((option: any) => <option key={option.id} value={option.name}>{option.name}</option>)}
                                                </select>
                                            </div>

                                            <button
                                                onClick={() => {
                                                    pushHistory();
                                                    const newMappings = logic.mappings.filter((_: any, i: number) => i !== mIdx);
                                                    setLogic({ ...logic, mappings: newMappings });
                                                }}
                                                className="absolute -right-2 -top-2 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-600 rounded-full p-1 text-slate-400 hover:text-red-500 shadow-sm opacity-0 group-hover/case:opacity-100 transition-opacity"
                                                title="Remove Mapping"
                                            >
                                                <Trash2 className="w-3.5 h-3.5" />
                                            </button>
                                        </div>
                                    ))}
                                </div>

                                <div className="pt-2 mt-2 border-t border-slate-100 dark:border-slate-700/50">
                                    <button
                                        onClick={() => {
                                            pushHistory();
                                            setLogic({ ...logic, mappings: [...(logic.mappings || []), { index: null, key: null, preview: '', targetVariable: '' }] });
                                        }}
                                        className="text-xs font-medium text-purple-600 dark:text-purple-400 hover:text-purple-700 bg-white dark:bg-slate-800 border border-dashed border-purple-300 dark:border-purple-700/50 hover:border-purple-400 dark:hover:border-purple-600 px-3 py-1.5 rounded-md flex items-center gap-1.5 transition-colors shadow-sm"
                                    >
                                        <Plus className="w-3.5 h-3.5" /> Add Mapping
                                    </button>
                                </div>
                            </div>
                        </div>
                    )}
                    {/* Execution & Result Bottom Area */}
                    <div className="pt-2 flex flex-col sm:flex-row gap-2">
                        {/* Fill Output Variable (Global for all modes but configured per mode usually, let's keep it clean) */}
                        {(v.model === 'if' || !v.model || v.model === 'switch') && (
                            <div className="flex-1 bg-slate-50 dark:bg-slate-900/50 rounded-lg border border-slate-200 dark:border-slate-700/80 p-1 flex items-center group/output relative transition-colors focus-within:border-purple-500/50 focus-within:ring-1 focus-within:ring-purple-500/50">
                                <div className="text-xs font-semibold text-slate-500 dark:text-slate-400 px-3 shrink-0 border-r border-slate-200 dark:border-slate-700">
                                    Destination
                                </div>
                                <select
                                    onFocus={pushHistory}
                                    value={logic.outputVariable || ''}
                                    onChange={e => setLogic({ ...logic, outputVariable: e.target.value })}
                                    className="w-full text-sm py-1.5 px-3 bg-transparent text-slate-700 dark:text-slate-300 border-none outline-none focus:ring-0 truncate cursor-pointer appearance-none"
                                >
                                    <option value="">Assign to the function itself</option>
                                    {assignableVarOptions.map(option => <option key={option.id} value={option.name}>{option.name}</option>)}
                                </select>
                            </div>
                        )}

                        <div className="flex-1 bg-slate-50 dark:bg-slate-900/50 rounded-lg border border-slate-200 dark:border-slate-700/80 p-1 flex items-center group/input relative transition-colors focus-within:border-purple-500/50 focus-within:ring-1 focus-within:ring-purple-500/50">
                            <div className="text-xs font-semibold text-slate-500 dark:text-slate-400 px-3 shrink-0 border-r border-slate-200 dark:border-slate-700">
                                Result
                            </div>
                            <input
                                type="text"
                                value={v.value || ''}
                                readOnly
                                className="w-full text-sm py-1.5 px-3 bg-transparent text-slate-800 dark:text-slate-200 border-none outline-none cursor-default font-medium truncate"
                                placeholder="..."
                            />
                            <button
                                onClick={() => { setActiveVariableId(v.id); setActiveField('value'); }}
                                className="absolute right-1.5 top-1.5 p-1 text-slate-400 hover:text-purple-600 dark:hover:text-purple-400 opacity-0 group-hover/input:opacity-100 transition-opacity bg-white dark:bg-slate-800 rounded-md shadow-sm border border-slate-200 dark:border-slate-700"
                            >
                                <ExternalLink className="w-3.5 h-3.5" />
                            </button>
                        </div>
                    </div>

                    {/* Footer: Delete - matches AI variable card layout */}
                    <div className="flex items-center justify-between mt-2 pt-1 border-t border-slate-100 dark:border-slate-800">
                        <div></div>
                        <button
                            onClick={() => { pushHistory(); if (window.confirm("Delete Function?")) { cancelFunctionPromptPersist(v.id); deleteVariable(v.id); } }}
                            className="p-1 text-slate-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 rounded transition-colors"
                            title="Delete"
                        >
                            <Trash2 className="w-3.5 h-3.5" />
                        </button>
                    </div>
                </div>
            </div>
        </div >
    );
};
