import React from 'react';
import { Database, Filter, Layers, ListFilter, Cpu, Brain, FileText, Trash2, Plus, Info } from 'lucide-react';
import { Button, Input, Modal, TextArea } from '../UI/UI';
import { HierarchicalModelSelector } from '../common/HierarchicalModelSelector';

interface ExtractionTabProps {
    formValue: any;
    handleChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => void;
    setFormValue: React.Dispatch<React.SetStateAction<any>>;
    handleOpenEntityModal: (index?: number | null) => void;
    handleRemoveEntityType: (index: number) => void;
    entityBulkText: string;
    setEntityBulkText: (val: string) => void;
    handleApplyEntityBulk: () => void;
    embedded?: boolean;
}

export const ExtractionTab: React.FC<ExtractionTabProps> = ({ 
    formValue, 
    handleChange, 
    setFormValue, 
    handleOpenEntityModal, 
    handleRemoveEntityType,
    entityBulkText,
    setEntityBulkText,
    handleApplyEntityBulk
}) => {

    return (
        <div className="w-full space-y-6 flex flex-col pt-2 animate-in slide-in-from-bottom">
            <div className="flex flex-col gap-1 px-1">
                <h2 className="text-xl font-semibold text-slate-800 dark:text-slate-100 flex items-center gap-2">
                    <Database className="w-5 h-5 text-indigo-500" /> Data Extraction
                </h2>
                <p className="text-sm text-slate-500">Business rules and computational engines to process PDFs and inject Graphs.</p>
            </div>

            <div className="grid grid-cols-1 gap-6">

                {/* Extraction and OCR */}
                <div className="p-5 border border-slate-200 dark:border-slate-800 rounded-xl bg-white dark:bg-slate-900 shadow-sm space-y-5">
                    <div className="flex items-center gap-2 border-b border-slate-100 dark:border-slate-800/60 pb-3">
                        <Layers className="w-4 h-4 text-emerald-500" />
                        <h3 className="font-semibold text-slate-800 dark:text-slate-200">Main Extractor Engine</h3>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        <div>
                            <div className="flex items-center gap-1.5 mb-2">
                                <label className="text-xs font-semibold uppercase text-slate-500">Standard Base Engine</label>
                                <span title="Sets the base library responsible for converting the visual PDF into structured text with Markdown and logical tables before going to the Graph."><Info className="w-3.5 h-3.5 shrink-0 text-slate-400 hover:text-blue-500 transition-colors" /></span>
                            </div>
                            <select
                                name="extraction_engine"
                                value={formValue.extraction_engine || 'docling'}
                                onChange={handleChange}
                                className="w-full p-2.5 rounded-lg border border-slate-200 dark:border-slate-600 bg-slate-50 dark:bg-slate-800 text-sm focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500"
                            >
                                <option value="pymupdf">PyMuPDF (Fast Pure)</option>
                                <option value="docling">Docling (Standard RapidOCR)</option>
                                <option value="docling_easy">Docling (Advanced EasyOCR)</option>
                                <option value="olmocr">Docling + OlmOCR (PDF+Vision Hybrid)</option>
                                <option value="olmocr_only">OlmOCR (Slow-Slow Vision)</option>
                                <option value="glm_ocr">GLM-OCR / Z.AI (Layout Parsing Premium)</option>
                            </select>
                        </div>

                        <div className="flex flex-col">
                            <div className="flex items-center gap-1.5 mb-2">
                                <label className="text-xs font-semibold uppercase text-slate-500">Hybrid VLM Model ( Visual Extraction)</label>
                                <span title="For pure computer vision flows where the AI 'looks' the document print to fill out form (Excess of visual complexity)."><Info className="w-3.5 h-3.5 shrink-0 text-slate-400 hover:text-blue-500 transition-colors" /></span>
                            </div>
                            <HierarchicalModelSelector
                                value={`${formValue.provider}:${formValue.model}`}
                                onChange={(value) => {
                                    const idx = value.indexOf(':');
                                    const [p, m] = [value.slice(0, idx), value.slice(idx + 1)];
                                    setFormValue((prev: any) => ({ ...prev, provider: p, model: m }));
                                }}
                                modelType="chat"
                                placeholder="Visual model (e.g. openai:gpt-4o)"
                                rememberSelection={false}
                            />
                            <p className="text-[10px] text-slate-400 mt-1">Used OlmOCR case or interactive LLM pipelines are triggered.</p>
                        </div>
                    </div>

                    <div className="border-t border-slate-100 dark:border-slate-800/60 pt-4 mt-2">
                         <div className="flex items-center gap-1.5 mb-2">
                             <label className="text-xs font-semibold uppercase text-slate-500">Extraction Instructions (Optional)</label>
                             <span title="Direct orders that will always be respected when translating PDF. Ex: 'If you see Title 3, skip the extraction'."><Info className="w-3.5 h-3.5 text-slate-400 hover:text-blue-500 transition-colors" /></span>
                         </div>
                         <TextArea
                             name="extraction_instructions"
                             value={formValue.extraction_instructions || ''}
                             onChange={handleChange}
                             placeholder="E.g. Always extract the full address of the applicant and the company document."
                             className="min-h-[80px] mt-1 text-sm font-mono"
                         />
                    </div>

                    {formValue.extraction_engine === 'olmocr' && (
                        <div className="p-4 bg-amber-50 dark:bg-amber-900/20 rounded-lg border border-amber-200 dark:border-amber-800/50 space-y-3">
                            <div>
                                <label className="flex items-center gap-3 cursor-pointer">
                                    <input
                                        type="checkbox"
                                        checked={formValue.olmocr_safety_enabled !== false}
                                        onChange={(e) => setFormValue((prev: any) => ({ ...prev, olmocr_safety_enabled: e.target.checked }))}
                                        className="w-4 h-4 text-amber-600 rounded border-slate-200 focus:ring-amber-500"
                                    />
                                    <span className="text-sm font-medium text-slate-700 dark:text-slate-300">
                                        Enable OMMOCR Security Guard
                                    </span>
                                    <span title="Block long PDFs to go into the massive VLM process so that you don't drop the server by blowing up the Video Card. You will receive a warning that the file was too giant to process in Vision."><Info className="w-3.5 h-3.5 text-amber-500/70 hover:text-amber-600 transition-colors" /></span>
                                </label>
                                <p className="text-xs text-slate-500 mt-1 ml-7">Prevents OOM errors from VRAM blocking VLM.</p>
                            </div>
                            <div className="ml-7 pt-1">
                                <div className="flex items-center gap-1.5 mb-1">
                                    <label className="text-xs font-semibold uppercase text-slate-500">Security Limit (Max Pages)</label>
                                    <span title="How many PDF pages will allow you to pass the Print and AI-based extraction by file before the system cancels for security."><Info className="w-3.5 h-3.5 text-amber-500/70 hover:text-amber-600 transition-colors" /></span>
                                </div>
                                <input
                                    type="number"
                                    name="olmocr_max_pages"
                                    value={formValue.olmocr_max_pages || 10}
                                    onChange={handleChange}
                                    min="1" max="500"
                                    className="w-full mt-1 p-2 rounded-lg border border-slate-200 dark:border-slate-600 bg-white dark:bg-slate-800 text-sm"
                                />
                            </div>
                        </div>
                    )}
                    
                    <div>
                        <label className="flex items-center gap-3 cursor-pointer mt-2">
                            <input
                                type="checkbox"
                                checked={formValue.exclude_headers_footers || false}
                                onChange={(e) => setFormValue((prev: any) => ({ ...prev, exclude_headers_footers: e.target.checked }))}
                                className="w-4 h-4 text-blue-600 rounded border-slate-200 focus:ring-accent-500/20 focus:border-accent-500"
                            />
                            <span className="text-sm font-medium text-slate-700 dark:text-slate-300">Remove PDF Headers and Footers</span>
                            <span title="It triggers a secondary routine of visual intelligence to clean repetitive page numbers and logos from the top before injecting in the searches, leaving the answers cleaner."><Info className="w-3.5 h-3.5 text-slate-400 hover:text-blue-500 transition-colors" /></span>
                        </label>
                    </div>
                </div>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">

                    {/* Vector e Embeddings */}
                    <div className="p-5 border border-slate-200 dark:border-slate-800 rounded-xl bg-white dark:bg-slate-900 shadow-sm space-y-5">
                        <div className="flex items-center gap-2 border-b border-slate-100 dark:border-slate-800/60 pb-3">
                            <Cpu className="w-4 h-4 text-blue-500" />
                            <h3 className="font-semibold text-slate-800 dark:text-slate-200">Segmentation and Vectors (Splitter)</h3>
                        </div>

                        <div className="space-y-4">
                            <div>
                                <div className="flex items-center gap-1.5 mb-1">
                                    <label className="text-xs font-semibold uppercase text-slate-500">Standard Embeddings Template</label>
                                    <span title="The Invisible Mathematic Model that transforms words into two-dimensional positions in a Graph to know who the mathematical equivalent of the word is. Important: If you change that, all passed files will have to have their matrices governed. Choose wisely."><Info className="w-3.5 h-3.5 text-slate-400 hover:text-blue-500 transition-colors" /></span>
                                </div>
                                <HierarchicalModelSelector
                                    value={`${formValue.embedding_provider}:${formValue.embedding_model}`}
                                    onChange={(value) => {
                                        const idx = value.indexOf(':');
                                        const [p, m] = [value.slice(0, idx), value.slice(idx + 1)];
                                        setFormValue((prev: any) => ({ ...prev, embedding_provider: p, embedding_model: m }));
                                    }}
                                    modelType="embedding"
                                    placeholder="Ex: openai:text-embedding-3-small"
                                    rememberSelection={false}
                                />
                            </div>
                            <div className="grid grid-cols-3 gap-4 pt-2">
                                <div>
                                    <div className="flex items-center gap-1.5 mb-1">
                                        <label className="text-xs font-semibold uppercase text-slate-500">Max Size. Chunk</label>
                                        <span title="SUPERIOR limit of tokens per chunk. Document is sliced and no chunk passes this size."><Info className="w-3.5 h-3.5 text-slate-400 hover:text-blue-500 transition-colors" /></span>
                                    </div>
                                    <input
                                        type="number" name="chunk_token_size" value={formValue.chunk_token_size} onChange={handleChange}
                                        className="w-full p-2 rounded-lg border border-slate-200 dark:border-slate-600 bg-slate-50 dark:bg-slate-800 text-sm font-mono"
                                    />
                                </div>
                                <div>
                                    <div className="flex items-center gap-1.5 mb-1">
                                        <label className="text-xs font-semibold uppercase text-slate-500">Min Size. Chunk</label>
                                        <span title="INFERIOR limit of tokens per chunk. Chunks smaller than that are MESCLATED with neighbor (anti-fragmentation by headers markdown). Default 100. Increase (200-300) if docs have many short headers."><Info className="w-3.5 h-3.5 text-slate-400 hover:text-blue-500 transition-colors" /></span>
                                    </div>
                                    <input
                                        type="number" name="chunk_min_token_size" value={formValue.chunk_min_token_size ?? 100} onChange={handleChange}
                                        className="w-full p-2 rounded-lg border border-slate-200 dark:border-slate-600 bg-slate-50 dark:bg-slate-800 text-sm font-mono"
                                    />
                                </div>
                                <div>
                                    <div className="flex items-center gap-1.5 mb-1">
                                        <label className="text-xs font-semibold uppercase text-slate-500">Overlay</label>
                                        <span title="How many Tokens of Position A we will leave repeated within the Slicing of Position B so that the concepts are not bluntly cut in the middle of an important sentence."><Info className="w-3.5 h-3.5 text-slate-400 hover:text-blue-500 transition-colors" /></span>
                                    </div>
                                    <input
                                        type="number" name="chunk_overlap_token_size" value={formValue.chunk_overlap_token_size} onChange={handleChange}
                                        className="w-full p-2 rounded-lg border border-slate-200 dark:border-slate-600 bg-slate-50 dark:bg-slate-800 text-sm font-mono"
                                    />
                                </div>
                            </div>
                        </div>
                    </div>

                    {/* Grafo e Refinamento */}
                    <div className="p-5 border border-slate-200 dark:border-slate-800 rounded-xl bg-white dark:bg-slate-900 shadow-sm space-y-4">
                        <div className="flex items-center gap-2 border-b border-slate-100 dark:border-slate-800/60 pb-3">
                            <Brain className="w-4 h-4 text-purple-500" />
                            <h3 className="font-semibold text-slate-800 dark:text-slate-200">AI Resolution and Entities</h3>
                        </div>
                        
                        <div className="space-y-3">
                            <div className="flex justify-between items-center">
                                <div className="flex items-center gap-1.5">
                                    <label className="text-[10px] font-semibold uppercase text-slate-500">Logic Categories for Graph Tracking</label>
                                    <span title="These categories guide which entities are extracted from PDFs into the Knowledge Graph."><Info className="w-3 h-3 text-slate-400 hover:text-purple-500 transition-colors" /></span>
                                </div>
                                <Button type="button" onClick={() => handleOpenEntityModal(null)} variant="secondary" size="sm" className="h-6 px-2 text-[10px]">
                                    <Plus className="w-3 h-3 mr-1" /> Add Category
                                </Button>
                            </div>
                            
                            <div className="flex flex-wrap gap-1 mt-1 max-h-32 overflow-y-auto p-1 border border-slate-100 dark:border-slate-800/50 rounded bg-slate-50 dark:bg-slate-900/50">
                                {(formValue.entity_types || []).map((type: any, index: number) => {
                                    const name = typeof type === 'string' ? type : type.name;
                                    const hasDesc = typeof type !== 'string' && type.description;
                                    return (
                                        <div key={index} className="group flex items-center gap-1 px-2 py-1 bg-white text-slate-700 border border-slate-200 rounded text-[10px] truncate dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700">
                                            <span className="font-semibold truncate cursor-pointer hover:text-blue-500 transition-colors" onClick={() => handleOpenEntityModal(index)} title={hasDesc ? type.description : name}>{name}</span>
                                            <button type="button" onClick={() => handleRemoveEntityType(index)} className="text-red-400 hover:text-red-600 shrink-0 ml-1"><Trash2 className="w-3 h-3" /></button>
                                        </div>
                                    );
                                })}
                                {(formValue.entity_types || []).length === 0 && <span className="text-[10px] text-slate-400 p-2 italic">Using primary engine entities (e.g. PERSON, ORGANIZATION)</span>}
                            </div>
                            
                            <details className="group">
                                <summary className="text-[10px] font-semibold text-blue-500 cursor-pointer list-none flex items-center gap-1 hover:text-blue-600 transition-colors">
                                    <ListFilter className="w-3 h-3" /> Edit Mass / Import
                                </summary>
                                <div className="mt-2 space-y-2 p-2 bg-slate-50 dark:bg-slate-900/50 border border-slate-100 dark:border-slate-800 rounded">
                                    <TextArea
                                        placeholder={`PERSON: Individuals with a name
COMPANY: CPNJ and corporations`}
                                        className="text-[10px] font-mono min-h-[60px] p-2 leading-relaxed"
                                        value={entityBulkText}
                                        onChange={e => setEntityBulkText(e.target.value)}
                                        style={{ marginBottom: 0 }}
                                    />
                                    <div className="flex justify-end">
                                        <Button type="button" size="sm" onClick={handleApplyEntityBulk} className="h-6 text-[10px]">Apply List</Button>
                                    </div>
                                </div>
                            </details>
                        </div>

                        <div className="border-t border-slate-100 dark:border-slate-800/60 pt-4 mt-2">
                            <label className="flex items-center gap-3 cursor-pointer">
                                <input
                                    type="checkbox"
                                    checked={formValue.dedup_llm_enabled || false}
                                    onChange={(e) => setFormValue((prev: any) => ({ ...prev, dedup_llm_enabled: e.target.checked }))}
                                    className="w-4 h-4 text-purple-600 rounded border-slate-200 focus:ring-accent-500/20 focus:border-accent-500"
                                />
                                <span className="text-sm font-medium text-slate-700 dark:text-slate-300">
                                    Enable Entities Deduplication by LLM
                                </span>
                                <span title="Injects an AI routine to unify 'Municipal Prefecture' and 'Municipal Prefecture.' as the same invisible WE, before the final rescue. Delays intake, increases global accuracy."><Info className="w-3.5 h-3.5 text-slate-400 hover:text-purple-500 transition-colors" /></span>
                            </label>
                            
                            {formValue.dedup_llm_enabled && (
                                <div className="mt-3 pl-7">
                                    <div className="flex items-center gap-1.5 mb-1">
                                        <label className="text-[10px] font-semibold uppercase text-slate-500">Model Judge Deduplication (Ex: gpt-4o-mini)</label>
                                        <span title="As deduplication performs numerous comparative micro-consultations, use an extremely fast and lightweight model (e.g. mini or flash)."><Info className="w-3 h-3 text-slate-400 hover:text-purple-500 transition-colors" /></span>
                                    </div>
                                    <HierarchicalModelSelector
                                        value={formValue.dedup_llm_model || ''}
                                        onChange={(value) => setFormValue((prev: any) => ({ ...prev, dedup_llm_model: value }))}
                                        modelType="chat"
                                        placeholder="Select the judge model..."
                                        rememberSelection={false}
                                    />
                                    <p className="text-[9px] text-slate-400 mt-1">Used only when the deterministic rules of the Knowledge Graph fail to assess whether two similar entities are the same object in real life.</p>
                                </div>
                            )}
                        </div>

                    </div>
                </div>

            </div>
        </div>
    );
};
