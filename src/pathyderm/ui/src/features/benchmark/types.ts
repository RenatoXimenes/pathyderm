export type BenchmarkReportSummary = {
  name: string;
  timestamp_utc: string;
  namespace: string;
  dataset_name?: string;
  split: string;
  embedding_model: string;
  top_k: number;
  max_corpus?: number | null;
  max_queries?: number | null;
  qrels_queries?: number | null;
  ndcg_at_10?: number;
  recall_at_10?: number;
  map_at_10?: number;
  mrr_at_10?: number;
};

export type BenchmarkDataset = {
  name: string;
  path: string;
  source: string;
  valid: boolean;
};

export type PublicSource = {
  id: string;
  name: string;
  type: string;
  url: string;
  notes: string;
};

export type BenchmarkAdapter = {
  id: string;
  name: string;
  kind: string;
  enabled: boolean;
  adapter_mode?: string;
  fairness_tier?: string;
  notes?: string;
  repo_path?: string;
  repo_exists?: boolean | null;
};

export type RefBenchmark = {
  id: string;
  name: string;
  ndcg10?: number;
  recall10?: number;
  map10?: number;
  mrr10?: number;
  source: string;
  url?: string;
};

export type RagasReportSummary = {
  name: string;
  timestamp_utc?: string;
  dataset_name?: string;
  split?: string;
  status?: string;
  llm_model?: string;
  embedding_model?: string;
  queries_evaluated?: number;
  faithfulness?: number;
  answer_relevancy?: number;
  context_precision?: number;
  context_recall?: number;
};
