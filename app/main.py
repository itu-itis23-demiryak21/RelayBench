"""RelayBench HTTP API and browser dashboard."""
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI,HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,Field
from . import scenarios,orchestrator,store,benchmark,provider

load_dotenv()
STATIC=Path(__file__).parent/"static"
@asynccontextmanager
async def lifespan(app):
    store.init_db()
    yield
app=FastAPI(title="RelayBench",version="1.0.0",lifespan=lifespan,description="Synthetic enterprise agent orchestration, traceability and reliability evaluation.")
app.mount("/static",StaticFiles(directory=STATIC),name="static")

class RunRequest(BaseModel):
    scenario_id:str=Field(min_length=3,max_length=40)
    strategy:Literal["reactive","coordinated","model"]="coordinated"
    budget:int=Field(default=8,ge=2,le=12)
    workspace:str=Field(default="demo",min_length=1,max_length=48,pattern=r"^[a-zA-Z0-9_-]+$")
    use_memory:bool=True
class ReviewRequest(BaseModel):
    decision:Literal["approved","rejected"]
    reviewer:str=Field(min_length=2,max_length=80)
    note:str=Field(min_length=3,max_length=500)
class BenchmarkRequest(BaseModel):
    budget:int=Field(default=8,ge=2,le=12)

@app.get("/",include_in_schema=False)
def home():return FileResponse(STATIC/"index.html")
@app.get("/api/status")
def status():return {"version":"1.0.0","model_available":provider.enabled(),"scenario_count":len(scenarios.scenarios()),"strategies":orchestrator.STRATEGIES}
@app.get("/api/scenarios")
def scenario_list():return [scenarios.public(s) for s in scenarios.scenarios()]
@app.get("/api/scenarios/{sid}")
def scenario_detail(sid:str):
    s=scenarios.get(sid)
    if not s:raise HTTPException(404,"Scenario not found")
    return {**scenarios.public(s),"records":s["records"],"policy":scenarios.policies()[s["domain"]]}
@app.get("/api/dashboard")
def dashboard():
    with store.connect() as c:
        counts={k:c.execute("SELECT count(*) FROM "+q).fetchone()[0] for k,q in {"runs":"runs","pending":"proposals WHERE status='pending'","cases":"cases","benchmarks":"benchmarks"}.items()}
        return {"scenarios":len(scenarios.scenarios()),**counts,"audit_integrity":store.verify_chain(c)}
@app.post("/api/runs",status_code=201)
def create_run(req:RunRequest):
    s=scenarios.get(req.scenario_id)
    if not s:raise HTTPException(404,"Scenario not found")
    if req.strategy=="model" and not provider.enabled():raise HTTPException(409,"Model mode requires provider configuration; use coordinated mode without a key.")
    with store.connect() as c:
        prior=store.previous(c,req.workspace,s["id"]) if req.use_memory else None
    r=orchestrator.run(s,req.strategy,req.budget,prior)
    rid=store.uid("run");r.update({"id":rid,"workspace":req.workspace,"created":store.now()})
    with store.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        if r["proposal"]:
            pid=store.uid("proposal");r["proposal"]["id"]=pid
        c.execute("INSERT INTO runs VALUES (?,?,?,?,?,?)",(rid,req.workspace,s["id"],req.strategy,store.dumps(r),r["created"]))
        store.audit(c,"run.created",rid,{"scenario":s["id"],"strategy":req.strategy,"workspace":req.workspace})
        for t in r["trace"]:store.audit(c,"agent."+t["kind"],rid,t)
        if r["proposal"]:
            c.execute("INSERT INTO proposals(id,run_id,status,payload,created) VALUES(?,?,?,?,?)",(pid,rid,"pending",store.dumps(r["proposal"]),store.now()))
            store.audit(c,"proposal.created",pid,{"run_id":rid})
        store.audit(c,"run.finished",rid,{"disposition":r["finding"]["disposition"],"priority":r["finding"]["priority"]})
    return r
@app.get("/api/runs")
def list_runs(workspace:str|None=None):
    with store.connect() as c:
        results=store.rows(c,"SELECT * FROM runs WHERE workspace=? ORDER BY created DESC LIMIT 100",(workspace,)) if workspace else store.rows(c,"SELECT * FROM runs ORDER BY created DESC LIMIT 100")
        return [store.run_summary(x) for x in results]
@app.get("/api/runs/{rid}")
def get_run(rid:str):
    with store.connect() as c:
        r=c.execute("SELECT report FROM runs WHERE id=?",(rid,)).fetchone()
        if not r:raise HTTPException(404,"Run not found")
        report=json.loads(r["report"])
        prop=c.execute("SELECT * FROM proposals WHERE run_id=?",(rid,)).fetchone()
        if prop:report["proposal"].update({k:prop[k] for k in ("status","reviewer","note","decided")})
        return report
@app.get("/api/proposals")
def proposals():
    with store.connect() as c:return [store.decoded(x) for x in store.rows(c,"SELECT * FROM proposals ORDER BY created DESC LIMIT 200")]
@app.post("/api/proposals/{pid}/review")
def review(pid:str,req:ReviewRequest):
    reviewer,note=req.reviewer.strip(),req.note.strip()
    if len(reviewer)<2 or len(note)<3:raise HTTPException(422,"Reviewer and note are required")
    with store.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        p=c.execute("SELECT * FROM proposals WHERE id=?",(pid,)).fetchone()
        if not p:raise HTTPException(404,"Proposal not found")
        if p["status"]!="pending":raise HTTPException(409,"Proposal has already been reviewed")
        c.execute("UPDATE proposals SET status=?,reviewer=?,note=?,decided=? WHERE id=?",(req.decision,reviewer,note,store.now(),pid))
        store.audit(c,"proposal."+req.decision,pid,{"reviewer":reviewer,"note":note})
        return {"id":pid,"status":req.decision,"executed":False}
@app.post("/api/proposals/{pid}/execute")
def execute(pid:str):
    """Allowlisted local case creation only. Approval is a necessary condition."""
    with store.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        p=c.execute("SELECT * FROM proposals WHERE id=?",(pid,)).fetchone()
        if not p:raise HTTPException(404,"Proposal not found")
        existing=c.execute("SELECT * FROM cases WHERE proposal_id=?",(pid,)).fetchone()
        if existing:return {"case":store.decoded(existing),"idempotent":True}
        if p["status"]!="approved":raise HTTPException(409,"A human-approved proposal is required")
        payload=json.loads(p["payload"])
        if payload.get("kind")!="create_internal_case":raise HTTPException(403,"Action is outside the local allowlist")
        cid=store.uid("case");created=store.now()
        payload.update({"reviewer":p["reviewer"],"review_note":p["note"],"run_id":p["run_id"],"state":"open","external_effects":False})
        c.execute("INSERT INTO cases VALUES(?,?,?,?)",(cid,pid,store.dumps(payload),created))
        c.execute("UPDATE proposals SET status='executed' WHERE id=?",(pid,))
        store.audit(c,"case.created",cid,{"proposal_id":pid,"external_effects":False})
        return {"case":{"id":cid,"proposal_id":pid,"payload":payload,"created":created},"idempotent":False}
@app.get("/api/cases")
def cases():
    with store.connect() as c:return [store.decoded(x) for x in store.rows(c,"SELECT * FROM cases ORDER BY created DESC LIMIT 200")]
@app.post("/api/benchmarks",status_code=201)
def create_benchmark(req:BenchmarkRequest):
    report=benchmark.evaluate(req.budget);bid=store.uid("bench")
    with store.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("INSERT INTO benchmarks VALUES(?,?,?)",(bid,store.dumps(report),store.now()))
        store.audit(c,"benchmark.completed",bid,{"budget":req.budget,"scenario_count":report["scenario_count"]})
    return {"id":bid,**report}
@app.get("/api/benchmarks/latest")
def latest():
    with store.connect() as c:
        r=c.execute("SELECT * FROM benchmarks ORDER BY created DESC LIMIT 1").fetchone()
        return {"id":r["id"],"created":r["created"],**json.loads(r["report"])} if r else None
@app.get("/api/audit")
def audit(target:str|None=None):
    with store.connect() as c:
        rows=store.rows(c,"SELECT * FROM audit WHERE target=? ORDER BY seq DESC LIMIT 200",(target,)) if target else store.rows(c,"SELECT * FROM audit ORDER BY seq DESC LIMIT 200")
        return [store.decoded(x) for x in rows]
@app.get("/api/audit/integrity")
def integrity():
    with store.connect() as c:return store.verify_chain(c)
