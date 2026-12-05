from pydantic import BaseModel, Field


class BenchmarkRunRequest(BaseModel):
    dataset_name: str = "scifact"
    split: str = Field(default="test", pattern="^(train|test|dev)$")
    namespace: str | None = None
    top_k: int = Field(default=100, ge=1, le=1000)
    k_values: str = Field(default="1,3,5,10,20,50,100")
    reset_namespace: bool = True
    max_corpus: int | None = Field(default=None, ge=1)
    max_queries: int | None = Field(default=None, ge=1)
    embedding_model: str | None = None
    extraction_model: str | None = None
    openai_base_url: str | None = None
    baseline_report_name: str | None = None


class BenchmarkSuiteRunRequest(BaseModel):
    dataset_name: str = "scifact"
    split: str = Field(default="test", pattern="^(train|test|dev)$")
    systems: list[str] = Field(default_factory=lambda: ["pathrag_current"])
    namespace_prefix: str = "suite_eval"
    top_k: int = Field(default=100, ge=1, le=1000)
    k_values: str = Field(default="1,3,5,10,20,50,100")
    reset_namespace: bool = True
    max_corpus: int | None = Field(default=None, ge=1)
    max_queries: int | None = Field(default=None, ge=1)
    embedding_model: str | None = None
    extraction_model: str | None = None
    openai_base_url: str | None = None
    strict_fairness: bool = True


class BenchmarkEstimateRequest(BaseModel):
    dataset_name: str = "scifact"
    split: str = Field(default="test", pattern="^(train|test|dev)$")
    systems: list[str] = Field(default_factory=lambda: ["pathrag_current"])
    max_corpus: int | None = Field(default=None, ge=1)
    max_queries: int | None = Field(default=None, ge=1)
    embedding_model: str | None = None
    extraction_model: str | None = None
    embedding_price_per_1m: float = Field(default=0.02, ge=0)
    extraction_price_per_1m: float = Field(default=0.15, ge=0)
    include_extraction_estimate: bool = False


class BenchmarkRagasRunRequest(BaseModel):
    dataset_name: str = "scifact"
    split: str = Field(default="test", pattern="^(train|test|dev)$")
    max_queries: int = Field(default=50, ge=1, le=1000)
    top_k: int = Field(default=5, ge=1, le=50)
    llm_model: str | None = None
    embedding_model: str | None = None
    metrics: str = "faithfulness,answer_relevancy,context_precision,context_recall"
    judge_temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    openai_base_url: str | None = None
