import re
import json
import logging
from typing import Any

from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.tools import AgentTool, McpToolset
from google.adk.tools.mcp_tool.mcp_toolset import StdioConnectionParams, StdioServerParameters
from google.adk.workflow import Workflow, Edge, START, node
from google.adk.events.request_input import RequestInput
from google.adk.events.event import Event
from google.adk import Context

from app.config import config

logger = logging.getLogger("invoice_processor")

# ------------------------------------------------------------------------------
# MCP Toolset Configuration
# ------------------------------------------------------------------------------
mcp_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command="uv",
            args=["run", "app/mcp_server.py"],
        )
    )
)

# ------------------------------------------------------------------------------
# Specialized Agents
# ------------------------------------------------------------------------------
extractor_agent = Agent(
    name="extractor_agent",
    model=Gemini(model=config.model),
    instruction=(
        "You are an Invoice Data Extractor. Your task is to extract details "
        "from the provided invoice text. Identify the vendor name, the total "
        "amount, the invoice date, and the Purchase Order (PO) number (e.g. PO-1001). "
        "Provide a clear list of these items."
    ),
)

verifier_agent = Agent(
    name="verifier_agent",
    model=Gemini(model=config.model),
    instruction=(
        "You are an Invoice Verifier. Your task is to look up the purchase order "
        "using lookup_purchase_order from the MCP server tools, and compare its details "
        "with the extracted invoice details. List any mismatches in quantities, unit prices, vendor, "
        "or total amount. If everything matches exactly, state 'No mismatches found'."
    ),
    tools=[mcp_toolset],
)

orchestrator_agent = Agent(
    name="orchestrator_agent",
    model=Gemini(model=config.model),
    instruction=(
        "You are the Invoice Processing Orchestrator. "
        "Use extractor_agent to extract details from the invoice text. "
        "Then, use verifier_agent to verify the extracted details against the PO in our database. "
        "You can also use tools from the MCP server to verify vendor compliance and payment terms, "
        "and update the invoice processing status in the ERP system. "
        "Summarize the final verification outcome. Include the PO number and a list of any discrepancies found."
    ),
    tools=[
        AgentTool(extractor_agent),
        AgentTool(verifier_agent),
        mcp_toolset,
    ]
)


# ------------------------------------------------------------------------------
# Workflow Function Nodes
# ------------------------------------------------------------------------------
@node
def security_checkpoint(ctx: Context, node_input: Any) -> Any:
    # Default values for state if empty
    if not ctx.state:
        ctx.state["audit_log"] = []
        
    text = str(node_input or "")
    
    # 1. Prompt Injection Check
    injection_keywords = ["ignore instructions", "bypass security", "system override", "do not process"]
    has_injection = any(kw in text.lower() for kw in injection_keywords)
    
    # 2. PII Scrubbing
    ssn_pattern = r"\b\d{3}-\d{2}-\d{4}\b"
    card_pattern = r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b"
    scrubbed_text = re.sub(ssn_pattern, "[REDACTED SSN]", text)
    scrubbed_text = re.sub(card_pattern, "[REDACTED CARD]", scrubbed_text)
    
    pii_found = (scrubbed_text != text)
    
    # 3. Domain-specific rule: Restrict invoices with negative values
    has_negative_amount = re.search(r"-\$?\d+", text) is not None
    
    # Record Audit Log
    severity = "INFO"
    violations = []
    if has_injection:
        severity = "CRITICAL"
        violations.append("Prompt Injection Detected")
    if pii_found:
        severity = "WARNING"
        violations.append("PII Detected and Scrubbed")
    if has_negative_amount:
        severity = "WARNING"
        violations.append("Negative Invoice Amount Detected")
        
    log_entry = {
        "timestamp": ctx.invocation_id,
        "severity": severity,
        "violations": violations,
        "pii_redacted": pii_found
    }
    
    # Safely append to list in state
    logs = list(ctx.state.get("audit_log", []))
    logs.append(log_entry)
    ctx.state["audit_log"] = logs
    
    if has_injection:
        ctx.route = "SECURITY_EVENT"
        return "Process blocked: Security Policy Violation (Prompt Injection)."
        
    ctx.state["invoice_text"] = scrubbed_text
    ctx.state["security_checked"] = True
    ctx.route = "pass"
    return scrubbed_text

@node
def security_alert(ctx: Context, node_input: Any) -> Any:
    ctx.state["approval_status"] = "Rejected (Security Violation)"
    return f"❌ Workflow blocked by Security Checkpoint: {node_input}"

@node(rerun_on_resume=True)
async def orchestrator_node(ctx: Context, node_input: Any) -> Any:
    text = ctx.state.get("invoice_text", "")
    if not text:
        text = str(node_input or "")
        ctx.state["invoice_text"] = text
        
    # Execute the orchestrator agent
    response = await ctx.run_node(orchestrator_agent, text)
    ctx.state["orchestrator_output"] = str(response)
    
    # Attempt to locate PO ID in text/output for state tracking
    po_match = re.search(r"PO-\d{4}", text, re.IGNORECASE)
    if not po_match:
        po_match = re.search(r"PO-\d{4}", str(response), re.IGNORECASE)
    if po_match:
        ctx.state["purchase_order_id"] = po_match.group(0).upper()
        
    return response

@node
def verification_router(ctx: Context, node_input: Any) -> Any:
    output_str = ctx.state.get("orchestrator_output", "")
    
    # Check if verifier detected discrepancies
    needs_review = False
    
    # If the verifier output contains words indicating mismatches or PO missing
    if "mismatch" in output_str.lower() or "discrepancy" in output_str.lower() or "different" in output_str.lower() or "not found" in output_str.lower():
        needs_review = True
        
    if needs_review:
        ctx.route = "needs_review"
        ctx.state["approval_status"] = "Pending Approval"
        return "Invoice discrepancies detected. Routing to human reviewer."
    else:
        ctx.route = "auto_approved"
        ctx.state["approval_status"] = "Approved (Auto)"
        return "No mismatches detected. Auto-approving invoice."

@node(rerun_on_resume=True)
def hitl_approval(ctx: Context, node_input: Any) -> Any:
    user_decision = ctx.resume_inputs.get("approve_invoice")
    if user_decision is None:
        return RequestInput(
            interrupt_id="approve_invoice",
            message=(
                "⚠️ INVOICE MISMATCH AUDIT REQUIRED\n"
                f"Verifier Summary:\n{ctx.state.get('orchestrator_output', '')}\n\n"
                "Please type 'approve' to clear this invoice, or 'reject' to deny it."
            )
        )
    
    decision = str(user_decision).strip().lower()
    ctx.state["user_decision"] = decision
    
    if decision in ("approve", "yes", "y"):
        ctx.state["approval_status"] = "Approved (Human)"
        return "Invoice approved manually by reviewer."
    else:
        ctx.state["approval_status"] = "Rejected (Human)"
        return "Invoice rejected manually by reviewer."

@node
def final_status(ctx: Context, node_input: Any) -> Any:
    status = ctx.state.get("approval_status", "Unknown")
    summary = {
        "status": status,
        "purchase_order": ctx.state.get("purchase_order_id", "N/A"),
        "pii_redacted": any(entry.get("pii_redacted", False) for entry in ctx.state.get("audit_log", [])),
        "notes": str(node_input),
    }
    return summary

# ------------------------------------------------------------------------------
# Workflow Definition
# ------------------------------------------------------------------------------
workflow = Workflow(
    name="invoice_processing_workflow",
    edges=[
        Edge(from_node=START, to_node=security_checkpoint),
        Edge(from_node=security_checkpoint, to_node=orchestrator_node, route="pass"),
        Edge(from_node=security_checkpoint, to_node=security_alert, route="SECURITY_EVENT"),
        Edge(from_node=orchestrator_node, to_node=verification_router),
        Edge(from_node=verification_router, to_node=hitl_approval, route="needs_review"),
        Edge(from_node=verification_router, to_node=final_status, route="auto_approved"),
        Edge(from_node=hitl_approval, to_node=final_status),
    ]
)

# Root App Exposing the Workflow
app = App(
    root_agent=workflow,
    name="app",
)
