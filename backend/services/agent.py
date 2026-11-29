from typing import TypedDict, List, Dict, Any

from langgraph.graph import StateGraph, END

from services.smalltalk import small_talk_reply
from services.embedding_service import create_query_embedding
from services.vector_store import hybrid_search_documents, get_user_chunks
from services.llm_service import llm, generate_answer, rewrite_question, NOT_FOUND

NO_DOCS = "I couldn't find anything relevant in your documents. Upload a document first."

OVERVIEW_QUESTION = (
    "Give a clear, well organised summary of the main content of these "
    "documents, using short headings or bullet points."
)


class AgentState(TypedDict, total=False):
    query: str
    history: List[Dict[str, str]]
    user_id: int
    standalone: str
    documents: List[str]
    metadatas: List[Dict[str, Any]]
    retries: int
    relevant: bool
    answer: str
    sources: List[Dict[str, Any]]


def _text(content) -> str:
    if isinstance(content, list):
        content = "".join(
            b.get("text", "") if isinstance(b, dict) else str(b) for b in content
        )
    return content.strip()


def _sources_from(metas, docs=None) -> List[Dict[str, Any]]:
    sources, seen = [], set()
    for i, meta in enumerate(metas):
        doc_id = meta["document_id"]
        if doc_id in seen:
            continue
        seen.add(doc_id)
        snippet = docs[i][:200] if docs else ""
        sources.append(
            {"document_id": int(doc_id), "filename": meta["filename"], "snippet": snippet}
        )
    return sources


def is_overview(query: str) -> bool:
    """Ask Gemini whether this is a general 'what is in my docs' request."""
    prompt = f"""
A user is chatting with an assistant about their uploaded documents.
Message: "{query}"

Is the user asking for a general overview of the documents (summary, revise,
explain, what is in it, key points) WITHOUT naming a specific topic?
Reply with only OVERVIEW or SPECIFIC.
"""
    try:
        return _text(llm.invoke(prompt).content).upper().startswith("OVERVIEW")
    except Exception:
        return False


# ---------- nodes ----------

def small_talk_node(state: AgentState):
    reply = small_talk_reply(state["query"])
    if reply:
        return {"answer": reply, "sources": []}
    return {}


def rewrite_node(state: AgentState):
    return {
        "standalone": rewrite_question(state["query"], state.get("history", [])),
        "retries": 0,
    }


def overview_node(state: AgentState):
    docs, metas = get_user_chunks(state["user_id"], limit=12)
    return {"documents": docs, "metadatas": metas, "standalone": OVERVIEW_QUESTION}


def retrieve_node(state: AgentState):
    question = state["standalone"]
    results = hybrid_search_documents(
        query=question,
        query_embedding=create_query_embedding(question),
        user_id=state["user_id"],
        top_k=5,
    )
    return {"documents": results["documents"][0], "metadatas": results["metadatas"][0]}


def grade_node(state: AgentState):
    docs = state.get("documents", [])
    if not docs:
        return {"relevant": False}
    preview = "\n---\n".join(d[:400] for d in docs)
    prompt = f"""
Question: {state["standalone"]}

Retrieved passages:
{preview}

Do these passages contain information that could help answer the question?
Reply with only YES or NO.
"""
    try:
        verdict = _text(llm.invoke(prompt).content).upper()
        return {"relevant": verdict.startswith("YES")}
    except Exception:
        return {"relevant": True}  # if grading fails, let the answer step decide


def broaden_node(state: AgentState):
    prompt = f"""
A document search for this question found nothing useful:
"{state["standalone"]}"

Rewrite it as a different search query that uses other likely keywords
and synonyms. Return ONLY the new query.
"""
    try:
        new_query = _text(llm.invoke(prompt).content) or state["standalone"]
    except Exception:
        new_query = state["standalone"]
    return {"standalone": new_query, "retries": state.get("retries", 0) + 1}


def answer_node(state: AgentState):
    context = "\n\n".join(state["documents"])
    answer = generate_answer(
        question=state["standalone"], context=context, history=state.get("history", [])
    )
    if NOT_FOUND in answer:
        return {"answer": answer, "sources": []}
    return {
        "answer": answer,
        "sources": _sources_from(state["metadatas"], state["documents"]),
    }


def not_found_node(state: AgentState):
    """Search failed twice. Safety net: let the model read the document's own
    chunks. It still refuses if the answer is really not in the text."""
    docs, metas = get_user_chunks(state["user_id"], limit=12)
    if not docs:
        return {"answer": NO_DOCS, "sources": []}
    answer = generate_answer(
        question=state["query"],
        context="\n\n".join(docs),
        history=state.get("history", []),
    )
    if NOT_FOUND in answer:
        return {"answer": NOT_FOUND, "sources": []}
    return {"answer": answer, "sources": _sources_from(metas)}


# ---------- routing decisions ----------

def after_small_talk(state: AgentState):
    return "done" if state.get("answer") else "rewrite"


def after_rewrite(state: AgentState):
    return "overview" if is_overview(state["query"]) else "retrieve"


def after_grade(state: AgentState):
    if state.get("relevant"):
        return "answer"
    if state.get("retries", 0) < 1:
        return "broaden"
    return "not_found"


# ---------- build the graph ----------

graph = StateGraph(AgentState)
graph.add_node("small_talk", small_talk_node)
graph.add_node("rewrite", rewrite_node)
graph.add_node("overview", overview_node)
graph.add_node("retrieve", retrieve_node)
graph.add_node("grade", grade_node)
graph.add_node("broaden", broaden_node)
graph.add_node("answer", answer_node)
graph.add_node("not_found", not_found_node)

graph.set_entry_point("small_talk")
graph.add_conditional_edges("small_talk", after_small_talk, {"done": END, "rewrite": "rewrite"})
graph.add_conditional_edges(
    "rewrite", after_rewrite, {"overview": "overview", "retrieve": "retrieve"}
)
graph.add_edge("overview", "answer")
graph.add_edge("retrieve", "grade")
graph.add_conditional_edges(
    "grade", after_grade, {"answer": "answer", "broaden": "broaden", "not_found": "not_found"}
)
graph.add_edge("broaden", "retrieve")
graph.add_edge("answer", END)
graph.add_edge("not_found", END)

agent = graph.compile()


def run_agent(query: str, history: list, user_id: int) -> dict:
    final = agent.invoke({"query": query, "history": history, "user_id": user_id})
    return {"query": query, "answer": final["answer"], "sources": final.get("sources", [])}