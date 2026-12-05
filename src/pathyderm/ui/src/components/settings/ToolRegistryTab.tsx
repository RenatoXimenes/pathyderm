import React, { useEffect, useState } from 'react';
import { Wrench, Shield, Database, LayoutTemplate, Globe, ChevronRight, Info, Terminal, Search, Brain, Save, Cloud } from 'lucide-react';
import { Button } from '../UI/UI';

interface ToolRegistryTabProps {
    formValue: any;
    setFormValue: React.Dispatch<React.SetStateAction<any>>;
}

export const ToolRegistryTab: React.FC<ToolRegistryTabProps> = ({ formValue, setFormValue }) => {
    
    // Tools metadata map
    const toolsData = [
        {
            id: 'pathrag_search',
            name: 'PathRAG Search (Graph Hybrid)',
            icon: <Database className="w-5 h-5 text-indigo-500" />,
            cat: 'Primary Search',
            desc: 'Semantic search + K-Neighbor expansion in the Graph.',
            details: 'The main tool of the system. When you ask a question, the AI uses this tool to search for the answer by analyzing not only the text, but the mapped relationships of the Graph (e.g., "who signed what?", "where does it work?"). It "fishes" small snippets in the documents instead of trying to read everything at once. Quick and smart.'
        },
        {
            id: 'rag_search',
            name: 'Classic RAG (Vector + BM25)',
            icon: <Search className="w-5 h-5 text-indigo-400" />,
            cat: 'Primary Search',
            desc: 'Traditional search using the whole sentence of the question.',
            details: 'Uses Semantic Classic Search + Words. Unlike PathRAG (which needs short keywords to cross graphs), the Classic RAG understands better when the AI copies and pastes its own original question inside. It is great for direct factual questions where the Graph relationship is not so useful at that time.'
        },
        {
            id: 'keyword_search',
            name: 'Exact Search (Keywords)',
            icon: <Globe className="w-5 h-5 text-emerald-500" />,
            cat: 'Secondary Search',
            desc: 'Linked "blind" search via PostgreSQL.',
            details: 'Unlike the intelligent search (which understands synonyms and the meaning of the phrase), this search is rigid and accurate, as well as traditional Google. It is the salvation of the AI to find ultra specific data quickly: numbers, process numbers, or car plates in the midst of thousands of pages.'
        },
        {
            id: 'grep_search_db',
            name: 'Grep Regex / Advanced Filter',
            icon: <Wrench className="w-5 h-5 text-emerald-400" />,
            cat: 'Secondary Search',
            desc: 'POSIX Standard Hunter via SQL Server.',
            details: 'A programmer skill that AI has in its hands. It can write textual "Mathematical Formulas" (Regular Expression) to hunt things with a complex pattern. For example, AI formulates a rule that scans the entire bank looking for "DD/MM/AAAA". It functions as a "CTRL+F" with superpowers.'
        },
        {
            id: 'read_document',
            name: 'Read Integral Document',
            icon: <LayoutTemplate className="w-5 h-5 text-amber-500" />,
            cat: 'Deep Reading',
            desc: 'Loads raw document in memory (Paginate).',
            details: 'It allows AI to open "PDF virtual" and read from start to finish using a pagination system to avoid blocking that much information. It is often used when you give comprehensive orders: "Resume all this giant contract", and almost never to take short questions (where you prefer Quick Search).'
        },
        {
            id: 'read_chunk_detail',
            name: 'Exact Context Pager',
            icon: <LayoutTemplate className="w-5 h-5 text-amber-400" />,
            cat: 'Deep Reading',
            desc: 'Zooms the view around a snippet (chunk).',
            details: 'It works as a precision magnifying glass. If the AI finds a strong "track" or the beginning of a clause in a Search result, it will use this tool to force the preview of the file by scrolling the page up or down, ensuring that it will pick up the full context of the phrase before giving it the answer.'
        },
        {
            id: 'inspect_document',
            name: 'Inspect Index (X-Ray)',
            icon: <Shield className="w-5 h-5 text-purple-500" />,
            cat: 'Structure',
            desc: 'Quick list of titles and entities in the file.',
            details: 'Delivery to the AI an agile "X-ray" of the document (The Index of Chapters and Important Entities) without it needing to read a normal drop of text. Gives her a geographic map of the text body so she knows which section has the most chance to find the target, saving colossal time and tokens.'
        },
        {
            id: 'list_documents',
            name: 'List File Inventory',
            icon: <Database className="w-5 h-5 text-slate-500" />,
            cat: 'Internal Management',
            desc: 'Ask for the entire database catalog.',
            details: 'The AI asks to see the "blueprint" of the project! Returns the titles of all files and their registration numbers in the system. Very used when you ask loose things like, "Which meeting minutes are here?" or for the AI to recognize the names of all files.'
        },
        {
            id: 'record_findings',
            name: 'Intelligence Notepad',
            icon: <Save className="w-5 h-5 text-fuchsia-400" />,
            cat: 'Internal Management',
            desc: 'Allows AI to note crucial facts in their pocket.',
            details: 'The Personal Notebook of Intelligence. The system limits how many "Virtual Pages" of research the AI can remember at once (Context Window). When the AI begins to forget excerpts read at the beginning, it uses this Notepad to "Save Multiple Vital Tracks" before reading the next document!'
        },
        {
            id: 'run_python',
            name: 'Python Code Sandbox',
            icon: <Terminal className="w-5 h-5 text-blue-400" />,
            cat: 'Swarms & Encoding',
            desc: 'Safe environment for AI to run scripts and maths.',
            details: 'Delivers the programming power in real time. AI writes small bits of Python code that run separately on the machine to process matrices, make complex mathematical crossover of clauses, separate large dictionaries in a blink of an eye and return only the ready answer.'
        },
        {
            id: 'sql_query',
            name: 'Native SQL Injection (Read-only)',
            icon: <Database className="w-5 h-5 text-red-500" />,
            cat: 'Analytics & Mathematics',
            desc: 'It allows raw count and average Queries in the Corpus.',
            details: 'It transforms AI into a Reading Database Analyst. It allows it itself to write orders in SQL (COUNT, SUM) to ask directly the engine how many mathematical occurrences there are and take exact averages, vital to avoid hallucinations if we try to make it count on the "head".'
        },
        {
            id: 'intuition_exploration',
            name: 'Imagination Flight (HyDE)',
            icon: <Brain className="w-5 h-5 text-fuchsia-600" />,
            cat: 'Analytics & Mathematics',
            desc: 'Simulate the abstract intuition of the model about doubt.',
            details: 'HyDE technology (Hypothetical Document Embeddings): When your question is too short or using strange jargons, the AI "pretends" and creates in real time an imaginary text with the general prior knowledge of life that she herself has about the theme. She uses these fancy words of hers, now merging them into a Real Search in Graph, shooting the right hits in the stars!'
        },
        {
            id: 'spawn_worker',
            name: 'Deputy Sub-Agent',
            icon: <Wrench className="w-5 h-5 text-amber-600" />,
            cat: 'Swarms & Encoding',
            desc: 'Hires auxiliary clones with fixed papers.',
            details: 'The Power of the Delegation! Gives the main AI permission to "clonate itself" and create a Team in the background. If the task requires extracting detailed details from 15 documents, it will send 15 Sub-Clones to sweep, process, and until they run these files in the parallel alone. They summarize everything, embellish the pattern, and deliver to her table only the clean result!'
        },
        {
            id: 'manage_todos',
            name: 'Task Manager (To-Do List)',
            icon: <LayoutTemplate className="w-5 h-5 text-indigo-400" />,
            cat: 'Internal Management',
            desc: 'Create and manage a dynamic subtask list.',
            details: 'Enables AI to dismember ultra-complex tasks in a traceable To-Do List. It marks what is "in_progress" or "completed", preventing you from getting lost in the middle of the multi-step process or creating infinite loops when crossing multiple directives.'
        },
        {
            id: 'web_fetch',
            name: 'Limited Web Browser',
            icon: <Cloud className="w-5 h-5 text-blue-500" />,
            cat: 'Integrations',
            desc: 'Internet-controlled connection in links.',
            details: 'A simple text browser for AI to pull external fonts. Used only if the question you ask is to analyze external information that is proven not in the evidence or internal Knowledge base. It only goes to the requested URL (in Markdown), does not run loose scripts from the page.'
        }
    ];

    const advancedConfig = formValue.advanced_config || {};
    const disabledTools = new Set<string>(advancedConfig.disabled_tools || []);

    const toggleTool = (e: React.MouseEvent, id: string) => {
        if ((e.target as HTMLElement).closest('button.info-btn')) return;
        
        const newDisabled = new Set(disabledTools);
        if (newDisabled.has(id)) {
            newDisabled.delete(id);
        } else {
            newDisabled.add(id);
        }
        
        setFormValue((prev: any) => ({
            ...prev,
            advanced_config: {
                ...prev.advanced_config,
                disabled_tools: Array.from(newDisabled).sort()
            }
        }));
    };

    const enableAll = () => {
        setFormValue((prev: any) => ({
            ...prev,
            advanced_config: {
                ...prev.advanced_config,
                disabled_tools: []
            }
        }));
    };

    const disableAll = () => {
        const allIds = toolsData.map(t => t.id);
        setFormValue((prev: any) => ({
            ...prev,
            advanced_config: {
                ...prev.advanced_config,
                disabled_tools: allIds.sort()
            }
        }));
    };

    return (
        <div className="w-full space-y-6 flex flex-col pt-2 animate-in slide-in-from-bottom">
            <div className="flex flex-col gap-1 px-1">
                <div className="flex items-center justify-between">
                    <h2 className="text-xl font-semibold text-slate-800 dark:text-slate-100 flex items-center gap-2">
                        <Wrench className="w-5 h-5 text-rose-500" /> Tool Registry
                    </h2>
                    <div className="flex gap-2">
                        <Button type="button" size="sm" variant="secondary" onClick={enableAll}>Enable All</Button>
                        <Button type="button" size="sm" variant="danger" onClick={disableAll}>Disable All</Button>
                    </div>
                </div>
                <p className="text-sm text-slate-500">Determine which unique tools you will allow the Main Brain to see and occupy in the Orchestration.</p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                {toolsData.map(tool => {
                    const isDisabled = disabledTools.has(tool.id);
                    return (
                        <div 
                            key={tool.id} 
                            onClick={(e) => toggleTool(e, tool.id)}
                            className={`p-4 border rounded-xl flex items-start gap-4 cursor-pointer transition-all duration-200 select-none overflow-hidden relative ${isDisabled ? 'bg-slate-50 border-slate-200 dark:bg-slate-900/50 dark:border-slate-800 opacity-60' : 'bg-white border-blue-200 dark:bg-slate-800 dark:border-blue-900/50 hover:shadow-md'}`}
                        >
                            <div className={`mt-0.5 shrink-0 ${isDisabled ? 'grayscale opacity-50' : ''}`}>
                                {tool.icon}
                            </div>
                            <div className="flex-1 min-w-0 z-10 pr-6">
                                <div className="flex items-center gap-1.5">
                                    <h3 className={`font-semibold text-sm truncate ${isDisabled ? 'text-slate-500 dark:text-slate-400 line-through' : 'text-slate-800 dark:text-slate-100'}`}>
                                        {tool.name}
                                    </h3>
                                </div>
                                <p className="text-[10px] text-slate-500 mt-1 line-clamp-2 leading-tight">
                                    {tool.desc}
                                </p>
                                <span className={`inline-block mt-2 px-1.5 py-0.5 rounded text-[9px] font-semibold uppercase tracking-wider ${isDisabled ? 'bg-slate-200 text-slate-500 dark:bg-slate-800 dark:text-slate-400' : 'bg-blue-100 text-blue-600 dark:bg-blue-900/30 dark:text-blue-400'}`}>
                                    {tool.cat}
                                </span>
                            </div>
                            
                            <button 
                                type="button" 
                                className="info-btn absolute top-3.5 right-3.5 z-20 text-slate-400 hover:text-blue-500 transition-colors p-1" 
                                title={tool.details}
                            >
                                <Info className="w-4 h-4" />
                            </button>

                            <div className="absolute bottom-4 right-4 z-0 pointer-events-none">
                                <div className={`w-8 h-4 rounded-full flex items-center transition-colors duration-200 ${isDisabled ? 'bg-slate-300 dark:bg-slate-700' : 'bg-blue-500'}`}>
                                    <div className={`w-3 h-3 bg-white rounded-full transition-transform duration-200 shadow-sm ${isDisabled ? 'translate-x-0.5' : 'translate-x-4'}`} />
                                </div>
                            </div>
                        </div>
                    );
                })}
            </div>
            
            <div className="p-4 bg-blue-50 dark:bg-blue-900/20 rounded-xl border border-blue-100 dark:border-blue-900/50 flex gap-3">
                <Shield className="w-5 h-5 text-blue-500 shrink-0 mt-0.5" />
                <p className="text-xs text-blue-800 dark:text-blue-300 leading-relaxed">
                    <strong>Prompt Integration:</strong> By deactivating a tool here, it is dynamically removed from schema <code>tools</code> sent to API of Intelligence so the Agent doesn't even know its existence, preventing `400 Bad Request` errors <i>Prompt Mutator</i> temporarily warns the agent's subconscious (System Prompts) about the momentary human prohibition.
                </p>
            </div>
        </div>
    );
};
