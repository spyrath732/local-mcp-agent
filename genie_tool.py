from langchain_core.tools import tool
from genie_client import ask_genie


@tool
def query_databricks_genie(question: str) -> str:
    """Query the governed Databricks Genie space for warehouse sales and customer segment metrics."""
    res = ask_genie(question)
    return (
        f"Answer: {res['answer']}\n"
        f"SQL: {res['sql'] or 'N/A'}\n"
        f"Columns: {res['columns']}\n"
        f"Rows: {res['rows'][:20]}"
    )