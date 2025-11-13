import os
import sys
import json
import argparse
import requests
from datetime import datetime, timedelta
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP  # from mcp-tools

# ---------- Env & Server ----------
load_dotenv()  # reads .env if present

MODE = os.getenv("JIRA_MODE", "real").lower()  # "dummy" or "real"
JIRA_TOKEN = os.getenv("JIRA_API_TOKEN")
JIRA_EMAIL = os.getenv("JIRA_USERNAME")
JIRA_URL = os.getenv("JIRA_URL")

server = FastMCP(name="jira-mcp-server")

print(f"🚀 Jira MCP Server starting in {MODE.upper()} mode", file=sys.stderr)

# ---------- Helpers ----------
def _req(url, method="GET", payload=None):
    if MODE == "dummy":
        return {"error": "Endpoint not available in dummy mode."}
    try:
        auth = (JIRA_EMAIL, JIRA_TOKEN)
        if method == "GET":
            r = requests.get(url, auth=auth, timeout=30)
        else:
            r = requests.post(url, auth=auth, json=payload, timeout=30)
        if r.status_code not in (200, 201):
            return {"error": f"Jira API {r.status_code}", "details": r.text}
        return r.json()
    except Exception as e:
        return {"error": "request-failed", "details": str(e)}

def _utc_iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

# ---------- TOOLS ----------

@server.tool()
def list_projects():
    """List Jira projects accessible by this user."""
    print("🧩 Tool: list_projects()", file=sys.stderr)
    if MODE == "dummy":
        return {"count": 1, "projects": [{"key": "DEMO", "name": "Demo Project"}]}
    url = f"{JIRA_URL}/rest/api/3/project/search"
    return _req(url)

@server.tool()
def list_issues(project_key: str):
    """List issues for a project key."""
    print(f"🧩 Tool: list_issues(project_key={project_key})", file=sys.stderr)
    if MODE == "dummy":
        return {
            "count": 1,
            "issues": [{"key": f"{project_key}-1", "summary": "Test issue", "status": "To Do"}]
        }
    url = f"{JIRA_URL}/rest/api/3/search"
    jql = f"project={project_key}"
    return _req(url, method="GET", payload={"jql": jql})

@server.tool()
def create_issue(project_key: str, summary: str, description: str = "", issue_type: str = "Task"):
    """Create a Jira issue."""
    print(f"🧩 Tool: create_issue(project_key={project_key}, summary={summary})", file=sys.stderr)
    if MODE == "dummy":
        return {"status": "success", "preview": {"project": project_key, "summary": summary, "description": description}}
    url = f"{JIRA_URL}/rest/api/3/issue"
    payload = {
        "fields": {
            "project": {"key": project_key},
            "summary": summary,
            "description": description,
            "issuetype": {"name": issue_type}
        }
    }
    return _req(url, method="POST", payload=payload)

@server.tool()
def comment_issue(issue_key: str, body: str):
    """Comment on a Jira issue."""
    print(f"🧩 Tool: comment_issue(issue_key={issue_key})", file=sys.stderr)
    if MODE == "dummy":
        return {"status": "success", "preview": {"issue_key": issue_key, "body": body}}
    url = f"{JIRA_URL}/rest/api/3/issue/{issue_key}/comment"
    payload = {"body": body}
    return _req(url, method="POST", payload=payload)

@server.tool()
def get_myself():
    """Fetch Jira user profile info."""
    print("🧩 Tool: get_myself()", file=sys.stderr)
    if MODE == "dummy":
        return {"status": "success", "accountId": "dummy", "displayName": "Dummy User", "emailAddress": "dummy@example.com"}
    url = f"{JIRA_URL}/rest/api/3/myself"
    return _req(url)

@server.tool()
def get_server_info():
    """Get Jira server info (version, base URL)."""
    print("🧩 Tool: get_server_info()", file=sys.stderr)
    if MODE == "dummy":
        return {"status": "success", "baseUrl": "https://dummy.atlassian.net", "version": "1000.0.0", "deploymentType": "Cloud"}
    url = f"{JIRA_URL}/rest/api/3/serverInfo"
    return _req(url)

# ---------- CLI TEST MODE ----------
def run_cli():
    parser = argparse.ArgumentParser(description="Jira MCP Server CLI Test")
    parser.add_argument("--test", choices=[
        "list_projects", "list_issues", "create_issue", "comment_issue", "get_myself", "get_server_info"
    ])
    parser.add_argument("--project_key")
    parser.add_argument("--summary")
    parser.add_argument("--description", default="")
    parser.add_argument("--issue_type", default="Task")
    parser.add_argument("--issue_key")
    parser.add_argument("--body", default="")
    args = parser.parse_args()

    if not args.test:
        print("✅ Jira MCP server ready.", file=sys.stderr)
        server.run()
        return

    if args.test == "list_projects":
        out = list_projects()
    elif args.test == "list_issues":
        out = list_issues(args.project_key)
    elif args.test == "create_issue":
        out = create_issue(args.project_key, args.summary, args.description, args.issue_type)
    elif args.test == "comment_issue":
        out = comment_issue(args.issue_key, args.body)
    elif args.test == "get_myself":
        out = get_myself()
    elif args.test == "get_server_info":
        out = get_server_info()
    else:
        out = {"error": "unknown-test"}

    print(json.dumps(out, indent=2))

if __name__ == "__main__":
    run_cli()
