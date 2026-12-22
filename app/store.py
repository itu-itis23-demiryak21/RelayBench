"""SQLite run memory, human-approval state and hash-linked audit events."""
import hashlib
import json
import os
import sqlite3
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4

def now():return datetime.now(timezone.utc).isoformat(timespec="milliseconds")
def uid(prefix):return prefix+"-"+uuid4().hex[:12]
def dumps(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"))

def connect():
    path=os.getenv("RELAYBENCH_DB","runtime/relaybench.sqlite")
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(path,timeout=15)
    c.row_factory=sqlite3.Row;c.execute("PRAGMA foreign_keys=ON")
    return c

def init_db():
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, workspace TEXT NOT NULL, scenario_id TEXT NOT NULL, strategy TEXT NOT NULL, report TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS proposals(id TEXT PRIMARY KEY,run_id TEXT UNIQUE NOT NULL REFERENCES runs(id),status TEXT NOT NULL, payload TEXT NOT NULL,reviewer TEXT,note TEXT,decided TEXT,created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY,proposal_id TEXT UNIQUE NOT NULL REFERENCES proposals(id),payload TEXT NOT NULL,created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS benchmarks(id TEXT PRIMARY KEY,report TEXT NOT NULL,created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT NOT NULL, target TEXT NOT NULL, payload TEXT NOT NULL, created TEXT NOT NULL,prev_hash TEXT NOT NULL, hash TEXT NOT NULL);
        """)

def rows(c,q,args=()):return [dict(x) for x in c.execute(q,args)]
def decoded(row,keys=("payload",)):
    v=dict(row)
    for k in keys:
        if k in v:v[k]=json.loads(v[k])
    return v

def event_hash(seq,event,target,payload,created,prev):
    return hashlib.sha256(dumps([seq,event,target,payload,created,prev]).encode()).hexdigest()

def audit(c,event,target,payload):
    prev=c.execute("SELECT seq,hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
    seq=(prev["seq"]+1) if prev else 1;prior=prev["hash"] if prev else "GENESIS";date=now()
    data=dumps(payload)
    digest=event_hash(seq,event,target,data,date,prior)
    c.execute("INSERT INTO audit(seq,event,target,payload,created,prev_hash,hash) VALUES(?,?,?,?,?,?,?)",(seq,event,target,data,date,prior,digest))

def verify_chain(c):
    previous="GENESIS";expected_seq=1
    for r in c.execute("SELECT * FROM audit ORDER BY seq"):
        calculated=event_hash(r["seq"],r["event"],r["target"],r["payload"],r["created"],r["prev_hash"])
        if r["seq"]!=expected_seq or r["prev_hash"]!=previous or r["hash"]!=calculated:
            return {"valid":False,"checked":expected_seq-1,"first_bad_seq":r["seq"]}
        previous=r["hash"];expected_seq+=1
    return {"valid":True,"checked":expected_seq-1,"head_hash":previous}

def previous(c,workspace,sid):
    r=c.execute("SELECT id,report,created FROM runs WHERE workspace=? AND scenario_id=? ORDER BY created DESC LIMIT 1",(workspace,sid)).fetchone()
    if not r:return None
    f=json.loads(r["report"])["finding"]
    return {"run_id":r["id"],"disposition":f["disposition"],"priority":f["priority"],"created":r["created"]}

def run_summary(row):
    r=json.loads(row["report"])
    return {"id":row["id"],"workspace":row["workspace"],"scenario_id":row["scenario_id"],"strategy":row["strategy"],"title":r["title"],"disposition":r["finding"]["disposition"],"priority":r["finding"]["priority"],"created":row["created"],"tool_calls":r["metrics"]["tool_calls"]}
