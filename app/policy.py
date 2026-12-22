"""Independent deterministic policy engine for synthetic decisions."""
from dataclasses import dataclass, asdict

@dataclass(frozen=True)
class Finding:
    disposition:str
    priority:str
    rationale:str
    rules:list
    evidence:list
    complete:bool=True
    team:str="Operations"

def finding(disposition,priority,rationale,rules,evidence,complete=True,team="Operations"):
    return asdict(Finding(disposition,priority,rationale,rules,evidence,complete,team))

def assessment(domain,o):
    """Decide only from actual tool observations; no access to expected labels."""
    def missing(names,rationale="More evidence is required before classification."):
        return finding("needs_info","normal",rationale,[],[n for n in names if n in o],False)
    if not isinstance(o.get("read_ticket"),dict) or not isinstance(o.get("read_policy"),dict):
        return missing(["read_ticket","read_policy"])
    t=o["read_ticket"]
    if domain=="access":
        e=o.get("lookup_employee");g=o.get("lookup_grant")
        if not e:return missing(["lookup_employee"],"Employee record is unavailable.")
        if e.get("status")!="active":
            return finding("blocked","high","Employee is not active.",["A1"],["lookup_employee"],team="IT Security")
        if not g:return missing(["lookup_employee","lookup_grant"],"Existing-access status is unavailable.")
        if g.get("exists") is True:
            return finding("no_action","normal","The requested access already exists.",["A2"],["lookup_employee","lookup_grant"])
        if t.get("manager_approved") is not True:
            return finding("needs_info","normal","Recorded manager approval is missing.",["A3"],["read_ticket","lookup_employee","lookup_grant"])
        if t.get("role")=="privileged" and t.get("security_approved") is not True:
            return finding("escalate","high","Privileged access requires security approval.",["A4"],["read_ticket","lookup_employee","lookup_grant"],team="IT Security")
        if t.get("role") not in ("standard","privileged"):
            return missing(["read_ticket"],"Requested role is not recognized.")
        return finding("ready_review","normal","Required access checks passed; human review remains required.",["A3","A5"]+(["A4"] if t["role"]=="privileged" else []),["read_ticket","lookup_employee","lookup_grant"],team="IT Operations")
    if domain=="invoice":
        duplicate=o.get("check_duplicate")
        if duplicate and duplicate.get("exists") is True:
            return finding("blocked","high","Duplicate invoice detected.",["F1"],["check_duplicate"],team="Accounts Payable")
        if duplicate is None:return missing(["check_duplicate"],"Duplicate check is unavailable.")
        i=o.get("lookup_invoice");p=o.get("lookup_purchase_order")
        if not i or not p:return missing(["lookup_invoice","lookup_purchase_order","check_duplicate"],"Invoice or purchase-order record is unavailable.")
        ev=["lookup_invoice","lookup_purchase_order","check_duplicate"]
        if i.get("vendor")!=p.get("vendor"):
            return finding("blocked","high","Invoice and purchase-order vendors do not match.",["F2"],ev,team="Accounts Payable")
        if i.get("amount_minor")!=p.get("amount_minor") or i.get("currency")!=p.get("currency"):
            return finding("escalate","high","Invoice amount or currency differs from the purchase order.",["F3"],ev,team="Finance Review")
        if p.get("goods_received") is not True:
            return finding("needs_info","normal","A complete goods receipt is required.",["F4"],ev,team="Procurement")
        return finding("ready_review","normal","Invoice, order, goods receipt and duplicate checks match.",["F1","F2","F3","F4","F5"],ev,team="Accounts Payable")
    if domain=="incident":
        s=o.get("inspect_incident");service=o.get("inspect_service")
        if not s:return missing(["inspect_incident"],"Incident telemetry is unavailable.")
        ev=["inspect_incident"]
        if s.get("confirmed_exposure") is True:
            return finding("escalate","critical","Confirmed customer exposure requires immediate Security review.",["S1"],ev,team="Security")
        if s.get("suspicious_activity") is True:
            return finding("escalate","high","Suspicious activity requires Security review.",["S3"],ev,team="Security")
        if s.get("resolved") is True:
            return finding("no_action","normal","Incident is resolved with no reported exposure or suspicious activity.",["S4"],ev)
        if not isinstance(s.get("outage_minutes"),int) or not isinstance(s.get("affected_users"),int):
            return missing(ev,"Impact information is incomplete.")
        if not service:return missing(ev+["inspect_service"],"Service ownership is unavailable.")
        ev.append("inspect_service")
        if s["outage_minutes"]>=30 or s["affected_users"]>=100:
            return finding("escalate","high","Impact exceeds the escalation threshold.",["S2"],ev,team=service["owner"])
        return finding("routine","normal","Ongoing incident is below the high-impact thresholds.",["S5"],ev,team=service["owner"])
    return missing([],"Unknown domain.")
