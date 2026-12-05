import React, { useEffect, useState } from 'react';
import { Button, Modal } from '../UI/UI';
import { userAPI, documentAPI } from '../../services/api';
import { HierarchicalModelSelector } from '../common/HierarchicalModelSelector';
import { Settings } from 'lucide-react';

interface ConfigModalProps {
  open: boolean;
  onClose: () => void;
  files: any[];
  onConfirm: (configs: any[]) => void;
}

const baseExtractionOptions = [
  { label: 'Default (User Settings)', value: '' },
  { label: 'No extraction (pure text / Markdown)', value: 'none' },
  { label: 'Docling (RapidOCR)', value: 'docling' },
  { label: 'Docling (EasyOCR)', value: 'docling_easy' },
  { label: 'PyMuPDF (Pure)', value: 'pymupdf' },
  { label: 'Docling + OlmOCR (Hybrid)', value: 'olmocr' },
  { label: 'Pure OlmOCR (VLM)', value: 'olmocr_only' },
  { label: 'GLM-OCR (Z.AI Layout)', value: 'glm_ocr' },
];



const UploadConfigModal: React.FC<ConfigModalProps> = ({ open, onClose, files, onConfirm }) => {
  const [fileConfigs, setFileConfigs] = useState<any[]>([]);
  const [extractionOptions, setExtractionOptions] = useState(baseExtractionOptions);

  const [globalExtraction, setGlobalExtraction] = useState('placeholder');
  const [globalLLM, setGlobalLLM] = useState('');
  const [globalEmbedding, setGlobalEmbedding] = useState('');
  const [globalAllowPymupdf, setGlobalAllowPymupdf] = useState(false);
  const [globalFactTriples, setGlobalFactTriples] = useState('placeholder');

  // Store user's default embedding for display
  const [defaultEmbeddingLabel, setDefaultEmbeddingLabel] = useState('User Settings');
  // Store user's default LLM for display
  const [defaultLLMLabel, setDefaultLLMLabel] = useState('User Settings');

  const applyGlobalExtraction = (val: string) => {
    setGlobalExtraction(val);
    setFileConfigs(prev => prev.map(cfg => ({ ...cfg, extraction_engine: val })));
  };

  const applyGlobalLLM = (val: string) => {
    setGlobalLLM(val);
    setFileConfigs(prev => prev.map(cfg => {
      if (!val) return { ...cfg, llm_provider: '', llm_model: '' };
      const idx = val.indexOf(':');
      return { ...cfg, llm_provider: val.slice(0, idx), llm_model: val.slice(idx + 1) };
    }));
  };

  const applyGlobalEmbedding = (val: string) => {
    setGlobalEmbedding(val);
    setFileConfigs(prev => prev.map(cfg => {
      if (!val) return { ...cfg, embedding_provider: '', embedding_model: '' };
      const idx = val.indexOf(':');
      return { ...cfg, embedding_provider: val.slice(0, idx), embedding_model: val.slice(idx + 1) };
    }));
  };

  const applyGlobalPymupdf = (val: boolean) => {
    setGlobalAllowPymupdf(val);
    setFileConfigs(prev => prev.map(cfg => ({ ...cfg, allow_pymupdf_fallback: val })));
  };

  const applyGlobalFactTriples = (val: string) => {
    setGlobalFactTriples(val);
    setFileConfigs(prev => prev.map(cfg => ({ ...cfg, fact_triples_enabled: val })));
  };

  useEffect(() => {
    if (open) {
      console.log("UploadConfigModal: Fetching user settings...");
      // Fetch user settings to show current defaults
      userAPI.getAPISettings().then(res => {
        console.log("UploadConfigModal: Settings response:", res);
        if (res.data) {
          const settings = res.data;
          console.log("UploadConfigModal: Settings data:", settings);

          // Update Extraction Options
          setExtractionOptions(prev => {
            const currentEngine = settings.extraction_engine || 'docling';
            // Find pretty name
            const targetOption = baseExtractionOptions.find(o => o.value === currentEngine);
            const prettyName = targetOption ? targetOption.label : currentEngine;

            return prev.map(opt => {
              if (opt.value === '') {
                return { ...opt, label: `Default (${prettyName})` };
              }
              return opt;
            });
          });

          // Set default LLM label from user settings
          if (settings.model) {
            const provider = settings.provider || 'openai';
            setDefaultLLMLabel(`${provider}: ${settings.model}`);
          }

          // Set default embedding label from user settings
          if (settings.embedding_model) {
            const provider = settings.embedding_provider || 'openai';
            setDefaultEmbeddingLabel(`${provider}: ${settings.embedding_model}`);
          }
        }
      }).catch(err => console.error("Failed to fetch settings for dropdown defaults", err));
    }
  }, [open]);

  useEffect(() => {
    if (open && files.length > 0) {
      const initialConfigs = files.map(file => {
        const ext = (file.name || '').toLowerCase().split('.').pop();
        const isMarkdown = ext === 'md' || ext === 'markdown';
        return {
          uid: file.uid,
          name: file.name,
          extraction_engine: isMarkdown ? 'none' : '',
          llm_model: '',
          llm_provider: '',
          embedding_model: '',
          embedding_provider: '',
          enabled: true,
          allow_pymupdf_fallback: false,
          fact_triples_enabled: 'inherit',
          rag_enabled: true,
          pathrag_enabled: true,
        };
      });
      setFileConfigs(initialConfigs);
    }
  }, [open, files]);

  const handleConfigChange = (uid: string, key: string, value: any) => {
    setFileConfigs(prev => prev.map(cfg => {
      if (cfg.uid !== uid) return cfg;
      return { ...cfg, [key]: value };
    }));
  };

  const handleModelChange = (uid: string, val: string) => {
    setFileConfigs(prev => prev.map(cfg => {
      if (cfg.uid !== uid) return cfg;
      if (!val) return { ...cfg, llm_provider: '', llm_model: '' };
      const idx = val.indexOf(':');
      return { ...cfg, llm_provider: val.slice(0, idx), llm_model: val.slice(idx + 1) };
    }));
  };

  const handleEmbeddingChange = (uid: string, val: string) => {
    setFileConfigs(prev => prev.map(cfg => {
      if (cfg.uid !== uid) return cfg;
      if (!val) return { ...cfg, embedding_provider: '', embedding_model: '' };
      const idx = val.indexOf(':');
      return { ...cfg, embedding_provider: val.slice(0, idx), embedding_model: val.slice(idx + 1) };
    }));
  };

  const handleConfirm = () => {
    onConfirm(fileConfigs);
  };

  return (
    <Modal
      isOpen={open}
      onClose={onClose}
      title={"Upload Settings"}
      className="max-w-6xl max-h-[90vh] flex flex-col"
    >
      <div className="flex-1">
        {fileConfigs.length > 1 && (
          <div className="mb-4 p-3 bg-slate-50 dark:bg-slate-800/50 rounded border border-slate-200 dark:border-slate-700">
            <h4 className="text-xs font-semibold text-slate-700 dark:text-slate-300 mb-2 flex items-center gap-1.5">
              <Settings className="w-4 h-4 text-slate-500" /> Apply to all
            </h4>
            <div className="grid grid-cols-4 gap-3">
              <div>
                <select
                  value={globalExtraction === '' ? 'system_default' : globalExtraction}
                  onChange={(e) => applyGlobalExtraction(e.target.value === 'system_default' ? '' : e.target.value)}
                  className="w-full h-9 text-xs p-1.5 rounded border border-slate-200 dark:border-slate-600 bg-white dark:bg-slate-800"
                >
                  <option value="placeholder" disabled>Select Extract for all...</option>
                  {extractionOptions.map(opt => <option key={opt.value} value={opt.value === '' ? 'system_default' : opt.value}>{opt.label}</option>)}
                </select>
              </div>
              <div>
                <select
                  value={globalFactTriples === 'placeholder' ? 'placeholder' : globalFactTriples}
                  onChange={(e) => applyGlobalFactTriples(e.target.value)}
                  className="w-full h-9 text-xs p-1.5 rounded border border-slate-200 dark:border-slate-600 bg-white dark:bg-slate-800"
                >
                  <option value="placeholder" disabled>Fact-Triples...</option>
                  <option value="inherit">Inheriting (Standard)</option>
                  <option value="on">Always on</option>
                  <option value="off">Always off</option>
                </select>
              </div>
              <div>
                <HierarchicalModelSelector
                  value={globalLLM}
                  onChange={applyGlobalLLM}
                  defaultOption={{ label: `Default (${defaultLLMLabel})`, value: '' }}
                  className="w-full min-w-[160px]"
                  rememberSelection={false}
                />
              </div>
              <div>
                <HierarchicalModelSelector
                  value={globalEmbedding}
                  onChange={applyGlobalEmbedding}
                  modelType="embedding"
                  defaultOption={{ label: `Default (${defaultEmbeddingLabel})`, value: '' }}
                  className="w-full min-w-[160px]"
                  rememberSelection={false}
                />
              </div>
            </div>
            <div className="mt-3 flex items-center gap-2">
              <input
                type="checkbox"
                id="global-pymupdf-fallback"
                checked={globalAllowPymupdf}
                onChange={(e) => applyGlobalPymupdf(e.target.checked)}
                className="w-4 h-4 text-blue-600 bg-gray-100 border-gray-300 rounded focus:ring-accent-500/20 focus:border-accent-500"
              />
              <label htmlFor="global-pymupdf-fallback" className="text-xs text-slate-600 dark:text-slate-400 cursor-pointer">
                Allow fallback for PyMuPDF (fast for native PDFs but may fail in scanned PDFs with bad built-in OCR)
              </label>
            </div>
          </div>
        )}
        <table className="w-full text-sm text-left border-collapse">
          <thead className="bg-slate-50 dark:bg-slate-700/50 text-slate-500 uppercase text-xs">
            <tr>
              <th className="p-3">Active</th>
              <th className="p-3">File</th>
              <th className="p-3">Extraction</th>
              <th className="p-3 text-center" title="Generate embeddings for vector search (RAG)">RAG</th>
              <th className="p-3 text-center" title="Extract entities and relationships to the knowledge graph (PathRAG)">PathRAG</th>
              <th className="p-3 text-center" title="Allow use of PyMuPDF if failed in main OCR extraction">Fallback PyMuPDF</th>
              <th className="p-3 text-center" title="Extracting atomic facts (Fact-Triples)">Fact-Triples</th>
              <th className="p-3">Model LLM</th>
              <th className="p-3">Embedding</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-700">
            {fileConfigs.map(cfg => (
              <tr key={cfg.uid}>
                <td className="p-3 text-center">
                  <input
                    type="checkbox"
                    checked={cfg.enabled}
                    onChange={(e) => handleConfigChange(cfg.uid, 'enabled', e.target.checked)}
                    className="w-4 h-4 text-blue-600 bg-gray-100 border-gray-300 rounded focus:ring-accent-500/20 focus:border-accent-500"
                  />
                </td>
                <td className="p-3 font-medium text-slate-800 dark:text-slate-200 truncate max-w-[200px]" title={cfg.name}>
                  {cfg.name}
                </td>
                <td className="p-3">
                  <select
                    value={cfg.extraction_engine}
                    onChange={(e) => handleConfigChange(cfg.uid, 'extraction_engine', e.target.value)}
                    disabled={!cfg.enabled}
                    className="w-full h-9 text-xs p-1.5 rounded border border-slate-200 dark:border-slate-600 bg-white dark:bg-slate-800 disabled:opacity-50"
                  >
                    {extractionOptions.map(opt => <option key={opt.value} value={opt.value}>{opt.label}</option>)}
                  </select>
                </td>
                <td className="p-3 text-center">
                  <input
                    type="checkbox"
                    checked={cfg.rag_enabled}
                    onChange={(e) => handleConfigChange(cfg.uid, 'rag_enabled', e.target.checked)}
                    disabled={!cfg.enabled || cfg.pathrag_enabled}
                    className="w-4 h-4 text-blue-600 bg-gray-100 border-gray-300 rounded focus:ring-accent-500/20 focus:border-accent-500 disabled:opacity-50 cursor-pointer"
                    title={cfg.pathrag_enabled ? 'RAG is mandatory when PathRAG is active' : 'Generate embeddings for vector search'}
                  />
                </td>
                <td className="p-3 text-center">
                  <input
                    type="checkbox"
                    checked={cfg.pathrag_enabled}
                    onChange={(e) => {
                      const checked = e.target.checked;
                      setFileConfigs(prev => prev.map(c => {
                        if (c.uid !== cfg.uid) return c;
                        return { ...c, pathrag_enabled: checked, ...(checked ? { rag_enabled: true } : {}) };
                      }));
                    }}
                    disabled={!cfg.enabled}
                    className="w-4 h-4 text-teal-600 bg-gray-100 border-gray-300 rounded focus:ring-teal-500 disabled:opacity-50 cursor-pointer"
                    title="Extract entities and relationships to the Knowledge Graph"
                  />
                </td>
                <td className="p-3 text-center">
                  <input
                    type="checkbox"
                    checked={cfg.allow_pymupdf_fallback}
                    onChange={(e) => handleConfigChange(cfg.uid, 'allow_pymupdf_fallback', e.target.checked)}
                    disabled={!cfg.enabled || cfg.extraction_engine === 'none'}
                    className="w-4 h-4 text-blue-600 bg-gray-100 border-gray-300 rounded focus:ring-accent-500/20 focus:border-accent-500 disabled:opacity-50 cursor-pointer"
                    title="Allow use of PyMuPDF if failed in main OCR extraction"
                  />
                </td>
                <td className="p-3 text-center">
                  <select
                    value={cfg.fact_triples_enabled}
                    onChange={(e) => handleConfigChange(cfg.uid, 'fact_triples_enabled', e.target.value)}
                    disabled={!cfg.enabled}
                    className="w-full h-9 text-xs p-1.5 rounded border border-slate-200 dark:border-slate-600 bg-white dark:bg-slate-800"
                  >
                    <option value="inherit">Inherit</option>
                    <option value="on">On</option>
                    <option value="off">Off</option>
                  </select>
                </td>
                <td className="p-3">
                  <HierarchicalModelSelector
                    value={cfg.llm_provider && cfg.llm_model ? `${cfg.llm_provider}:${cfg.llm_model}` : ''}
                    onChange={(val) => handleModelChange(cfg.uid, val)}
                    defaultOption={{ label: `Default (${defaultLLMLabel})`, value: '' }}
                    className="w-full min-w-[140px]"
                    rememberSelection={false}
                  />
                </td>
                <td className="p-3">
                  <HierarchicalModelSelector
                    value={cfg.embedding_provider && cfg.embedding_model ? `${cfg.embedding_provider}:${cfg.embedding_model}` : ''}
                    onChange={(val) => handleEmbeddingChange(cfg.uid, val)}
                    modelType="embedding"
                    defaultOption={{ label: `Default (${defaultEmbeddingLabel})`, value: '' }}
                    className="w-full min-w-[140px]"
                    rememberSelection={false}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex justify-end gap-3 mt-6">
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button onClick={handleConfirm}>Start Upload</Button>
      </div>
    </Modal>
  );
};

export default UploadConfigModal;
