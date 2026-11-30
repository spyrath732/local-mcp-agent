import asyncio
from langchain_ollama import ChatOllama
from langchain_mcp_adapters.tools import load_mcp_tools
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from langgraph.graph import StateGraph, START, END
from langgraph.prebuilt import ToolNode
from langchain_core.messages import SystemMessage

from agent import State, classify_route
from genie_tool import query_databricks_genie
from evaluate_rag import extract_tool_contexts, run_evaluation

EVAL_QUESTIONS = [
    {
        "id": "local_lignite_1",
        "question": "Πόση συνολική παραγωγή ενέργειας (generation_mwh) είχαμε από Lignite;",
        "expected_route": "local_mcp",
        "reference": "",
    },
    {
        "id": "genie_segment_rev_1",
        "question": "What is total revenue by customer segment?",
        "expected_route": "databricks_genie",
        "reference": "",
    },
]


async def run_batch_eval():
    server_params = StdioServerParameters(
        command="python",
        args=["mcp_server.py"],
    )

    records: list[dict] = []

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            mcp_tools = await load_mcp_tools(session)
            all_tools = [*mcp_tools, query_databricks_genie]

            llm = ChatOllama(model="qwen2.5:7b", temperature=0)
            llm_with_tools = llm.bind_tools(all_tools)

            def call_model(state: State):
                route_hint = SystemMessage(
                    content=(
                        f"Routing hint: prefer '{state['route']}' tools for this query. "
                        "Use local MCP DuckDB tools for local/energy generation data, "
                        "and use query_databricks_genie for Databricks sales/customer segment data. "
                        "Never invent numbers not present in tool output."
                    )
                )
                response = llm_with_tools.invoke([route_hint, *state["messages"]])
                return {"messages": [response]}

            def should_continue(state: State):
                last_message = state["messages"][-1]
                if getattr(last_message, "tool_calls", None):
                    return "tools"
                return END

            workflow = StateGraph(State)
            workflow.add_node("router", classify_route)
            workflow.add_node("agent", call_model)
            workflow.add_node("tools", ToolNode(all_tools))

            workflow.add_edge(START, "router")
            workflow.add_edge("router", "agent")
            workflow.add_conditional_edges("agent", should_continue, {"tools": "tools", END: END})
            workflow.add_edge("tools", "agent")

            app = workflow.compile()

            for item in EVAL_QUESTIONS:
                print(f"\n--- Running [{item['id']}]: {item['question']} ---")
                result = await app.ainvoke({"messages": [("user", item["question"])]})

                actual_route = result.get("route")
                route_ok = actual_route == item["expected_route"]
                answer = result["messages"][-1].content
                contexts = extract_tool_contexts(result["messages"])

                print(f"Expected route: {item['expected_route']} | Actual: {actual_route} | Match: {route_ok}")
                print(f"Tool contexts count: {len(contexts)}")

                records.append({
                    "id": item["id"],
                    "route": actual_route,
                    "expected_route": item["expected_route"],
                    "route_match": route_ok,
                    "user_input": item["question"],
                    "response": answer,
                    "retrieved_contexts": contexts,
                    "reference": item.get("reference", ""),
                })

    print("\n=== ROUTING SUMMARY ===")
    for r in records:
        print(f"{r['id']}: expected={r['expected_route']} actual={r['route']} match={r['route_match']}")

    return run_evaluation(records)


if __name__ == "__main__":
    asyncio.run(run_batch_eval())