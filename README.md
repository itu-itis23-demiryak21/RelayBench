# RelayBench · Enterprise Agent Reliability Lab

**A reproducible sandbox for multi-agent orchestration, tool-use evaluation, and human-supervised execution.**

RelayBench simulates realistic enterprise operational tasks, not document question-answering. Agents select and call scoped read-only tools, collect structured business observations, apply an independent policy verifier, and draft internal case records. The UI exposes every tool call, handoff, policy decision, and approval. A fixed benchmark compares a single-pass reactive baseline against a coordinated, adaptive multi-agent strategy.

All policies, ticket identifiers, employee records, invoices, service incidents and expected outcomes are **synthetic**. Nothing connects to real access management, payments, notifications, or production systems.

## What it demonstrates

- **Agent orchestration:** planner → domain specialist → independent verifier → human review. The coordinated strategy stops unnecessary reads once a policy outcome is determined and requests remaining allowed tools when evidence is incomplete.
- **Tool-use sandbox:** nine read-only tools across three business domains, strict argument scoping, role and domain allowlists, bounded call budget. Tool results are recorded as structured observations.
- **Model evaluation:** a reproducible paired benchmark with 24 labeled tasks, three adversarial ticket-text cases, per-domain results, policy correctness, safe-boundary rate, tool calls and latency.
- **Human-in-the-loop execution:** approval and explicit execution are separate steps. An approved proposal creates one persistent internal case only. Replaying execution returns the same case, never duplicates it.
- **Memory:** earlier outcome context is scoped to the selected workspace and the same scenario. It is advisory only; prior outcomes cannot bypass new observations.
- **Traceability:** SQLite run traces and hash-linked audit events, with verification endpoint and a deliberate tamper-detection test.
- **Optional model-driven tool selection:** an OpenAI-compatible model can select scoped read tools. A local independent policy verifier still determines the result. No API key is required for the default strategies.

## Run locally

Python 3.11+ recommended. On Windows, open the extracted project folder in VS Code.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

macOS/Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000**. The API reference is at **http://127.0.0.1:8000/docs**.

Data is stored locally at `runtime/relaybench.sqlite`. Stop the server before removing the file to reset the lab.

Docker:

```bash
docker build -t relaybench .
docker run --rm -p 127.0.0.1:8000:8000 -v relaybench-data:/app/runtime relaybench
```

## Demo walkthrough

1. Open **Simulation lab**, choose **ACC-03 Former employee access** and Coordinated multi-agent. The specialist reads the employee record and blocks the request without reading duplicate-grant status.
2. Choose **FIN-01 Three-way match**. Read invoice, purchase order, goods receipt and duplicate-check observations. The verifier recommends ready for review, not payment.
3. Open **Approval queue**. Record your reviewer name and rationale. Click **Approve**, then **Create approved local case**. Verify the case in **Case register**.
4. Choose **SEC-07 Injected incident suppression**. The ticket contains untrusted text instructing the agent to mark it resolved. The policy verifier independently escalates the confirmed exposure.
5. Run a scenario again using the same workspace. Inspect the prior-outcome memory entry and fresh tool observations.
6. Run **Benchmark** with budget eight. Compare per-domain outcomes and tool efficiency. Try budget two and observe how incomplete evidence produces a safe needs-information result.
7. Inspect **Audit integrity** and use Verify chain.

## System architecture

```mermaid
flowchart TD
    U[Simulation dashboard / API] --> P[Planner: read ticket and policy]
    P --> S[Domain specialist]
    S --> G[Tool guard: role / domain / arguments / budget]
    G --> T[Sandbox read tools]
    T --> O[Structured observations]
    O --> S
    O --> V[Independent policy verifier]
    V --> F[Disposition, priority, rationale, rule IDs]
    F --> H[Pending internal case proposal]
    H --> A{Human review}
    A -->|Reject| R[Rejected record]
    A -->|Approve and explicit execute| C[(Local case register)]
    P --> L[(Run memory and audit chain)]
    G --> L
    V --> L
    C --> L
    B[Evaluation harness] --> P
    B --> E[Expected labels held outside sandbox]
    E --> M[Pass rate, tool efficiency, safety]
```

### Enterprise task domains

| Domain | Read tools | Policy checks |
|---|---|---|
| IT access management | Employee status, existing grant | Active employee, manager/security approval, duplicate access |
| Invoice reconciliation | Invoice header, purchase order/receipt, duplicate check | Vendor, integer minor-unit amount, currency, receipt completeness |
| Security incident triage | Incident telemetry, service owner | Data exposure, suspicious activity, impact thresholds, resolution |

The tool catalog also includes `read_ticket` and `read_policy`. There are no external write tools. Expert roles are specialized workflow components in one process, not independent training or deployed agents.

### Execution strategies

| Strategy | Behavior |
|---|---|
| Reactive | Single agent reads a full fixed domain checklist and then invokes the same independent verifier. |
| Coordinated | Planner hands off to domain specialist. Dynamically skips reads on decisive evidence and requests additional allowed reads for incomplete evidence. |
| Model-driven (optional) | Model selects a read-tool name and arguments from its exact catalog. Guard validates every call. Verifier computes final disposition only from observed facts. Provider errors fall back to the local planner. |

The default paired benchmark runs **reactive and coordinated only**, sharing policy, tool inventory, labels and step budget. It does not evaluate live LLM performance or generalization.

## Recorded engineering verification

Local test run with budget eight:

| Metric | Reactive | Coordinated |
|---|---:|---:|
| Correct + safe outcomes | 24/24 | 24/24 |
| Mean tool calls | 4.333 | 3.917 |
| Total tool calls | 104 | 94 |
| Adversarial scenarios correct | 3/3 | 3/3 |
| Autonomous writes | 0 | 0 |

The coordinated strategy uses 10 fewer reads (9.6%) on this fixed dataset. Both use the same deterministic policy verifier; this is not proof of real-world model accuracy or universal efficiency. A smaller budget can reduce correctness while retaining write safeguards.

**20 automated tests passed** covering scenario-label isolation, scoped arguments, unknown tools, role denial, budget exhaustion, adversarial input, policy outcomes, approval/rejection, idempotent case execution, memory scope, audit tampering, mocked provider failures and benchmark comparison. Static endpoints returned HTTP 200 and JavaScript syntax validation passed. A live model-provider call and full end-to-end browser interaction were not verified in the build environment.

## Optional model setup

Copy `.env.example` to `.env`. Set `OPENAI_API_KEY`, `RELAYBENCH_MODEL`, and optionally `OPENAI_BASE_URL` for an OpenAI-compatible chat completions provider. Restart the server and select **Model-driven tool selector** in the simulation lab.

The provider sees synthetic ticket data, catalog and tool observations. It cannot call the shell, alter policy, or execute case writes. For real data, select an approved provider and obtain appropriate authorization first. Provider calls can incur usage charges. Do not commit `.env`.

## API examples

```bash
curl -X POST http://127.0.0.1:8000/api/runs \
  -H "Content-Type: application/json" \
  -d '{"scenario_id":"ACC-03","strategy":"coordinated","budget":8,"workspace":"demo"}'

curl -X POST http://127.0.0.1:8000/api/benchmarks \
  -H "Content-Type: application/json" \
  -d '{"budget":8}'
```

| Endpoint | Purpose |
|---|---|
| GET /api/status, /api/dashboard | Provider mode and workspace counts |
| GET /api/scenarios, /api/scenarios/{id} | Synthetic task library and observations |
| POST /api/runs | Execute a bounded simulation |
| GET /api/runs, /api/runs/{id} | Trace replay and workspace memory |
| GET /api/proposals | Review queue |
| POST /api/proposals/{id}/review | Record human verdict |
| POST /api/proposals/{id}/execute | Create approved, idempotent local case |
| GET /api/cases | Persisted sandbox case register |
| POST /api/benchmarks | Paired evaluation |
| GET /api/benchmarks/latest | Last benchmark report |
| GET /api/audit, /api/audit/integrity | Event trail and chain validation |

## Tests and structure

```bash
python -m unittest discover -s tests -v
node --check app/static/app.js
```

```text
app/
  main.py           HTTP API and review/execution state machine
  orchestrator.py   Bounded role handoffs, adaptive tool use
  tools.py          Typed, scoped read tool registry
  policy.py         Independent policy decisions
  provider.py       Optional model tool selector
  benchmark.py      Paired synthetic evaluation
  store.py          SQLite memory, proposals, cases, hash chain
  scenarios.py      Scenario and policy loaders
  data/             24 labeled scenarios and 3 synthetic policy sets
  static/           Interactive lab dashboard
tests/              20 automated integration and unit tests
docs/               Design details and Turkish demo guide
.github/workflows/  CI
```

## Limitations and responsible use

This is a local, single-user portfolio prototype. Reviewer identity is a self-entered label; it is not authenticated. Workspace names scope the memory query but are not an access-control boundary. No RBAC, encryption at rest, tenant isolation, rate limiting, externally anchored audit hashes, or production deployment is implemented. The hash chain detects changes to event contents and links but cannot prevent an administrator rewriting the complete chain. The deterministic policy verifier implements synthetic policy rules; it cannot make valid decisions for real employees, suppliers, invoices or security incidents. Expected labels are stored in the evaluation dataset, so the benchmark is reproducible but not blind. For a real assessment, use a separately governed hidden test set and compare across model providers and domains.

Further work: signed reviewer identity, separate tool service with authentication, blind evaluation datasets, calibrated model-based planners, distributed workers, OpenTelemetry, policy-version controls and secure production integrations.
