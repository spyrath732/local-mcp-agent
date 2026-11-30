from datasets import Dataset
from ragas import evaluate
from ragas.llms import LangchainLLMWrapper
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.metrics import Faithfulness, AnswerRelevancy
from langchain_ollama import ChatOllama, OllamaEmbeddings


def extract_tool_contexts(messages: list) -> list[str]:
    """Pull exact outputs from ToolMessages (DuckDB MCP or Databricks Genie)."""
    contexts: list[str] = []
    for m in messages:
        if getattr(m, "type", None) == "tool" and m.content:
            contexts.append(str(m.content))
    return contexts


def run_evaluation(records: list[dict] | None = None):
    print("Initializing Ragas with LangChain wrappers for local Ollama...")

    eval_llm = LangchainLLMWrapper(ChatOllama(model="qwen2.5:7b", temperature=0))
    eval_embeddings = LangchainEmbeddingsWrapper(OllamaEmbeddings(model="nomic-embed-text"))

    metrics = [
        Faithfulness(llm=eval_llm),
        AnswerRelevancy(llm=eval_llm, embeddings=eval_embeddings),
    ]

    if not records:
        records = [
            {
                "id": "local_lignite_1",
                "route": "local_mcp",
                "user_input": "Πόση συνολική παραγωγή ενέργειας (generation_mwh) είχαμε από Lignite;",
                "response": "Συνολική παραγωγή ενέργειας από lignite ήταν 4200.5 MWh.",
                "retrieved_contexts": [
                    "plant_id: PLT-01, plant_name: Ptolemaida V, fuel_type: Lignite, generation_mwh: 4200.5"
                ],
                "reference": "4200.5 MWh",
            }
        ]

    # Filter out empty-context runs so Ragas doesn't fail on empty retrieved_contexts
    valid_records = [r for r in records if r.get("retrieved_contexts")]
    skipped_ids = [r.get("id") for r in records if not r.get("retrieved_contexts")]
    if skipped_ids:
        print(f"Skipping Ragas scoring for empty-context runs: {skipped_ids}")

    dataset = Dataset.from_dict({
        "user_input": [r["user_input"] for r in valid_records],
        "response": [r["response"] for r in valid_records],
        "retrieved_contexts": [r["retrieved_contexts"] for r in valid_records],
        "reference": [r.get("reference", "") for r in valid_records],
    })

    print(f"Running evaluation on {len(valid_records)} records...")
    results = evaluate(dataset=dataset, metrics=metrics)
    df = results.to_pandas()

    # Attach route/id metadata for side-by-side inspection
    for col in ("id", "route"):
        if all(col in r for r in valid_records):
            df[col] = [r[col] for r in valid_records]

    print("\n--- RAGAS EVALUATION RESULTS ---")
    print(results)
    print("\nDetailed DataFrame View:")
    print(df)
    return df


if __name__ == "__main__":
    run_evaluation()