
import React from 'react';
import { Input, Button } from '../UI/UI';
import { Plus, Trash2 } from 'lucide-react';

interface IntegrationsTabProps {
    formValue: any;
    handleChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => void;
    templates: any[];
    newTemplate: { name: string; template_id: string; entity_type: string };
    setNewTemplate: (template: { name: string; template_id: string; entity_type: string }) => void;
    handleAddTemplate: () => void;
    handleDeleteTemplate: (id: string) => void;
}

export const IntegrationsTab: React.FC<IntegrationsTabProps> = ({
    formValue,
    handleChange,
    templates,
    newTemplate,
    setNewTemplate,
    handleAddTemplate,
    handleDeleteTemplate
}) => {
    const cardClass = 'w-full bg-white p-6 rounded-lg shadow-sm border border-slate-200 dark:bg-slate-800 dark:border-slate-700';

    return (
        <div className="w-full max-w-none space-y-6 min-h-[68vh]" role="tabpanel" aria-label="Integrations and templates">
            <div className={`${cardClass} space-y-6`}>
                <Input label="Webhook URL (Google Apps Script)" name="app_script_webhook_url" value={formValue.app_script_webhook_url} onChange={handleChange} />
                <Input label="Google Drive Folder ID Standard" name="google_docs_folder_id" value={formValue.google_docs_folder_id} onChange={handleChange} />
            </div>

            <h3 className="text-sm font-semibold text-slate-700 dark:text-slate-200">Document Templates</h3>
            <div className={`${cardClass} space-y-6`}>
                <div className="flex gap-4">
                    <Input
                        label="Template Name"
                        value={newTemplate.name}
                        onChange={(e) => setNewTemplate({ ...newTemplate, name: e.target.value })}
                        className="flex-1"
                    />
                    <Input
                        label="Google Doc ID"
                        value={newTemplate.template_id}
                        onChange={(e) => setNewTemplate({ ...newTemplate, template_id: e.target.value })}
                        className="flex-1"
                    />
                    <div className="flex items-end mb-4">
                        <Button type="button" onClick={handleAddTemplate} disabled={!newTemplate.name}><Plus className="w-4 h-4 mr-2" /> Add</Button>
                    </div>
                </div>

                <div className="space-y-2">
                    {(templates || []).map(t => (
                        <div key={t.id} className="flex items-center justify-between p-3 bg-slate-50 rounded border border-slate-100 dark:bg-slate-700/50 dark:border-slate-600">
                            <div>
                                <div className="font-semibold text-sm text-slate-700 dark:text-slate-200">{t.name}</div>
                                <div className="text-xs text-slate-500 font-mono">{t.template_id}</div>
                            </div>
                            <button type="button" onClick={() => handleDeleteTemplate(t.id)} className="text-red-500 hover:text-red-700 p-2">
                                <Trash2 className="w-4 h-4" />
                            </button>
                        </div>
                    ))}
                    {templates.length === 0 && <p className="text-slate-400 italic text-sm">No registered template.</p>}
                </div>
            </div>
        </div>
    );
};
