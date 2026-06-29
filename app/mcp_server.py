import os
import json
from mcp.server.fastmcp import FastMCP

# Initialize FastMCP server
mcp = FastMCP("project_status_server")

# Mock database of projects
PROJECT_DATABASE = {
    "proj-101": {
        "metadata": {
            "name": "CloudMigration",
            "manager": "Alice Johnson",
            "team_size": 8,
            "deadline": "2026-12-15",
            "description": "Migrate core legacy database infrastructure to Google Cloud."
        },
        "commits": [
            "Alice: Updated terraform scripts for Cloud SQL configuration",
            "Bob: Patched schema migration utility script",
            "Charlie: Implemented fallback connection pooling to handle DB disconnects"
        ],
        "tasks": [
            {"id": "TASK-001", "title": "Setup Cloud SQL replication", "status": "COMPLETED", "assignee": "Alice"},
            {"id": "TASK-002", "title": "Run data verification scripts", "status": "OVERDUE", "assignee": "Bob"},
            {"id": "TASK-003", "title": "Perform latency test on replication lag", "status": "BLOCKED", "assignee": "Charlie"}
        ]
    },
    "proj-202": {
        "metadata": {
            "name": "NexusBilling",
            "manager": "David Lee",
            "team_size": 5,
            "deadline": "2026-10-01",
            "description": "Build next-generation subscription billing and payment orchestrator."
        },
        "commits": [
            "David: Integrated Stripe webhooks for subscription updates",
            "Eva: Refactored invoicing template to match new guidelines"
        ],
        "tasks": [
            {"id": "TASK-101", "title": "Integrate Stripe webhooks", "status": "COMPLETED", "assignee": "David"},
            {"id": "TASK-102", "title": "Design billing dashboard UI", "status": "IN_PROGRESS", "assignee": "Frank"},
            {"id": "TASK-103", "title": "Audit tax compliance module", "status": "OVERDUE", "assignee": "Eva"}
        ]
    }
}

@mcp.tool()
def fetch_project_metadata(project_id: str) -> str:
    """Retrieve key metadata for a project.

    Args:
        project_id: The unique identifier of the project (e.g., 'proj-101' or 'proj-202').
    """
    proj = PROJECT_DATABASE.get(project_id.strip())
    if not proj:
        return f"Error: Project '{project_id}' not found."
    return json.dumps(proj["metadata"], indent=2)

@mcp.tool()
def fetch_recent_commits(project_id: str) -> str:
    """Retrieve recent code commits or task updates for a project.

    Args:
        project_id: The unique identifier of the project (e.g., 'proj-101' or 'proj-202').
    """
    proj = PROJECT_DATABASE.get(project_id.strip())
    if not proj:
        return f"Error: Project '{project_id}' not found."
    return json.dumps(proj["commits"], indent=2)

@mcp.tool()
def fetch_outstanding_tasks(project_id: str) -> str:
    """Retrieve outstanding or overdue tasks for a project.

    Args:
        project_id: The unique identifier of the project (e.g., 'proj-101' or 'proj-202').
    """
    proj = PROJECT_DATABASE.get(project_id.strip())
    if not proj:
        return f"Error: Project '{project_id}' not found."
    return json.dumps(proj["tasks"], indent=2)

@mcp.tool()
def save_status_report(project_id: str, report_content: str) -> str:
    """Save a weekly status report for a project.

    Args:
        project_id: The unique identifier of the project (e.g., 'proj-101' or 'proj-202').
        report_content: The formatted weekly status report.
    """
    proj = PROJECT_DATABASE.get(project_id.strip())
    if not proj:
        return f"Error: Project '{project_id}' not found."
    
    # Simulating save operation
    print(f"Saving status report for {project_id}: {report_content[:50]}...")
    return f"Success: Weekly status report for project '{project_id}' saved successfully."

if __name__ == "__main__":
    mcp.run(transport="stdio")
