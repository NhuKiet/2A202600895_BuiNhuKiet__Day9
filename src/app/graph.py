from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import create_react_agent

from app.config import Settings
from app.data_access import ShoppingDataStore, build_data_tools
from app.prompts import (
    DATA_WORKER_PROMPT,
    POLICY_WORKER_PROMPT,
    RESPONSE_WORKER_PROMPT,
    SUPERVISOR_PROMPT,
)
from app.state import ShoppingState
from provider import get_chat_model
from rag.embeddings import SentenceTransformerEmbeddings
from rag.vector_store import ChromaPolicyStore


class ShoppingAssistant:
    """Student scaffold.

    Mục tiêu:
    - Dùng `Settings` để load config.
    - Dùng provider trong `src/provider/`.
    - Dùng embedding loader thật trong `src/rag/embeddings.py`.
    - Tự hoàn thiện phần còn lại: graph, routing, tool calling, RAG search, response synthesis.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings.load()

        self.chat_model = get_chat_model(self.settings)

        self.data_store = ShoppingDataStore(self.settings.orders_path)
        self.data_tools = build_data_tools(self.data_store)

        embedding_model = SentenceTransformerEmbeddings(self.settings.embedding_model_name)
        self.policy_store = ChromaPolicyStore(
            persist_directory=self.settings.chroma_dir,
            embedding_model=embedding_model,
        )
        self.policy_store.ensure_index(self.settings.policy_path)

        @tool
        def search_policy(query: str) -> list[dict[str, Any]]:
            """Search the e-commerce policy to find rules, conditions, and guidelines."""
            return self.policy_store.search(query, top_k=self.settings.top_k)

        self.policy_tools = [search_policy]

        self.graph = build_graph(self.chat_model, self.data_tools, self.policy_tools)

    def ask(
        self,
        question: str,
        trace_file: Path | None = None,
        rebuild_index: bool = False,
    ) -> dict[str, Any]:
        if rebuild_index:
            self.policy_store.rebuild(self.settings.policy_path)

        initial_state = ShoppingState(question=question, trace=[])

        final_state = self.graph.invoke(initial_state)

        if trace_file:
            trace_file.parent.mkdir(parents=True, exist_ok=True)
            with open(trace_file, "w", encoding="utf-8") as f:
                json.dump(final_state.get("trace", []), f, ensure_ascii=False, indent=2)

        return {
            "route": final_state.get("route", {}),
            "policy_result": final_state.get("policy_result", {}),
            "data_result": final_state.get("data_result", {}),
            "final_answer": final_state.get("final_answer", ""),
            "trace": final_state.get("trace", []),
        }

    def run_batch(
        self,
        test_file: Path,
        output_dir: Path,
        rebuild_index: bool = False,
    ) -> dict[str, Any]:
        if rebuild_index:
            self.policy_store.rebuild(self.settings.policy_path)

        with open(test_file, "r", encoding="utf-8") as f:
            test_data = json.load(f)

        summary = []
        for i, item in enumerate(test_data):
            question = item["question"]
            trace_file = output_dir / f"trace_{i}.json"
            result = self.ask(question, trace_file=trace_file)
            summary.append(
                {
                    "question": question,
                    "expected": item.get("expected", {}),
                    "actual_route": result["route"],
                    "final_answer": result["final_answer"],
                }
            )

        summary_file = output_dir / "summary.json"
        summary_file.parent.mkdir(parents=True, exist_ok=True)
        with open(summary_file, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

        return {"total": len(test_data), "summary": summary}


def build_graph(chat_model: Any, data_tools: list, policy_tools: list) -> Any:
    workflow = StateGraph(ShoppingState)

    def _supervisor_node(state: ShoppingState):
        return supervisor_node(state, chat_model)

    def _worker_1_policy_node(state: ShoppingState):
        return worker_1_policy_node(state, chat_model, policy_tools)

    def _worker_2_data_node(state: ShoppingState):
        return worker_2_data_node(state, chat_model, data_tools)

    def _worker_3_response_node(state: ShoppingState):
        return worker_3_response_node(state, chat_model)

    workflow.add_node("supervisor", _supervisor_node)
    workflow.add_node("policy_worker", _worker_1_policy_node)
    workflow.add_node("data_worker", _worker_2_data_node)
    workflow.add_node("response_worker", _worker_3_response_node)

    workflow.add_edge(START, "supervisor")

    def route_from_supervisor(state: ShoppingState) -> list[str]:
        route = state.get("route", {})
        if route.get("status") == "clarification_needed":
            return ["response_worker"]

        destinations = []
        if route.get("needs_policy"):
            destinations.append("policy_worker")
        if route.get("needs_data"):
            destinations.append("data_worker")

        if not destinations:
            return ["response_worker"]
        return destinations

    workflow.add_conditional_edges(
        "supervisor", route_from_supervisor, ["policy_worker", "data_worker", "response_worker"]
    )

    workflow.add_edge("policy_worker", "response_worker")
    workflow.add_edge("data_worker", "response_worker")
    workflow.add_edge("response_worker", END)

    return workflow.compile()


def parse_json_from_llm(text: str) -> dict:
    try:
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            text = text.split("```")[1].split("```")[0].strip()
        return json.loads(text)
    except Exception:
        return {"status": "error", "raw": text}


def supervisor_node(state: ShoppingState, chat_model: Any) -> dict:
    messages = [SystemMessage(content=SUPERVISOR_PROMPT), HumanMessage(content=state["question"])]
    response = chat_model.invoke(messages)
    route = parse_json_from_llm(response.content)

    return {"route": route, "trace": [{"node": "supervisor", "output": route}]}


def worker_1_policy_node(state: ShoppingState, chat_model: Any, policy_tools: list) -> dict:
    agent = create_react_agent(chat_model, tools=policy_tools, prompt=POLICY_WORKER_PROMPT)
    result = agent.invoke({"messages": [HumanMessage(content=state["question"])]})

    last_msg = result["messages"][-1].content
    policy_result = parse_json_from_llm(last_msg)

    return {"policy_result": policy_result, "trace": [{"node": "policy_worker", "output": policy_result}]}


def worker_2_data_node(state: ShoppingState, chat_model: Any, data_tools: list) -> dict:
    agent = create_react_agent(chat_model, tools=data_tools, prompt=DATA_WORKER_PROMPT)
    result = agent.invoke({"messages": [HumanMessage(content=state["question"])]})

    last_msg = result["messages"][-1].content
    data_result = parse_json_from_llm(last_msg)

    return {"data_result": data_result, "trace": [{"node": "data_worker", "output": data_result}]}


def worker_3_response_node(state: ShoppingState, chat_model: Any) -> dict:
    route = state.get("route", {})
    if route.get("status") == "clarification_needed":
        status_text = f"Clarification Question from Supervisor: {route.get('clarification_question')}"
    else:
        status_text = "No clarification needed from Supervisor."

    context = f"""
    User Question: {state['question']}
    
    Supervisor Status:
    {status_text}
    
    Policy Worker Result:
    {json.dumps(state.get('policy_result', {}), ensure_ascii=False, indent=2)}
    
    Data Worker Result:
    {json.dumps(state.get('data_result', {}), ensure_ascii=False, indent=2)}
    """

    messages = [SystemMessage(content=RESPONSE_WORKER_PROMPT), HumanMessage(content=context)]

    response = chat_model.invoke(messages)
    final_answer = response.content

    return {"final_answer": final_answer, "trace": [{"node": "response_worker", "output": final_answer}]}
