import asyncio
from typing import Annotated, Literal, TypedDict
from langchain_ollama import ChatOllama
from langchain_mcp_adapters.tools import load_mcp_tools
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langchain_core.messages import BaseMessage, SystemMessage
from genie_tool import query_databricks_genie


class State(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    route: Literal["local_mcp", "databricks_genie"]


def classify_route(state: State) -> dict:
    # Extract latest user text safely
    last_user = next(
        (m.content for m in reversed(state["messages"]) if getattr(m, "type", None) == "human" or (isinstance(m, tuple) and m[0] == "user")),
        "",
    )
    text = str(last_user).lower()
    genie_hints = ("genie", "databricks", "customer", "segment", "revenue_eur", "daily_sales")
    route = "databricks_genie" if any(h in text for h in genie_hints) else "local_mcp"
    return {"route": route}


async def main():
    server_params = StdioServerParameters(
        command="python",
        args=["mcp_server.py"],
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            mcp_tools = await load_mcp_tools(session)
            all_tools = [*mcp_tools, query_databricks_genie]
            print(f"Loaded tools: {[t.name for t in all_tools]}")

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

            # Test 1: Local DuckDB MCP
            q1 = "Πόση συνολική παραγωγή ενέργειας (generation_mwh) είχαμε από Lignite;"
            r1 = await app.ainvoke({"messages": [("user", q1)]})
            print(f"\n[Route={r1['route']}] Q1: {q1}\nAnswer:\n{r1['messages'][-1].content}")

            # Test 2: Databricks Genie
            q2 = "What is total revenue by customer segment?"
            r2 = await app.ainvoke({"messages": [("user", q2)]})
            print(f"\n[Route={r2['route']}] Q2: {q2}\nAnswer:\n{r2['messages'][-1].content}")


if __name__ == "__main__":
    asyncio.run(main())