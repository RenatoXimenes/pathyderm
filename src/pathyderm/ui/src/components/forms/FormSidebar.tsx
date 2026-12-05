import React, { useState } from 'react';
import { useForm } from '../../context/FormContext';
import { Plus, Trash2, Edit2, ClipboardList } from 'lucide-react';
import AppSidebar from '../layout/AppSidebar';

interface FormSidebarProps {
    isOpen: boolean;
    toggleSidebar: () => void;
}

const FormSidebar: React.FC<FormSidebarProps> = ({ isOpen, toggleSidebar }) => {
    const {
        forms,
        selectedForm,
        setSelectedForm,
        createForm,
        updateForm,
        deleteForm
    } = useForm();

    const [editingFormId, setEditingFormId] = useState<string | null>(null);
    const [editingFormName, setEditingFormName] = useState('');

    const handleRenameForm = async (formId: string) => {
        if (editingFormName.trim() && editingFormName.trim() !== forms.find(f => f.id === formId)?.name) {
            await updateForm(formId, { name: editingFormName.trim() });
        }
        setEditingFormId(null);
    };

    return (
        <AppSidebar isOpen={isOpen} toggleSidebar={toggleSidebar}>
            <div className="p-3 shrink-0 flex items-center h-14">
                <button
                    onClick={async () => {
                        const name = window.prompt("Name of new form:");
                        if (name) await createForm({ name, schema: [] });
                    }}
                    className="w-full flex items-center justify-center gap-2 bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 px-4 py-2 rounded-lg text-sm font-medium transition-colors"
                >
                    <Plus className="w-4 h-4" />
                    <span>New Form</span>
                </button>
            </div>

            <div className="flex-1 overflow-y-auto px-2 pb-3 space-y-0.5">
                {forms.map(f => (
                    <div
                        key={f.id}
                        onClick={() => {
                            setSelectedForm(f);
                            if (window.innerWidth < 1024) toggleSidebar();
                        }}
                        className={`w-full flex items-center gap-3 px-3 py-2 rounded-md cursor-pointer transition-colors group/item ${selectedForm?.id === f.id
                            ? 'bg-slate-100 text-slate-900 dark:bg-slate-800 dark:text-slate-100 border border-transparent'
                            : 'text-slate-500 hover:bg-slate-50 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/50 border border-transparent'
                            }`}
                    >
                        <div className={`p-0.5 rounded ${selectedForm?.id === f.id ? 'text-accent-600 dark:text-accent-400' : 'text-slate-400'}`}>
                            <ClipboardList className="w-4 h-4 shrink-0" />
                        </div>
                        {editingFormId === f.id ? (
                            <input
                                type="text"
                                value={editingFormName}
                                onChange={(e) => setEditingFormName(e.target.value)}
                                onKeyDown={(e) => {
                                    if (e.key === 'Enter') handleRenameForm(f.id);
                                    if (e.key === 'Escape') setEditingFormId(null);
                                }}
                                onBlur={() => handleRenameForm(f.id)}
                                className="flex-1 min-w-0 px-1 py-0.5 border border-blue-500 rounded bg-white dark:bg-slate-900 text-sm font-medium focus:outline-none focus:ring-1 focus:ring-accent-500/20 focus:border-accent-500 text-slate-800 dark:text-slate-100 placeholder:text-slate-400"
                                autoFocus
                                onClick={(e) => e.stopPropagation()}
                            />
                        ) : (
                            <span className="truncate flex-1 font-medium text-sm">{f.name}</span>
                        )}
                        <div className={`flex items-center gap-1 opacity-0 group-hover/item:opacity-100 transition-opacity ${editingFormId ? 'hidden' : ''}`}>
                            <button
                                onClick={(e) => {
                                    e.stopPropagation();
                                    setEditingFormId(f.id);
                                    setEditingFormName(f.name);
                                }}
                                className="p-1 hover:bg-slate-200/80 dark:hover:bg-slate-700 hover:text-blue-600 dark:hover:text-blue-400 rounded transition-all text-slate-400 shrink-0"
                                title="Rename Form"
                            >
                                <Edit2 className="w-3 h-3" />
                            </button>
                            <button
                                onClick={(e) => {
                                    e.stopPropagation();
                                    if (window.confirm(`Delete form "${f.name}"?`)) deleteForm(f.id);
                                }}
                                className="p-1 hover:bg-red-100 hover:text-red-600 rounded transition-all dark:hover:bg-red-900/30 text-slate-400"
                                title="Delete Form"
                            >
                                <Trash2 className="w-3 h-3" />
                            </button>
                        </div>
                    </div>
                ))}
                {forms.length === 0 && (
                    <div className="text-center text-xs text-slate-600 mt-4">No form</div>
                )}
            </div>
        </AppSidebar>
    );
};

export default FormSidebar;
