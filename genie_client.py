import os
import requests
from databricks.sdk import WorkspaceClient


def _extract_rows(stmt) -> tuple[list[str], list[list]]:
    if not stmt or not stmt.manifest or not stmt.result:
        return [], []

    columns = [c.name for c in (stmt.manifest.schema.columns or [])]
    rows: list[list] = []

    if stmt.result.data_array:
        rows.extend(stmt.result.data_array)

    # Handle EXTERNAL_LINKS if the warehouse returns presigned URLs instead of inline rows
    if stmt.result.external_links:
        for link in stmt.result.external_links:
            resp = requests.get(link.external_link, timeout=30)
            resp.raise_for_status()
            for line in resp.text.splitlines():
                if line.strip():
                    rows.append(line.split("\t"))

    return columns, rows


def ask_genie(question: str, space_id: str | None = None) -> dict:
    space_id = space_id or os.environ["GENIE_SPACE_ID"]
    w = WorkspaceClient()

    msg = w.genie.start_conversation_and_wait(
        space_id=space_id,
        content=question,
    )

    text_parts: list[str] = []
    sql_query: str | None = None
    columns: list[str] = []
    rows: list[list] = []

    for att in msg.attachments or []:
        if att.text and att.text.content:
            text_parts.append(att.text.content)
        if att.query and att.query.query:
            sql_query = att.query.query
            if att.attachment_id:
                qres = w.genie.get_message_attachment_query_result(
                    space_id=space_id,
                    conversation_id=msg.conversation_id,
                    message_id=msg.id,
                    attachment_id=att.attachment_id,
                )
                columns, rows = _extract_rows(qres.statement_response)

    answer = "\n".join(text_parts) if text_parts else (msg.content or "")
    context_text = (
        f"Source: databricks_genie\n"
        f"SQL: {sql_query or 'N/A'}\n"
        f"Columns: {columns}\n"
        f"Rows: {rows[:20]}"
    )

    return {
        "source": "databricks_genie",
        "answer": answer,
        "sql": sql_query,
        "columns": columns,
        "rows": rows,
        "context_text": context_text,
    }


if __name__ == "__main__":
    result = ask_genie("What is total revenue by customer segment?")
    print(result["context_text"])
    print("\nAnswer:", result["answer"])