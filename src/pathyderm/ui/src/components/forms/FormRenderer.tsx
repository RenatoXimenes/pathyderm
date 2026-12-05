import React, { useEffect, useState } from 'react';
import { Button } from '../UI/UI';
import { Plus, Trash2 } from 'lucide-react';

interface FormField {
    id: string;
    type: string;
    name: string;
    label: string;
    placeholder?: string;
    required?: boolean;
    options?: string[];
    schema?: any[]; // for entity_list
    gridSpan?: number;
}

interface FormRendererProps {
    schema: FormField[];
    onSubmit: (data: any) => void;
    isSubmitting?: boolean;
    themeColor?: string;
    initialData?: any;
    readOnly?: boolean;
}

const FormRenderer: React.FC<FormRendererProps> = ({
    schema,
    onSubmit,
    isSubmitting = false,
    themeColor = '#3B82F6',
    initialData = {},
    readOnly = false
}) => {
    // Local state to track form values
    const [formData, setFormData] = useState<Record<string, any>>(initialData);
    const [errors, setErrors] = useState<Record<string, string>>({});

    useEffect(() => {
        setFormData(initialData || {});
        setErrors({});
    }, [initialData]);

    const handleChange = (name: string, value: any) => {
        if (readOnly) return;
        setFormData(prev => ({ ...prev, [name]: value }));
        // Clear error when user types
        if (errors[name]) {
            setErrors(prev => {
                const newErrs = { ...prev };
                delete newErrs[name];
                return newErrs;
            });
        }
    };

    const validate = () => {
        let isValid = true;
        const newErrors: Record<string, string> = {};

        schema.forEach(field => {
            if (field.required) {
                const val = formData[field.name];
                if (val === undefined || val === null || val === '' || (Array.isArray(val) && val.length === 0)) {
                    newErrors[field.name] = 'This field is required.';
                    isValid = false;
                }
            }
        });

        setErrors(newErrors);
        return isValid;
    };

    const handleSubmit = (e: React.FormEvent) => {
        e.preventDefault();
        if (readOnly) return;

        if (validate()) {
            onSubmit(formData);
        } else {
            // Scroll to top or first error could go here
        }
    };

    const renderDynamicList = (field: FormField) => {
        let items: string[] = [];
        const rawValue = formData[field.name];

        if (Array.isArray(rawValue)) {
            items = rawValue;
        } else if (typeof rawValue === 'string' && rawValue.trim().startsWith('[')) {
            try {
                const parsed = JSON.parse(rawValue);
                items = Array.isArray(parsed) ? parsed : [];
            } catch (e) {
                items = [];
            }
        }

        const addItem = () => {
            handleChange(field.name, [...items, '']);
        };

        const updateItem = (idx: number, val: string) => {
            const newItems = [...items];
            newItems[idx] = val;
            handleChange(field.name, newItems);
        };

        const removeItem = (idx: number) => {
            const newItems = [...items];
            newItems.splice(idx, 1);
            handleChange(field.name, newItems);
        };

        return (
            <div className="space-y-3">
                {items.length > 0 && (
                    <div className="space-y-3">
                        {items.map((item: string, idx: number) => (
                            <div key={idx} className="flex items-start gap-3">
                                <div className="flex items-center justify-center shrink-0 w-8 h-12">
                                    <span className="text-sm font-semibold text-slate-400 dark:text-slate-500 font-mono">
                                        {idx + 1}.
                                    </span>
                                </div>
                                <div className="flex-1">
                                    {readOnly ? (
                                        <div className="bg-slate-50 dark:bg-slate-900/50 border border-slate-100 dark:border-slate-800 rounded-xl px-4 py-3 min-h-[48px] text-base text-slate-800 dark:text-slate-200">
                                            {item}
                                        </div>
                                    ) : (
                                        <input
                                            type="text"
                                            className="w-full bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-4 py-3 text-base text-slate-800 dark:text-slate-200 transition-colors focus:bg-white dark:focus:bg-slate-900 focus:border-blue-400 focus:ring-2 focus:ring-blue-500/20 outline-none"
                                            value={item || ''}
                                            onChange={e => updateItem(idx, e.target.value)}
                                            placeholder="Type here..."
                                        />
                                    )}
                                </div>
                                {!readOnly && (
                                    <button
                                        type="button"
                                        onClick={() => removeItem(idx)}
                                        className="mt-1 p-2.5 text-slate-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/30 rounded-lg transition-colors shrink-0"
                                    >
                                        <Trash2 className="w-5 h-5" />
                                    </button>
                                )}
                            </div>
                        ))}
                    </div>
                )}
                {!readOnly && (
                    <button
                        type="button"
                        onClick={addItem}
                        className="flex items-center gap-2 text-sm font-semibold mt-3 hover:opacity-80 transition-opacity ml-11"
                        style={{ color: themeColor }}
                    >
                        <Plus className="w-4 h-4" />
                        <span>Add Item</span>
                    </button>
                )}
            </div>
        );
    };

    const renderEntityList = (field: FormField) => {
        let items: any[] = [];
        const rawValue = formData[field.name];

        if (Array.isArray(rawValue)) {
            items = rawValue;
        } else if (typeof rawValue === 'string' && rawValue.trim().startsWith('[')) {
            try {
                const parsed = JSON.parse(rawValue);
                items = Array.isArray(parsed) ? parsed : [];
            } catch (e) {
                items = [];
            }
        }

        const itemSchema = field.schema || [];

        const addItem = () => {
            handleChange(field.name, [...items, {}]);
        };

        const updateItem = (idx: number, colName: string, val: any) => {
            const newItems = [...items];
            newItems[idx] = { ...newItems[idx], [colName]: val };
            handleChange(field.name, newItems);
        };

        const removeItem = (idx: number) => {
            const newItems = [...items];
            newItems.splice(idx, 1);
            handleChange(field.name, newItems);
        };

        return (
            <div className="space-y-4">
                {items.length > 0 && (
                    <div className="border border-slate-200 dark:border-slate-700 rounded-2xl overflow-hidden bg-slate-50 dark:bg-slate-900/50 shadow-sm">

                        {/* Mobile View (Cards) */}
                        <div className="md:hidden divide-y divide-slate-100 dark:divide-slate-800">
                            {items.map((item: any, idx: number) => (
                                <div key={idx} className="p-5 bg-white dark:bg-slate-800 space-y-4 relative">
                                    <div className="flex items-center justify-between mb-2">
                                        <div className="font-semibold text-slate-800 dark:text-slate-200 text-sm bg-slate-100 dark:bg-slate-700 px-2.5 py-1 rounded-md">
                                            Item {idx + 1}
                                        </div>
                                        {!readOnly && (
                                            <button
                                                type="button"
                                                onClick={() => removeItem(idx)}
                                                className="p-2 text-slate-400 hover:text-red-500 rounded-lg hover:bg-red-50 dark:hover:bg-red-900/30 transition-colors"
                                            >
                                                <Trash2 className="w-4 h-4" />
                                            </button>
                                        )}
                                    </div>

                                    <div className="space-y-4">
                                        {itemSchema.map((col: any) => (
                                            <div key={col.name} className="flex flex-col gap-1.5">
                                                <label className="text-xs font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">{col.label}</label>
                                                {readOnly ? (
                                                    <span className="text-base font-medium text-slate-800 dark:text-slate-200 bg-slate-50 dark:bg-slate-900/50 p-3 rounded-xl border border-slate-100 dark:border-slate-700">{item[col.name]}</span>
                                                ) : (
                                                    <input
                                                        type={col.type === 'date' ? 'date' : col.type === 'number' ? 'number' : 'text'}
                                                        className="w-full bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-700 rounded-xl px-4 py-3 text-base text-slate-800 dark:text-slate-200 transition-colors focus:bg-white dark:focus:bg-slate-800 focus:border-blue-400 focus:ring-2 focus:ring-blue-500/20 outline-none"
                                                        value={item[col.name] || ''}
                                                        onChange={e => updateItem(idx, col.name, e.target.value)}
                                                        placeholder={col.type === 'text' ? 'Type here...' : ''}
                                                    />
                                                )}
                                            </div>
                                        ))}
                                    </div>
                                </div>
                            ))}
                        </div>

                        {/* Desktop View (Table) */}
                        <div className="hidden md:block overflow-x-auto">
                            <table className="w-full text-sm text-left">
                                <thead className="text-xs text-slate-600 bg-slate-100/80 dark:bg-slate-800/80 dark:text-slate-400 uppercase tracking-wider">
                                    <tr>
                                        {itemSchema.map((col: any) => (
                                            <th key={col.name} className="px-5 py-4 font-semibold">{col.label}</th>
                                        ))}
                                        {!readOnly && <th className="px-5 py-4 whitespace-nowrap w-20">Actions</th>}
                                    </tr>
                                </thead>
                                <tbody>
                                    {items.map((item: any, idx: number) => (
                                        <tr key={idx} className="border-t border-slate-100 dark:border-slate-800/60 bg-white dark:bg-slate-800/90 hover:bg-slate-50/50 dark:hover:bg-slate-800 transition-colors">
                                            {itemSchema.map((col: any) => (
                                                <td key={col.name} className="px-5 py-3 align-top">
                                                    {readOnly ? (
                                                        <div className="font-medium text-slate-700 dark:text-slate-300 py-2">{item[col.name]}</div>
                                                    ) : (
                                                        <input
                                                            type={col.type === 'date' ? 'date' : col.type === 'number' ? 'number' : 'text'}
                                                            className="w-full bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-700 rounded-lg px-4 py-2 text-sm transition-colors focus:bg-white dark:focus:bg-slate-800 focus:border-blue-400 focus:ring-2 focus:ring-blue-500/20 outline-none"
                                                            value={item[col.name] || ''}
                                                            onChange={e => updateItem(idx, col.name, e.target.value)}
                                                            placeholder={col.type === 'text' ? '...' : ''}
                                                        />
                                                    )}
                                                </td>
                                            ))}
                                            {!readOnly && (
                                                <td className="px-5 py-3 align-top">
                                                    <button
                                                        type="button"
                                                        onClick={() => removeItem(idx)}
                                                        className="p-2 mt-0.5 text-slate-400 hover:text-red-500 rounded-lg bg-slate-50 hover:bg-red-50 dark:bg-slate-900/50 dark:hover:bg-red-900/30 transition-colors"
                                                    >
                                                        <Trash2 className="w-4 h-4" />
                                                    </button>
                                                </td>
                                            )}
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    </div>
                )}

                {!readOnly && (
                    <button
                        type="button"
                        onClick={addItem}
                        className="flex items-center gap-2 text-sm font-medium hover:opacity-80 transition-opacity"
                        style={{ color: themeColor }}
                    >
                        <Plus className="w-4 h-4" />
                        <span className="border-b" style={{ borderColor: themeColor }}>Add item in table</span>
                    </button>
                )}
            </div>
        );
    };

    const renderField = (field: FormField) => {
        const value = formData[field.name];
        const error = errors[field.name];
        const baseInputClasses = `w-full bg-slate-50/50 hover:bg-slate-50 dark:bg-slate-900/30 dark:hover:bg-slate-900/60 border ${error ? 'border-red-300 focus:ring-red-500' : 'border-slate-200 dark:border-slate-700 focus:ring-accent-500/20 focus:border-accent-500'} rounded-2xl px-4 sm:px-5 py-3.5 sm:py-4 text-slate-900 dark:text-slate-100 transition-all duration-200 outline-none focus:bg-white dark:focus:bg-slate-900 focus:border-blue-400 dark:focus:border-blue-600 focus:ring-4 focus:ring-blue-500/10 shadow-sm text-base font-medium max-w-full box-border`;

        switch (field.type) {
            case 'text':
                return (
                    <input
                        type="text"
                        value={value || ''}
                        onChange={e => handleChange(field.name, e.target.value)}
                        placeholder={field.placeholder}
                        className={baseInputClasses}
                        disabled={readOnly}
                    />
                );
            case 'textarea':
                return (
                    <textarea
                        value={value || ''}
                        onChange={e => handleChange(field.name, e.target.value)}
                        placeholder={field.placeholder}
                        className={`${baseInputClasses} min-h-[120px] resize-y`}
                        disabled={readOnly}
                    />
                );
            case 'date':
                return (
                    <input
                        type="date"
                        value={value || ''}
                        onChange={e => handleChange(field.name, e.target.value)}
                        className={`${baseInputClasses} pr-10`}
                        disabled={readOnly}
                    />
                );
            case 'select':
                return (
                    <select
                        value={value || ''}
                        onChange={e => handleChange(field.name, e.target.value)}
                        className={`${baseInputClasses} appearance-none`}
                        style={{ backgroundImage: `url("data:image/svg+xml,%3csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 20 20'%3e%3cpath stroke='%236b7280' stroke-linecap='round' stroke-linejoin='round' stroke-width='1.5' d='M6 8l4 4 4-4'/%3e%3c/svg%3e")`, backgroundPosition: 'right 0.75rem center', backgroundRepeat: 'no-repeat', backgroundSize: '1.5em 1.5em', paddingRight: '2.5rem' }}
                        disabled={readOnly}
                    >
                        <option value="" disabled>Select an option...</option>
                        {(field.options || []).map(opt => (
                            <option key={opt} value={opt}>{opt}</option>
                        ))}
                    </select>
                );
            case 'radio':
                return (
                    <div className="space-y-3 mt-2">
                        {(field.options || []).map(opt => (
                            <label key={opt} className={`flex items-start gap-4 p-4 rounded-2xl border cursor-pointer transition-all duration-200 ${value === opt ? 'bg-blue-50/80 border-blue-300 dark:bg-blue-900/20 dark:border-blue-700 shadow-sm' : 'bg-white dark:bg-slate-800/30 border-slate-200 dark:border-slate-700/80 hover:bg-slate-50 dark:hover:bg-slate-800 hover:border-slate-300 dark:hover:border-slate-600'}`}>
                                <div className="flex h-6 items-center mt-0.5">
                                    <input
                                        type="radio"
                                        name={`radio_${field.name}`}
                                        value={opt}
                                        checked={value === opt}
                                        onChange={() => handleChange(field.name, opt)}
                                        className="h-5 w-5 cursor-pointer rounded-full border-slate-200 text-blue-600 focus:ring-accent-500/20 focus:border-accent-500  dark:border-slate-600 dark:bg-slate-800 dark:focus:ring-offset-slate-900 transition-all"
                                        style={value === opt ? { color: themeColor } : {}}
                                        disabled={readOnly}
                                    />
                                </div>
                                <div className="text-base font-medium text-slate-700 dark:text-slate-200 leading-snug">{opt}</div>
                            </label>
                        ))}
                    </div>
                );
            case 'checkbox':
                let selectedOptions: string[] = [];
                if (Array.isArray(value)) {
                    selectedOptions = value;
                } else if (typeof value === 'string' && value.trim().startsWith('[')) {
                    try {
                        const parsed = JSON.parse(value);
                        if (Array.isArray(parsed)) selectedOptions = parsed;
                    } catch (e) {
                        selectedOptions = [];
                    }
                }

                return (
                    <div className="space-y-3 mt-2">
                        {(field.options || []).map(opt => {
                            const isChecked = selectedOptions.includes(opt);
                            return (
                                <label key={opt} className={`flex items-start gap-4 p-4 rounded-2xl border cursor-pointer transition-all duration-200 ${isChecked ? 'bg-blue-50/80 border-blue-300 dark:bg-blue-900/20 dark:border-blue-700 shadow-sm' : 'bg-white dark:bg-slate-800/30 border-slate-200 dark:border-slate-700/80 hover:bg-slate-50 dark:hover:bg-slate-800 hover:border-slate-300 dark:hover:border-slate-600'}`}>
                                    <div className="flex h-6 items-center mt-0.5">
                                        <input
                                            type="checkbox"
                                            checked={isChecked}
                                            onChange={(e) => {
                                                if (readOnly) return;
                                                if (e.target.checked) {
                                                    handleChange(field.name, [...selectedOptions, opt]);
                                                } else {
                                                    handleChange(field.name, selectedOptions.filter(o => o !== opt));
                                                }
                                            }}
                                            className="h-5 w-5 cursor-pointer rounded border-slate-200 text-blue-600 focus:ring-accent-500/20 focus:border-accent-500  dark:border-slate-600 dark:bg-slate-800 dark:focus:ring-offset-slate-900 transition-all"
                                            style={isChecked ? { color: themeColor } : {}}
                                            disabled={readOnly}
                                        />
                                    </div>
                                    <div className="text-base font-medium text-slate-700 dark:text-slate-200 leading-snug">{opt}</div>
                                </label>
                            );
                        })}
                    </div>
                );
            case 'dynamic_list':
                return renderDynamicList(field);
            case 'entity_list':
                return renderEntityList(field);
            case 'file':
                return (
                    <div>
                        {value && typeof value === 'string' && value.startsWith('data:') && (
                            <div className="mb-3 flex items-center justify-between p-3 bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 rounded-lg">
                                <div className="flex items-center gap-2">
                                    <div className="w-8 h-8 bg-blue-100 dark:bg-blue-900/50 text-blue-600 dark:text-blue-400 rounded flex items-center justify-center">
                                        <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15.172 7l-6.586 6.586a2 2 0 102.828 2.828l6.414-6.586a4 4 0 00-5.656-5.656l-6.415 6.585a6 6 0 108.486 8.486L20.5 13" /></svg>
                                    </div>
                                    <span className="text-sm font-medium text-blue-900 dark:text-blue-100 line-clamp-1 flex-1">Attached File (Ready for upload)</span>
                                </div>
                                {!readOnly && (
                                    <button type="button" onClick={() => handleChange(field.name, '')} className="text-blue-500 hover:text-blue-700 p-1">
                                        <Trash2 className="w-4 h-4" />
                                    </button>
                                )}
                            </div>
                        )}
                        {!readOnly && (
                            <input
                                type="file"
                                onChange={e => {
                                    const file = e.target.files?.[0];
                                    if (file) {
                                        // Max 5MB check (heuristic to prevent DB bloat)
                                        if (file.size > 5 * 1024 * 1024) {
                                            alert("The file must not exceed 5MB.");
                                            e.target.value = '';
                                            return;
                                        }
                                        const reader = new FileReader();
                                        reader.onloadend = () => {
                                            handleChange(field.name, reader.result);
                                        };
                                        reader.readAsDataURL(file);
                                    } else {
                                        handleChange(field.name, null);
                                    }
                                }}
                                className={`${baseInputClasses} file:mr-4 file:py-2 file:px-4 file:rounded-full file:border-0 file:text-sm file:font-semibold file:bg-blue-50 file:text-blue-700 hover:file:bg-blue-100 dark:file:bg-slate-800 dark:file:text-blue-400`}
                            />
                        )}
                    </div>
                );
            case 'section':
                return null; // Handled by outer renderer switch
            default:
                return <p className="text-red-500">Unknown field type: {field.type}</p>;
        }
    };

    return (
        <form onSubmit={handleSubmit} className="grid grid-cols-12 gap-x-0 sm:gap-x-4 gap-y-6 max-w-full overflow-hidden">
            {schema.map(field => {
                if (field.type === 'section') {
                    return (
                        <div key={field.id} className="col-span-12 pt-8 pb-4 border-b border-slate-100 dark:border-slate-800/60 mt-2 first:mt-0 first:pt-0">
                            <h3 className="text-3xl font-semibold text-slate-900 dark:text-white tracking-tight mb-2">{field.label}</h3>
                            {field.placeholder && <p className="text-slate-500 dark:text-slate-400 text-base font-medium leading-relaxed">{field.placeholder}</p>}
                        </div>
                    );
                }

                const getColSpanClass = (span?: number) => {
                    switch (span) {
                        case 4: return 'col-span-12 lg:col-span-4';
                        case 6: return 'col-span-12 lg:col-span-6';
                        case 12:
                        default: return 'col-span-12';
                    }
                };

                return (
                    <div key={field.id} className={`${getColSpanClass(field.gridSpan)} group`}>
                        <label className="block text-sm font-semibold text-slate-700 dark:text-slate-300 mb-3 uppercase tracking-wider">
                            {field.label}
                            {field.required && <span className="text-red-500 ml-1.5" title="Mandatory">*</span>}
                        </label>

                        {renderField(field)}

                        {errors[field.name] && (
                            <p className="mt-2 text-sm text-red-500 animate-in fade-in slide-in-from-top-1">
                                {errors[field.name]}
                            </p>
                        )}
                    </div>
                );
            })}

            {!readOnly && (
                <div className="col-span-12 pt-8 mt-4 border-t border-slate-100 dark:border-slate-800/60">
                    <button
                        type="submit"
                        disabled={isSubmitting}
                        className="w-full text-white font-semibold tracking-wide text-lg px-5 sm:px-6 py-4 sm:py-5 rounded-2xl shadow-xl hover:shadow-2xl transition-all duration-300 disabled:opacity-50 disabled:cursor-not-allowed disabled:transform-none disabled:shadow-none"
                        style={{ backgroundColor: themeColor }}
                    >
                        {isSubmitting ? 'Sending an answer...' : 'Send Answer'}
                    </button>
                </div>
            )}
        </form>
    );
};

export { FormRenderer as default };
