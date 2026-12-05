import React, { useState, useEffect, useRef } from 'react';
import { Button, Modal } from '../components/UI/UI';
import Layout from '../components/Layout';
import GraphFast, { PhysicsConfig } from '../components/knowledge-graph/GraphFast';
import QueryForm from '../components/knowledge-graph/QueryForm';
import { folderAPI, knowledgeGraphAPI } from '../services/api';
import { Network, Folder, Check, Zap, Merge, Settings, ArrowLeftRight, Loader2, Info, Lightbulb } from 'lucide-react';
import { toast, Toaster } from 'sonner';
import { HierarchicalModelSelector } from '../components/common/HierarchicalModelSelector';

interface FolderItem {
  id: string;
  name: string;
}

const DEFAULT_PHYSICS: PhysicsConfig = {
  repulsion: 120,
  linkDistance: 30,
  centerGravity: 0.1,
  particles: false,
  textScale: 1.0,
  bgColor: '',
};

const KnowledgeGraphFastPage: React.FC = () => {
  const [graphData, setGraphData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [querying, setQuerying] = useState(false);
  const [folders, setFolders] = useState<FolderItem[]>([]);
  const [isSearchResult, setIsSearchResult] = useState(false);
  const [selectedFolderId, setSelectedFolderId] = useState<string | null>(() => {
    return localStorage.getItem('pathrag_last_upload_folder_id') || null;
  });
  const [folderDialogOpen, setFolderDialogOpen] = useState(false);

  // Settings state
  const [showSettingsModal, setShowSettingsModal] = useState(false);
  const [physicsConfig, setPhysicsConfig] = useState<PhysicsConfig>(() => {
    const saved = localStorage.getItem('pathrag_graph_physics_settings');
    return saved ? JSON.parse(saved) : DEFAULT_PHYSICS;
  });

  useEffect(() => {
    localStorage.setItem('pathrag_graph_physics_settings', JSON.stringify(physicsConfig));
  }, [physicsConfig]);

  // Deduplication state
  const [showDedupModal, setShowDedupModal] = useState(false);
  const [dedupThreshold, setDedupThreshold] = useState(0.9);
  const [dedupMode, setDedupMode] = useState('hybrid');
  const [dedupLlm, setDedupLlm] = useState('');
  const [analyzingDedup, setAnalyzingDedup] = useState(false);
  const [dedupProposals, setDedupProposals] = useState<any[]>([]);
  const [selectedProposals, setSelectedProposals] = useState<string[]>([]);
  const [applyingDedup, setApplyingDedup] = useState(false);
  const [showSimTooltip, setShowSimTooltip] = useState(false);

  useEffect(() => {
    folderAPI.getFolders().then(res => {
      const fetchedFolders = res.data.folders || [];
      setFolders(fetchedFolders);
      
      if (fetchedFolders.length > 0) {
        const savedId = localStorage.getItem('pathrag_last_upload_folder_id');
        const exists = fetchedFolders.some((f: FolderItem) => String(f.id) === savedId);
        
        if (exists) {
          setSelectedFolderId(savedId);
        } else {
          // Default to the last available folder if the saved one doesn't exist
          setSelectedFolderId(String(fetchedFolders[fetchedFolders.length - 1].id));
        }
      } else {
        setSelectedFolderId(null);
      }
    }).catch(console.error);
  }, []);

  useEffect(() => {
    fetchGraph();
  }, [selectedFolderId]);

  // Listen for navbar custom event (mobile)
  useEffect(() => {
    const handleOpenFolder = () => setFolderDialogOpen(true);
    window.addEventListener('kg-open-folder', handleOpenFolder);
    return () => window.removeEventListener('kg-open-folder', handleOpenFolder);
  }, []);

  const currentFetchIdRef = useRef<number>(0);

  const fetchGraph = async () => {
    const fetchId = ++currentFetchIdRef.current;
    
    const startFetch = performance.now();
    console.log(`[PERF_LOG] fetchGraph started for folder: ${selectedFolderId} (ID: ${fetchId})`);
    setLoading(true);
    setIsSearchResult(false);
    try {
      const response = await knowledgeGraphAPI.getGraph(selectedFolderId);
      const afterFetch = performance.now();
      
      // If a newer fetch was started, discard this result to prevent double-renders
      if (fetchId !== currentFetchIdRef.current) {
         console.log(`[PERF_LOG] Discarding stale fetch ${fetchId} in favor of ${currentFetchIdRef.current}`);
         return;
      }
      
      const rawJsonString = JSON.stringify(response.data);
      const sizeMB = (rawJsonString.length / 1024 / 1024).toFixed(3);
      
      console.log(`[PERF_LOG] fetchGraph API Network response took ${(afterFetch - startFetch).toFixed(2)} ms. Payload Size: ${sizeMB} MB. Nodes: ${response.data.nodes?.length}, Edges: ${response.data.edges?.length}`);
      setGraphData(response.data);
    } catch (error) {
      console.error(error);
    } finally {
      if (fetchId === currentFetchIdRef.current) {
        const afterSetData = performance.now();
        console.log(`[PERF_LOG] fetchGraph finished (React State Updated). Total time: ${(afterSetData - startFetch).toFixed(2)} ms`);
        setLoading(false);
      }
    }
  };

  const handleQuerySubmit = async (query: string) => {
    if (!query.trim() || querying) return;
    setQuerying(true);
    setIsSearchResult(true);
    try {
      const response = await knowledgeGraphAPI.queryGraph(query, selectedFolderId);
      setGraphData(response.data);
    } catch (error) {
      console.error(error);
      alert("Query error");
    } finally {
      setQuerying(false);
    }
  };

  const handleFolderChange = (folderId: string | null) => {
    setSelectedFolderId(folderId);
    setFolderDialogOpen(false);
  };

  const selectedFolderName = folders.find(f => String(f.id) === String(selectedFolderId))?.name || (folders.length > 0 ? 'Selecting...' : 'No Project');

  const handleAnalyzeDedup = async () => {
    setAnalyzingDedup(true);
    setDedupProposals([]);
    setSelectedProposals([]);
    try {
      const response = await knowledgeGraphAPI.analyzeDeduplication(dedupThreshold, dedupMode, dedupLlm, selectedFolderId);
      setDedupProposals(response.data.proposals || []);
      // Auto-select all by default
      setSelectedProposals((response.data.proposals || []).map((p: any) => `${p.source}|${p.target}`));
      toast.success(`${(response.data.proposals || []).length} merge proposals found.`);
    } catch (error: any) {
      console.error(error);
      toast.error(error.response?.data?.detail || "Could not analyze duplicates");
    } finally {
      setAnalyzingDedup(false);
    }
  };

  const handleApplyDedup = async () => {
    if (selectedProposals.length === 0) return;
    setApplyingDedup(true);
    try {
      const mergesToApply = dedupProposals.filter(p => selectedProposals.includes(`${p.source}|${p.target}`));
      const response = await knowledgeGraphAPI.applyDeduplication(mergesToApply, selectedFolderId);
      toast.success(`${response.data.merged_count} merges applied.`);
      setShowDedupModal(false);
      fetchGraph(); // Reload graph
    } catch (error: any) {
      console.error(error);
      toast.error(error.response?.data?.detail || "Could not apply merges");
    } finally {
      setApplyingDedup(false);
    }
  };

  return (
    <Layout>
      <div className="flex flex-col h-full gap-0 md:gap-4 md:p-4 md:max-w-[1600px] md:mx-auto">
        {/* Controls bar - desktop: full row, mobile: just query (folder in navbar) */}
        <div className="flex flex-col md:flex-row gap-2 md:gap-4 items-center bg-white dark:bg-slate-800 p-3 md:p-4 md:rounded-xl md:border md:border-slate-200 md:dark:border-slate-700 md:shadow-sm shrink-0">
          {/* Folder selector - desktop only */}
          <div className="hidden md:block w-72 shrink-0">
            <select
              className="w-full h-[42px] px-3 rounded-lg border border-slate-200 dark:border-slate-600 bg-slate-50 dark:bg-slate-900 text-sm focus:ring-2 focus:ring-accent-500/20 focus:border-accent-500 outline-none"
              value={selectedFolderId || ''}
              onChange={(e) => setSelectedFolderId(e.target.value || null)}
            >
              {folders.length === 0 && <option value="">No Project</option>}
              {folders.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}
            </select>
          </div>

          {/* Mobile: show selected folder label */}
          <div className="md:hidden w-full flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400 px-1">
            <Folder className="w-3.5 h-3.5" />
            <span className="truncate">{selectedFolderName}</span>
          </div>

          <div className="flex-grow w-full">
            <QueryForm onSubmit={handleQuerySubmit} isLoading={querying} />
          </div>

          {/* Deduplication Button */}
          <div className="hidden md:flex shrink-0 gap-2">
            <button
              onClick={() => setShowSettingsModal(true)}
              className="flex items-center justify-center w-[42px] h-[42px] bg-white border border-slate-200 text-slate-500 hover:text-slate-800 hover:bg-slate-50 dark:bg-slate-800 dark:border-slate-600 dark:text-slate-400 dark:hover:text-slate-200 dark:hover:bg-slate-700 rounded-lg shadow-sm transition-all"
              title="Physics and Rendering Settings"
            >
              <Settings className="w-5 h-5" />
            </button>

            <button
              type="button"
              onClick={() => {
                setDedupProposals([]);
                setSelectedProposals([]);
                setShowDedupModal(true);
              }}
              title="Merge Repeated Nodes (Deduplication)"
              className="flex items-center gap-2 h-[42px] px-5 bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 dark:bg-slate-800 dark:border-slate-600 dark:text-slate-200 dark:hover:bg-slate-700 text-sm font-medium rounded-lg shadow-sm transition-all shrink-0"
            >
              <Merge className="w-4 h-4" />
              Merge
            </button>
          </div>
        </div>

        {/* Graph area - full width on mobile, no borders */}
        <div className="flex-grow md:rounded-xl overflow-hidden flex flex-col min-h-0 relative"
             style={{ 
                 background: physicsConfig?.bgColor || '#18181b',
             }}
        >
          {loading ? (
            <div className="h-full flex-grow flex flex-col items-center justify-center gap-3 relative z-10">
              <div className="w-6 h-6 border-2 border-white/15 border-t-white/70 rounded-full animate-spin" />
              <span className="text-xs text-white/50">Loading graph…</span>
            </div>
          ) : !graphData || graphData.nodes.length === 0 ? (
            <div className="h-full flex-grow flex flex-col items-center justify-center text-slate-400 relative z-10">
              <Network className="w-16 h-16 mb-4 opacity-30 text-white" />
              <p className="text-slate-300">No data found for this context.</p>
              <Button variant="secondary" onClick={fetchGraph} className="mt-4 bg-slate-800 text-slate-200 border-slate-700 hover:bg-slate-700">Reload</Button>
            </div>
          ) : (
            <GraphFast data={graphData} folderId={selectedFolderId} onRefresh={fetchGraph} physicsConfig={physicsConfig} isSearchResult={isSearchResult} />
          )}
        </div>
      </div>

      {/* Mobile Folder Selection Dialog */}
      {folderDialogOpen && (
        <div className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-900/30 md:hidden" onClick={() => setFolderDialogOpen(false)}>
          <div className="bg-white dark:bg-slate-800 rounded-2xl shadow-2xl border border-slate-200 dark:border-slate-700 w-[90%] max-w-sm mx-auto" onClick={e => e.stopPropagation()}>
            <div className="px-4 py-3 border-b border-slate-100 dark:border-slate-700 flex items-center justify-between">
              <span className="text-sm font-semibold text-slate-700 dark:text-slate-200">Select Project</span>
              <button onClick={() => setFolderDialogOpen(false)} className="p-1 text-slate-400 hover:text-slate-600 dark:hover:text-slate-300">✕</button>
            </div>
            <div className="max-h-[60vh] overflow-y-auto py-1">
              {folders.length === 0 && (
                <div className="px-4 py-3 text-sm text-slate-500 text-center">No project found</div>
              )}
              {folders.map(f => (
                <button
                  key={f.id}
                  onClick={() => handleFolderChange(String(f.id))}
                  className={`w-full flex items-center gap-3 px-4 py-3 text-sm hover:bg-slate-50 dark:hover:bg-slate-700/50 transition-colors ${String(selectedFolderId) === String(f.id) ? 'bg-blue-50/50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400' : 'text-slate-700 dark:text-slate-300'}`}
                >
                  <div className={`p-1.5 rounded ${String(selectedFolderId) === String(f.id) ? 'bg-blue-100 dark:bg-blue-900/50' : 'bg-slate-100 dark:bg-slate-700'}`}>
                    <Folder className="w-4 h-4" />
                  </div>
                  <span className="flex-1 text-left font-medium truncate">{f.name}</span>
                  {String(selectedFolderId) === String(f.id) && <Check className="w-4 h-4" />}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
      {/* Deduplication Modal */}
      <Modal
        isOpen={showDedupModal}
        onClose={() => setShowDedupModal(false)}
        title="Consolidate Nodes (Deduplication)"
        className="max-w-4xl max-h-[90vh] flex flex-col"
        contentClassName="overflow-visible flex-1 p-6"
      >
        <div className="space-y-4">
          <p className="text-sm text-slate-600 dark:text-slate-400">
            Analyze and unify nodes representing the same entity (e.g. "Company X" and "Company X S.A.") to improve graph cohesion.
          </p>

          <div className="flex flex-col md:flex-row gap-4 bg-slate-50 dark:bg-slate-800/50 p-4 rounded-lg border border-slate-200 dark:border-slate-700 relative z-10">
            <div className="flex-1">
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">Analysis Mode</label>
              <select
                value={dedupMode}
                onChange={(e) => setDedupMode(e.target.value)}
                className="w-full p-2 text-sm rounded border border-slate-200 dark:border-slate-600 bg-white dark:bg-slate-900"
              >
                <option value="deterministic">Quick (Text Rules and Standardization)</option>
                <option value="ai">Precise (Artificial Intelligence / Context)</option>
                <option value="hybrid">Hybrid (Both)</option>
              </select>
            </div>
            {dedupMode !== 'deterministic' && (
              <div className="flex-1">
                <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">AI model (verification)</label>
                <HierarchicalModelSelector
                  value={dedupLlm}
                  onChange={setDedupLlm}
                  defaultOption={{ label: 'Settings Default', value: '' }}
                  className="w-full h-[38px]"
                />
              </div>
            )}
            <div className="flex-1 relative">
              <label className="flex items-center gap-1.5 text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1 group">
                Minimum Similarity (0.1 - 1.0)
                <span className="inline-flex items-center justify-center w-4 h-4 rounded-full bg-slate-200 dark:bg-slate-700 text-[10px] text-slate-500 dark:text-slate-400 cursor-help font-semibold">i</span>

                {/* CSS Tooltip on Hover */}
                <div className="absolute z-50 left-0 top-6 hidden group-hover:block w-[280px] p-3 text-xs bg-slate-800 text-slate-100 rounded-lg shadow-xl border border-slate-700 pointer-events-none">
                  <p className="font-semibold mb-1">How does it work?</p>
                  <p>Defines how similar two knots need to be to be suggested for merger.</p>
                  <ul className="list-disc pl-4 mt-1 space-y-1">
                    <li><strong>AI / Hybrid:</strong> It evaluates the semantic context using Cosine Similarity between vectors.</li>
                    <li><strong>Quick:</strong> Evaluates the similarity of the node name in the form of text (Jaro-Winkler and Levenshtein).</li>
                  </ul>
                </div>
              </label>
              <input
                type="number"
                min="0.1"
                max="1.0"
                step="0.05"
                value={dedupThreshold}
                onChange={(e) => setDedupThreshold(parseFloat(e.target.value))}
                className="w-full p-2 text-sm rounded border border-slate-200 dark:border-slate-600 bg-white dark:bg-slate-900"
              />
            </div>
            <div className="flex items-end">
              <Button onClick={handleAnalyzeDedup} loading={analyzingDedup} disabled={analyzingDedup}>
                <Zap className="w-4 h-4 mr-2" />
                Analyze
              </Button>
            </div>
          </div>

          {analyzingDedup && (
            <div className="flex flex-col items-center justify-center py-12 text-slate-500 space-y-4">
              <Loader2 className="w-10 h-10 animate-spin text-blue-500" />
              <p className="font-medium text-slate-700 dark:text-slate-300">Analyzing graph and searching for similar nodes...</p>
              <p className="text-xs text-center max-w-sm">
                This can take a few seconds to several minutes, depending on the size of the graph and the chosen AI mode.
              </p>
            </div>
          )}

          {!analyzingDedup && dedupProposals.length > 0 && (
            <div className="border border-slate-200 dark:border-slate-700 rounded-lg overflow-hidden">
              <div className="max-h-[50vh] overflow-y-auto">
                <table className="w-full text-sm text-left">
                  <thead className="bg-slate-50 dark:bg-slate-800 sticky top-0">
                    <tr>
                      <th className="p-3 w-12">
                        <input
                          type="checkbox"
                          checked={selectedProposals.length === dedupProposals.length}
                          onChange={(e) => {
                            if (e.target.checked) setSelectedProposals(dedupProposals.map(p => `${p.source}|${p.target}`));
                            else setSelectedProposals([]);
                          }}
                        />
                      </th>
                      <th className="p-3">Keep</th>
                      <th className="p-3">Merge with</th>
                      <th className="p-3">Reason</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-700">
                    {dedupProposals.map((p, idx) => {
                      const id = `${p.source}|${p.target}`;
                      const handleSwapProposal = (idx: number) => {
                        setDedupProposals(prev => {
                          const newProposals = [...prev];
                          const p = newProposals[idx];
                          const oldId = `${p.source}|${p.target}`;
                          const newId = `${p.target}|${p.source}`;

                          newProposals[idx] = {
                            ...p,
                            source: p.target,
                            target: p.source,
                          };

                          setSelectedProposals(sel => {
                            if (sel.includes(oldId)) {
                              return [...sel.filter(x => x !== oldId), newId];
                            }
                            return sel;
                          });

                          return newProposals;
                        });
                      };

                      return (
                        <tr key={idx} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                          <td className="p-3">
                            <input
                              type="checkbox"
                              checked={selectedProposals.includes(id)}
                              onChange={(e) => {
                                if (e.target.checked) setSelectedProposals([...selectedProposals, id]);
                                else setSelectedProposals(selectedProposals.filter(x => x !== id));
                              }}
                            />
                          </td>
                          <td className="p-3">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold text-blue-600 dark:text-blue-400">{p.target}</span>
                              <button
                                onClick={() => handleSwapProposal(idx)}
                                className="p-1 text-slate-400 hover:text-blue-500 bg-slate-100 hover:bg-blue-50 dark:bg-slate-800 dark:hover:bg-slate-700 rounded transition-colors"
                                title="Invert (Keep the other node)"
                              >
                                <ArrowLeftRight className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </td>
                          <td className="p-3 font-medium text-slate-700 dark:text-slate-300">{p.source}</td>
                          <td className="p-3 text-xs text-slate-500">{p.reason}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <div className="p-4 bg-slate-50 dark:bg-slate-800 border-t border-slate-200 dark:border-slate-700 flex justify-between items-center">
                <span className="text-sm text-slate-600 dark:text-slate-400">
                  {selectedProposals.length} de {dedupProposals.length} propostas selecionadas
                </span>
                <Button onClick={handleApplyDedup} disabled={selectedProposals.length === 0} loading={applyingDedup}>
                  Apply Mergers
                </Button>
              </div>
            </div>
          )}
        </div>
      </Modal>

      {/* Settings Modal */}
      <Modal
        isOpen={showSettingsModal}
        onClose={() => setShowSettingsModal(false)}
        title="Physics and Rendering"
        className="max-w-md"
      >
        <div className="space-y-6">
          <div>
            <label className="flex justify-between items-center text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              <span>Repulsion Force</span>
              <span className="text-slate-500">{physicsConfig.repulsion}</span>
            </label>
            <input
              type="range"
              min="0" max="500" step="1"
              value={physicsConfig.repulsion}
              onChange={(e) => setPhysicsConfig({ ...physicsConfig, repulsion: parseInt(e.target.value) })}
              className="w-full"
            />
            <p className="text-xs text-slate-500 mt-1">How strongly nodes repel each other (0 = no repulsion).</p>
          </div>

          <div>
            <label className="flex justify-between items-center text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              <span>Connection Distance</span>
              <span className="text-slate-500">{physicsConfig.linkDistance}</span>
            </label>
            <input
              type="range"
              min="1" max="400" step="1"
              value={physicsConfig.linkDistance}
              onChange={(e) => setPhysicsConfig({ ...physicsConfig, linkDistance: parseInt(e.target.value) })}
              className="w-full"
            />
            <p className="text-xs text-slate-500 mt-1">Ideal length of lines connecting entities.</p>
          </div>

          <div>
            <label className="flex justify-between items-center text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              <span>Central Gravity</span>
              <span className="text-slate-500">{physicsConfig.centerGravity.toFixed(2)}x</span>
            </label>
            <input
              type="range"
              min="0" max="2" step="0.05"
              value={physicsConfig.centerGravity}
              onChange={(e) => setPhysicsConfig({ ...physicsConfig, centerGravity: parseFloat(e.target.value) })}
              className="w-full"
            />
            <p className="text-xs text-slate-500 mt-1">How fast loose knots are sucked into the center of the screen.</p>
          </div>

          <div>
            <label className="flex justify-between items-center text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              <span>Text Scale</span>
              <span className="text-slate-500">{physicsConfig.textScale.toFixed(1)}x</span>
            </label>
            <input
              type="range"
              min="0.5" max="2.0" step="0.1"
              value={physicsConfig.textScale}
              onChange={(e) => setPhysicsConfig({ ...physicsConfig, textScale: parseFloat(e.target.value) })}
              className="w-full"
            />
            <p className="text-xs text-slate-500 mt-1">Increases or decreases the base size of labels.</p>
          </div>

          <div className="flex items-center justify-between p-3 bg-slate-50 dark:bg-slate-800/50 rounded-lg border border-slate-200 dark:border-slate-700">
            <div>
              <p className="text-sm font-medium text-slate-700 dark:text-slate-300">Flow Particles</p>
              <p className="text-xs text-slate-500">It shows the direction of relations actively flowing.</p>
            </div>
            <label className="relative inline-flex items-center cursor-pointer">
              <input
                type="checkbox"
                className="sr-only peer"
                checked={physicsConfig.particles}
                onChange={(e) => setPhysicsConfig({ ...physicsConfig, particles: e.target.checked })}
              />
              <div className="w-11 h-6 bg-slate-200 peer-focus:outline-none rounded-full peer dark:bg-slate-700 peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all dark:border-slate-600 peer-checked:bg-blue-600"></div>
            </label>
          </div>

          <div className="flex items-center justify-between p-3 bg-slate-50 dark:bg-slate-800/50 rounded-lg border border-slate-200 dark:border-slate-700">
            <div>
              <p className="text-sm font-medium text-slate-700 dark:text-slate-300">Background Color</p>
              <p className="text-xs text-slate-500">Change the background color of the graph canvas.</p>
            </div>
            <div className="flex flex-col items-end gap-2">
              <div className="flex items-center gap-3">
                {physicsConfig.bgColor && (
                  <button
                    type="button"
                    onClick={() => setPhysicsConfig({ ...physicsConfig, bgColor: '' })}
                    className="text-[11px] font-semibold text-slate-500 hover:text-red-500 hover:underline"
                  >
                    Clear
                  </button>
                )}
                <input
                  type="color"
                  value={physicsConfig.bgColor || '#0f172a'}
                  onChange={(e) => setPhysicsConfig({ ...physicsConfig, bgColor: e.target.value })}
                  className="w-9 h-9 rounded shadow-sm shrink-0 cursor-pointer border border-slate-200 dark:border-slate-600 p-0.5 bg-white dark:bg-slate-800"
                  title="Choose custom color"
                />
              </div>
              <div className="flex gap-2 mr-0.5">
                <button 
                  type="button" 
                  onClick={() => setPhysicsConfig({ ...physicsConfig, bgColor: '#2f3237' })} 
                  className="w-5 h-5 rounded-full border border-slate-200 dark:border-slate-500 cursor-pointer shadow-sm transition-transform" 
                  style={{ backgroundColor: '#2f3237' }} 
                  title="Dark Lead" 
                />
                <button 
                  type="button" 
                  onClick={() => setPhysicsConfig({ ...physicsConfig, bgColor: '#0f172a' })} 
                  className="w-5 h-5 rounded-full border border-slate-200 dark:border-slate-500 cursor-pointer shadow-sm transition-transform" 
                  style={{ backgroundColor: '#0f172a' }} 
                  title="Stellar Blue" 
                />
              </div>
            </div>
          </div>
          
          <div className="pt-2 flex justify-end">
            <Button variant="secondary" onClick={() => setPhysicsConfig(DEFAULT_PHYSICS)}>
              Restore Patterns
            </Button>
          </div>
        </div>
      </Modal>

    </Layout>
  );
};

export default KnowledgeGraphFastPage;
