# github_mcp_server.py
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

MODE = os.getenv("GITHUB_MODE", "dummy").lower()  # "dummy" or "real"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")

server = FastMCP(name="github-mcp-server")

# Log to stderr so MCP stdio stream stays clean
print(f"🚀 GitHub MCP Server starting in {MODE.upper()} mode", file=sys.stderr)

# ---------- Helpers ----------
def _headers():
    h = {"Accept": "application/vnd.github+json"}
    if GITHUB_TOKEN:
        h["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    return h

def _req(url, method="GET", params=None, payload=None):
    if MODE == "dummy":
        return {"error": "Endpoint not available in dummy mode."}
    try:
        if method == "GET":
            r = requests.get(url, headers=_headers(), params=params, timeout=30)
        else:
            r = requests.post(url, headers=_headers(), json=payload, timeout=30)
        if r.status_code not in (200, 201):
            return {"error": f"GitHub API {r.status_code}", "details": r.text}
        return r.json()
    except Exception as e:
        return {"error": "request-failed", "details": str(e)}

def _utc_iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

# ---------- TOOLS ----------
@server.tool()
def get_new_repos(user: str, days: int = 7):
    """
    Get repositories created by a GitHub user in the last N days.
    """
    print(f"🧩 Tool: get_new_repos(user={user}, days={days})", file=sys.stderr)
    if MODE == "dummy":
        now = datetime.utcnow()
        return {
            "mode": "dummy",
            "user": user,
            "days": days,
            "count": 2,
            "repos": [
                {"name": "demo-repo-1", "url": f"https://github.com/{user}/demo-repo-1", "created_at": _utc_iso(now - timedelta(days=1))},
                {"name": "demo-repo-2", "url": f"https://github.com/{user}/demo-repo-2", "created_at": _utc_iso(now - timedelta(days=3))},
            ],
        }

    url = f"https://api.github.com/users/{user}/repos"
    data = _req(url, params={"sort": "created", "direction": "desc", "per_page": 100})
    if isinstance(data, dict) and "error" in data:
        return data

    cutoff = datetime.utcnow() - timedelta(days=days)
    new_repos = []
    for repo in data:
        try:
            created = datetime.strptime(repo["created_at"], "%Y-%m-%dT%H:%M:%SZ")
            if created > cutoff:
                new_repos.append({"name": repo["name"], "url": repo["html_url"], "created_at": repo["created_at"]})
        except Exception:
            continue

    return {"user": user, "days": days, "count": len(new_repos), "repos": new_repos}

@server.tool()
def search_repos(query: str, sort: str = "updated", order: str = "desc"):
    """
    Search repositories. Example query: 'topic:ai language:python'
    """
    print(f"🧩 Tool: search_repos(query={query!r}, sort={sort}, order={order})", file=sys.stderr)
    if MODE == "dummy":
        return {
            "mode": "dummy",
            "query": query,
            "items": [
                {"full_name": "openai/gpt-demo", "html_url": "https://github.com/openai/gpt-demo", "stargazers_count": 1234},
                {"full_name": "microsoft/vision-ai", "html_url": "https://github.com/microsoft/vision-ai", "stargazers_count": 987},
            ],
        }

    url = "https://api.github.com/search/repositories"
    data = _req(url, params={"q": query, "sort": sort, "order": order, "per_page": 30})
    return data

@server.tool()
def list_issues(owner: str, repo: str, state: str = "open"):
    """
    List issues for a repo. (GitHub includes PRs in this endpoint.)
    """
    print(f"🧩 Tool: list_issues(owner={owner}, repo={repo}, state={state})", file=sys.stderr)
    if MODE == "dummy":
        return {
            "mode": "dummy",
            "issues": [
                {"number": 1, "title": "Bug: login fails", "state": "open", "html_url": f"https://github.com/{owner}/{repo}/issues/1"},
                {"number": 2, "title": "Feature: add export", "state": "open", "html_url": f"https://github.com/{owner}/{repo}/issues/2"},
            ],
        }

    url = f"https://api.github.com/repos/{owner}/{repo}/issues"
    return _req(url, params={"state": state, "per_page": 50})

@server.tool()
def create_issue(owner: str, repo: str, title: str, body: str = ""):
    """
    Create an issue (requires token with repo/public_repo).
    """
    print(f"🧩 Tool: create_issue(owner={owner}, repo={repo}, title={title!r})", file=sys.stderr)
    if MODE == "dummy":
        return {
            "mode": "dummy",
            "status": "success",
            "note": "No real issue created in dummy mode.",
            "preview": {"owner": owner, "repo": repo, "title": title, "body": body},
        }
    if not GITHUB_TOKEN:
        return {"error": "GITHUB_TOKEN not set; cannot create issues in real mode."}

    url = f"https://api.github.com/repos/{owner}/{repo}/issues"
    return _req(url, method="POST", payload={"title": title, "body": body})

@server.tool()
def comment_issue(owner: str, repo: str, issue_number: int, body: str):
    """
    Comment on an existing issue (requires token).
    """
    print(f"🧩 Tool: comment_issue(owner={owner}, repo={repo}, issue_number={issue_number})", file=sys.stderr)
    if MODE == "dummy":
        return {
            "mode": "dummy",
            "status": "success",
            "note": "No real comment posted in dummy mode.",
            "preview": {"owner": owner, "repo": repo, "issue_number": issue_number, "body": body},
        }
    if not GITHUB_TOKEN:
        return {"error": "GITHUB_TOKEN not set; cannot comment in real mode."}

    url = f"https://api.github.com/repos/{owner}/{repo}/issues/{issue_number}/comments"
    return _req(url, method="POST", payload={"body": body})

# ---------- CLI TEST MODE ----------
def run_cli():
    """
    Simple CLI to test tools without an MCP client.
    Usage examples:
      python github_mcp_server.py --test get_new_repos --user microsoft --days 10
      python github_mcp_server.py --test search_repos --query "topic:ai language:python"
      python github_mcp_server.py --test list_issues --owner microsoft --repo vscode
    """
    parser = argparse.ArgumentParser(description="GitHub MCP Server (with CLI test mode)")
    parser.add_argument("--test", choices=["get_new_repos","search_repos","list_issues","create_issue","comment_issue"])
    parser.add_argument("--user")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--query")
    parser.add_argument("--owner")
    parser.add_argument("--repo")
    parser.add_argument("--title")
    parser.add_argument("--body", default="")
    parser.add_argument("--issue_number", type=int)
    args = parser.parse_args()

    if not args.test:
        # Normal MCP server mode
        print("✅ GitHub MCP server ready.", file=sys.stderr)
        server.run()
        return

    # CLI calls (no MCP)
    if args.test == "get_new_repos":
        out = get_new_repos(args.user, args.days)
    elif args.test == "search_repos":
        out = search_repos(args.query)
    elif args.test == "list_issues":
        out = list_issues(args.owner, args.repo)
    elif args.test == "create_issue":
        out = create_issue(args.owner, args.repo, args.title, args.body)
    elif args.test == "comment_issue":
        out = comment_issue(args.owner, args.repo, args.issue_number, args.body)
    else:
        out = {"error": "unknown-test"}

    print(json.dumps(out, indent=2))

if __name__ == "__main__":
    run_cli()