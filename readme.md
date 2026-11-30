# Hybrid Local MCP + Databricks Genie & Ragas Evaluation Pipeline

An agentic data workflow combining a zero-cost local-first stack (**Ollama**, **DuckDB**, **FastMCP**, **LangGraph ReAct Agents**, and **Ragas**) with a governed **Databricks Genie** space on Databricks Free Edition—routing queries across local operational data and governed warehouse tables while evaluating groundedness.

---

## 🏗️ Architecture Overview

This repository implements a hybrid analytical agent framework designed for powertech and enterprise data workloads:
- **Local LLM & Embeddings:** Powered locally by **Ollama** (`qwen2.5:7b` and `nomic-embed-text`).
- **Local Analytical Storage:** Local analytical database via **DuckDB**.
- **Governed Lakehouse Integration:** **Databricks Genie** space backed by Unity Catalog tables (`daily_sales`, `dim_customers`) on a Serverless SQL Warehouse, accessed via `databricks-sdk` (`genie_client.py` + `genie_tool.py`).
- **Secure Tooling:** Custom **FastMCP** server enforcing strict read-only SQL guardrails and explicit docstrings alongside the Genie tool.
- **Orchestration:** **LangGraph** `StateGraph` ReAct Agent with a routing step (`classify_route`), communicating over `stdio` with the MCP server.
- **Evaluation:** Evaluation pipeline leveraging **Ragas** and reference-free metrics across routes.

---

## 🛠️ 1. Environment Setup & Installation

### A. Model Installation (Ollama)
Ensure Ollama is running locally, then pull the required models:
```bash
ollama pull qwen2.5:7b
ollama pull nomic-embed-text
```

### B. Virtual Environment & Dependencies
Navigate to your project folder and run:
```bash
python -m venv .venv
.venv\Scripts\activate

# Install stable pinned versions
pip install "mcp<2" duckdb langgraph langchain-ollama ragas langchain-mcp-adapters databricks-sdk datasets pandas python-dotenv
```

### C. Databricks Environment Variables
Set your Databricks workspace credentials and Genie Space ID in your shell or `.env` file (do not commit `.env`):
```powershell
$env:DATABRICKS_HOST = "https://<your-workspace>.cloud.databricks.com"
$env:DATABRICKS_TOKEN = "<your-pat>"
$env:GENIE_SPACE_ID = "<your-genie-space-id>"
```
### D. Databricks Unity Catalog Tables creation
CREATE SCHEMA IF NOT EXISTS workspace.ai_poc;

CREATE OR REPLACE TABLE workspace.ai_poc.dim_customers (
  customer_id STRING NOT NULL COMMENT 'Primary customer identifier',
  segment STRING COMMENT 'Customer segment (e.g., Enterprise, SMB, Retail)',
  country STRING COMMENT 'Customer country or market'
) COMMENT 'Governed customer dimension';

INSERT INTO workspace.ai_poc.dim_customers VALUES
  ('C001', 'Enterprise', 'DE'),
  ('C002', 'SMB', 'GR'),
  ('C003', 'Retail', 'IT');

CREATE OR REPLACE TABLE workspace.ai_poc.daily_sales (
  order_date DATE COMMENT 'Order or settlement date',
  customer_id STRING COMMENT 'Foreign key to dim_customers.customer_id',
  region STRING COMMENT 'Commercial region (EU, NA, APAC)',
  channel STRING COMMENT 'Sales channel (Online, Retail)',
  revenue_eur DOUBLE COMMENT 'Net revenue in EUR',
  orders INT COMMENT 'Number of orders'
) COMMENT 'Governed daily sales summary';

INSERT INTO workspace.ai_poc.daily_sales VALUES
  ('2026-10-01', 'C001', 'EU', 'Online', 12400.50, 145),
  ('2026-10-01', 'C002', 'EU', 'Retail', 8300.00, 92),
  ('2026-10-02', 'C001', 'NA', 'Online', 19150.75, 210),
  ('2026-10-02', 'C003', 'APAC', 'Online', 6420.00, 78);
---

## 🗄️ 2. Database Initialization (`setup_db.py`)
This script initializes a local **DuckDB** database populated with structured energy production and operational datasets.

- **Run:**
```bash
python setup_db.py
```

---

## 🔌 3. Custom MCP Server (`mcp_server.py`) & Genie Tool (`genie_client.py`, `genie_tool.py`)
- **`mcp_server.py`:** Exposes the local DuckDB database securely via the **Model Context Protocol (MCP)**, enforcing strict read-only SQL execution guardrails and semantic docstrings tailored for tool-calling LLMs.
- **`genie_client.py` & `genie_tool.py`:** Query the configured Databricks Genie space (`start_conversation_and_wait` and query result retrieval) and return normalized answer text, generated SQL, columns, and rows so downstream reasoning and Ragas evaluation can inspect the underlying query evidence.

---

## 🤖 4. LangGraph ReAct Agent (`agent.py`)
Implements a **StateGraph** ReAct Agent that routes questions (`local_mcp` vs. `databricks_genie`), connects to the custom MCP server via `stdio`, and coordinates reasoning loops using local Ollama (`qwen2.5:7b`) and `ToolNode`.

- **Run:**
```bash
python agent.py
```

---

## 📊 5. Ragas Evaluation & Production Patterns (`evaluate_rag.py`, `batch_eval.py`)

Evaluating agentic workflows in real-world environments presents challenges when expected ground truths are unknown beforehand. This pipeline handles evaluations using production patterns:

### Production Evaluation Strategies:
1. **Reference-Free Metrics (Live Monitoring):** Metrics like **Faithfulness** and **Answer Relevancy** require no `ground_truth`. They evaluate live traffic using only `user_input`, `response`, and `retrieved_contexts` extracted from tool outputs.
2. **Batch Route & Groundedness Checks (`batch_eval.py`):** Runs test prompts across local DuckDB and Databricks Genie, comparing expected vs. actual routing alongside Ragas scores.
3. **Synthetic Dataset Generation:** Use Ragas's built-in `TestsetGenerator` to feed raw documents or specs and automatically synthesize test triplets (`[Question, Context, Ground Truth]`) for regression testing.
4. **Golden Datasets (Human-in-the-Loop):** Curate production logs periodically with domain experts to build robust CI/CD evaluation gates.

- **Run Evaluation Script:**
```bash
python evaluate_rag.py
```