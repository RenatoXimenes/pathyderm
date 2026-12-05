import React, { useState, forwardRef, useImperativeHandle } from 'react';
import { useForm } from '../../context/FormContext';
import { Settings, Save, LayoutTemplate, Share, Plus, GripVertical, Trash2, FileJson, X, Wand2, Loader2, Download } from 'lucide-react';
import { Button } from '../UI/UI';
import { toast } from 'sonner';
import { FieldTypePicker } from './FieldTypePicker';
import { HierarchicalModelSelector } from '../common/HierarchicalModelSelector';
import { GoogleDrivePicker } from '../documents/GoogleDrivePicker';
import { formsAPI, driveAPI } from '../../services/api';

const FIELD_TYPES = [
    { type: 'text', label: 'Short Text' },
    { type: 'textarea', label: 'Long Text' },
    { type: 'date', label: 'Date' },
    { type: 'select', label: 'Single Selection (Dropdown)' },
    { type: 'radio', label: 'Unique Selection (Radio)' },
    { type: 'checkbox', label: 'Multiple Choice (Checkbox)' },
    { type: 'file', label: 'File/Photo Upload' },
    { type: 'dynamic_list', label: 'Enumerated Text Boxes' },
    { type: 'entity_list', label: 'Dynamic List (objects)' },
    { type: 'section', label: 'Section / Title Splitter' }
];

export interface FormBuilderRef {
    handleSave: () => Promise<void>;
    openImportModal: () => void;
}

const FormBuilder = forwardRef<FormBuilderRef, {}>((props, ref) => {
    const { selectedForm, updateForm, setIsDirty } = useForm();

    // Local state for immediate edits
    const [fields, setFields] = useState<any[]>(selectedForm?.schema || []);

    // Drag and Drop state
    const [draggedItemIndex, setDraggedItemIndex] = useState<number | null>(null);
    const [draggedOverItemIndex, setDraggedOverItemIndex] = useState<number | null>(null);
    const [dragPosition, setDragPosition] = useState<'top' | 'bottom' | 'left' | 'right' | null>(null);

    // Import JSON Modal State
    const [isImportModalOpen, setIsImportModalOpen] = useState(false);
    const [importJsonText, setImportJsonText] = useState('');
    const [importMode, setImportMode] = useState<'manual' | 'ai'>('manual');
    const [aiInstructions, setAiInstructions] = useState('');
    const [aiProvider, setAiProvider] = useState('');
    const [isGenerating, setIsGenerating] = useState(false);

    // Drive Picker State
    const [drivePickerOpenForIdx, setDrivePickerOpenForIdx] = useState<number | null>(null);

    // Sync when selected form changes
    React.useEffect(() => {
        if (selectedForm) {
            setFields(selectedForm.schema || []);
        }
    }, [selectedForm?.id]);

    useImperativeHandle(ref, () => ({
        handleSave: async () => {
            if (!selectedForm) return;
            try {
                const res = await updateForm(selectedForm.id, { schema: fields });
                if (!res) {
                    toast.error("Save failed. Check the console.");
                }
            } catch (e) {
                console.error("Save error:", e);
                toast.error("Unknown error while saving the form.");
            }
        },
        openImportModal: () => setIsImportModalOpen(true)
    }));

    const addField = (presetType: string = 'text') => {
        const newField = {
            id: `fld_${Date.now()}_${Math.random().toString(36).substr(2, 5)}`,
            type: presetType,
            name: `campo_${fields.length + 1}`,
            label: 'New Question',
            placeholder: '',
            required: presetType === 'section' ? false : true,
            options: presetType === 'select' || presetType === 'radio' || presetType === 'checkbox' ? ['Option 1', 'Option 2'] : [],
            schema: presetType === 'entity_list' ? [{ name: 'item', type: 'text', label: 'Item' }] : undefined
        };
        setFields([...fields, newField]);
        setIsDirty(true);
    };

    const updateField = (index: number, updates: any) => {
        const newFields = [...fields];
        newFields[index] = { ...newFields[index], ...updates };
        setFields(newFields);
        setIsDirty(true);
    };

    const removeField = (index: number) => {
        if (window.confirm('Are you sure you want to remove this field?')) {
            const newFields = [...fields];
            newFields.splice(index, 1);
            setFields(newFields);
            setIsDirty(true);
        }
    };

    // Use a ref for drag position so onDrop always reads the latest value
    // (React state batching can cause stale reads in event handlers)
    const dragPositionRef = React.useRef<'top' | 'bottom' | 'left' | 'right' | null>(null);
    const draggedItemRef = React.useRef<number | null>(null);
    const draggedOverRef = React.useRef<number | null>(null); // Last hovered target index
    const isDraggingRef = React.useRef(false); // Guard against double handleDragEnd

    const handleDragStart = (e: React.DragEvent, index: number) => {
        console.log(`[DND] 🟢 DRAG START: index=${index}, field="${fields[index]?.label}"`);
        setDraggedItemIndex(index);
        draggedItemRef.current = index;
        isDraggingRef.current = true;
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', String(index)); // Required for Firefox
    };

    const handleDragOver = (e: React.DragEvent, index: number) => {
        e.preventDefault();
        e.dataTransfer.dropEffect = 'move';

        const src = draggedItemRef.current;
        if (src === null || src === index) return;

        const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;
        const width = rect.width;
        const height = rect.height;

        // 35% edges for left/right column merge intent
        // (wider zone ensures tall cards like checkbox/radio are still easy to target laterally)
        const edgeX = width * 0.35;

        let position: 'top' | 'bottom' | 'left' | 'right';
        if (x < edgeX) {
            position = 'left';
        } else if (x > width - edgeX) {
            position = 'right';
        } else if (y < height / 2) {
            position = 'top';
        } else {
            position = 'bottom';
        }

        // Sections and items being dragged as sections cannot merge side-by-side
        const targetField = fields[index];
        const srcField = fields[src];
        if ((targetField?.type === 'section' || srcField?.type === 'section') && (position === 'left' || position === 'right')) {
            // Force to vertical-only for sections
            position = y < height / 2 ? 'top' : 'bottom';
        }

        // Always update the ref (cheap, synchronous)
        dragPositionRef.current = position;
        draggedOverRef.current = index;

        // Only update state when changed (to avoid re-renders)
        if (draggedOverItemIndex !== index || dragPosition !== position) {
            setDraggedOverItemIndex(index);
            setDragPosition(position);
        }
    };

    /**
     * Normalize rows: scan ALL fields and group them into "rows" (sum of gridSpans <= 12).
     * Fix orphaned items that have fractional spans but are alone on their row.
     */
    const normalizeRows = (arr: any[]) => {
        console.log('[DND] normalizeRows BEFORE:', arr.map((f, i) => `[${i}] ${f.label} span=${f.gridSpan || 12}`).join(' | '));
        let i = 0;
        while (i < arr.length) {
            // Sections always full width
            if (arr[i].type === 'section') {
                arr[i].gridSpan = 12;
                i++;
                continue;
            }

            // Collect one visual row
            const rowStart = i;
            let rowSum = 0;
            while (
                i < arr.length &&
                arr[i].type !== 'section' &&
                rowSum + (arr[i].gridSpan || 12) <= 12
            ) {
                rowSum += arr[i].gridSpan || 12;
                i++;
            }

            const rowCount = i - rowStart;
            console.log(`[DND]   row [${rowStart}..${i - 1}] count=${rowCount} sum=${rowSum}`);

            // If a single item sits alone with a fractional span, expand it to full
            if (rowCount === 1 && (arr[rowStart].gridSpan || 12) < 12) {
                console.log(`[DND]   → orphan "${arr[rowStart].label}" span ${arr[rowStart].gridSpan} → 12`);
                arr[rowStart].gridSpan = 12;
            }
            // If two items sit on a row but their spans don't add up to 12, equalize
            else if (rowCount === 2 && rowSum !== 12) {
                console.log(`[DND]   → equalize 2 items to 6+6`);
                arr[rowStart].gridSpan = 6;
                arr[rowStart + 1].gridSpan = 6;
            }
            // If three items on a row, equalize
            else if (rowCount === 3 && rowSum !== 12) {
                console.log(`[DND]   → equalize 3 items to 4+4+4`);
                arr[rowStart].gridSpan = 4;
                arr[rowStart + 1].gridSpan = 4;
                arr[rowStart + 2].gridSpan = 4;
            }
        }
        console.log('[DND] normalizeRows AFTER:', arr.map((f, i) => `[${i}] ${f.label} span=${f.gridSpan || 12}`).join(' | '));
    };

    /**
     * Find which "row" (group of fields up to span sum 12) a given index belongs to.
     * Returns [rowStartIndex, rowEndIndex (exclusive)].
     */
    const findRow = (arr: any[], targetIdx: number): [number, number] => {
        let i = 0;
        while (i < arr.length) {
            if (arr[i].type === 'section') {
                if (i === targetIdx) return [i, i + 1];
                i++;
                continue;
            }
            const rowStart = i;
            let rowSum = 0;
            while (
                i < arr.length &&
                arr[i].type !== 'section' &&
                rowSum + (arr[i].gridSpan || 12) <= 12
            ) {
                rowSum += arr[i].gridSpan || 12;
                i++;
            }
            if (targetIdx >= rowStart && targetIdx < i) {
                console.log(`[DND] findRow(${targetIdx}): row=[${rowStart},${i}) count=${i - rowStart}`);
                return [rowStart, i];
            }
        }
        console.log(`[DND] findRow(${targetIdx}): fallback single`);
        return [targetIdx, targetIdx + 1];
    };

    const handleDrop = (e: React.DragEvent, targetIndex: number) => {
        e.preventDefault();
        e.stopPropagation();

        // Read from refs (always fresh, no stale state)
        const srcIndex = draggedItemRef.current;
        const pos = dragPositionRef.current;

        console.log(`[DND] 🔵 DROP: src=${srcIndex} → target=${targetIndex}, pos="${pos}"`);
        console.log(`[DND]   fields before:`, fields.map((f, i) => `[${i}]"${f.label}" span=${f.gridSpan || 12}`).join(' | '));

        if (srcIndex === null || srcIndex === targetIndex || pos === null) {
            console.log(`[DND] ❌ DROP CANCELLED: srcIndex=${srcIndex}, targetIndex=${targetIndex}, pos=${pos}`);
            handleDragEnd();
            return;
        }

        const newFields = fields.map(f => ({ ...f })); // deep copy each field
        const draggedItem = { ...newFields[srcIndex] };

        console.log(`[DND]   dragged="${draggedItem.label}" (idx ${srcIndex}) → target="${newFields[targetIndex]?.label}" (idx ${targetIndex})`);

        // Remove from original position
        newFields.splice(srcIndex, 1);

        // Adjust target index after removal
        const tgt = srcIndex < targetIndex ? targetIndex - 1 : targetIndex;
        console.log(`[DND]   adjusted target index: ${tgt} (src was ${srcIndex < targetIndex ? 'before' : 'at/after'} target)`);

        if (pos === 'left' || pos === 'right') {
            // ───── Column merge logic ─────
            const target = newFields[tgt];
            console.log(`[DND]   SIDE DROP (${pos}) onto "${target?.label}"`);

            // Don't allow merging sections
            if (draggedItem.type === 'section' || target?.type === 'section') {
                console.log(`[DND]   → section detected, converting to vertical reorder`);
                toast.info('Section splitters cannot share columns.');
                draggedItem.gridSpan = 12;
                const ins = pos === 'left' ? tgt : tgt + 1;
                newFields.splice(ins, 0, draggedItem);
            } else {
                // How many items are already on the target's row?
                const [rowStart, rowEnd] = findRow(newFields, tgt);
                const rowCount = rowEnd - rowStart;
                console.log(`[DND]   target row: [${rowStart},${rowEnd}) has ${rowCount} items`);

                if (rowCount >= 3) {
                    console.log(`[DND]   → row full, inserting below`);
                    draggedItem.gridSpan = 12;
                    newFields.splice(tgt + 1, 0, draggedItem);
                } else if (rowCount === 2) {
                    console.log(`[DND]   → 2→3 items, all get span 4`);
                    for (let r = rowStart; r < rowEnd; r++) {
                        newFields[r].gridSpan = 4;
                    }
                    draggedItem.gridSpan = 4;
                    const ins = pos === 'left' ? tgt : tgt + 1;
                    newFields.splice(ins, 0, draggedItem);
                } else {
                    console.log(`[DND]   → 1→2 items, both get span 6`);
                    target.gridSpan = 6;
                    draggedItem.gridSpan = 6;
                    const ins = pos === 'left' ? tgt : tgt + 1;
                    newFields.splice(ins, 0, draggedItem);
                }
            }
        } else {
            // ───── Reorder logic (top/bottom) ─────
            console.log(`[DND]   VERTICAL DROP (${pos})`);
            draggedItem.gridSpan = 12;
            const ins = pos === 'top' ? tgt : tgt + 1;
            newFields.splice(ins, 0, draggedItem);
        }

        // Normalize all rows to fix orphans
        normalizeRows(newFields);

        console.log(`[DND] ✅ RESULT:`, newFields.map((f, i) => `[${i}]"${f.label}" span=${f.gridSpan || 12}`).join(' | '));

        setFields(newFields);
        setIsDirty(true);
        handleDragEnd();
    };

    const handleDragEnd = () => {
        if (!isDraggingRef.current) return; // Prevent double fire
        console.log(`[DND] 🔴 DRAG END`);
        isDraggingRef.current = false;
        setDraggedItemIndex(null);
        draggedItemRef.current = null;
        draggedOverRef.current = null;
        setDraggedOverItemIndex(null);
        setDragPosition(null);
        dragPositionRef.current = null;
    };

    const getColSpanClass = (span?: number) => {
        switch (span) {
            case 4: return 'col-span-12 lg:col-span-4';
            case 6: return 'col-span-12 lg:col-span-6';
            case 12:
            default: return 'col-span-12';
        }
    };

    const handleImportJson = () => {
        try {
            const parsed = JSON.parse(importJsonText);
            if (Array.isArray(parsed)) {
                setFields(parsed);
                setIsImportModalOpen(false);
                setImportJsonText('');
                setIsDirty(true);
                toast.success('Successfully imported schema! Click Save to persist.');
            } else {
                toast.error('JSON must be a field array.');
            }
        } catch (e) {
            toast.error('Invalid JSON. Check syntax.');
        }
    };

    const handleExportJson = () => {
        try {
            const dataStr = JSON.stringify(fields, null, 2);
            const blob = new Blob([dataStr], { type: 'text/plain' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `form_${selectedForm?.id || 'export'}_schema.txt`;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
            toast.success('Schema successfully exported!');
        } catch (e) {
            console.error('Export error:', e);
            toast.error('Error exporting schema.');
        }
    };

    const handleGenerateAI = async () => {
        if (!aiInstructions.trim()) {
            toast.error('Tell the AI instructions.');
            return;
        }

        setIsGenerating(true);
        try {
            const systemPrompt = `Create a PathRAG form that follows the user’s instructions and the schema below.
Return a raw JSON array of objects. Omit Markdown formatting, including \`\`\`json, and surrounding prose. Begin with [ and end with ].
Allowed field types: 'text', 'textarea', 'date', 'select', 'radio', 'checkbox', 'file', 'dynamic_list', 'entity_list', 'section'.
Example field:
{
  "id": "fld_123",
  "type": "text",
  "name": "variable_name_snake_case",
  "label": "Question text",
  "required": true
}
Additional rules:
- Fields 'select', 'radio', 'checkbox' must include the property "options": ["Option 1", "Option 2"]
- A field of type 'entity_list' must include "schema": [{"name": "column_name", "type": "text", "label": "Column name"}]
- A field of type 'section' must include "type": "section", "label": "Section title", "placeholder": "Optional subtitle" and may omit "name".
- Every type except section may set "required" to true or false.`;

            let provider = undefined;
            let model = undefined;
            if (aiProvider && aiProvider !== 'default') {
                const parts = aiProvider.split(':');
                provider = parts[0];
                if (parts.length > 1) {
                    model = parts.slice(1).join(':');
                }
            }

            const res = await formsAPI.generateSchema({
                instructions: aiInstructions,
                system_prompt: systemPrompt,
                provider,
                model,
                agentMode: false
            });

            if (res.data && res.data.schema) {
                const parsed = JSON.parse(res.data.schema);
                if (Array.isArray(parsed)) {
                    setFields(parsed);
                    setIsImportModalOpen(false);
                    setAiInstructions('');
                    setIsDirty(true);
                    toast.success('Form generated with AI and successfully imported! Click Save to persist.');
                } else {
                    toast.error('The AI generated an invalid format. Try again.');
                }
            }
        } catch (e: any) {
            console.error('AI Generation error:', e);
            toast.error('Error while generating form with AI.');
        } finally {
            setIsGenerating(false);
        }
    };

    if (!selectedForm) return null;

    return (
        <div className="flex flex-col h-full bg-slate-50 dark:bg-slate-900/40">
            {/* Builder Main Area — also accepts drops anywhere */}
            <div
                className="flex-1 overflow-y-auto p-3 md:p-4"
                onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; }}
                onDrop={(e) => {
                    e.preventDefault();
                    const lastTarget = draggedOverRef.current;
                    const lastPos = dragPositionRef.current;
                    if (lastTarget !== null && lastPos !== null) {
                        console.log(`[DND] 🔵 OUTER DROP — using last target=${lastTarget}, pos=${lastPos}`);
                        handleDrop(e, lastTarget);
                    } else {
                        handleDragEnd();
                    }
                }}
            >
                <div className="max-w-5xl mx-auto">

                    {/* Fields List — ALL drops handled at grid level via refs */}
                    <div
                        className="grid grid-cols-12 gap-x-4 gap-y-4 mb-8"
                        onDragOver={(e) => {
                            e.preventDefault();
                            e.dataTransfer.dropEffect = 'move';
                        }}
                        onDrop={(e) => {
                            // ALL drops land here. We always use the last-known indicator refs.
                            e.preventDefault();
                            const lastTarget = draggedOverRef.current;
                            const lastPos = dragPositionRef.current;
                            console.log(`[DND] 🔵 GRID DROP — using last target=${lastTarget}, pos=${lastPos}`);
                            if (lastTarget !== null && lastPos !== null) {
                                handleDrop(e, lastTarget);
                            } else {
                                handleDragEnd();
                            }
                        }}
                        onDragEnd={() => handleDragEnd()}
                    >
                        {fields.map((field, idx) => (
                            <div
                                key={field.id}
                                className={`${getColSpanClass(field.gridSpan)} group relative bg-white dark:bg-slate-800 border ${draggedOverItemIndex === idx && (dragPosition === 'top' || dragPosition === 'bottom') ? 'border-blue-500 border-2 scale-[1.01]' : 'border-slate-200 dark:border-slate-700'} rounded-xl shadow-sm overflow-visible transition-all hover:border-blue-300 dark:hover:border-blue-700 ${draggedItemIndex === idx ? 'opacity-50' : ''}`}
                                draggable
                                onDragStart={(e) => {
                                    e.stopPropagation();
                                    handleDragStart(e, idx);
                                }}
                                onDragOver={(e) => {
                                    e.stopPropagation();
                                    handleDragOver(e, idx);
                                }}
                            >
                                {/* Transparent overlay to capture ALL drag events while dragging.
                                    Without this, child elements (inputs, buttons, selects) 
                                    steal drag events and the drop never reaches the card. */}
                                {draggedItemIndex !== null && draggedItemIndex !== idx && (
                                    <div
                                        className="absolute inset-0 z-20"
                                        style={{ cursor: 'move' }}
                                        onDragOver={(e) => {
                                            e.preventDefault();
                                            e.stopPropagation();
                                            e.dataTransfer.dropEffect = 'move';
                                            handleDragOver(e, idx);
                                        }}
                                        onDragEnter={(e) => {
                                            e.preventDefault();
                                        }}
                                    />
                                )}

                                {/* Drop Indicators (Inner) */}
                                {draggedOverItemIndex === idx && dragPosition === 'left' && <div className="absolute left-0 top-0 bottom-0 w-2 bg-blue-500 z-30 rounded-l-xl" />}
                                {draggedOverItemIndex === idx && dragPosition === 'right' && <div className="absolute right-0 top-0 bottom-0 w-2 bg-blue-500 z-30 rounded-r-xl" />}
                                {draggedOverItemIndex === idx && dragPosition === 'top' && <div className="absolute top-0 left-0 right-0 h-2 bg-blue-500 z-30 rounded-t-xl" />}
                                {draggedOverItemIndex === idx && dragPosition === 'bottom' && <div className="absolute bottom-0 left-0 right-0 h-2 bg-blue-500 z-30 rounded-b-xl" />}

                                <div className="flex h-full items-stretch">
                                    {/* Drag Handle */}
                                    <div className="p-4 pt-5 cursor-grab active:cursor-grabbing text-slate-300 dark:text-slate-600 hover:text-slate-500">
                                        <GripVertical className="w-5 h-5 pointer-events-none" />
                                    </div>

                                    {/* Field Editor Core */}
                                    <div className="flex-1 p-4 pl-0 pr-12 pb-6 flex flex-col min-w-0">
                                        <div className="flex flex-col xl:flex-row gap-4 mb-4">
                                            {/* Label Input */}
                                            <div className="flex-1 min-w-0">
                                                <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1.5">Label (Question)</label>
                                                <input
                                                    type="text"
                                                    value={field.label}
                                                    onChange={e => updateField(idx, { label: e.target.value })}
                                                    className="w-full bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-700 rounded-lg px-3 py-2 text-sm font-medium focus:ring-2 focus:ring-blue-500/20 outline-none transition-all"
                                                    placeholder="Ex: What's the employee's name?"
                                                />
                                            </div>

                                            {/* Variable Name Input (Hidden for Section) */}
                                            {field.type !== 'section' && (
                                                <div className="flex-1 min-w-0">
                                                    <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1.5">Variable (Name)</label>
                                                    <div className="flex items-center form-variable-input">
                                                        <span className="bg-slate-100 dark:bg-slate-700 text-slate-500 px-3 py-2 border border-r-0 border-slate-200 dark:border-slate-600 rounded-l-lg text-sm font-mono">
                                                            {`{{`}
                                                        </span>
                                                        <input
                                                            type="text"
                                                            value={field.name}
                                                            onChange={e => updateField(idx, { name: e.target.value.replace(/[^a-z0-9_]/g, '') })}
                                                            className="w-full bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-700 px-3 py-2 text-sm font-mono focus:ring-2 focus:ring-blue-500/20 outline-none transition-all"
                                                            placeholder="variable_name"
                                                        />
                                                        <span className="bg-slate-100 dark:bg-slate-700 text-slate-500 px-3 py-2 border border-l-0 border-slate-200 dark:border-slate-600 rounded-r-lg text-sm font-mono">
                                                            {`}}`}
                                                        </span>
                                                    </div>
                                                    <p className="text-[10px] text-slate-400 mt-1 ml-1">Use only lowercase and underline letters.</p>
                                                </div>
                                            )}
                                        </div>

                                        <div className="flex flex-col xl:flex-row gap-4 mt-auto">
                                            {/* Field Type Selector */}
                                            <div className="min-w-[200px]">
                                                <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1.5">Field Type</label>
                                                <select
                                                    value={field.type}
                                                    onChange={e => {
                                                        const newType = e.target.value;
                                                        const update: any = { type: newType };
                                                        // Auto-init options or schema if missing and switching to a complex type
                                                        if ((newType === 'select' || newType === 'radio' || newType === 'checkbox') && !field.options?.length) {
                                                            update.options = ['Option 1', 'Option 2'];
                                                        }
                                                        if (newType === 'entity_list' && !field.schema?.length) {
                                                            update.schema = [{ name: 'item', type: 'text', label: 'Item' }];
                                                        }
                                                        updateField(idx, update);
                                                    }}
                                                    className="w-full bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500/20 outline-none appearance-none"
                                                >
                                                    {FIELD_TYPES.map(t => (
                                                        <option key={t.type} value={t.type}>{t.label}</option>
                                                    ))}
                                                </select>
                                            </div>

                                            {/* Placeholder / Description */}
                                            {field.type !== 'file' && (
                                                <div className="flex-1 min-w-0">
                                                    <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1.5">
                                                        {field.type === 'section' ? 'Description / Subtitle' : 'Placeholder'}
                                                    </label>
                                                    <input
                                                        type="text"
                                                        value={field.placeholder || ''}
                                                        onChange={e => updateField(idx, { placeholder: e.target.value })}
                                                        className="w-full bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500/20 outline-none transition-all"
                                                        placeholder={field.type === 'section' ? "Text that appears under the title of the section..." : "Tip text ex: Enter the name here..."}
                                                        disabled={field.type === 'entity_list' || field.type === 'date'}
                                                    />
                                                </div>
                                            )}
                                        </div>

                                        {/* Nested Logic (Options / Schema) */}
                                        {['select', 'radio', 'checkbox'].includes(field.type) && (
                                            <div className="mt-4 p-4 bg-slate-50 dark:bg-slate-900/30 rounded-lg border border-slate-200 dark:border-slate-700">
                                                <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">Available Options</label>
                                                <div className="space-y-2">
                                                    {(field.options || []).map((opt: string, optIdx: number) => (
                                                        <div key={optIdx} className="flex items-center gap-2">
                                                            <input
                                                                type="text"
                                                                value={opt}
                                                                onChange={e => {
                                                                    const newOpts = [...(field.options || [])];
                                                                    newOpts[optIdx] = e.target.value;
                                                                    updateField(idx, { options: newOpts });
                                                                }}
                                                                className="flex-1 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-md px-3 py-1.5 text-sm"
                                                            />
                                                            <button
                                                                onClick={() => {
                                                                    const newOpts = [...(field.options || [])];
                                                                    newOpts.splice(optIdx, 1);
                                                                    updateField(idx, { options: newOpts });
                                                                }}
                                                                className="p-1.5 text-slate-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 rounded"
                                                            >
                                                                <Trash2 className="w-4 h-4" />
                                                            </button>
                                                        </div>
                                                    ))}
                                                    <button
                                                        onClick={() => updateField(idx, { options: [...(field.options || []), `Option ${(field.options?.length || 0) + 1}`] })}
                                                        className="text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline flex items-center gap-1 mt-2"
                                                    >
                                                        <Plus className="w-3 h-3" /> Add Option
                                                    </button>
                                                </div>
                                            </div>
                                        )}

                                        {field.type === 'entity_list' && (
                                            <div className="mt-4 p-4 bg-orange-50 dark:bg-orange-900/10 rounded-lg border border-orange-200 dark:border-orange-800/30">
                                                <label className="block text-xs font-semibold text-orange-600 dark:text-orange-400 tracking-wider mb-2">
                                                    Columns of the Dynamic List (Subfields)
                                                </label>
                                                <div className="space-y-2">
                                                    {(field.schema || []).map((subField: any, subIdx: number) => (
                                                        <div key={subIdx} className="flex items-center gap-2 bg-white dark:bg-slate-800 p-2 rounded border border-orange-100 dark:border-slate-700 shadow-sm">
                                                            <input
                                                                type="text"
                                                                value={subField.label}
                                                                placeholder="Label (Ex. Part Name)"
                                                                onChange={e => {
                                                                    const newSchema = [...(field.schema || [])];
                                                                    newSchema[subIdx] = { ...newSchema[subIdx], label: e.target.value };
                                                                    updateField(idx, { schema: newSchema });
                                                                }}
                                                                className="flex-1 bg-transparent border-0 border-r border-slate-200 dark:border-slate-700 px-2 text-sm focus:ring-0"
                                                            />
                                                            <input
                                                                type="text"
                                                                value={subField.name}
                                                                placeholder="var_name"
                                                                onChange={e => {
                                                                    const newSchema = [...(field.schema || [])];
                                                                    newSchema[subIdx] = { ...newSchema[subIdx], name: e.target.value };
                                                                    updateField(idx, { schema: newSchema });
                                                                }}
                                                                className="w-28 bg-transparent border-0 border-r border-slate-200 dark:border-slate-700 px-2 text-xs font-mono text-slate-500 focus:ring-0"
                                                            />
                                                            <select
                                                                value={subField.type}
                                                                onChange={e => {
                                                                    const newSchema = [...(field.schema || [])];
                                                                    newSchema[subIdx] = { ...newSchema[subIdx], type: e.target.value };
                                                                    updateField(idx, { schema: newSchema });
                                                                }}
                                                                className="w-28 bg-transparent border-0 text-sm focus:ring-0 text-slate-600 dark:text-slate-300 appearance-none"
                                                            >
                                                                <option value="text">Text</option>
                                                                <option value="number">Number</option>
                                                                <option value="date">Date</option>
                                                            </select>
                                                            <button
                                                                onClick={() => {
                                                                    const newSchema = [...(field.schema || [])];
                                                                    newSchema.splice(subIdx, 1);
                                                                    updateField(idx, { schema: newSchema });
                                                                }}
                                                                className="p-1 text-slate-400 hover:text-red-500"
                                                            >
                                                                <Trash2 className="w-4 h-4" />
                                                            </button>
                                                        </div>
                                                    ))}
                                                    <button
                                                        onClick={() => {
                                                            const newSchema = [...(field.schema || [])];
                                                            newSchema.push({ name: `col_${newSchema.length + 1}`, label: 'New Column', type: 'text' });
                                                            updateField(idx, { schema: newSchema });
                                                        }}
                                                        className="text-xs font-medium text-orange-600 dark:text-orange-400 hover:underline flex items-center gap-1 mt-2 mx-1"
                                                    >
                                                        <Plus className="w-3 h-3" /> Add Column
                                                    </button>
                                                </div>
                                            </div>
                                        )}

                                        {field.type === 'file' && (
                                            <div className="mt-4 p-4 bg-blue-50 dark:bg-blue-900/10 rounded-lg border border-blue-200 dark:border-blue-800/30">
                                                <div className="flex items-center justify-between mb-2">
                                                    <label className="block text-xs font-semibold text-blue-700 dark:text-blue-400 uppercase tracking-wider">
                                                        Save to Google Drive folder
                                                    </label>
                                                </div>
                                                <p className="text-xs text-slate-500 mb-3 leading-relaxed hidden md:block">
                                                    Choose a Google Drive folder to store the files automatically when submitting the form.
                                                </p>

                                                <div className="flex items-center gap-3">
                                                    <Button
                                                        type="button"
                                                        variant="secondary"
                                                        onClick={() => setDrivePickerOpenForIdx(idx)}
                                                        className="text-xs whitespace-nowrap bg-white border-blue-200 text-blue-600 hover:bg-blue-50 dark:bg-slate-800 dark:border-blue-800 dark:text-blue-400 dark:hover:bg-slate-700"
                                                    >
                                                        <img src="/drive.ico" alt="Drive" className="w-4 h-4 mr-2" />
                                                        Select Folder
                                                    </Button>

                                                    <div className="flex-1 min-w-0 bg-white dark:bg-slate-800 border border-blue-200 dark:border-blue-700/50 rounded-lg px-3 py-2 text-sm text-slate-600 dark:text-slate-300 truncate">
                                                        {field.driveFolderName || field.driveFolderId ? (
                                                            <span className="font-medium text-slate-800 dark:text-slate-200">
                                                                {field.driveFolderName || field.driveFolderId}
                                                            </span>
                                                        ) : (
                                                            <span className="text-slate-400 font-medium">Root Folder (My Drive)</span>
                                                        )}
                                                    </div>

                                                    {field.driveFolderId && (
                                                        <button
                                                            type="button"
                                                            onClick={() => updateField(idx, { driveFolderId: null, driveFolderName: null })}
                                                            className="p-2 text-slate-400 hover:text-red-500 hover:bg-white dark:hover:bg-slate-800 rounded transition-colors"
                                                            title="Clear Selection"
                                                        >
                                                            <X className="w-4 h-4" />
                                                        </button>
                                                    )}
                                                </div>
                                            </div>
                                        )}

                                    </div>
                                </div>

                                {/* Required toggle — top right corner */}
                                {field.type !== 'section' && (
                                    <label className="absolute top-2 right-2 z-10 flex items-center gap-1 cursor-pointer opacity-70 hover:opacity-100 transition-opacity" title="Mark as required">
                                        <input
                                            type="checkbox"
                                            checked={field.required}
                                            onChange={e => updateField(idx, { required: e.target.checked })}
                                            className="sr-only peer"
                                        />
                                        <div className="w-7 h-4 bg-slate-200 peer-focus:ring-1 peer-focus:ring-blue-300 rounded-full peer dark:bg-slate-700 peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-3 after:w-3 after:transition-all dark:border-slate-600 peer-checked:bg-blue-600 relative"></div>
                                        <span className="text-[8px] font-semibold text-slate-400 uppercase">Obrig.</span>
                                    </label>
                                )}

                                {/* Delete button — bottom right corner */}
                                <button
                                    onClick={() => removeField(idx)}
                                    className="absolute bottom-1.5 right-1.5 z-10 text-slate-300 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 p-1 rounded transition-colors opacity-0 group-hover:opacity-100"
                                    title="Delete Field"
                                >
                                    <Trash2 className="w-3.5 h-3.5" />
                                </button>

                                {/* Resize Controls Overlay (Visible on Hover) */}
                                {field.type !== 'section' && (
                                    <div className="hidden absolute top-2 right-20 flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity bg-white dark:bg-slate-800 rounded shadow-sm border border-slate-200 dark:border-slate-700 p-0.5">
                                        <button
                                            title="Expand"
                                            className="p-1 hover:bg-slate-100 dark:hover:bg-slate-700 rounded text-slate-500"
                                            onClick={(e) => {
                                                e.stopPropagation();
                                                const currentSpan = field.gridSpan || 12;
                                                if (currentSpan < 12) {
                                                    const newSpan = currentSpan === 4 ? 6 : 12;
                                                    const newFields = [...fields];
                                                    newFields[idx].gridSpan = newSpan;
                                                    setFields(newFields);
                                                    setIsDirty(true);
                                                }
                                            }}
                                            disabled={(field.gridSpan || 12) === 12}
                                        >
                                            <Plus className={`w-3 h-3 ${(field.gridSpan || 12) === 12 ? 'opacity-30' : ''}`} />
                                        </button>
                                        <span className="text-[9px] font-mono px-1 font-semibold">{(field.gridSpan || 12)}/12</span>
                                    </div>
                                )}
                            </div>
                        ))}
                    </div>

                    {/* Drop Zone at bottom for dragging to the very end */}
                    {fields.length > 0 && draggedItemIndex !== null && (
                        <div
                            className="col-span-12 h-16 border-2 border-dashed border-blue-200 dark:border-blue-900/50 rounded-xl mb-6 flex items-center justify-center bg-blue-50/50 dark:bg-blue-900/10 text-blue-500 font-medium opacity-50 hover:opacity-100 transition-opacity"
                            onDragEnter={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; }}
                            onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; }}
                            onDrop={(e) => {
                                e.preventDefault();
                                if (draggedItemIndex !== null) {
                                    const newFields = fields.map(f => ({ ...f }));
                                    const draggedItem = newFields.splice(draggedItemIndex, 1)[0];
                                    draggedItem.gridSpan = 12;
                                    newFields.push(draggedItem);
                                    normalizeRows(newFields);
                                    setFields(newFields);
                                    setIsDirty(true);
                                }
                                handleDragEnd();
                            }}
                        >
                            Release at the end of the form
                        </div>
                    )}

                    {/* Add Field Button */}
                    <div className="flex justify-center border-2 border-dashed border-slate-200 dark:border-slate-700 rounded-xl p-8 bg-slate-50/50 dark:bg-slate-800/20 hover:bg-slate-50 hover:border-blue-300 dark:hover:bg-slate-800/80 transition-all">
                        <div className="text-center w-full">
                            <div className="w-12 h-12 bg-white dark:bg-slate-800 rounded-full shadow-sm flex items-center justify-center mx-auto mb-3 border border-slate-100 dark:border-slate-700">
                                <Plus className="w-6 h-6 text-blue-500" />
                            </div>
                            <h3 className="font-medium text-slate-700 dark:text-slate-200 mb-1">Add Field</h3>
                            <p className="text-xs text-slate-500 mb-6">Choose a type to insert into the form</p>

                            <FieldTypePicker onSelect={addField} />
                        </div>
                    </div>

                </div>
            </div>

            {/* Import JSON Modal */}
            {isImportModalOpen && (
                <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/30">
                    <div className="bg-white dark:bg-slate-800 rounded-2xl shadow-xl w-full max-w-2xl overflow-hidden border border-slate-200 dark:border-slate-700">
                        <div className="flex justify-between items-center p-4 border-b border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50">
                            <h3 className="font-semibold text-slate-800 dark:text-slate-200 flex items-center gap-2">
                                {importMode === 'manual' ? <FileJson className="w-5 h-5 text-blue-500" /> : <Wand2 className="w-5 h-5 text-purple-500" />}
                                Import or Generate Schema
                            </h3>
                            <button onClick={() => setIsImportModalOpen(false)} className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 transition-colors p-1">
                                <X className="w-5 h-5" />
                            </button>
                        </div>

                        <div className="flex border-b border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50">
                            <button
                                onClick={() => setImportMode('manual')}
                                className={`flex-1 py-3 text-sm font-medium transition-colors ${importMode === 'manual' ? 'text-blue-600 border-b-2 border-blue-600 dark:text-blue-400 dark:border-blue-400' : 'text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200'}`}
                            >
                                Import Manually
                            </button>
                            <button
                                onClick={() => setImportMode('ai')}
                                className={`flex-1 py-3 text-sm font-medium transition-colors flex items-center justify-center gap-2 ${importMode === 'ai' ? 'text-purple-600 border-b-2 border-purple-600 dark:text-purple-400 dark:border-purple-400' : 'text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200'}`}
                            >
                                <Wand2 className="w-4 h-4" />
                                Generate with AI
                            </button>
                        </div>

                        <div className="p-4">
                            {importMode === 'manual' ? (
                                <>
                                    <p className="text-sm text-slate-500 dark:text-slate-400 mb-3">
                                        Paste the schema JSON (Object array) to overwrite the current fields of the form. This is useful for migrating large forms.
                                    </p>
                                    <textarea
                                        value={importJsonText}
                                        onChange={(e) => setImportJsonText(e.target.value)}
                                        className="w-full h-96 p-4 font-mono text-sm bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg outline-none focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 resize-none text-slate-700 dark:text-slate-300"
                                        placeholder={`[\n  {\n    "id": "fld_123",\n    "type": "text",\n    "name": "example",\n    "label": "Example"\n  }\n]`}
                                        spellCheck={false}
                                    />
                                </>
                            ) : (
                                <div className="space-y-4">
                                    <p className="text-sm text-slate-500 dark:text-slate-400">
                                        Describe how you want the form to be. AI will configure field types (text, multiple choice, etc.) and options for you.
                                    </p>
                                    <div>
                                        <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1.5 flex items-center gap-2">
                                            AI model
                                        </label>
                                        <HierarchicalModelSelector
                                            value={aiProvider}
                                            onChange={setAiProvider}
                                            className="w-full bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg px-3 py-2.5 text-sm focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 outline-none text-slate-700 dark:text-slate-200"
                                        />
                                    </div>
                                    <div>
                                        <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1.5">Instructions for AI</label>
                                        <textarea
                                            value={aiInstructions}
                                            onChange={(e) => setAiInstructions(e.target.value)}
                                            className="w-full h-48 p-4 text-sm bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg outline-none focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 resize-none text-slate-700 dark:text-slate-300"
                                            placeholder="E.g. Create an onboarding form for new employees. I need a full name, date of birth, position (options: Junior, Full, Senior), and upload a photo of the document."
                                            disabled={isGenerating}
                                        />
                                    </div>
                                </div>
                            )}
                        </div>
                        <div className="p-4 border-t border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50 flex justify-between items-center">
                            <div>
                                <Button variant="secondary" onClick={handleExportJson} className="flex items-center gap-2">
                                    <Download className="w-4 h-4" />
                                    Export Current Schema (.txt)
                                </Button>
                            </div>
                            <div className="flex justify-end gap-2">
                                <Button variant="secondary" onClick={() => setIsImportModalOpen(false)}>Cancel</Button>
                                {importMode === 'manual' ? (
                                    <Button variant="primary" onClick={handleImportJson}>Import and Replace</Button>
                                ) : (
                                    <button
                                        onClick={handleGenerateAI}
                                        disabled={isGenerating}
                                        className="px-4 py-2 font-medium bg-purple-600 hover:bg-purple-700 text-white rounded-lg transition-colors flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
                                    >
                                        {isGenerating ? (
                                            <>
                                                <Loader2 className="w-4 h-4 animate-spin" />
                                                Generating...
                                            </>
                                        ) : (
                                            <>
                                                <Wand2 className="w-4 h-4" />
                                                Generate Form
                                            </>
                                        )}
                                    </button>
                                )}
                            </div>
                        </div>
                    </div>
                </div>
            )}
            <GoogleDrivePicker
                isOpen={drivePickerOpenForIdx !== null}
                onClose={() => setDrivePickerOpenForIdx(null)}
                mode="folder"
                onSelect={(items: any[]) => {
                    if (items.length > 0 && drivePickerOpenForIdx !== null) {
                        updateField(drivePickerOpenForIdx, {
                            driveFolderId: items[0].id,
                            driveFolderName: items[0].name
                        });
                    }
                    setDrivePickerOpenForIdx(null);
                }}
            />

        </div>
    );
});

FormBuilder.displayName = 'FormBuilder';
export default FormBuilder;
