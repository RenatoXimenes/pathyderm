import React, { useState, useEffect, useMemo } from 'react';
import { formsAPI } from '../services/api';
import { useParams, useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
// @ts-ignore
import FormRenderer from '../components/forms/FormRenderer'; // forced recompile
import { toast } from 'sonner';
import { Check, Edit3, Menu, X, Search, FileText, Calendar, Filter, MessageSquare, Code, Plus, Trash2, Tag, Activity, Database, Settings, ClipboardList, ChevronLeft } from 'lucide-react';
import { Button } from '../components/UI/UI';
import { useOfflineQueue } from '../hooks/useOfflineQueue';
import OfflineStatusBanner from '../components/forms/OfflineStatusBanner';

const PublicFormPage: React.FC = () => {
    const { formId } = useParams<{ formId: string }>();
    const navigate = useNavigate();
    const location = useLocation();
    const { isAuthenticated, logout } = useAuth();
    const { isOnline, pendingCount, isSyncing, submitWithQueue, syncQueue } = useOfflineQueue();

    // Core Form State
    const [form, setForm] = useState<any>(null);
    const [isLoading, setIsLoading] = useState(true);
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [isSuccess, setIsSuccess] = useState(false);
    const [responseId, setResponseId] = useState<string | null>(null);

    // Navigation Menu State
    const [isMenuOpen, setIsMenuOpen] = useState(false);

    const navItems = [
        { path: '/', label: 'Graph ⚡', icon: <Database className="w-4 h-4 text-blue-400" /> },
        { path: '/documents', label: 'Documents', icon: <FileText className="w-4 h-4" /> },
        { path: '/chat', label: 'Chat', icon: <MessageSquare className="w-4 h-4" /> },
        { path: '/prompt-design', label: 'Prompts', icon: <Code className="w-4 h-4" /> },
        { path: '/forms', label: 'Forms', icon: <ClipboardList className="w-4 h-4" /> },
        { path: '/knowledge-graph', label: 'Graph', icon: <Database className="w-4 h-4" /> },
        { path: '/settings', label: 'Settings', icon: <Settings className="w-4 h-4" /> },
    ];

    // Hub State
    const [publicForms, setPublicForms] = useState<any[]>([]);

    const [isListModalOpen, setIsListModalOpen] = useState(false);
    const [searchTerm, setSearchTerm] = useState('');
    const [sortBy, setSortBy] = useState<'date' | 'name'>('date');

    // Instance Management
    const [viewMode, setViewMode] = useState<'list' | 'new' | 'edit'>('list');
    const [instances, setInstances] = useState<any[]>([]);
    const [currentInstance, setCurrentInstance] = useState<any | null>(null);
    const [isLoadingInstances, setIsLoadingInstances] = useState(false);
    const [isDeleteMode, setIsDeleteMode] = useState(false);

    // Tagging Management
    const [isTagMode, setIsTagMode] = useState(false);
    const [editingTagId, setEditingTagId] = useState<string | null>(null);
    const [newTagValue, setNewTagValue] = useState('');

    const handleDeleteInstance = async (e: React.MouseEvent, id: string) => {
        e.stopPropagation();
        if (!window.confirm("Are you sure you want to delete this fillout?")) return;
        try {
            await formsAPI.deleteResponse(id);
            setInstances(prev => prev.filter(inst => inst.id !== id));
            toast.success("Complete deleted successfully!");
        } catch (error) {
            console.error("Error deleting instance:", error);
            toast.error("Error deleting fill.");
        }
    };

    const handleAddTag = async (e: React.FormEvent, id: string) => {
        e.preventDefault();
        e.stopPropagation();
        const trimVal = newTagValue.trim();
        if (!trimVal) {
            setEditingTagId(null);
            return;
        }

        const inst = instances.find(i => i.id === id);
        if (!inst) return;

        const currentTags = inst.data?._tags || [];
        if (currentTags.includes(trimVal)) {
            setEditingTagId(null);
            setNewTagValue('');
            return;
        }

        const updatedTags = [...currentTags, trimVal];
        const newData = { ...inst.data, _tags: updatedTags };

        // Optimistic UI
        setInstances(prev => prev.map(i => i.id === id ? { ...i, data: newData } : i));
        setEditingTagId(null);
        setNewTagValue('');

        try {
            await formsAPI.updateResponse(id, { data: newData });
        } catch (err) {
            console.error(err);
            toast.error("Error while adding tag.");
            // Revert changes on fail
            setInstances(prev => prev.map(i => i.id === id ? { ...i, data: inst.data } : i));
        }
    };

    const handleRemoveTag = async (e: React.MouseEvent, id: string, tagToRemove: string) => {
        e.stopPropagation();
        const inst = instances.find(i => i.id === id);
        if (!inst) return;

        const currentTags = inst.data?._tags || [];
        const updatedTags = currentTags.filter((t: string) => t !== tagToRemove);
        const newData = { ...inst.data, _tags: updatedTags };

        // Optimistic UI
        setInstances(prev => prev.map(i => i.id === id ? { ...i, data: newData } : i));

        try {
            await formsAPI.updateResponse(id, { data: newData });
        } catch (err) {
            console.error(err);
            toast.error("Error removing tag.");
            // Revert changes on fail
            setInstances(prev => prev.map(i => i.id === id ? { ...i, data: inst.data } : i));
        }
    };

    useEffect(() => {
        // Load the list of forms (user's forms if authenticated, otherwise all public forms)
        const fetchFormsList = async () => {
            try {
                const res = isAuthenticated
                    ? await formsAPI.getForms()
                    : await formsAPI.getPublicForms();
                setPublicForms(res.data);
            } catch (error) {
                console.error("Error loading forms list:", error);
            }
        };
        fetchFormsList();
    }, [isAuthenticated]);

    useEffect(() => {
        // Load the specific form if formId is present
        const fetchForm = async () => {
            if (!formId) {
                setForm(null);
                setIsLoading(false);
                setIsSuccess(false);
                return;
            }

            setIsLoading(true);
            try {
                // Try authenticated endpoint first (owner can always see their forms),
                // fallback to public endpoint for non-owners
                let res;
                try {
                    res = await formsAPI.getForm(formId);
                } catch {
                    res = await formsAPI.getPublicForm(formId);
                }
                setForm(res.data);
                // Reset states when changing forms
                setIsSuccess(false);
                setResponseId(null);
                setCurrentInstance(null);
                setViewMode('list');
                setIsDeleteMode(false);

                // Fetch instances
                setIsLoadingInstances(true);
                try {
                    const instRes = await formsAPI.getResponses(formId).catch(() => formsAPI.getPublicResponses(formId));
                    setInstances(instRes.data || []);
                } catch (err) {
                    console.error("Error loading instances:", err);
                    setInstances([]);
                } finally {
                    setIsLoadingInstances(false);
                }
            } catch (error: any) {
                console.error("Error loading form:", error);
                setForm(null);
                toast.error("Form not found or not public.");
            } finally {
                setIsLoading(false);
            }
        };

        fetchForm();
    }, [formId]);

    const handleSubmit = async (data: any) => {
        if (!formId) return;
        setIsSubmitting(true);
        try {
            const { queued, result } = await submitWithQueue(formId, data, responseId);
            if (queued) {
                // Saved offline — show success so user can move on
                setIsSuccess(true);
            } else {
                // Sent online
                if (responseId) {
                    toast.success("Answer successfully updated!");
                } else {
                    if (result?.data?.id) {
                        setResponseId(result.data.id);
                    }
                    toast.success("Answer sent successfully!");
                }
                setIsSuccess(true);
            }
        } catch (error: any) {
            console.error("Error submitting form:", error);
            toast.error("Error sending reply. Try again.");
        } finally {
            setIsSubmitting(false);
        }
    };

    // Filter and sort for the sidebar
    const filteredForms = useMemo(() => {
        let filtered = publicForms.filter(f =>
            f.name.toLowerCase().includes(searchTerm.toLowerCase()) ||
            (f.id && f.id.toLowerCase().includes(searchTerm.toLowerCase()))
        );

        if (sortBy === 'date') {
            filtered.sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
        } else {
            filtered.sort((a, b) => a.name.localeCompare(b.name));
        }

        return filtered;
    }, [publicForms, searchTerm, sortBy]);



    const themeColor = form?.theme_color || '#3B82F6';



    const renderListModal = () => {
        if (!isListModalOpen) return null;

        return (
            <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 sm:p-6">
                <div
                    className="absolute inset-0 bg-slate-900/30 transition-opacity"
                    onClick={() => setIsListModalOpen(false)}
                />

                <div className="relative bg-white dark:bg-slate-900 rounded-2xl shadow-2xl w-full max-w-2xl flex flex-col max-h-[90vh] overflow-hidden transform transition-all animate-in zoom-in-95 duration-200 border border-slate-200 dark:border-slate-800">
                    {/* Modal Header */}
                    <div className="flex items-center justify-between p-4 sm:p-6 border-b border-slate-100 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/50">
                        <div className="flex items-center gap-3">
                            <div className="p-2 bg-blue-100 dark:bg-blue-500/20 text-blue-600 dark:text-blue-400 rounded-xl">
                                <FileText className="w-6 h-6" />
                            </div>
                            <div>
                                <h2 className="text-xl font-semibold text-slate-800 dark:text-slate-100">Select Form</h2>
                                <p className="text-sm text-slate-500 dark:text-slate-400">Choose a form to fill out</p>
                            </div>
                        </div>
                        <button
                            onClick={() => setIsListModalOpen(false)}
                            className="p-2 text-slate-400 hover:text-slate-600 hover:bg-slate-200 dark:hover:bg-slate-800 dark:hover:text-slate-300 rounded-xl transition-colors"
                        >
                            <X className="w-5 h-5" />
                        </button>
                    </div>

                    {/* Search & Filters */}
                    <div className="p-4 sm:p-6 border-b border-slate-100 dark:border-slate-800 space-y-4">
                        <div className="relative">
                            <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 w-5 h-5 text-slate-400" />
                            <input
                                type="text"
                                placeholder="Search by Name or ID..."
                                value={searchTerm}
                                onChange={(e) => setSearchTerm(e.target.value)}
                                className="w-full pl-11 pr-4 py-3 bg-slate-100 dark:bg-slate-800 border-transparent focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:bg-white dark:focus:bg-slate-900 rounded-xl text-sm transition-all outline-none"
                            />
                        </div>

                        <div className="flex items-center gap-2">
                            <Button
                                variant={sortBy === 'date' ? 'primary' : 'secondary'}
                                onClick={() => setSortBy('date')}
                                className="flex-1 text-sm py-2 font-medium"
                            >
                                <Calendar className="w-4 h-4 mr-2" /> Date
                            </Button>
                            <Button
                                variant={sortBy === 'name' ? 'primary' : 'secondary'}
                                onClick={() => setSortBy('name')}
                                className="flex-1 text-sm py-2 font-medium"
                            >
                                <Filter className="w-4 h-4 mr-2" /> Name
                            </Button>
                        </div>
                    </div>

                    {/* Form List */}
                    <div className="flex-1 overflow-y-auto p-2 sm:p-4 space-y-2 bg-slate-50/50 dark:bg-slate-900/20">
                        {filteredForms.length === 0 ? (
                            <div className="flex flex-col items-center justify-center p-12 text-slate-500 dark:text-slate-400">
                                <Search className="w-12 h-12 mb-4 opacity-20" />
                                <p className="text-sm font-medium">No form found.</p>
                                <p className="text-xs mt-1 opacity-70">Try looking with other terms.</p>
                            </div>
                        ) : (
                            filteredForms.map((f) => {
                                const isActive = formId === f.id;
                                const dateStr = new Date(f.created_at).toLocaleDateString('en-US');

                                return (
                                    <button
                                        key={f.id}
                                        onClick={() => {
                                            navigate(`/f/${f.id}`);
                                            setIsListModalOpen(false);
                                        }}
                                        className={`w-full text-left p-4 rounded-xl transition-all border ${isActive ? 'bg-blue-50 dark:bg-blue-900/20 border-blue-200 dark:border-blue-800/50 shadow-sm' : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 hover:border-blue-300 dark:hover:border-blue-700 hover:shadow-md'}`}
                                    >
                                        <div className="flex items-start gap-4">
                                            <div className={`mt-0.5 p-2 rounded-lg ${isActive ? 'bg-blue-100 text-blue-600 dark:bg-blue-500/20 dark:text-blue-400' : 'bg-slate-100 text-slate-500 dark:bg-slate-700 dark:text-slate-400'}`}>
                                                <FileText className="w-5 h-5" />
                                            </div>
                                            <div className="flex-1 min-w-0">
                                                <div className={`font-semibold text-base truncate mb-1 ${isActive ? 'text-blue-700 dark:text-blue-300' : 'text-slate-800 dark:text-slate-200'}`}>
                                                    {f.name}
                                                </div>
                                                <div className="text-xs text-slate-500 dark:text-slate-400 flex items-center gap-3">
                                                    <span className="flex items-center gap-1"><Calendar className="w-3 h-3" /> {dateStr}</span>
                                                    <span className="flex items-center gap-1 opacity-50"><Code className="w-3 h-3" /> {f.id.split('-')[0]}...</span>
                                                </div>
                                            </div>
                                            {isActive && (
                                                <div className="self-center">
                                                    <div className="w-2 h-2 rounded-full bg-blue-500"></div>
                                                </div>
                                            )}
                                        </div>
                                    </button>
                                );
                            })
                        )}
                    </div>
                </div>
            </div>
        );
    };

    // Initial Loading State
    if (isLoading && publicForms.length === 0) {
        return (
            <div className="flex items-center justify-center min-h-screen bg-slate-50 dark:bg-slate-900">
                <div className="w-8 h-8 border-4 border-blue-500/20 border-t-blue-500 rounded-full animate-spin"></div>
            </div>
        );
    }

    return (
        <div className="min-h-screen bg-white dark:bg-slate-950 font-sans text-slate-900 dark:text-slate-100 flex flex-col items-center overflow-x-hidden w-full max-w-[100vw] box-border">

            {renderListModal()}

            {/* Hub Header with Hamburger */}
            <nav className="bg-white/95 text-slate-900 border-b border-slate-200 sticky top-0 z-50 print:hidden w-full">

                <div className="max-w-7xl mx-auto px-4 sm:px-6 w-full">
                    <div className="flex items-center justify-between h-14 w-full">
                        <div className="flex items-center gap-2">
                            <div className="flex items-center gap-1.5 cursor-pointer" onClick={() => navigate('/')}>
                                <div className="flex items-center justify-center p-0">
                                    <img src="/pathyderm.svg" alt="Pathyderm" className="w-7 h-7 invert" />
                                </div>
                                <span className="font-semibold text-sm tracking-tight hidden sm:block text-slate-900">
                                    Pathyderm
                                </span>
                            </div>
                        </div>

                        <div className="flex items-center gap-2">
                            {/* Desktop Menu */}
                            <div className="hidden md:flex items-center gap-1">
                                {navItems.map((item) => (
                                    <button
                                        key={item.path}
                                        onClick={() => {
                                            const targetPath = item.path === '/forms' && window.innerWidth < 1024 ? '/f' : item.path;
                                            navigate(targetPath);
                                        }}
                                        className={`px-3 py-1.5 rounded-md text-sm transition-colors flex items-center gap-2 ${(item.path === '/forms' || item.path === '/f') && location.pathname.startsWith('/f')
                                            ? 'bg-slate-100 text-slate-900 font-medium'
                                            : 'text-slate-500 hover:text-slate-900'
                                            }`}
                                    >
                                        {item.icon}
                                        {item.label}
                                    </button>
                                ))}
                                <button
                                    onClick={logout}
                                    className="px-3 py-1.5 text-sm text-slate-500 hover:text-slate-900 flex items-center gap-2 ml-3 pl-4 border-l border-slate-200"
                                >
                                    Sign out
                                </button>
                            </div>

                            {/* Button to open forms sidebar */}
                            <button
                                onClick={() => setIsListModalOpen(true)}
                                className="p-2 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-100 focus:outline-none transition-colors"
                                aria-label="List Forms"
                                title="List Forms"
                            >
                                <ClipboardList className="w-5 h-5" />
                            </button>

                            {/* Mobile Hamburger Menu Button */}
                            <button
                                onClick={() => setIsMenuOpen(!isMenuOpen)}
                                className="p-2 -mr-2 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-100 focus:outline-none transition-colors md:hidden"
                                aria-label="Open Navigation Menu"
                            >
                                {isMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
                            </button>
                        </div>
                    </div>
                </div>

                {/* Mobile Navigation Menu */}
                {isMenuOpen && (
                    <div className="md:hidden bg-white border-t border-slate-100">
                        <div className="px-3 py-3 space-y-0.5">
                            {navItems.map((item) => (
                                <button
                                    key={item.path}
                                    onClick={() => {
                                        const targetPath = item.path === '/forms' && window.innerWidth < 1024 ? '/f' : item.path;
                                        navigate(targetPath);
                                        setIsMenuOpen(false);
                                    }}
                                    className={`block w-full text-left px-3 py-2.5 rounded-md text-sm ${(item.path === '/forms' || item.path === '/f') && location.pathname.startsWith('/f')
                                        ? 'bg-slate-100 text-slate-900 font-medium'
                                        : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
                                        }`}
                                >
                                    <div className="flex items-center gap-2">
                                        {item.icon} {item.label}
                                    </div>
                                </button>
                            ))}
                            <button
                                onClick={() => { logout(); setIsMenuOpen(false); }}
                                className="block w-full text-left px-3 py-2.5 mt-2 rounded-md text-sm text-slate-500 border-t border-slate-100 hover:text-red-600"
                            >
                                Sign out
                            </button>
                        </div>
                    </div>
                )}
            </nav>

            {/* Offline Status Banner */}
            <OfflineStatusBanner
                isOnline={isOnline}
                pendingCount={pendingCount}
                isSyncing={isSyncing}
                onSync={syncQueue}
            />

            {/* Main Content Area - Form View */}
            <main className="w-full max-w-full flex-1 flex flex-col relative h-full overflow-x-hidden">
                {/* Edge to Edge Container */}
                {!formId ? (
                    // Empty State - No Form Selected
                    <div className="flex flex-col items-center justify-center flex-1 p-6 md:p-12 text-center">
                        <div className="w-24 h-24 bg-slate-100 dark:bg-slate-800 rounded-full flex items-center justify-center mb-6">
                            <FileText className="w-10 h-10 text-slate-400" />
                        </div>
                        <h2 className="text-2xl font-semibold text-slate-800 dark:text-white mb-2">Welcome to the Gate</h2>
                        <p className="text-slate-500 dark:text-slate-400 max-w-md">
                            Select a form from the side menu to start filling or searching through the available options.
                        </p>
                        <Button
                            variant="primary"
                            className="mt-6"
                            onClick={() => setIsListModalOpen(true)}
                        >
                            <ClipboardList className="w-4 h-4 mr-2" /> Browse Forms
                        </Button>
                    </div>
                ) : isLoading ? (
                    <div className="flex items-center justify-center flex-1">
                        <div className="w-8 h-8 border-4 border-blue-500/20 border-t-blue-500 rounded-full animate-spin"></div>
                    </div>
                ) : !form || !form.is_active ? (
                    <div className="flex flex-col items-center justify-center flex-1 p-8 text-center bg-slate-50 dark:bg-slate-900">
                        <h1 className="text-2xl font-semibold text-slate-800 dark:text-slate-200 mb-2">Unavailable Form</h1>
                        <p className="text-slate-600 dark:text-slate-400">
                            This form does not exist or is no longer accepting answers.
                        </p>
                    </div>
                ) : (
                    // Form Content Layer (Edge to Edge)
                    <>
                        {/* Instance Hub Header */}
                        <div className="w-full max-w-5xl mx-auto px-4 sm:px-6 pt-8 pb-4 md:px-10 flex flex-col md:flex-row md:items-center justify-between gap-4 relative">
                            {/* Absolute Action Buttons for Mobile (Top Right) */}
                            {viewMode === 'list' && (
                                <div className="absolute top-6 right-4 md:hidden flex gap-2">
                                    <button
                                        className={`transition-all duration-200 flex items-center justify-center p-1.5 rounded-lg border ${isTagMode ? 'bg-green-50 border-green-200 text-green-600 dark:bg-green-500/20 dark:border-green-500/30 dark:text-green-400 shadow-sm scale-110 relative z-10 block' : 'border-transparent text-slate-400 hover:text-slate-600 hover:bg-slate-100 dark:hover:text-slate-300 dark:hover:bg-slate-800'}`}
                                        onClick={() => { setIsTagMode(!isTagMode); setIsDeleteMode(false); }}
                                        title="Enable Tag Mode"
                                    >
                                        <Tag className="w-4 h-4" />
                                    </button>
                                    <button
                                        className={`transition-all duration-200 flex items-center justify-center p-1.5 rounded-lg border ${isDeleteMode ? 'bg-red-50 border-red-200 text-red-600 dark:bg-red-500/20 dark:border-red-500/30 dark:text-red-400 shadow-sm scale-110 relative z-10 block' : 'border-transparent text-slate-400 hover:text-slate-600 hover:bg-slate-100 dark:hover:text-slate-300 dark:hover:bg-slate-800'}`}
                                        onClick={() => { setIsDeleteMode(!isDeleteMode); setIsTagMode(false); }}
                                        title="Enable mode of exclusion"
                                    >
                                        <Trash2 className="w-4 h-4" />
                                    </button>
                                </div>
                            )}

                            <div className="pr-20 md:pr-0"> {/* padding-right to avoid overlap with absolute buttons on mobile */}
                                {viewMode !== 'list' && (
                                    <button
                                        onClick={() => {
                                            setViewMode('list');
                                            setIsSuccess(false);
                                            const fetchInst = async () => {
                                                setIsLoadingInstances(true);
                                                try {
                                                    const res = await formsAPI.getResponses(formId).catch(() => formsAPI.getPublicResponses(formId));
                                                    setInstances(res.data || []);
                                                } catch (err) { }
                                                finally { setIsLoadingInstances(false); }
                                            };
                                            fetchInst();
                                        }}
                                        className="md:hidden flex items-center text-xs font-semibold text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200 mb-2 transition-colors"
                                    >
                                        <ChevronLeft className="w-4 h-4 mr-1" /> Back to list
                                    </button>
                                )}
                                <h1 className="text-2xl sm:text-3xl font-semibold text-slate-800 dark:text-white break-words">
                                    {viewMode === 'list' ? form.name : (viewMode === 'new' ? 'New Entry' : (() => {
                                        const idx = instances.findIndex(i => i.id === currentInstance?.id);
                                        const num = instances.length - (idx >= 0 ? idx : 0);
                                        return `${form.name} - ${String(num).padStart(4, '0')}`;
                                    })())}
                                </h1>
                                <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                                    {viewMode === 'list'
                                        ? form.description || 'Manage the instances of this form.'
                                        : (viewMode === 'new' ? form.name : (() => {
                                            const totalFields = form?.schema?.length || 0;
                                            const filledFields = Object.keys(currentInstance?.data || {}).length;
                                            return `${filledFields}/${totalFields} fields filled`;
                                        })())}
                                </p>
                            </div>

                            <div>
                                {viewMode === 'list' ? (
                                    <div className="flex items-center gap-2 mt-3 md:mt-0">
                                        <button
                                            className={`transition-all duration-200 hidden md:flex items-center justify-center p-1.5 rounded-lg border ${isTagMode ? 'bg-green-50 border-green-200 text-green-600 dark:bg-green-500/20 dark:border-green-500/30 dark:text-green-400 shadow-sm scale-110' : 'border-transparent text-slate-400 hover:text-slate-600 hover:bg-slate-100 dark:hover:text-slate-300 dark:hover:bg-slate-800'}`}
                                            onClick={() => { setIsTagMode(!isTagMode); setIsDeleteMode(false); }}
                                            title="Enable Tag Mode"
                                        >
                                            <Tag className="w-4 h-4" />
                                        </button>
                                        <button
                                            className={`transition-all duration-200 hidden md:flex items-center justify-center p-1.5 rounded-lg border ${isDeleteMode ? 'bg-red-50 border-red-200 text-red-600 dark:bg-red-500/20 dark:border-red-500/30 dark:text-red-400 shadow-sm scale-110' : 'border-transparent text-slate-400 hover:text-slate-600 hover:bg-slate-100 dark:hover:text-slate-300 dark:hover:bg-slate-800'}`}
                                            onClick={() => { setIsDeleteMode(!isDeleteMode); setIsTagMode(false); }}
                                            title="Enable mode of exclusion"
                                        >
                                            <Trash2 className="w-4 h-4" />
                                        </button>
                                        <Button
                                            variant="primary"
                                            className="w-full md:w-auto"
                                            style={{ backgroundColor: themeColor }}
                                            onClick={() => {
                                                setViewMode('new');
                                                setResponseId(null);
                                                setCurrentInstance(null);
                                                setIsSuccess(false);
                                                setIsDeleteMode(false);
                                            }}
                                        >
                                            <Plus className="w-4 h-4 mr-2" /> New Entry
                                        </Button>
                                    </div>
                                ) : (
                                    <Button
                                        variant="secondary"
                                        className="hidden md:flex w-full md:w-auto mt-2 md:mt-0 items-center justify-center"
                                        onClick={() => {
                                            setViewMode('list');
                                            setIsSuccess(false);
                                            // refetch instances
                                            const fetchInst = async () => {
                                                setIsLoadingInstances(true);
                                                try {
                                                    const res = await formsAPI.getResponses(formId).catch(() => formsAPI.getPublicResponses(formId));
                                                    setInstances(res.data || []);
                                                } catch (err) { }
                                                finally { setIsLoadingInstances(false); }
                                            };
                                            fetchInst();
                                        }}
                                    >
                                        <X className="w-4 h-4 mr-2" /> Back to List
                                    </Button>
                                )}
                            </div>
                        </div>

                        {viewMode === 'list' ? (
                            <div className="w-full max-w-5xl mx-auto px-3 sm:px-6 py-4 sm:py-6 md:px-10">
                                {isLoadingInstances ? (
                                    <div className="flex justify-center p-12">
                                        <div className="w-6 h-6 border-2 border-blue-500/20 border-t-blue-500 rounded-full animate-spin"></div>
                                    </div>
                                ) : instances.length === 0 ? (
                                    <div className="text-center p-12 border-2 border-dashed border-slate-200 dark:border-slate-800 rounded-2xl">
                                        <FileText className="w-12 h-12 text-slate-300 dark:text-slate-700 mx-auto mb-4" />
                                        <h3 className="text-lg font-medium text-slate-700 dark:text-slate-300">No completion yet</h3>
                                        <p className="text-slate-500 dark:text-slate-500 mt-1">Click "New Fill" to start.</p>
                                    </div>
                                ) : (
                                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 sm:gap-4">
                                        {instances.map((inst, idx) => {
                                            const num = instances.length - idx;
                                            const instanceName = `${form.name} - ${String(num).padStart(4, '0')}`;
                                            const totalFields = form?.schema?.length || 0;
                                            const filledFields = Object.keys(inst.data || {}).length;

                                            return (
                                                <div key={inst.id} className="relative group">
                                                    <button
                                                        onClick={() => {
                                                            if (isDeleteMode) return;
                                                            if (!window.confirm("Do you want to edit this completed form?")) return;
                                                            setViewMode('edit');
                                                            setResponseId(inst.id);
                                                            setCurrentInstance(inst);
                                                            setIsSuccess(false);
                                                        }}
                                                        className={`w-full flex flex-col text-left p-4 sm:p-5 rounded-2xl bg-white dark:bg-slate-900 border ${isDeleteMode ? 'border-red-200 dark:border-red-900/50 opacity-80' : 'border-slate-200 dark:border-slate-800 hover:border-blue-400 dark:hover:border-blue-500 hover:shadow-md'} transition-all overflow-hidden`}
                                                        disabled={isDeleteMode}
                                                    >
                                                        <div className="flex items-center justify-between mb-3 w-full">
                                                            <div className="p-2 rounded-lg bg-blue-50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400">
                                                                <FileText className="w-5 h-5" />
                                                            </div>
                                                            <span className="text-xs font-medium px-2 py-1 bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 rounded-md">
                                                                {new Date(inst.created_at).toLocaleDateString('en-US')}
                                                            </span>
                                                        </div>
                                                        <h4 className="font-semibold text-slate-800 dark:text-slate-200 mb-1 line-clamp-1 truncate w-full">
                                                            {instanceName}
                                                        </h4>
                                                        <div className="flex items-end justify-between mt-auto pt-2 w-full gap-2">
                                                            <p className="text-xs text-slate-500 dark:text-slate-400 shrink-0">
                                                                {filledFields}/{totalFields} campos
                                                            </p>

                                                            {/* Tags Container */}
                                                            <div className="flex items-center gap-1.5 sm:gap-2 flex-wrap justify-end min-w-0 overflow-hidden">
                                                                {(inst.data?._tags || []).map((t: string) => (
                                                                    <span
                                                                        key={t}
                                                                        onClick={(e) => isTagMode ? e.preventDefault() : null}
                                                                        className="relative text-[10px] font-medium px-2 py-0.5 rounded-md bg-slate-100/80 hover:bg-slate-200 text-slate-600 dark:bg-slate-800/80 dark:hover:bg-slate-700 dark:text-slate-300 flex items-center gap-1 border border-slate-200 dark:border-slate-700 transition-colors max-w-[120px] truncate"
                                                                    >
                                                                        {t}
                                                                        {isTagMode && (
                                                                            <button
                                                                                onClick={(e) => handleRemoveTag(e, inst.id, t)}
                                                                                className="absolute -top-1.5 -right-1.5 w-4 h-4 rounded-full bg-red-400 hover:bg-red-500 dark:bg-red-500 dark:hover:bg-red-600 text-white flex items-center justify-center shadow-lg transition-transform focus:outline-none z-10"
                                                                                title="Remove Tag"
                                                                            >
                                                                                <X className="w-3 h-3" />
                                                                            </button>
                                                                        )}
                                                                    </span>
                                                                ))}

                                                                {isTagMode && (
                                                                    editingTagId === inst.id ? (
                                                                        <form onSubmit={(e) => handleAddTag(e, inst.id)} className="flex items-center">
                                                                            <input
                                                                                autoFocus
                                                                                value={newTagValue}
                                                                                onChange={e => setNewTagValue(e.target.value)}
                                                                                onBlur={(e) => {
                                                                                    // Small delay to allow click on submit before blur dismount
                                                                                    setTimeout(() => { if (editingTagId === inst.id) handleAddTag(e as any, inst.id); }, 100);
                                                                                }}
                                                                                onClick={e => e.stopPropagation()}
                                                                                className="text-[10px] px-2 py-0.5 rounded-md bg-green-50 border border-green-300 text-green-700 dark:bg-green-900/30 dark:border-green-600 dark:text-green-300 w-20 outline-none focus:ring-1 focus:ring-green-400 placeholder:text-green-300 dark:placeholder:text-green-700 transition-all font-medium"
                                                                                placeholder="Name..."
                                                                            />
                                                                        </form>
                                                                    ) : (
                                                                        <button
                                                                            onClick={(e) => {
                                                                                e.stopPropagation();
                                                                                if (!isDeleteMode) {
                                                                                    setEditingTagId(inst.id);
                                                                                    setNewTagValue('');
                                                                                }
                                                                            }}
                                                                            disabled={isDeleteMode}
                                                                            className="text-[10px] font-medium px-1.5 py-0.5 rounded-md bg-green-500/10 hover:bg-green-500/20 text-green-600 dark:bg-green-500/10 dark:hover:bg-green-500/20 dark:text-green-400 transition-colors flex items-center gap-1 border border-green-500/20 disabled:opacity-50 disabled:cursor-not-allowed"
                                                                            title="Add Tag"
                                                                        >
                                                                            <Plus className="w-3 h-3" /> Tag
                                                                        </button>
                                                                    )
                                                                )}
                                                            </div>
                                                        </div>
                                                    </button>
                                                    {isDeleteMode && (
                                                        <button
                                                            onClick={(e) => handleDeleteInstance(e, inst.id)}
                                                            className="absolute -top-2 -right-2 p-2 bg-red-500 hover:bg-red-600 text-white rounded-full shadow-lg transition-all duration-200 z-10 animate-in zoom-in-50 "
                                                            title="Delete entry"
                                                        >
                                                            <Trash2 className="w-4 h-4" />
                                                        </button>
                                                    )}
                                                </div>
                                            );
                                        })}
                                    </div>
                                )}
                            </div>
                        ) : (
                            <div className={`flex flex-col flex-1 w-full relative`}>
                                {/* Success View Overlay */}
                                {isSuccess && (
                                    <div className="absolute inset-0 z-20 flex flex-col items-center justify-center bg-white/95 dark:bg-slate-950/95 backdrop-blur-sm p-4">
                                        <div className="max-w-md w-full text-center relative z-10 animate-in fade-in slide-in-from-bottom-4 duration-500">
                                            <div className="w-24 h-24 bg-green-500 text-white rounded-full flex items-center justify-center mx-auto mb-6 shadow-xl ">
                                                <Check className="w-12 h-12" />
                                            </div>

                                            <h2 className="text-3xl font-semibold text-slate-800 dark:text-slate-100 mb-3">Received!</h2>
                                            <p className="text-slate-600 dark:text-slate-400 mb-10 text-lg leading-relaxed">
                                                The instance was successfully saved.
                                            </p>

                                            <div className="space-y-4">
                                                <button
                                                    onClick={() => setIsSuccess(false)}
                                                    className="w-full flex items-center justify-center gap-2 bg-slate-100 hover:bg-slate-200 text-slate-700 dark:bg-slate-800 dark:hover:bg-slate-700 dark:text-slate-200 py-4 px-6 rounded-2xl font-semibold transition-all duration-200 group text-lg"
                                                >
                                                    <Edit3 className="w-5 h-5 opacity-50 group-hover:opacity-100 transition-opacity" />
                                                    Continue Editing
                                                </button>
                                                <button
                                                    onClick={() => {
                                                        setViewMode('list');
                                                        setIsSuccess(false);
                                                        const fetchInst = async () => {
                                                            setIsLoadingInstances(true);
                                                            try {
                                                                const res = await formsAPI.getResponses(formId).catch(() => formsAPI.getPublicResponses(formId));
                                                                setInstances(res.data || []);
                                                            } catch (err) { }
                                                            finally { setIsLoadingInstances(false); }
                                                        };
                                                        fetchInst();
                                                    }}
                                                    className="w-full flex items-center justify-center text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200 py-3 font-medium transition-colors"
                                                >
                                                    Back to List
                                                </button>
                                            </div>
                                        </div>
                                    </div>
                                )}

                                {/* Actual Form Render View */}
                                <div className={`flex-1 w-full relative ${isSuccess ? 'hidden' : 'block'}`}>
                                    <div className="w-full max-w-5xl mx-auto px-3 sm:px-6 pb-10 md:px-10">
                                        <FormRenderer
                                            key={currentInstance?.id || 'new'}
                                            schema={form.schema}
                                            initialData={currentInstance?.data || {}}
                                            onSubmit={handleSubmit}
                                            isSubmitting={isSubmitting}
                                            themeColor={themeColor}
                                        />
                                    </div>
                                </div>
                            </div>
                        )}
                    </>
                )}
            </main>
        </div>
    );
};

export default PublicFormPage;
