# linkedin_server.py
import os
import sys
import requests
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

# Load .env environment variables
load_dotenv()

server = FastMCP(name="linkedin-mcp-server")

# Mode switch: dummy (default) or real
MODE = os.getenv("LINKEDIN_MODE", "dummy").lower()
ACCESS_TOKEN = os.getenv("LINKEDIN_ACCESS_TOKEN")
CLIENT_ID = os.getenv("LINKEDIN_CLIENT_ID")
CLIENT_SECRET = os.getenv("LINKEDIN_CLIENT_SECRET")
USER_ID = os.getenv("LINKEDIN_USER_ID")

# 🚀 Startup log (send to stderr so MCP stdio isn't broken)
print(f"🚀 LinkedIn MCP Server starting in {MODE.upper()} mode", file=sys.stderr)

# -------------- Helper Function --------------
def linkedin_request(endpoint, method="GET", payload=None):
    """Make LinkedIn API call (only used in real mode)"""
    headers = {
        "Authorization": f"Bearer {ACCESS_TOKEN}",
        "Content-Type": "application/json"
    }
    url = f"https://api.linkedin.com/v2/{endpoint}"
    if method == "GET":
        response = requests.get(url, headers=headers)
    else:
        response = requests.post(url, headers=headers, json=payload)
    if response.status_code not in (200, 201):
        return {"error": f"LinkedIn API error: {response.status_code}", "details": response.text}
    return response.json()

# -------------- Tools --------------

@server.tool()
def get_my_profile():
    """Retrieve LinkedIn profile (dummy or real)"""
    print("🧩 Tool called: get_my_profile", file=sys.stderr)
    if MODE == "dummy":
        return {
            "firstName": "Trusha",
            "lastName": "Jadhav",
            "headline": "AI & Data Science Enthusiast",
            "connections": 420,
            "location": "Pune, India",
            "mode": "dummy"
        }

    return linkedin_request("me")


@server.tool()
def search_people(keyword: str):
    """Search LinkedIn people (dummy or real)"""
    print(f"🧩 Tool called: search_people (keyword={keyword})", file=sys.stderr)
    if MODE == "dummy":
        return [
            {"name": "Alice Sharma", "headline": "ML Engineer | Google"},
            {"name": "Rahul Verma", "headline": "Data Analyst | TCS"},
            {"name": "Sneha Mehta", "headline": "Product Manager | Zomato"}
        ]

    endpoint = f"search?q=people&keywords={keyword}"
    return linkedin_request(endpoint)


@server.tool()
def post_update(message: str):
    """Post a LinkedIn update"""
    print(f"🧩 Tool called: post_update (message='{message[:20]}...')", file=sys.stderr)
    if MODE == "dummy":
        return {
            "status": "success",
            "message": message,
            "note": "Dummy LinkedIn mode — no real post sent"
        }

    payload = {
        "author": f"urn:li:person:{USER_ID}",
        "lifecycleState": "PUBLISHED",
        "specificContent": {
            "com.linkedin.ugc.ShareContent": {
                "shareCommentary": {"text": message},
                "shareMediaCategory": "NONE"
            }
        },
        "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"}
    }
    return linkedin_request("ugcPosts", method="POST", payload=payload)


@server.tool()
def get_connections():
    """Retrieve user connections"""
    print("🧩 Tool called: get_connections", file=sys.stderr)
    if MODE == "dummy":
        return [
            {"name": "Aarav Singh", "role": "Software Engineer"},
            {"name": "Neha Gupta", "role": "UX Designer"},
            {"name": "Karan Patel", "role": "AI Researcher"}
        ]

    return linkedin_request("connections")


if __name__ == "__main__":
    print("✅ LinkedIn MCP server ready.", file=sys.stderr)
    server.run()
