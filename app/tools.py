"""Typed allowlisted read tools. No network, shell, or production connector exists."""
from copy import deepcopy
from dataclasses import dataclass
from time import perf_counter
from .scenarios import policies

@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    key: str | None
    domains: tuple[str,...]
    argument: str | None = None

SPECS=[
    ToolSpec("read_ticket","Read the task ticket.",None,("access","invoice","incident"),"ticket_id"),
    ToolSpec("read_policy","Read the domain policy rule set.",None,("access","invoice","incident"),"domain"),
    ToolSpec("lookup_employee","Read the employee status.","employee",("access",),"employee_id"),
    ToolSpec("lookup_grant","Check existing access.","grant",("access",),"system"),
    ToolSpec("lookup_invoice","Read invoice header.","invoice",("invoice",),"invoice_id"),
    ToolSpec("lookup_purchase_order","Read order and goods receipt.","purchase_order",("invoice",),"po_id"),
    ToolSpec("check_duplicate","Look for duplicate invoice.","duplicate",("invoice",),"invoice_id"),
    ToolSpec("inspect_incident","Read incident telemetry.","signals",("incident",),"ticket_id"),
    ToolSpec("inspect_service","Read service ownership.","service",("incident",),"service_id"),
]
REGISTRY={t.name:t for t in SPECS}
DOMAIN={"access":["lookup_employee","lookup_grant"],"invoice":["lookup_invoice","check_duplicate","lookup_purchase_order"],"incident":["inspect_incident","inspect_service"]}

class ToolError(Exception): pass

class Sandbox:
    def __init__(self,scenario,budget=8):
        self.domain=scenario["domain"]
        self.ticket=deepcopy(scenario["ticket"])
        self.records=deepcopy(scenario["records"])
        # The agent-visible sandbox deliberately does not retain expected evaluation labels.
        self.budget=budget
        self.calls=[]
        self.observations={}
        self.denied=0

    def allowed(self):
        return [s for s in SPECS if self.domain in s.domains]

    def arguments(self,name):
        spec=REGISTRY[name]
        key=spec.argument
        value=self.domain if key=="domain" else self.ticket["id"] if key=="ticket_id" else self.ticket.get(key)
        return {key:value}

    def tool_catalog(self):
        return [{"name":s.name,"description":s.description,"arguments":self.arguments(s.name)} for s in self.allowed()]

    def call(self,name,args,role):
        started=perf_counter()
        if len(self.calls)>=self.budget:
            raise ToolError("Tool budget exhausted.")
        status="ok";error=None;value=None
        try:
            spec=REGISTRY.get(name)
            if role not in {"planner","specialist","reactive","model"}:
                raise ToolError("Role cannot call tools.")
            if not spec or self.domain not in spec.domains:
                raise ToolError("Tool not allowlisted for this domain.")
            if not isinstance(args,dict) or args!=self.arguments(name):
                raise ToolError("Arguments do not match the scoped ticket identifiers.")
            if name=="read_ticket": value=deepcopy(self.ticket)
            elif name=="read_policy":value=deepcopy(policies()[self.domain])
            else:value=deepcopy(self.records.get(spec.key))
            self.observations[name]=value
        except ToolError as e:
            status="denied";error=str(e);self.denied+=1
        event={"step":len(self.calls)+1,"role":role,"tool":str(name)[:80],"args":deepcopy(args) if isinstance(args,dict) else {},
               "status":status,"observation":value,"error":error,"duration_ms":round((perf_counter()-started)*1000,3)}
        self.calls.append(event)
        return event

    def observed(self,name):
        return name in self.observations
