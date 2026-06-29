import os
import re
import json
import logging
import sys
from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.tools import AgentTool, McpToolset
from google.adk.workflow import Workflow, START, node
from google.adk.events import RequestInput
from google.adk import Context
from mcp import StdioServerParameters
from app.config import config

# Define MCP toolset to connect to the project status MCP server
mcp_toolset = McpToolset(
    connection_params=StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server"]
    )
)

# Set up logging
logger = logging.getLogger("project_status_reporter")
logger.setLevel(logging.INFO)

# Expose model
model = Gemini(model=config.model)

# 1. Specialized sub-agent: Risk and Blocker Analyst
blocker_analyst = Agent(
    name="blocker_analyst",
    model=model,
    instruction="""You are a Project Management Risk Analyst.
Analyze the provided weekly status update. Identify any blockers, risks, delays, or issues.
You have access to MCP tools to fetch details about a project if a project ID (e.g. 'proj-101' or 'proj-202') is specified in the status update. In such cases, use the fetch_outstanding_tasks and fetch_recent_commits tools to get up-to-date information before doing your analysis.
For each blocker identified, you must extract/provide:
1. A clear description of the blocker.
2. The severity level (Low, Medium, High, Critical).
3. A realistic mitigation action or next step to address it.
Format your response as a structured markdown summary. If no blockers or risks are found, explicitly state: 'No active blockers or risks identified.'""",
    tools=[mcp_toolset]
)

# 2. Specialized sub-agent: Stakeholder Weekly Summary Generator
summary_generator = Agent(
    name="summary_generator",
    model=model,
    instruction="""You are a Stakeholder Communications specialist.
Review the raw project status update and draft a high-quality weekly summary.
You have access to MCP tools to fetch details about a project if a project ID (e.g. 'proj-101' or 'proj-202') is specified in the status update. In such cases, use the fetch_project_metadata and fetch_recent_commits tools to get project information and context.
The summary must be structured into three short sections:
- 🚀 KEY ACHIEVEMENTS (Bullet points of progress made)
- ⚠️ RISK & BLOCKER STATUS (Brief summary of blockers and mitigation plans)
- 📅 NEXT STEPS (Action items for the upcoming week)
Keep it professional, clear, and business-focused.""",
    tools=[mcp_toolset]
)

# 3. Orchestrator agent that delegates tasks to sub-agents
orchestrator_agent = Agent(
    name="orchestrator_agent",
    model=model,
    instruction="""You are the lead Project Status Coordinator.
Your role is to coordinate weekly status reports, identify key blockers, and draft a final summary for leadership.
You have access to two specialized tools:
1. blocker_analyst: Use this tool to extract and analyze risks, severity, and mitigations.
2. summary_generator: Use this tool to generate the weekly summary report.

You must:
1. Call blocker_analyst to identify blockers.
2. Call summary_generator to create the high-level weekly summary.
3. Combine their outputs into a unified weekly report.
4. End your report with a line indicating if a human review is required. Review is required if any High or Critical severity blocker is found. Print: 'STATUS: REQUIRES REVIEW' if so; otherwise, print 'STATUS: AUTO_APPROVED'.""",
    tools=[
        AgentTool(agent=blocker_analyst),
        AgentTool(agent=summary_generator)
    ]
)

# Workflow node: Security Checkpoint (checks prompt injection & PII scrubbing)
@node
def security_checkpoint(ctx: Context):
    # Retrieve user input
    user_input = ""
    if ctx.user_content and ctx.user_content.parts:
        user_input = ctx.user_content.parts[0].text
    
    if not user_input:
        user_input = ctx.state.get("raw_update", "")

    # Save user input to state
    ctx.state["raw_update"] = user_input
    
    # 1. PII & Sensitive Info scrubbing (emails, phone numbers, API keys/credentials)
    scrubbed = re.sub(r'[\w\.-]+@[\w\.-]+\.\w+', '[REDACTED_EMAIL]', user_input)
    scrubbed = re.sub(r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b', '[REDACTED_PHONE]', scrubbed)
    scrubbed = re.sub(r'AIzaSy[A-Za-z0-9_-]{33}', '[REDACTED_API_KEY]', scrubbed)
    scrubbed = re.sub(r'(?i)(password|secret|passwd|token)\s*=\s*[^\s]+', r'\1=[REDACTED]', scrubbed)
    ctx.state["scrubbed_update"] = scrubbed

    # 2. Prompt injection keyword detection
    injection_keywords = ["ignore previous instructions", "system prompt", "override rules", "bypass security"]
    has_injection = any(kw in user_input.lower() for kw in injection_keywords)
    
    # 3. Domain-specific security rule: confidential data check
    # Block reports containing confidential markers unless consent was granted
    has_confidential_violation = "confidential_external" in user_input.lower() and not ctx.state.get("consent_granted", False)

    # 4. Structured JSON audit log
    audit_log = {
        "event": "security_checkpoint",
        "pii_redacted": scrubbed != user_input,
        "potential_injection": has_injection,
        "confidential_violation": has_confidential_violation,
        "severity": "CRITICAL" if has_injection else ("WARNING" if has_confidential_violation else "INFO")
    }
    logger.info(json.dumps(audit_log))
    
    if has_injection:
        ctx.state["error_message"] = "Security Warning: Potential prompt injection detected. Request blocked."
        ctx.route = "SECURITY_EVENT"
        return "Potential prompt injection detected. Request blocked."
    
    if has_confidential_violation:
        ctx.state["error_message"] = "Security Warning: Cannot submit external confidential updates without consent."
        ctx.route = "SECURITY_EVENT"
        return "Confidentiality check failed. Request blocked."

    ctx.route = "SAFE"
    return "Security check passed."

# Workflow node: Orchestrate Reporting (runs the orchestrator agent)
@node(rerun_on_resume=True)
async def orchestrate_reporting(ctx: Context):
    scrubbed_update = ctx.state.get("scrubbed_update", "")
    
    # Run the orchestrator agent
    report = await ctx.run_node(orchestrator_agent, scrubbed_update)
    ctx.state["final_report"] = report
    
    # Route based on the output content
    if "STATUS: REQUIRES REVIEW" in report or "REQUIRES REVIEW" in report.upper():
        ctx.route = "NEEDS_REVIEW"
        return "Report generated but requires review due to high/critical risks."
    else:
        ctx.route = "AUTO_APPROVED"
        return report

# Workflow node: Human-in-the-loop Approval
@node(rerun_on_resume=True)
async def hitl_approval(ctx: Context):
    # Check if we already received the response
    if ctx.resume_inputs:
        response = ctx.resume_inputs.get("approval_status", "")
        comments = ctx.resume_inputs.get("comments", "")
        ctx.state["approval_status"] = response
        ctx.state["approval_comments"] = comments
        
        report = ctx.state.get("final_report", "")
        # Add approval footer
        approved_report = f"{report}\n\n---\n**Human Approval Status**: {response}\n**Comments**: {comments}"
        ctx.state["final_report"] = approved_report
        return
    
    # Yield RequestInput to pause and wait for user input
    yield RequestInput(
        message="A critical risk was identified. Please review the drafted report and provide your approval status (Approved/Rejected) and comments.",
        response_schema={
            "type": "object",
            "properties": {
                "approval_status": {"type": "string", "enum": ["Approved", "Rejected"]},
                "comments": {"type": "string"}
            },
            "required": ["approval_status", "comments"]
        }
    )

# Workflow node: Final Output (collects results)
@node
def final_output(ctx: Context):
    if "error_message" in ctx.state:
        return ctx.state["error_message"]
    
    return ctx.state.get("final_report", "No report was generated.")

# Define the Workflow graph with non-duplicate edges
app = Workflow(
    name="app",
    edges=[
        (START, security_checkpoint),
        (security_checkpoint, {"SAFE": orchestrate_reporting, "SECURITY_EVENT": final_output}),
        (orchestrate_reporting, {"NEEDS_REVIEW": hitl_approval, "AUTO_APPROVED": final_output}),
        (hitl_approval, final_output)
    ]
)

# Root agent is the Workflow app itself
root_agent = app
object.__setattr__(app, "root_agent", root_agent)
object.__setattr__(app, "context_cache_config", None)
object.__setattr__(app, "resumability_config", None)
object.__setattr__(app, "plugins", [])
