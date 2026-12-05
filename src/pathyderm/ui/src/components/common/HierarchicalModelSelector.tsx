import React, { useState, useRef, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { ChevronRight, Check, ChevronDown, Cpu, Globe, Database, Search } from 'lucide-react';
import { useModels, ProviderInfo, ModelInfo } from '../../hooks/useModels';

interface HierarchicalModelSelectorProps {
    value: string; // Format: "provider:model"
    onChange: (value: string) => void;
    modelType?: 'chat' | 'embedding' | 'stt';
    className?: string;
    placeholder?: string;
    defaultOption?: { label: string; value: string };
    rememberSelection?: boolean;
}

export const HierarchicalModelSelector: React.FC<HierarchicalModelSelectorProps> = ({
    value,
    onChange,
    modelType = 'chat',
    className,
    placeholder = "Select model...",
    defaultOption,
    rememberSelection = true
}) => {
    const { providers, loading, getProviderName, getModelName } = useModels(modelType);
    const [isOpen, setIsOpen] = useState(false);
    const [hoveredProvider, setHoveredProvider] = useState<string | null>(null);
    const [searchTerm, setSearchTerm] = useState('');
    const [menuCoords, setMenuCoords] = useState({ top: 0, left: 0, width: 0, openUp: false });
    const [submenuCoords, setSubmenuCoords] = useState({ top: 0, left: 0 });
    const dropdownRef = useRef<HTMLDivElement>(null);
    const portalMenuRef = useRef<HTMLDivElement>(null);
    const portalSubmenuRef = useRef<HTMLDivElement>(null);
    const triggerRef = useRef<HTMLButtonElement>(null);

    useEffect(() => {
        setSearchTerm('');
    }, [hoveredProvider, isOpen]);

    const storageKey = `pathrag_last_selected_${modelType}_model`;
    const [hasInitialized, setHasInitialized] = useState(false);

    useEffect(() => {
        if (!hasInitialized) {
            setHasInitialized(true);
            if (rememberSelection) {
                const saved = localStorage.getItem(storageKey);
                if ((!value || value === 'default') && saved && saved !== 'default') {
                    onChange(saved);
                }
            }
        }
    }, [value, storageKey, onChange, hasInitialized, rememberSelection]);

    // Parse current value or fallback
    const displayValue = value && value !== 'default' ? value : (rememberSelection ? (localStorage.getItem(storageKey) || '') : '');
    const [currentProvider, currentModel] = displayValue.includes(':')
        ? [displayValue.slice(0, displayValue.indexOf(':')), displayValue.slice(displayValue.indexOf(':') + 1)]
        : [null, null];

    useEffect(() => {
        const handleClickOutside = (event: MouseEvent) => {
            const target = event.target as Node;
            const inTrigger = dropdownRef.current?.contains(target);
            const inMenu = portalMenuRef.current?.contains(target);
            const inSubmenu = portalSubmenuRef.current?.contains(target);
            if (!inTrigger && !inMenu && !inSubmenu) {
                setIsOpen(false);
                setHoveredProvider(null);
            }
        };

        document.addEventListener('mousedown', handleClickOutside);
        return () => document.removeEventListener('mousedown', handleClickOutside);
    }, []);

    const updateMenuCoords = () => {
        if (!triggerRef.current) return;
        const rect = triggerRef.current.getBoundingClientRect();
        const viewportHeight = window.innerHeight;
        const estimatedMenuHeight = 320;
        const spaceBelow = viewportHeight - rect.bottom;
        const spaceAbove = rect.top;
        const openUp = spaceBelow < estimatedMenuHeight && spaceAbove > spaceBelow;
        setMenuCoords({
            top: openUp ? rect.top : rect.bottom + 4,
            left: rect.left,
            width: Math.max(rect.width, 256),
            openUp,
        });
    };

    useEffect(() => {
        if (!isOpen) return;
        updateMenuCoords();
        window.addEventListener('resize', updateMenuCoords);
        window.addEventListener('scroll', updateMenuCoords, true);
        return () => {
            window.removeEventListener('resize', updateMenuCoords);
            window.removeEventListener('scroll', updateMenuCoords, true);
        };
    }, [isOpen]);

    const handleSelect = (providerId: string, modelId: string) => {
        const newValue = `${providerId}:${modelId}`;
        if (rememberSelection) {
            localStorage.setItem(`pathrag_last_selected_${modelType}_model`, newValue);
        }
        onChange(newValue);
        setIsOpen(false);
        setHoveredProvider(null);
    };

    const getProviderIcon = (providerId: string) => {
        switch (providerId) {
            case 'openai': return <Cpu className="w-4 h-4 text-green-600" />;
            case 'gemini': return <Database className="w-4 h-4 text-blue-500" />;
            case 'deepseek': return <Cpu className="w-4 h-4 text-purple-600" />;
            case 'openrouter': return <Cpu className="w-4 h-4 text-orange-600" />;
            default: return <Cpu className="w-4 h-4 text-slate-500" />;
        }
    };

    const displayLabel = defaultOption && value === defaultOption.value
        ? defaultOption.label
        : (currentProvider && currentModel
            ? `${getProviderName(currentProvider)} - ${getModelName(currentProvider, currentModel)}`
            : placeholder);

    return (
        <div className="relative w-full" ref={dropdownRef}>
            <button
                ref={triggerRef}
                type="button"
                onClick={() => setIsOpen(!isOpen)}
                className={`w-full h-9 px-2 py-1 flex items-center justify-between text-left rounded border border-slate-200 dark:border-slate-600 bg-white dark:bg-slate-700 text-xs focus:outline-none focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 ${className || ''}`}
            >
                <div className="flex items-center gap-2 min-w-0 truncate">
                    {currentProvider && getProviderIcon(currentProvider)}
                    <span className="truncate">{displayLabel}</span>
                </div>
                <ChevronDown className={`w-4 h-4 shrink-0 transition-transform ${isOpen ? 'rotate-180' : ''}`} />
            </button>

            {isOpen && createPortal(
                <div
                    ref={portalMenuRef}
                    className="bg-white dark:bg-slate-800 rounded-lg shadow-xl border border-slate-200 dark:border-slate-700 overflow-visible"
                    style={{
                        position: 'fixed',
                        top: menuCoords.openUp ? 'auto' : menuCoords.top,
                        bottom: menuCoords.openUp ? `calc(100vh - ${menuCoords.top}px)` : 'auto',
                        left: menuCoords.left,
                        width: menuCoords.width,
                        zIndex: 99999,
                    }}
                >
                    <div className="py-1">
                        {defaultOption && (
                            <button
                                type="button"
                                onClick={() => {
                                    if (rememberSelection) {
                                        localStorage.setItem(`pathrag_last_selected_${modelType}_model`, defaultOption.value);
                                    }
                                    onChange(defaultOption.value);
                                    setIsOpen(false);
                                    setHoveredProvider(null);
                                }}
                                className={`w-full text-left px-4 py-2 text-sm flex items-center justify-between hover:bg-slate-100 dark:hover:bg-slate-700 border-b border-slate-100 dark:border-slate-700 ${value === defaultOption.value ? 'bg-blue-50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400' : ''}`}
                            >
                                <span className="font-semibold">{defaultOption.label}</span>
                                {value === defaultOption.value && <Check className="w-4 h-4 text-blue-600" />}
                            </button>
                        )}
                        {loading && <div className="px-4 py-2 text-xs text-slate-500">Loading templates...</div>}

                        {!loading && providers.filter(p => p.models && p.models.length > 0).map((provider: ProviderInfo) => (
                            <div
                                key={provider.id}
                                className="relative group"
                                onMouseEnter={(e) => {
                                    setHoveredProvider(provider.id);
                                    const rowRect = e.currentTarget.getBoundingClientRect();
                                    setSubmenuCoords({
                                        top: rowRect.top,
                                        left: rowRect.right + 4,
                                    });
                                }}
                            >
                                <button
                                    type="button"
                                    className={`w-full text-left px-4 py-2 text-sm flex items-center justify-between hover:bg-slate-100 dark:hover:bg-slate-700 ${hoveredProvider === provider.id ? 'bg-slate-100 dark:bg-slate-700' : ''}`}
                                >
                                    <div className="flex items-center gap-2">
                                        {getProviderIcon(provider.id)}
                                        <span>{provider.name}</span>
                                    </div>
                                    <ChevronRight className="w-4 h-4 text-slate-400" />
                                </button>
                            </div>
                        ))}
                    </div>
                </div>,
                document.body
            )}

            {/* Submenu portal — separate from main menu to avoid nesting issues */}
            {isOpen && hoveredProvider && createPortal(
                <div
                    ref={portalSubmenuRef}
                    className="max-h-80 overflow-y-auto bg-white dark:bg-slate-800 rounded-lg shadow-xl border border-slate-200 dark:border-slate-700"
                    style={{
                        position: 'fixed',
                        top: Math.min(submenuCoords.top, window.innerHeight - 320),
                        left: submenuCoords.left,
                        width: 256,
                        zIndex: 100000,
                    }}
                    onMouseLeave={() => setHoveredProvider(null)}
                >
                    <div className="py-1">
                        <div className="px-3 py-2 text-xs font-semibold text-slate-500 border-b border-slate-100 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 sticky top-0 z-10 flex flex-col gap-2">
                            <span>Models {providers.find(p => p.id === hoveredProvider)?.name}</span>
                            <div className="relative">
                                <Search className="absolute left-2 top-1/2 -translate-y-1/2 w-3 h-3 text-slate-400" />
                                <input
                                    type="text"
                                    placeholder="Search..."
                                    value={searchTerm}
                                    onChange={(e) => setSearchTerm(e.target.value)}
                                    onClick={(e) => e.stopPropagation()}
                                    onKeyDown={(e) => e.stopPropagation()}
                                    className="w-full pl-7 pr-2 py-1 text-xs font-normal text-slate-700 dark:text-slate-200 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-600 rounded focus:outline-none focus:border-blue-500"
                                />
                            </div>
                        </div>
                        {providers.find(p => p.id === hoveredProvider)?.models
                            .filter((model: ModelInfo) => model.name.toLowerCase().includes(searchTerm.toLowerCase()) || model.id.toLowerCase().includes(searchTerm.toLowerCase()))
                            .map((model: ModelInfo) => {
                                const isSelected = currentProvider === hoveredProvider && currentModel === model.id;
                                return (
                                    <button
                                        key={model.id}
                                        type="button"
                                        onClick={(e) => {
                                            e.stopPropagation();
                                            handleSelect(hoveredProvider, model.id);
                                        }}
                                        className={`w-full text-left px-4 py-2 text-xs flex items-center justify-between hover:bg-slate-100 dark:hover:bg-slate-700 ${isSelected ? 'bg-blue-50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400' : ''}`}
                                    >
                                        <div className="flex items-center gap-2 truncate pr-2">
                                            <span className="truncate">{model.name}</span>
                                            {model.oauth_compatible && (
                                                <span className="shrink-0 bg-purple-100 text-purple-700 dark:bg-purple-500/20 dark:text-purple-400 p-0.5 rounded flex items-center justify-center leading-none" title="Compatible with native system OAuth Login">
                                                    <Globe className="w-3 h-3" />
                                                </span>
                                            )}
                                        </div>
                                        {isSelected && <Check className="w-3 h-3 text-blue-600 shrink-0" />}
                                    </button>
                                );
                            })}
                    </div>
                </div>,
                document.body
            )}
        </div>
    );
};
