export const formatMetric = (v?: number) => (typeof v === 'number' ? v.toFixed(4) : '-');

export const METRIC_TIPS = {
  ndcg10: 'NDCG@10: measures ranking quality at the top (considers position and relevance). Closer to 1.0 is better.',
  recall10: 'Recall@10: share of relevant documents retrieved in the top 10. Higher means better coverage.',
  map10: 'MAP@10: mean of cumulative precision at relevant positions up to the top 10. Higher is better.',
  mrr10: 'MRR@10: measures how early the first relevant document appears in the top 10. Higher is better.',
};
