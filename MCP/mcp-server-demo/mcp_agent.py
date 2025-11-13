from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.graph import StateGraph, MessagesState, START, END
from langgraph.prebuilt import ToolNode
from langchain.chat_models import init_chat_model
from mistral_wrapper import MistralMCPWrapper
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from langchain_core.messages import HumanMessage, SystemMessage, BaseMessage
from langgraph.checkpoint.mysql.aio import AIOMySQLSaver
from contextlib import asynccontextmanager
from typing import Dict, Any, List
import os
import json
import logging
import aiomysql
import httpx

# --- Load environment variables ---
load_dotenv()
db_host = os.getenv("DB_HOST")
db_user = os.getenv("DB_USER")
db_password = os.getenv("DB_PASSWORD")
db_name = os.getenv("DB_NAME")
db_port = int(os.getenv("DB_PORT", 3306))
mistral_api_key = os.getenv("MISTRAL_API_KEY")

# --- Logging setup ---
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# --- Global variables ---
client = None
tools = []
graph = None
conn = None
checkpointer = None

# --- Load MCP config ---
CONFIG_PATH = "D:\\MCP\\mcp-server-demo\\mcp.json"
def load_mcp_config():
    if not os.path.exists(CONFIG_PATH):
        raise FileNotFoundError(f"MCP config file not found: {CONFIG_PATH}")
    with open(CONFIG_PATH, "r") as f:
        config = json.load(f)
    return config["mcpServers"]

# --- Initialize Mistral LLM ---
mistral_llm = init_chat_model(model="mistral-large-2411", api_key=mistral_api_key)

# --- Async startup ---
async def start():
    global client, tools, graph, conn, checkpointer

    servers_config = load_mcp_config()
    server_names = list(servers_config.keys())

    system_prompt = SystemMessage(content=f"""
You are an AI assistant with access to these tools: {', '.join(server_names)}.
Rules:
1. Always use the MySQL tool for database operations.
2. Never guess results.
3. Keep thread ID context for each conversation.
""")

    client = MultiServerMCPClient(servers_config)
    tools = await client.get_tools()
    for t in tools:
        logger.info(f"Loaded tool: {t.name}, server_name={getattr(t, 'server_name', None)}")
    tool_node = ToolNode(tools)
    model_with_tools = mistral_llm.bind_tools(tools)

    async def call_model(state: MessagesState):
        messages = state["messages"]

        messages_with_system = [system_prompt] + messages
        response = await model_with_tools.ainvoke(messages_with_system)

        # Normalize tool calls
        if hasattr(response, "tool_calls") and response.tool_calls:
            for tool_call in response.tool_calls:
                if "arguments" not in tool_call or tool_call["arguments"] is None:
                    tool_call["arguments"] = {}
                if "query" in tool_call and "arguments" not in tool_call:
                    tool_call["arguments"] = {"query": tool_call.pop("query")}
                logger.info(f"🛠 Tool called: {tool_call.get('name')} with args: {tool_call['arguments']}")

        return {"messages": messages + [response]}

    def should_continue(state: MessagesState):
        messages = state["messages"]
        last_message = messages[-1]
        if hasattr(last_message, "tool_calls") and last_message.tool_calls:
            return "tools"
        return END

    # --- Async MySQL connection ---
    conn = await aiomysql.connect(
        host=db_host, user=db_user, password=db_password, db=db_name, port=db_port, autocommit=True
    )
    checkpointer = AIOMySQLSaver(conn=conn)
    await checkpointer.setup()

    # --- Build LangGraph ---
    builder = StateGraph(MessagesState)
    builder.add_node("call_model", call_model)
    builder.add_node("tools", tool_node)
    builder.add_edge(START, "call_model")
    builder.add_conditional_edges("call_model", should_continue)
    builder.add_edge("tools", "call_model")
    builder.set_entry_point("call_model")

    graph = builder.compile(checkpointer=checkpointer)
    graph.checkpointer = checkpointer
    logger.info("✅ LangGraph compiled and ready.")
    return graph

# --- FastAPI lifespan ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    global graph, conn
    logger.info("🚀 Starting LangGraph initialization...")
    try:
        graph = await start()
        logger.info("✅ LangGraph and AIOMySQL connection fully initialized.")
    except Exception as e:
        logger.error(f"❌ Initialization failed: {e}", exc_info=True)
    yield
    logger.info("🛑 Shutting down. Closing AIOMySQL connection...")
    if conn and not conn.closed:
        conn.close()
        await conn.wait_closed()
        logger.info("✅ AIOMySQL connection closed.")

# --- FastAPI app ---
app = FastAPI(lifespan=lifespan)

# --- API Models ---
class ChatRequest(BaseModel):
    message: str
    configurable: Dict[str, str] = {"thread_id": "default_thread"}

# --- Endpoints ---
@app.get("/threads", response_model=Dict[str, List[str]])
async def get_all_threads():
    global checkpointer
    if checkpointer is None:
        return {"threads": []}
    all_threads = set()
    try:
        async for checkpoint in checkpointer.alist(None):
            thread_id = checkpoint.config.get("configurable", {}).get("thread_id")
            if thread_id:
                all_threads.add(thread_id)
    except Exception as e:
        logger.error(f"Error retrieving threads: {e}", exc_info=True)
    return {"threads": list(all_threads)}

@app.get("/threads/{thread_id}", response_model=Dict[str, List[Dict[str, str]]])
async def get_thread(thread_id: str):
    if graph is None:
        raise HTTPException(status_code=503, detail="Graph not initialized")
    try:
        state = await graph.aget_state(config={"configurable": {"thread_id": thread_id}})
        messages = state.values.get("messages", [])
        formatted = [
            {"role": "user" if getattr(msg, "type", "assistant") == "human" else "assistant", "content": msg.content}
            for msg in messages
        ]
        return {"messages": formatted}
    except Exception as e:
        logger.error(f"Error retrieving thread {thread_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/chat", response_model=Dict[str, str])
async def chat_endpoint(data: ChatRequest):
    if graph is None:
        raise HTTPException(status_code=503, detail="Graph not initialized")
    try:
        thread_id = data.configurable.get("thread_id", "default_thread")
        graph_input = {"messages": [HumanMessage(content=data.message)]}

        response = await graph.ainvoke(graph_input, config={"configurable": {"thread_id": thread_id}})

        # Normalize tool_calls
        if "tool_calls" in response:
            for tool_call in response["tool_calls"]:
                if "arguments" not in tool_call or tool_call["arguments"] is None:
                    tool_call["arguments"] = {}

        ai_msg = response["messages"][-1]
        ai_content = ai_msg.content if isinstance(ai_msg, BaseMessage) else str(ai_msg)
        return {"response": ai_content, "thread_id": thread_id}
    except httpx.HTTPStatusError as e:
        logger.error(f"Mistral API error: {e.response.json()}")
        raise HTTPException(status_code=500, detail=f"Mistral API Error: {e.response.json()}")
    except Exception as ex:
        logger.error(f"Error in chat_endpoint: {ex}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(ex))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)