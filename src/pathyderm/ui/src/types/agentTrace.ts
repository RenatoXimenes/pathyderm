export interface IAgentTraceStep {
  id: string;
  type: 'reasoning' | 'tool_call' | 'tool_output' | 'error' | 'final_answer' | 'llm_call' | 'token' | 'meta';
  tool_name?: string;
  inputs?: Record<string, any>;
  output?: string;
  thoughts?: string;
  meta?: Record<string, any>;
  duration_ms?: number;
  tokens_prompt?: number;
  tokens_completion?: number;
  status?: string;
}

export interface IAgentTraceLog {
  thread_uuid: string;
  model: string;
  input_question: string;
  steps: IAgentTraceStep[];
  final_answer: string;
  total_duration_ms?: number;
}

export interface IAgentTraceResponse {
  id: number;
  thread_uuid: string;
  user_id?: number | null;
  model?: string | null;
  input_question?: string | null;
  final_answer?: string | null;
  execution_trace: IAgentTraceStep[];
  total_duration_ms?: number | null;
  created_at: string;
}
