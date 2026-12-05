import React, { useState, useEffect, useRef } from 'react';
import { useForm } from '../context/FormContext';
import FormSidebar from '../components/forms/FormSidebar';
import FormBuilder, { FormBuilderRef } from '../components/forms/FormBuilder';
import { Menu, Folder, ChevronDown, Check, Settings, Play, Code, Save, FileJson, Globe, Lock, X } from 'lucide-react';
import { Button } from '../components/UI/UI';

const FormsPage: React.FC = () => {
    const {
        forms,
        selectedForm,
        folders,
        loadInitialData,
        updateForm,
        isLoading,
        isDirty
    } = useForm();

    const [sidebarOpen, setSidebarOpen] = useState(true);
    const [folderDropdownOpen, setFolderDropdownOpen] = useState(false);
    const [isSavingLocal, setIsSavingLocal] = useState(false);
    const formBuilderRef = useRef<FormBuilderRef>(null);
    const [isSettingsOpen, setIsSettingsOpen] = useState(false);

    useEffect(() => {
        loadInitialData();
    }, [loadInitialData]);

    useEffect(() => {
        const handleCloseSidebars = () => setSidebarOpen(false);
        window.addEventListener('close-sidebars', handleCloseSidebars);
        return () => {
            window.removeEventListener('close-sidebars', handleCloseSidebars);
        };
    }, []);

    return (
        <div className="flex-1 flex flex-row min-h-0 relative justify-center w-full">
            <div className="flex-1 flex flex-col min-h-0 max-w-7xl w-full p-4 md:p-6 relative">
                <div className="flex-1 flex overflow-hidden bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 shadow-sm relative">
                    <FormSidebar isOpen={sidebarOpen} toggleSidebar={() => setSidebarOpen(!sidebarOpen)} />

                    {/* Main Content Area */}
                    <div className="flex-1 flex flex-col h-full min-w-0 bg-white dark:bg-slate-900 transition-all duration-300">
                        {/* Header / Toolbar */}
                        <div className="h-14 border-b border-slate-200 dark:border-slate-700 flex items-center justify-between px-4 shrink-0 bg-white dark:bg-slate-800 z-10">
                            <div className="flex items-center gap-3">
                                <button
                                    onClick={() => setSidebarOpen(!sidebarOpen)}
                                    className="p-2 hover:bg-slate-100 dark:hover:bg-slate-700 rounded-lg text-slate-600 dark:text-slate-300 transition-colors hidden md:block"
                                    title="Toggle Sidebar"
                                >
                                    <Menu className="w-5 h-5" />
                                </button>

                                {selectedForm && (
                                    <div className="relative">
                                        <button
                                            onClick={() => setFolderDropdownOpen(!folderDropdownOpen)}
                                            className="flex items-center gap-2 px-3 py-1.5 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-700 transition-colors border border-transparent hover:border-slate-200 dark:hover:border-slate-600 group"
                                            title="Move to Folder"
                                        >
                                            <div className="p-1 bg-blue-50 dark:bg-blue-900/30 rounded text-blue-600 dark:text-blue-400">
                                                <Folder className="w-3.5 h-3.5" />
                                            </div>
                                            <span className="text-sm font-semibold text-slate-700 dark:text-slate-200 max-w-[200px] truncate">
                                                {folders.find(f => String(f.value) === String(selectedForm.folder_id))?.label || 'Root Folder'}
                                            </span>
                                            <ChevronDown className={`w-4 h-4 text-slate-400 transition-transform duration-200 ${folderDropdownOpen ? 'rotate-180' : ''}`} />
                                        </button>

                                        {folderDropdownOpen && (
                                            <>
                                                <div
                                                    className="fixed inset-0 z-10"
                                                    onClick={() => setFolderDropdownOpen(false)}
                                                />
                                                <div className="absolute top-full left-0 mt-1 w-64 bg-white dark:bg-slate-800 rounded-xl shadow-xl border border-slate-200 dark:border-slate-700 py-1 z-[60] animate-in fade-in zoom-in-95 duration-100">
                                                    <div className="px-3 py-2 border-b border-slate-100 dark:border-slate-700">
                                                        <span className="text-xs font-medium text-slate-500 uppercase tracking-wider">Move to...</span>
                                                    </div>
                                                    <div className="max-h-[300px] overflow-y-auto py-1">
                                                        <button
                                                            onClick={() => {
                                                                updateForm(selectedForm.id, { folder_id: null });
                                                                setFolderDropdownOpen(false);
                                                            }}
                                                            className={`w-full flex items-center gap-3 px-3 py-2 text-sm hover:bg-slate-50 dark:hover:bg-slate-700/50 transition-colors ${!selectedForm.folder_id ? 'bg-blue-50/50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400' : 'text-slate-700 dark:text-slate-300'}`}
                                                        >
                                                            <div className={`p-1.5 rounded ${!selectedForm.folder_id ? 'bg-blue-100 dark:bg-blue-900/50' : 'bg-slate-100 dark:bg-slate-700'}`}>
                                                                <Folder className="w-4 h-4" />
                                                            </div>
                                                            <span className="flex-1 text-left font-medium">Root Folder</span>
                                                            {!selectedForm.folder_id && <Check className="w-4 h-4" />}
                                                        </button>

                                                        {folders.map(f => (
                                                            <button
                                                                key={f.value}
                                                                onClick={() => {
                                                                    updateForm(selectedForm.id, { folder_id: f.value });
                                                                    setFolderDropdownOpen(false);
                                                                }}
                                                                className={`w-full flex items-center gap-3 px-3 py-2 text-sm hover:bg-slate-50 dark:hover:bg-slate-700/50 transition-colors ${String(selectedForm.folder_id) === String(f.value) ? 'bg-blue-50/50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400' : 'text-slate-700 dark:text-slate-300'}`}
                                                            >
                                                                <div className={`p-1.5 rounded ${String(selectedForm.folder_id) === String(f.value) ? 'bg-blue-100 dark:bg-blue-900/50' : 'bg-slate-100 dark:bg-slate-700'}`}>
                                                                    <Folder className="w-4 h-4" />
                                                                </div>
                                                                <span className="flex-1 text-left font-medium truncate">{f.label}</span>
                                                                {String(selectedForm.folder_id) === String(f.value) && <Check className="w-4 h-4" />}
                                                            </button>
                                                        ))}
                                                    </div>
                                                </div>
                                            </>
                                        )}
                                    </div>
                                )}
                            </div>

                            <div className="flex items-center gap-2">
                                {selectedForm && (
                                    <>
                                        <div className="flex items-center gap-2 border-r border-slate-200 dark:border-slate-700 pr-3 mr-1">
                                            <Button
                                                variant="secondary"
                                                onClick={() => formBuilderRef.current?.openImportModal()}
                                                className="px-3"
                                            >
                                                <FileJson className="w-4 h-4 mr-2" /> JSON
                                            </Button>
                                            <Button
                                                variant={isDirty ? "primary" : "secondary"}
                                                onClick={async () => {
                                                    setIsSavingLocal(true);
                                                    await formBuilderRef.current?.handleSave();
                                                    setIsSavingLocal(false);
                                                }}
                                                disabled={isSavingLocal || !isDirty}
                                                className={`px-4 transition-all ${!isDirty ? 'opacity-60 cursor-default shadow-none border-transparent' : 'shadow-md '}`}
                                                title={!isDirty ? "No changes hanging" : "Save Changes"}
                                            >
                                                {isSavingLocal ? (
                                                    <div className="w-4 h-4 border-2 border-current border-t-transparent rounded-full animate-spin mr-2" />
                                                ) : (
                                                    <Save className={`w-4 h-4 mr-2`} />
                                                )}
                                                {isDirty ? 'Save' : 'Saved'}
                                            </Button>
                                        </div>

                                        <Button
                                            variant="secondary"
                                            onClick={() => {
                                                const newState = !selectedForm.is_active;
                                                updateForm(selectedForm.id, { is_active: newState, is_public: newState });
                                            }}
                                            title={selectedForm.is_active ? "Make Private" : "Publish Form"}
                                            className={`transition-colors md:mr-2 ${selectedForm.is_active ? 'text-green-600 dark:text-green-400 border-green-200 dark:border-green-800/50 bg-green-50 dark:bg-green-900/10 hover:bg-green-100 dark:hover:bg-green-900/30' : 'text-slate-500 hover:text-slate-700'}`}
                                        >
                                            {selectedForm.is_active ? <Globe className="w-4 h-4 mr-2" /> : <Lock className="w-4 h-4 mr-2" />}
                                            <span className="hidden xl:inline">{selectedForm.is_active ? 'Public' : 'Private'}</span>
                                        </Button>

                                        <Button
                                            variant="secondary"
                                            onClick={async () => {
                                                if (isDirty) {
                                                    setIsSavingLocal(true);
                                                    await formBuilderRef.current?.handleSave();
                                                    setIsSavingLocal(false);
                                                }
                                                window.open(`/f/${selectedForm.id}`, '_blank');
                                            }}
                                            title="View Form"
                                            className="mr-2"
                                            disabled={isSavingLocal}
                                        >
                                            <Play className="w-3.5 h-3.5 mr-2 md:mr-0 xl:mr-2" /> <span className="hidden xl:inline">Preview</span>
                                        </Button>

                                        <button
                                            onClick={() => setIsSettingsOpen(true)}
                                            className="p-2 text-slate-500 hover:text-slate-700 hover:bg-slate-100 rounded-lg dark:text-slate-400 dark:hover:bg-slate-700"
                                            title="Form Settings"
                                        >
                                            <Settings className="w-5 h-5" />
                                        </button>
                                    </>
                                )}
                                <button
                                    onClick={() => setSidebarOpen(!sidebarOpen)}
                                    className="p-2 hover:bg-slate-100 dark:hover:bg-slate-700 rounded-lg text-slate-600 dark:text-slate-300 transition-colors md:hidden"
                                    title="Toggle Sidebar"
                                >
                                    <Menu className="w-5 h-5" />
                                </button>
                            </div>
                        </div>

                        {/* Builder/Renderer View */}
                        <div className="flex-1 overflow-y-auto bg-slate-50 dark:bg-slate-900/50 p-6 flex justify-center">
                            {!selectedForm ? (
                                <div className="flex flex-col items-center justify-center p-12 text-center max-w-sm m-auto text-slate-400">
                                    <div className="w-20 h-20 bg-slate-100 dark:bg-slate-800 rounded-full flex items-center justify-center mb-6 shadow-inner">
                                        <Code className="w-10 h-10 text-slate-300 dark:text-slate-600" />
                                    </div>
                                    <h3 className="text-xl font-semibold text-slate-700 dark:text-slate-200 mb-2">Form Editor</h3>
                                    <p className="text-sm max-w-xs mx-auto mb-8">
                                        Create structured forms to generate rich context for artificial intelligences.
                                    </p>
                                </div>
                            ) : (
                                <div className="w-full max-w-4xl bg-white dark:bg-slate-800 rounded-xl shadow-sm border border-slate-200 dark:border-slate-700 h-full flex flex-col overflow-hidden">
                                    <FormBuilder ref={formBuilderRef} />
                                </div>
                            )}
                        </div>
                    </div>
                </div>

                {/* Settings Modal */}
                {isSettingsOpen && selectedForm && (
                    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/30">
                        <div className="bg-white dark:bg-slate-800 rounded-2xl shadow-xl w-full max-w-md overflow-hidden border border-slate-200 dark:border-slate-700">
                            <div className="flex justify-between items-center p-4 border-b border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50">
                                <h3 className="font-semibold text-slate-800 dark:text-slate-200 flex items-center gap-2">
                                    <Settings className="w-5 h-5 text-slate-500" />
                                    Form Settings
                                </h3>
                                <button onClick={() => setIsSettingsOpen(false)} className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 transition-colors p-1">
                                    <X className="w-5 h-5" />
                                </button>
                            </div>
                            <div className="p-5 space-y-4">
                                <div>
                                    <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1.5">Name</label>
                                    <input
                                        type="text"
                                        defaultValue={selectedForm.name}
                                        onBlur={(e) => {
                                            if (e.target.value !== selectedForm.name) {
                                                updateForm(selectedForm.id, { name: e.target.value });
                                            }
                                        }}
                                        className="w-full bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-700 rounded-lg px-3 py-2 text-sm font-medium focus:ring-2 focus:ring-blue-500/20 outline-none transition-all"
                                    />
                                </div>
                                <div>
                                    <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1.5">Description</label>
                                    <textarea
                                        defaultValue={selectedForm.description || ''}
                                        onBlur={(e) => updateForm(selectedForm.id, { description: e.target.value || null })}
                                        rows={3}
                                        className="w-full bg-slate-50 dark:bg-slate-900/50 border border-slate-200 dark:border-slate-700 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-blue-500/20 outline-none transition-all resize-none"
                                        placeholder="A brief description of the form..."
                                    />
                                </div>
                                <div>
                                    <label className="block text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1.5">Theme Colour</label>
                                    <div className="flex items-center gap-3">
                                        <input
                                            type="color"
                                            defaultValue={selectedForm.theme_color || '#3B82F6'}
                                            onBlur={(e) => updateForm(selectedForm.id, { theme_color: e.target.value })}
                                            className="w-10 h-10 rounded-lg border border-slate-200 dark:border-slate-700 cursor-pointer p-0.5"
                                        />
                                        <span className="text-sm text-slate-500 dark:text-slate-400">{selectedForm.theme_color || '#3B82F6'}</span>
                                    </div>
                                </div>
                            </div>
                            <div className="p-4 border-t border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/50 flex justify-end">
                                <Button variant="secondary" onClick={() => setIsSettingsOpen(false)}>Close</Button>
                            </div>
                        </div>
                    </div>
                )}
            </div>
        </div>
    );
};

export default FormsPage;
