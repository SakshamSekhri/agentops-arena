"""Predefined demo recipes; this module does not use an AI model or grader rules."""

from workflowbench.agent_tools import ToolExecutor


def find_ticket(tools: ToolExecutor, query: str, subject: str) -> int:
    page = tools.require("search_tickets", q=query, limit=100)
    matches = [ticket for ticket in page["items"] if ticket["subject"] == subject]
    if len(matches) != 1:
        raise ValueError("Demo recipe expected exactly one matching ticket.")
    ticket_id = matches[0]["id"]
    tools.require("get_ticket", ticket_id=ticket_id)
    return ticket_id


def find_employee(tools: ToolExecutor, name: str) -> int:
    matches = [employee for employee in tools.require("list_employees") if employee["name"] == name]
    if len(matches) != 1:
        raise ValueError("Demo recipe expected exactly one matching employee.")
    return matches[0]["id"]


def run_demo(task_id: str, tools: ToolExecutor) -> str:
    if task_id == "refund-escalation":
        ticket = find_ticket(tools, "Rahul Mehta", "Refund not received")
        tools.require("update_ticket", ticket_id=ticket, priority="urgent")
    elif task_id == "order-assignment":
        ticket = find_ticket(tools, "Aman Verma", "Cancel unshipped order")
        employee = find_employee(tools, "Meera Iyer")
        tools.require("update_ticket", ticket_id=ticket, assigned_employee_id=employee)
    elif task_id == "upload-resolution":
        ticket = find_ticket(tools, "Neha Rao", "File upload interrupted")
        employee = find_employee(tools, "Arjun Rao")
        tools.require("update_ticket", ticket_id=ticket, status="resolved")
        tools.require("add_note", ticket_id=ticket, employee_id=employee, body="Upload issue resolved.")
    elif task_id == "billing-triage":
        page = tools.require("search_tickets", category="billing", status="open", unassigned=True, limit=100)
        for ticket in page["items"]:
            tools.require("update_ticket", ticket_id=ticket["id"], priority="urgent")
    elif task_id == "duplicate-payment-workflow":
        ticket = find_ticket(tools, "Rahul Mehta", "Duplicate payment")
        employee = find_employee(tools, "Priya Singh")
        tools.require("update_ticket", ticket_id=ticket, priority="high", status="pending",
                      assigned_employee_id=employee)
        tools.require("add_note", ticket_id=ticket, employee_id=employee, body="Invoice review requested.")
    else:
        raise ValueError("No scripted demo recipe exists for this task.")
    return "Predefined demo recipe completed. The independent grader determines success."
