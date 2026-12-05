import React, { useState, useEffect } from 'react';
import { Button } from '../UI/UI';
import { userAPI } from '../../services/api';
import { Save, RefreshCw, Loader2, Sparkles, Brain, MessageSquareCode, Settings2, ShieldAlert, FileText, ChevronLeft, ChevronRight, PenTool } from 'lucide-react';
import { toast } from 'sonner';
import MarkdownRenderer from '../common/MarkdownRenderer';

interface PromptDef {
    name: string;
    category: string;
    content: string;
    is_custom: boolean;
}

export function SystemPromptsStudio() {
    const [prompts, setPrompts] = useState<PromptDef[]>([]);
    const [activePrompt, setActivePrompt] = useState<PromptDef | null>(null);
    const [loading, setLoading] = useState(true);
    const [saving, setSaving] = useState(false);
    
    const [editedContent, setEditedContent] = useState<string>('');
    const [isDirty, setIsDirty] = useState(false);
    const [viewMode, setViewMode] = useState<'edit' | 'preview'>(() => {
        return (localStorage.getItem('pathrag_prompt_view_mode') as 'edit' | 'preview') || 'edit';
    });
    
    useEffect(() => {
        localStorage.setItem('pathrag_prompt_view_mode', viewMode);
    }, [viewMode]);
    
    // View state for mobile responsive layout
    const [showSidebarOnMobile, setShowSidebarOnMobile] = useState(true);

    const loadPrompts = async () => {
        try {
            setLoading(true);
            const response = await userAPI.getPrompts();
            const data = response.data;
            setPrompts(data);
            
            if (data.length > 0 && !activePrompt) {
                setActivePrompt(data[0]);
                setEditedContent(data[0].content);
            } else if (activePrompt) {
                const updated = data.find((p: PromptDef) => p.name === activePrompt.name);
                if (updated) {
                    setActivePrompt(updated);
                    setEditedContent(updated.content);
                }
            }
        } catch (error) {
            console.error('Error loading prompts:', error);
            toast.error('Error loading system prompts');
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        loadPrompts();
    }, []);

    useEffect(() => {
        if (!activePrompt) {
            setIsDirty(false);
            return;
        }
        setIsDirty(editedContent !== activePrompt.content);
    }, [editedContent, activePrompt]);

    const handleSave = async () => {
        if (!activePrompt || !isDirty) return;
        try {
            setSaving(true);
            await userAPI.updatePrompt(activePrompt.name, editedContent);
            
            toast.success(`Prompt ${activePrompt.name} saved successfully!`);
            await loadPrompts();
        } catch (error) {
            console.error('Save error:', error);
            toast.error('An error occurred while saving prompt.');
        } finally {
            setSaving(false);
        }
    };

    const handleReset = async () => {
        if (!activePrompt || !activePrompt.is_custom) return;
        
        if (!window.confirm('Are you sure you want to restore the original prompt from the source code? This will delete your edits.')) {
            return;
        }
        
        try {
            setSaving(true);
            await userAPI.deletePrompt(activePrompt.name);
            
            toast.success('Prompt restored to system pattern!');
            setActivePrompt(null);
            await loadPrompts();
        } catch (error) {
            console.error('Reset error:', error);
            toast.error('An error occurred while restoring the prompt.');
        } finally {
            setSaving(false);
        }
    };

    const grouped = prompts.reduce((acc, p) => {
        if (!acc[p.category]) acc[p.category] = [];
        acc[p.category].push(p);
        return acc;
    }, {} as Record<string, PromptDef[]>);
    
    const categories = ['Orchestrator', 'Workers', 'Rules', 'Extra'];

    const getIconForCategory = (cat: string) => {
        if (cat === 'Orchestrator') return <Brain className="w-4 h-4 shrink-0" />;
        if (cat === 'Workers') return <Settings2 className="w-4 h-4 shrink-0" />;
        if (cat === 'Rules') return <ShieldAlert className="w-4 h-4 shrink-0" />;
        return <PenTool className="w-4 h-4 shrink-0" />;
    };

    if (loading && prompts.length === 0) return <div className="flex justify-center p-10"><Loader2 className="animate-spin text-blue-500" /></div>;

    return (
        <div className="flex w-full h-[80vh] min-h-[600px] border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden bg-white dark:bg-slate-900 shadow-sm relative">
            
            {/* Left: Custom side menu identical to the Document/Form Sidebar pattern but in the box */}
            <div className={`w-full lg:w-72 shrink-0 border-r border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#0d1117] flex flex-col h-full transform transition-transform duration-300 ${!showSidebarOnMobile ? '-translate-x-full lg:translate-x-0 hidden lg:flex' : 'flex'}`}>
                
                {/* Header identical to System Sidebars */}
                <div className="p-3 border-b border-slate-200 dark:border-slate-800 shrink-0 flex items-center h-14 bg-slate-50 dark:bg-slate-900/50">
                    <div className="w-full flex items-center justify-center gap-2 bg-slate-200 dark:bg-slate-800 text-slate-700 dark:text-slate-300 px-4 py-2 rounded-lg text-sm font-medium">
                        <MessageSquareCode className="w-4 h-4" />
                        <span>System Prompts Registry</span>
                    </div>
                </div>
                
                <div className="flex-1 overflow-y-auto p-2 space-y-4">
                    {categories.map(cat => grouped[cat]?.length > 0 && (
                        <div key={cat} className="space-y-1">
                            <div className="px-2 pb-1 pt-2">
                                <p className="text-[10px] font-semibold uppercase tracking-widest text-slate-400 dark:text-slate-500">
                                    {cat === 'Orchestrator' ? 'Main Architect' : 
                                     cat === 'Workers' ? 'Sub-Agents (Swarms)' : 
                                     cat === 'Rules' ? 'RAG & Quote Rules' : 'Other Utilities'}
                                </p>
                            </div>
                            
                            {grouped[cat].map(p => {
                                const isActive = activePrompt?.name === p.name;
                                return (
                                    <div
                                        key={p.name}
                                        onClick={() => {
                                            setActivePrompt(p);
                                            setEditedContent(p.content);
                                            if (window.innerWidth < 1024) setShowSidebarOnMobile(false);
                                        }}
                                        className={`w-full flex items-center gap-3 p-2.5 rounded-lg cursor-pointer transition-all group/item ${isActive
                                            ? 'bg-white dark:bg-slate-800 shadow-sm text-blue-600 dark:text-blue-400 border border-blue-100 dark:border-blue-800/50'
                                            : 'text-slate-600 hover:bg-slate-200/50 dark:text-slate-400 dark:hover:bg-slate-800/50 border border-transparent'
                                            }`}
                                    >
                                        <div className={`p-1.5 rounded ${isActive ? 'bg-blue-100 dark:bg-blue-900/40 text-blue-600 dark:text-blue-400' : 'text-slate-400 bg-slate-100 dark:bg-slate-800 dark:group-hover/item:text-slate-300'}`}>
                                            {getIconForCategory(cat)}
                                        </div>
                                        
                                        <div className="flex flex-col flex-1 min-w-0">
                                            <span className="truncate font-medium text-sm">{p.name.replace(/_/g, ' ')}</span>
                                        </div>
                                        
                                        <div className="shrink-0 flex items-center">
                                            {p.is_custom && <div title="Data overwritten by user" className="p-1 rounded-md bg-amber-100 text-amber-600 dark:bg-amber-900/40 dark:text-amber-400"><Sparkles className="w-3 h-3" /></div>}
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    ))}
                </div>
            </div>

            {/* Direita: Editor Central */}
            <div className={`flex-1 flex flex-col h-full bg-white dark:bg-[#0d1117] min-w-0 ${showSidebarOnMobile ? 'hidden lg:flex' : 'flex'}`}>
                {activePrompt ? (
                    <>
                        <div className="flex h-14 border-b border-slate-200 dark:border-slate-800 items-center justify-between px-3 md:px-4 shrink-0 bg-white dark:bg-[#0d1117] relative">
                            
                            {/* Mobile Back Button */}
                            <button
                                type="button"
                                onClick={() => setShowSidebarOnMobile(true)}
                                className="lg:hidden mr-3 p-1.5 rounded-md text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
                            >
                                <ChevronLeft className="w-5 h-5" />
                            </button>

                            <div className="min-w-0 flex-1 flex flex-col justify-center">
                                <h3 className="text-sm font-semibold text-slate-800 dark:text-slate-100 flex items-center gap-2 truncate">
                                    <FileText className="w-4 h-4 text-slate-400" /> 
                                    {activePrompt.name}
                                    {activePrompt.is_custom ? (
                                        <span className="ml-2 bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-400 text-[10px] px-2 py-0.5 rounded-md font-semibold uppercase border border-amber-200 dark:border-amber-700/50 shrink-0 whitespace-nowrap">Override</span>
                                    ) : (
                                        <span className="ml-2 bg-slate-100 text-slate-500 dark:bg-slate-800/60 dark:text-slate-400 text-[10px] px-2 py-0.5 rounded-md font-semibold uppercase border border-slate-200 dark:border-slate-700 shrink-0 whitespace-nowrap">Default</span>
                                    )}
                                </h3>
                            </div>
                            
                            <div className="flex items-center gap-2 shrink-0 ml-auto">
                                <div className="hidden sm:flex items-center bg-slate-100 dark:bg-slate-800/80 p-0.5 rounded-lg mr-2 border border-slate-200 dark:border-slate-700/50">
                                    <button
                                        type="button"
                                        onClick={() => setViewMode('edit')}
                                        className={`px-3 py-1 text-xs font-semibold rounded-md transition-all ${viewMode === 'edit' ? 'bg-white dark:bg-slate-700 shadow-sm text-slate-800 dark:text-slate-100 ring-1 ring-slate-200 dark:ring-slate-600' : 'text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'}`}
                                    >
                                        Texto (Editor)
                                    </button>
                                    <button
                                        type="button"
                                        onClick={() => setViewMode('preview')}
                                        className={`px-3 py-1 text-xs font-semibold rounded-md transition-all ${viewMode === 'preview' ? 'bg-white dark:bg-slate-700 shadow-sm text-slate-800 dark:text-slate-100 ring-1 ring-slate-200 dark:ring-slate-600' : 'text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'}`}
                                    >
                                        Markdown
                                    </button>
                                </div>

                                {activePrompt.is_custom && (
                                    <Button type="button" variant="danger" size="sm" onClick={handleReset} className="h-8 px-2 shadow-sm">
                                        <RefreshCw className="w-3.5 h-3.5 sm:mr-1.5" /> <span className="hidden sm:inline">Restore</span>
                                    </Button>
                                )}
                                <Button type="button" size="sm" onClick={handleSave} disabled={!isDirty || saving} className={`h-8 px-3 transition-all ${isDirty ? 'bg-blue-600 hover:bg-blue-700 text-white shadow-md' : 'bg-slate-100 text-slate-400 dark:bg-slate-800 dark:text-slate-500 border-none'}`}>
                                    {saving ? <Loader2 className="w-3.5 h-3.5 sm:mr-1.5 animate-spin" /> : <Save className="w-3.5 h-3.5 sm:mr-1.5" />}
                                    <span className="hidden sm:inline">{isDirty ? 'Save' : 'Saved'}</span>
                                </Button>
                            </div>
                        </div>
                        
                        {/* Mobile Toggle since lack of space in header */}
                        <div className="sm:hidden flex w-full border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#0d1117] px-4 py-2 shrink-0">
                            <div className="flex w-full items-center bg-slate-200/50 dark:bg-slate-800/80 p-1 rounded-lg border border-slate-200 dark:border-slate-700/50">
                                <button
                                    type="button"
                                    onClick={() => setViewMode('edit')}
                                    className={`flex-1 px-3 py-1.5 text-xs font-semibold rounded-md transition-all ${viewMode === 'edit' ? 'bg-white dark:bg-slate-700 shadow-sm text-slate-800 dark:text-slate-100 ring-1 ring-slate-200/50 dark:ring-slate-600/50' : 'text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'}`}
                                >
                                    Text
                                </button>
                                <button
                                    type="button"
                                    onClick={() => setViewMode('preview')}
                                    className={`flex-1 px-3 py-1.5 text-xs font-semibold rounded-md transition-all ${viewMode === 'preview' ? 'bg-white dark:bg-slate-700 shadow-sm text-slate-800 dark:text-slate-100 ring-1 ring-slate-200/50 dark:ring-slate-600/50' : 'text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'}`}
                                >
                                    Markdown
                                </button>
                            </div>
                        </div>

                        <div className="flex-1 p-0 relative bg-slate-50/30 dark:bg-[#090b10]">
                            {viewMode === 'edit' ? (
                                <textarea
                                    value={editedContent}
                                    onChange={(e) => setEditedContent(e.target.value)}
                                    className="absolute inset-0 outline-none break-words whitespace-pre-wrap font-mono text-[13.5px] leading-relaxed p-6 resize-none w-full h-full bg-transparent text-slate-700 dark:text-slate-300 caret-blue-600 dark:caret-blue-400 border-none focus:ring-0 selection:bg-blue-200/50 dark:selection:bg-blue-400/30 font-medium"
                                    placeholder="Enter the system prompt..."
                                    spellCheck={false}
                                />
                            ) : (
                                <div className="absolute inset-0 overflow-y-auto p-6 bg-transparent text-[14px]">
                                    <MarkdownRenderer 
                                        content={editedContent.replace(/(?<!`)(<\/?[\w-]+(?:\s+[^>]*)*>)(?!`)/g, '`$1`')}
                                        className="prose prose-sm dark:prose-invert max-w-none prose-pre:my-2 prose-p:my-2 prose-headings:my-3 prose-li:my-0" 
                                        disableCitations
                                        disableThinkParsing
                                    />
                                </div>
                            )}
                        </div>
                    </>
                ) : (
                    <div className="flex-1 flex flex-col items-center justify-center text-slate-400 relative overflow-hidden">
                        <Brain className="w-16 h-16 mb-5 opacity-10 text-slate-600" />
                        <p className="font-medium text-slate-500 text-sm bg-white/50 dark:bg-slate-800/50 px-4 py-2 rounded-xl border border-slate-200 dark:border-slate-800 z-10">
                            Select a side prompt for editing
                        </p>
                    </div>
                )}
            </div>
        </div>
    );
}

