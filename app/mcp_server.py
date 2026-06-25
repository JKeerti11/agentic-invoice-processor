from mcp.server.fastmcp import FastMCP
import logging

mcp = FastMCP("InvoiceProcessorMCPServer")

# Mock Purchase Order Database
pos = {
    "PO-1001": "PO-1001 Details:\nVendor: ACME Corp\nItem: Office Chairs\nQuantity: 5\nUnit Price: 150.00\nTotal Amount: 750.00",
    "PO-1002": "PO-1002 Details:\nVendor: TechWorld\nItem: Developer Laptops\nQuantity: 2\nUnit Price: 1200.00\nTotal Amount: 2400.00",
    "PO-1003": "PO-1003 Details:\nVendor: SupplyLine\nItem: Paper Reams\nQuantity: 50\nUnit Price: 5.00\nTotal Amount: 250.00",
}

@mcp.tool()
def lookup_purchase_order(po_id: str) -> str:
    """Mock PO database lookup tool. Use this to retrieve details of a Purchase Order.
    
    Args:
        po_id: The ID of the purchase order to lookup (e.g., PO-1001).
        
    Returns:
        A text representation of the Purchase Order details.
    """
    po_clean = str(po_id).strip().upper()
    return pos.get(po_clean, f"Purchase Order {po_clean} not found in database.")

@mcp.tool()
def verify_vendor_compliance(vendor_name: str) -> str:
    """Check if a vendor is on the approved list and is compliant with corporate policies.
    
    Args:
        vendor_name: Name of the vendor to check (e.g., ACME Corp).
        
    Returns:
        Compliance status message.
    """
    vendor_clean = str(vendor_name).strip().upper()
    compliant_vendors = ["ACME CORP", "TECHWORLD", "SUPPLYLINE"]
    if vendor_clean in compliant_vendors:
        return f"Vendor '{vendor_name}' is fully compliant."
    else:
        return f"WARNING: Vendor '{vendor_name}' is not registered or non-compliant. Audit recommended."

@mcp.tool()
def get_vendor_payment_terms(vendor_name: str) -> str:
    """Retrieve payment terms (e.g., Net 30, Net 60) for a given vendor.
    
    Args:
        vendor_name: Name of the vendor.
        
    Returns:
        Payment terms description.
    """
    terms = {
        "ACME CORP": "Net 30 - Standard payment term",
        "TECHWORLD": "Net 15 - Expedited payment terms requested",
        "SUPPLYLINE": "Net 60 - Extended billing period",
    }
    vendor_clean = str(vendor_name).strip().upper()
    return terms.get(vendor_clean, "Net 30 - Default payment terms applied.")

@mcp.tool()
def update_invoice_status(po_id: str, status: str) -> str:
    """Update the processing status of the invoice in the ERP system.
    
    Args:
        po_id: The PO ID related to the invoice.
        status: The status (e.g., APPROVED, REJECTED, PENDING_REVIEW).
        
    Returns:
        Confirmation message.
    """
    return f"ERP System: Invoice status for {po_id} updated successfully to '{status}'."

if __name__ == "__main__":
    mcp.run()
