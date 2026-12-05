
import React, { useState, useRef } from 'react';
import { useScrollDirection } from './hooks/useScrollDirection';
import { Routes, Route, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from './context/AuthContext';
import { ChatProvider } from './context/ChatContext';
import { PromptProvider } from './context/PromptContext';
import { FormProvider } from './context/FormContext';
import { ThemeProvider } from './context/ThemeContext';
import ResizeObserverErrorBoundary from './components/ResizeObserverErrorBoundary';
import './index.css';

// Icons
import { FileText, MessageSquare, Menu, X, Settings, Database, Activity, Code, ClipboardList, FolderOpen, PanelLeftOpen, Folder, Network } from 'lucide-react';
import { PathRAGLogo } from './components/common/PathRAGLogo';

// Pages
import Login from './pages/Login';
import Register from './pages/Register'; // Assuming this exists/needs porting
import ChatPage from './pages/ChatPage';
import KnowledgeGraphPage from './pages/KnowledgeGraphPage';
import KnowledgeGraphFastPage from './pages/KnowledgeGraphFastPage';
import DocumentsPage from './pages/DocumentsPage';
import SettingsPage from './pages/SettingsPage';
import PromptDesignPage from './pages/PromptDesignPage';
import BenchmarkPage from './pages/BenchmarkPage';
import FormsPage from './pages/FormsPage';
import PublicFormPage from './pages/PublicFormPage';
import AuditPage from './pages/AuditPage';

// Components
import PrivateRoute from './components/PrivateRoute';



const App: React.FC = () => {
    return (
        <ResizeObserverErrorBoundary>
            <ChatProvider>
                <PromptProvider>
                    <FormProvider>
                        <ThemeProvider>
                            <AppContent />
                        </ThemeProvider>
                    </FormProvider>
                </PromptProvider>
            </ChatProvider>
        </ResizeObserverErrorBoundary >
    );
};



const AppContent: React.FC = () => {
    const { logout } = useAuth();
    const location = useLocation();
    const navigate = useNavigate();
    const [isMenuOpen, setIsMenuOpen] = useState(false);
    const scrollDirection = useScrollDirection(8);
    const navRef = useRef<HTMLElement>(null);
    const isNavHidden = scrollDirection === 'down' && !isMenuOpen;

    // Hide text labels on mobile, show icons
    const navItems = [
        { path: '/', label: 'Graph', icon: <Network className="w-4 h-4" /> },
        { path: '/documents', label: 'Documents', icon: <FileText className="w-4 h-4" /> },
        { path: '/chat', label: 'Chat', icon: <MessageSquare className="w-4 h-4" /> },
        { path: '/prompt-design', label: 'Prompts', icon: <Code className="w-4 h-4" /> },
        { path: '/forms', label: 'Forms', icon: <ClipboardList className="w-4 h-4" /> },
        { path: '/audit', label: 'API Audit', icon: <Activity className="w-4 h-4" /> },
        { path: '/settings', label: 'Settings', icon: <Settings className="w-4 h-4" /> },
    ];

    const isAuthPage = ['/login', '/register', '/f'].includes(location.pathname) || location.pathname.startsWith('/f/');

    if (isAuthPage) {
        return (
            <Routes>
                <Route path="/login" element={<Login />} />
                <Route path="/register" element={<Register />} />
                {/* Public Form Route */}
                <Route path="/f" element={<PublicFormPage />} />
                <Route path="/f/:formId" element={<PublicFormPage />} />
                <Route path="*" element={<Navigate to="/login" />} />
            </Routes>
        );
    }

    return (
        <div className="h-[100dvh] bg-slate-50 font-sans text-slate-900 antialiased dark:bg-slate-950 dark:text-slate-100 flex flex-col overflow-hidden">
            {/* Navigation */}
            <nav
                ref={navRef}
                className={`bg-white/95 text-slate-900 border-b border-slate-200 sticky top-0 z-50 print:hidden dark:bg-slate-950/95 dark:text-slate-100 dark:border-slate-800 transition-transform duration-300 ease-in-out ${isNavHidden ? '-translate-y-full md:translate-y-0' : 'translate-y-0'}`}
            >
                <div className="max-w-7xl mx-auto px-4 sm:px-6">
                    <div className="flex items-center justify-between h-14 w-full">
                        <div className="flex items-center gap-2">
                            <div className="flex items-center gap-2 cursor-pointer" onClick={() => navigate('/')}>
                                <div className="flex items-center justify-center p-0">
                                    <img src="/pathyderm.svg" alt="Pathyderm" className="w-7 h-7 invert dark:invert-0" />
                                </div>
                                <span className="font-semibold text-sm tracking-tight text-slate-900 dark:text-slate-100 hidden sm:block">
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
                                        className={`px-3 py-1.5 rounded-md text-sm transition-colors flex items-center gap-2 ${location.pathname === item.path
                                            ? 'bg-slate-100 text-slate-900 font-medium dark:bg-slate-800 dark:text-slate-100'
                                            : 'text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100'
                                            }`}
                                    >
                                        {item.icon}
                                        {item.label}
                                    </button>
                                ))}
                                <button
                                    onClick={logout}
                                    className="px-3 py-1.5 rounded-md text-sm text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100 flex items-center gap-2 ml-3 pl-4 border-l border-slate-200 dark:border-slate-800 rounded-none"
                                >
                                    Sign out
                                </button>
                            </div>

                            {/* Page-specific action buttons */}
                            {location.pathname === '/prompt-design' && (
                                <div className="flex md:hidden items-center gap-1">
                                    <button
                                        onClick={() => window.dispatchEvent(new CustomEvent('prompt-toggle-sidebar'))}
                                        className="p-2 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:text-slate-100 dark:hover:bg-slate-800 focus:outline-none transition-colors"
                                        aria-label="Toggle Project Sidebar"
                                        title="Projects"
                                    >
                                        <PanelLeftOpen className="w-5 h-5" />
                                    </button>
                                    <button
                                        onClick={() => window.dispatchEvent(new CustomEvent('prompt-open-settings'))}
                                        className="p-2 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:text-slate-100 dark:hover:bg-slate-800 focus:outline-none transition-colors"
                                        aria-label="Project Settings"
                                        title="Settings"
                                    >
                                        <Settings className="w-5 h-5" />
                                    </button>
                                </div>
                            )}

                            {location.pathname.startsWith('/chat') && (
                                <div className="flex md:hidden items-center gap-1">
                                    <button
                                        onClick={() => window.dispatchEvent(new CustomEvent('chat-toggle-sidebar'))}
                                        className="p-2 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:text-slate-100 dark:hover:bg-slate-800 focus:outline-none transition-colors"
                                        aria-label="Toggle Conversation Sidebar"
                                        title="Conversations"
                                    >
                                        <PanelLeftOpen className="w-5 h-5" />
                                    </button>
                                    <button
                                        onClick={() => window.dispatchEvent(new CustomEvent('chat-open-folder'))}
                                        className="p-2 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:text-slate-100 dark:hover:bg-slate-800 focus:outline-none transition-colors"
                                        aria-label="Select Folder"
                                        title="Folder"
                                    >
                                        <Folder className="w-5 h-5" />
                                    </button>
                                    <button
                                        onClick={() => window.dispatchEvent(new CustomEvent('chat-open-settings'))}
                                        className="p-2 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:text-slate-100 dark:hover:bg-slate-800 focus:outline-none transition-colors"
                                        aria-label="Chat Settings"
                                        title="Settings"
                                    >
                                        <Settings className="w-5 h-5" />
                                    </button>
                                </div>
                            )}

                            {location.pathname === '/knowledge-graph' && (
                                <div className="flex items-center gap-1 md:hidden">
                                    <button
                                        onClick={() => window.dispatchEvent(new CustomEvent('kg-open-folder'))}
                                        className="p-2 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:text-slate-100 dark:hover:bg-slate-800 focus:outline-none transition-colors"
                                        aria-label="Select Folder"
                                        title="Folder"
                                    >
                                        <Folder className="w-5 h-5" />
                                    </button>
                                </div>
                            )}

                            {location.pathname.startsWith('/documents') && (
                                <div className="flex items-center gap-1 md:hidden">
                                    <button
                                        onClick={() => window.dispatchEvent(new CustomEvent('documents-toggle-sidebar'))}
                                        className="p-2 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:text-slate-100 dark:hover:bg-slate-800 focus:outline-none transition-colors"
                                        aria-label="Toggle Folders"
                                        title="Folders"
                                    >
                                        <PanelLeftOpen className="w-5 h-5" />
                                    </button>
                                </div>
                            )}

                            {/* Mobile Menu Button */}
                            <div className="md:hidden flex items-center gap-1">
                                <button
                                    onClick={() => {
                                        const newIsOpen = !isMenuOpen;
                                        setIsMenuOpen(newIsOpen);
                                        if (newIsOpen) {
                                            window.dispatchEvent(new CustomEvent('close-sidebars'));
                                        }
                                    }}
                                    className="p-2 -mr-2 rounded-md text-slate-500 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:text-slate-100 dark:hover:bg-slate-800 focus:outline-none"
                                >
                                    {isMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
                                </button>
                            </div>
                        </div>
                    </div>
                </div>

                {/* Mobile Menu */}
                {isMenuOpen && (
                    <div className="md:hidden absolute top-full left-0 w-full z-[9999] bg-white dark:bg-slate-950 border-b border-slate-200 dark:border-slate-800 shadow-lg">
                        <div className="px-3 py-3 space-y-0.5">
                            {navItems.map((item) => (
                                <button
                                    key={item.path}
                                    onClick={() => {
                                        const targetPath = item.path === '/forms' && window.innerWidth < 1024 ? '/f' : item.path;
                                        navigate(targetPath);
                                        setIsMenuOpen(false);
                                    }}
                                    className={`block w-full text-left px-3 py-2.5 rounded-md text-sm ${location.pathname === item.path
                                        ? 'bg-slate-100 text-slate-900 font-medium dark:bg-slate-800 dark:text-slate-100'
                                        : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-900 dark:hover:text-slate-100'
                                        }`}
                                >
                                    <div className="flex items-center gap-3">
                                        {item.icon} {item.label}
                                    </div>
                                </button>
                            ))}
                            <button
                                onClick={() => { logout(); setIsMenuOpen(false); }}
                                className="block w-full text-left px-3 py-2.5 mt-2 rounded-md text-sm text-slate-500 border-t border-slate-100 dark:border-slate-800 hover:text-red-600 dark:text-slate-400 dark:hover:text-red-400"
                            >
                                Sign out
                            </button>
                        </div>
                    </div>
                )}
            </nav>

            {/* Main Content */}
            <main className={`flex-1 w-full flex flex-col min-h-0 ${location.pathname.startsWith('/chat') || location.pathname.startsWith('/documents') || location.pathname.startsWith('/prompt-design') || location.pathname.startsWith('/forms') || location.pathname.startsWith('/knowledge-graph') || location.pathname.startsWith('/settings') ? 'overflow-hidden' : 'max-w-7xl mx-auto overflow-y-scroll'}`}>
                <div className={`flex-1 flex flex-col min-h-0 ${location.pathname.startsWith('/chat') || location.pathname.startsWith('/documents') || location.pathname.startsWith('/prompt-design') || location.pathname.startsWith('/forms') || location.pathname.startsWith('/knowledge-graph') || location.pathname.startsWith('/settings') ? '' : 'px-4 py-6 md:px-8 md:py-10'}`}>
                    <Routes>
                        <Route path="/" element={
                            <PrivateRoute>
                                <KnowledgeGraphFastPage />
                            </PrivateRoute>
                        } />
                        <Route path="/google-callback" element={
                            <PrivateRoute>
                                <Navigate to="/" />
                            </PrivateRoute>
                        } />
                        <Route path="/chat" element={
                            <PrivateRoute>
                                <ChatPage />
                            </PrivateRoute>
                        } />
                        <Route path="/chat/:threadId" element={
                            <PrivateRoute>
                                <ChatPage />
                            </PrivateRoute>
                        } />
                        <Route path="/documents" element={
                            <PrivateRoute>
                                <DocumentsPage />
                            </PrivateRoute>
                        } />
                        <Route path="/knowledge-graph" element={
                            <PrivateRoute>
                                <KnowledgeGraphPage />
                            </PrivateRoute>
                        } />
                        <Route path="/settings" element={
                            <PrivateRoute>
                                <SettingsPage />
                            </PrivateRoute>
                        } />
                        <Route path="/prompt-design" element={
                            <PrivateRoute>
                                <PromptDesignPage />
                            </PrivateRoute>
                        } />
                        <Route path="/forms" element={
                            <PrivateRoute>
                                <FormsPage />
                            </PrivateRoute>
                        } />
                        <Route path="/audit" element={
                            <PrivateRoute>
                                <AuditPage />
                            </PrivateRoute>
                        } />
                        <Route path="/benchmark" element={
                            <PrivateRoute>
                                <BenchmarkPage />
                            </PrivateRoute>
                        } />
                        <Route path="*" element={<Navigate to="/" />} />
                    </Routes>
                </div>
            </main>
        </div>
    );
}

export default App;
