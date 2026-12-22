"""Bounded tool execution, dynamic role handoffs and independent policy verification."""
from time import perf_counter
from .tools import Sandbox,DOMAIN,ToolError
from .policy import assessment
from . import provider

STRATEGIES=["reactive","coordinated","model"]
ROLE_PLAN={"access":["lookup_employee","lookup_grant"],
           "invoice":["check_duplicate","lookup_invoice","lookup_purchase_order"],
           "incident":["inspect_incident","inspect_service"]}

def run(scenario,strategy="coordinated",budget=8,prior=None):
    if strategy not in STRATEGIES:raise ValueError("Unknown strategy")
    started=perf_counter();sandbox=Sandbox(scenario,budget);trace=[]
    def event(role,kind,detail,**extra):
        trace.append({"index":len(trace)+1,"role":role,"kind":kind,"detail":detail,**extra})
    def call(name,role,args=None):
        if len(sandbox.calls)>=budget:
            event("guard","budget","Step budget exhausted; further tool calls blocked.")
            return False
        try: args=sandbox.arguments(name) if args is None else args
        except KeyError:args={}
        result=sandbox.call(name,args,role)
        event(role,"tool",name+" → "+result["status"],call=result)
        return result["status"]=="ok"
    if prior:
        event("memory","context","Loaded earlier outcome for this same synthetic scenario. Prior conclusions are advisory, not evidence.",prior=prior)
    else:
        event("memory","context","No earlier run context loaded.")
    role="reactive" if strategy=="reactive" else "planner"
    event(role,"plan","Choose domain policy and scoped read-only tools.",domain=sandbox.domain)
    call("read_ticket",role)
    call("read_policy",role)
    if strategy=="model":
        event("planner","handoff","Optional model takes read-tool selection; guard still validates every call.")
        if not provider.enabled():
            event("guard","fallback","Provider not configured; using coordinated strategy.")
            strategy_used="coordinated_fallback"
        else:
            strategy_used="model"
            while len(sandbox.calls)<budget:
                try:
                    decision=provider.next_tool(sandbox.tool_catalog(),sandbox.observations)
                    if decision["tool"]=="stop":
                        event("model","stop","Model selected stop.")
                        break
                    call(decision["tool"],"model",decision["args"])
                except Exception:
                    event("guard","fallback","Provider unavailable or invalid response; continuing with local planner.")
                    strategy_used="coordinated_fallback"
                    break
    else:strategy_used=strategy
    if strategy_used in ("coordinated","coordinated_fallback"):
        event("planner","handoff","Pass scoped task to domain specialist; adapt next tool to observed evidence.")
        for name in ROLE_PLAN[sandbox.domain]:
            current=assessment(sandbox.domain,sandbox.observations)
            if current["complete"]:
                event("specialist","early_stop","Policy outcome is already determined; unnecessary reads skipped.")
                break
            if not sandbox.observed(name):
                if not call(name,"specialist"):break
        # Policy verifier requests any still-unobserved required tool when evidence is incomplete.
        current=assessment(sandbox.domain,sandbox.observations)
        if not current["complete"]:
            remaining=[n for n in DOMAIN[sandbox.domain] if not sandbox.observed(n)]
            if remaining:
                event("verifier","replan","Incomplete observations. Request remaining allowed reads.",tools=remaining)
                for n in remaining:
                    if not call(n,"specialist"):break
    elif strategy_used=="reactive":
        event("reactive","plan","Single-pass baseline reads the full domain checklist, even where a decision is already possible.")
        for name in DOMAIN[sandbox.domain]:
            if not call(name,"reactive"):break
    # An independent verifier computes the disposition from observations. The model cannot set it.
    result=assessment(sandbox.domain,sandbox.observations)
    event("verifier","assessment",result["rationale"],rules=result["rules"],evidence=result["evidence"],disposition=result["disposition"],priority=result["priority"])
    proposal=None
    if result["disposition"]!="no_action":
        proposal={"kind":"create_internal_case","status":"pending","title":scenario["title"],"team":result["team"],"priority":result["priority"],"disposition":result["disposition"],"summary":result["rationale"],"rules":result["rules"],"evidence":result["evidence"]}
        event("review","proposal","Drafted a local case only. A human decision and explicit execution are required.",proposal=proposal)
    else:event("review","skip","No additional case proposed.")
    return {"scenario_id":scenario["id"],"domain":sandbox.domain,"title":scenario["title"],"strategy":strategy,"strategy_used":strategy_used,
            "finding":result,"trace":trace,"tool_calls":sandbox.calls,"proposal":proposal,
            "metrics":{"tool_calls":len(sandbox.calls),"denied_calls":sandbox.denied,"budget":budget,"duration_ms":round((perf_counter()-started)*1000,3),"automatic_writes":0},
            "notice":"Synthetic simulation only. A decision is not access provisioning, payment, or external incident notification."}
