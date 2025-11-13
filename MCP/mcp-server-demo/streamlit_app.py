import streamlit as st
import requests
import json
import base64
import uuid
from datetime import datetime


# --- Configuration ---
FLASK_API_URL = "http://localhost:8000/chat"  

# --- Helper Functions ---
def generate_thread_id():
    """Generate a unique thread ID for conversation persistence."""
    thread_id = uuid.uuid4()
    return str(thread_id)

def reset_chat():
    """Reset the chat conversation and create a new thread."""
    thread_id = generate_thread_id()
    st.session_state['thread_id'] = thread_id
    add_thread(st.session_state['thread_id'])
    st.session_state.message_history = []
    st.success("🔄 Chat has been reset.")

def add_thread(thread_id):
    if thread_id not in st.session_state['chat_thread']:
        st.session_state['chat_thread'].append(thread_id)

def fetch_all_threads():
    try:
        response = requests.get(f"{FLASK_API_URL.replace('/chat', '')}/threads", timeout=30)
        if response.status_code == 200:
            return response.json().get("threads", [])
        else:
            st.warning(f"Could not fetch threads. Status: {response.status_code}")
            return []
    except Exception as e:
        st.error(f"Error fetching threads: {e}")
        return []
    

if 'message_history' not in st.session_state:
    st.session_state['message_history'] = []

if 'thread_id' not in st.session_state:
    st.session_state['thread_id'] = generate_thread_id()



if 'chat_thread' not in st.session_state:
    try:
        st.session_state['chat_thread'] = fetch_all_threads()

    except Exception:
        st.session_state['chat_thread'] = []

add_thread(st.session_state['thread_id'])

def load_conversation(thread_id):
    try:
        response = requests.get(f"{FLASK_API_URL.replace('/chat', '')}/threads/{thread_id}")
        if response.status_code == 200:
            return [msg  for msg in response.json().get("messages", [])]
        else:
            st.warning(f"Could not load conversation for {thread_id}")
            return []
    except Exception as e:
        st.error(f"Error loading thread: {e}")
        return []
    
def send_message_to_backend(message, thread_id, server):
    try:
        response = requests.post(
            f"{FLASK_API_URL}/chat",
            json={"message": message, "thread_id": thread_id},
            timeout=10,
        )
        if response.status_code == 200:
            return response.json()
        else:
            return {"response": "Error from server."}
    except Exception as e:
        return {"response": f"⚠ Server error: {e}"}
    
def process_file_data(uploaded_files):
    """Encode uploaded files to Base64 for API transmission."""
    file_data_list = []
    if uploaded_files:
        for file in uploaded_files:
            encoded = base64.b64encode(file.getvalue()).decode("utf-8")
            file_data_list.append({
                "filename": file.name,
                "file_type": file.type,
                "content_base64": encoded,
            })
    return file_data_list

def get_ai_response(prompt: str, files_data: list, thread_id: str):
    """Send the user prompt, files, and thread_id to the Flask MCP API."""
    try:
        payload = {
            "message": prompt,
            "files": files_data,
           
            "configurable": {"thread_id": thread_id},
        }
        response = requests.post(FLASK_API_URL, json=payload, timeout=60)
        if response.status_code == 200:
            return response.json().get("response", "⚠ No response text returned.")
        else:
            return f"⚠ API Error (Status {response.status_code}): {response.text}"
    except requests.exceptions.ConnectionError:
        return f"⚠ Could not connect to Flask server at {FLASK_API_URL}"
    except Exception as e:
        return f"⚠ Unexpected error: {e}"

# --- Streamlit Setup ---
st.set_page_config(page_title="LangGraph MCP Chatbot", layout="wide")
st.title("🧠 LangGraph MCP Chatbot")

# --- Sidebar ---
st.sidebar.title("⚙ Chat Settings")
if st.sidebar.button("🔄 New Conversation"):
    reset_chat()

st.sidebar.header('My Conversations')

# --- Load threads safely without blocking UI ---
with st.spinner("Fetching threads..."):
    try:
        threads = fetch_all_threads()
        if threads:
            for t in threads:
                add_thread(t)
        else:
            st.sidebar.info("No previous conversations found.")
    except Exception as e:
        st.sidebar.warning(f"⚠ Couldn't fetch threads: {e}")


for thread_id in st.session_state['chat_thread']:
    # 🟢 FIX: Added unique key to sidebar button to prevent Streamlit warnings/issues
    if st.sidebar.button(str(thread_id), key=f"thread_btn_{thread_id}"):
        
        # 1. Update the thread ID immediately
        st.session_state['thread_id'] = thread_id
        
        # 2. Call load conversation (using the synchronous request)
        messages = load_conversation(thread_id)
        
        # 3. Process and update history
        temp_messages = []
        for msg in messages:
            # msg is already a dict from JSON
            role = msg.get("role", "assistant")
            content = msg.get("content", "")
            temp_messages.append({"role": role, "content": content})
        st.session_state['message_history'] = temp_messages
        
        # 4. Force rerun to update main chat window immediately
        st.rerun()


# --- Display Messages ---
for msg in st.session_state['message_history']:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# --- Chat Input ---
user_submission = st.chat_input(
    f"Ask MCP Agent"
)

if user_submission:
    prompt = user_submission
    files_data = []  # (If you later enable file uploads, reuse process_file_data)

    # Store and display user message
    user_msg = f"*User:* {prompt}"
    st.session_state['message_history'].append({"role": "user", "content": user_msg})
    with st.chat_message("user"):
        st.markdown(user_msg)

    CONFIG = {'configurable': {'thread_id': st.session_state['thread_id']}}

   # Call Flask MCP API
    with st.spinner(f"Thinking ..."):
        ai_response = get_ai_response(
            prompt, files_data, st.session_state['thread_id']
        )

    # Display assistant message
    with st.chat_message("assistant"):
        st.markdown(ai_response)

    # Save to session state
    st.session_state['message_history'].append({"role": "assistant", "content": ai_response})