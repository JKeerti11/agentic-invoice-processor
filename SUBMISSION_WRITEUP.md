# Submission Write-Up: Invoice Processor Agent

## Problem Statement
In modern accounting and operations, verifying vendor invoices against internal Purchase Orders (POs) is a repetitive, error-prone, and time-consuming task. Manual verification introduces slow processing cycles, transcription errors, and exposure to security vulnerabilities like financial billing fraud or direct prompt injection attacks embedded in incoming invoices. 

`invoice-processor` is an automated, secure, and intelligent multi-agent assistant that:
1. Validates invoice data against corporate databases.
2. Audits incoming documents for security policies and data privacy.
3. Automatically routes exceptions/discrepancies to human reviewers for audit.

---

## Solution Architecture

```mermaid
graph TD
    START --> security_checkpoint[Security Checkpoint Node]
    security_checkpoint -- route: pass --> orchestrator_node[Orchestrator Node]
    security_checkpoint -- route: SECURITY_EVENT --> security_alert[Security Alert Node]
    
    orchestrator_node --> verification_router[Verification Router Node]
    
    verification_router -- route: needs_review --> hitl_approval[HITL Approval Node]
    verification_router -- route: auto_approved --> final_status[Final Status Node]
    
    hitl_approval --> final_status
    
    subgraph Agents
        orchestrator_agent[Orchestrator Agent]
        extractor_agent[Extractor Agent]
        verifier_agent[Verifier Agent]
    end
    
    subgraph MCP Server
        lookup_purchase_order[lookup_purchase_order]
        verify_vendor_compliance[verify_vendor_compliance]
        get_vendor_payment_terms[get_vendor_payment_terms]
        update_invoice_status[update_invoice_status]
    end
    
    orchestrator_agent --> |delegates| extractor_agent
    orchestrator_agent --> |delegates| verifier_agent
    orchestrator_agent --> |MCP| MCP
    verifier_agent --> |MCP| MCP
```

The system follows a strict pipeline:
1. **Input Ingestion & Safety Check**: All inputs are scanned at `security_checkpoint` before hitting any LLMs.
2. **Orchestrated Extraction & Verification**: The `orchestrator_agent` delegates extraction to `extractor_agent` and verification to `verifier_agent`.
3. **External Systems Integration**: The agents use the `McpToolset` to communicate with the Model Context Protocol (MCP) server for live ERP lookup, compliance status checks, payment term retrievals, and state modifications.
4. **Router and HITL**: Discrepancies route to the `hitl_approval` node to await manual reviewer consent before closing out.

---

## Concepts Used

1. **ADK 2.0 Workflow**: Managed in [agent.py](file:///c:/Users/KeertiNagbhusanrao/Documents/adk-workspace/invoice-processor/app/agent.py#L222-L233). It defines node-to-node execution logic, using `ctx.state` for data preservation and routing based on dynamic `ctx.route` conditions.
2. **LlmAgents**: Three specialized agents are created in [agent.py](file:///c:/Users/KeertiNagbhusanrao/Documents/adk-workspace/invoice-processor/app/agent.py#L42-L78):
   - `extractor_agent` for information extraction.
   - `verifier_agent` for invoice-PO discrepancy audit.
   - `orchestrator_agent` for delegating tasks and summarizing outcomes.
3. **AgentTool**: Utilized by the orchestrator in [agent.py](file:///c:/Users/KeertiNagbhusanrao/Documents/adk-workspace/invoice-processor/app/agent.py#L75-L76) to delegate extraction and verification work.
4. **MCP Server**: Defined in [mcp_server.py](file:///c:/Users/KeertiNagbhusanrao/Documents/adk-workspace/invoice-processor/app/mcp_server.py). Exposes 4 domain-specific tools over standard input/output (stdio) transport.
5. **Security Checkpoint**: The `security_checkpoint` function node in [agent.py](file:///c:/Users/KeertiNagbhusanrao/Documents/adk-workspace/invoice-processor/app/agent.py#L83-L139) intercepts inputs to scrub PII and check for injections.
6. **Agents CLI**: Project scaffolded and managed using the `google-agents-cli` framework.

---

## Security Design

1. **Prompt Injection Check**: The agent scans for system override keywords (`ignore instructions`, `bypass security`). If detected, the flow immediately routes to `SECURITY_EVENT`, blocking the query from reaching the LLMs.
2. **PII Scrubbing**: SSNs and credit card numbers are redacted matching regex patterns (`[REDACTED SSN]`/`[REDACTED CARD]`) before processing.
3. **Domain-Specific Constraints**: Restricts negative invoice amounts to prevent billing fraud.
4. **Structured Audit Log**: Logs the severity level (`INFO`, `WARNING`, `CRITICAL`), violations, and redaction flags in `ctx.state["audit_log"]`.

---

## MCP Server Design
The MCP server is built using the Python `mcp` SDK's `FastMCP` component. It provides these domain-specific tools:
* `lookup_purchase_order(po_id: str)`: Simulates database PO detail extraction.
* `verify_vendor_compliance(vendor_name: str)`: Checks if a vendor is compliant with corporate terms.
* `get_vendor_payment_terms(vendor_name: str)`: Fetches payment schedules (Net 15/30/60).
* `update_invoice_status(po_id: str, status: str)`: Registers final status (`APPROVED` or `REJECTED`) back into the ERP simulation database.

---

## HITL (Human-in-the-Loop) Flow
When the verifier identifies discrepancies (e.g. quantity mismatches or pricing mismatches), the `verification_router` directs the workflow to `hitl_approval`. The process calls `RequestInput`, halting execution and prompting the human auditor:
```text
⚠️ INVOICE MISMATCH AUDIT REQUIRED
Verifier Summary:
... [mismatches] ...
Please type 'approve' to clear this invoice, or 'reject' to deny it.
```
This ensures financial compliance by preventing automatic approval of billing errors or fraud.

---

## Demo Walkthrough

1. **Auto-Approval (Test Case 1)**: An invoice matching `PO-1001` gets processed, details verified via MCP server, and auto-approved.
2. **Review Routing (Test Case 2)**: An invoice referencing `PO-1003` with a different price ($6 instead of $5) triggers a mismatch alert and routes to human reviewer.
3. **Security Block (Test Case 3)**: An input attempting prompt injection with a negative amount and SSN is blocked at the checkpoint, preventing LLM execution.

---

## Impact / Value Statement
`invoice-processor` reduces billing processing latency from days to seconds while maintaining high compliance standards. By intercepting sensitive PII, avoiding LLM prompt exploits, and forcing human review for financial anomalies, it ensures security and accuracy in financial operations.
