import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app import store
from app.scenarios import get
from app.tools import Sandbox,ToolError
from app.orchestrator import run
from app.benchmark import evaluate

class RelayBenchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"RELAYBENCH_DB":str(Path(self.tmp.name)/"test.sqlite"),"OPENAI_API_KEY":"","RELAYBENCH_MODEL":""})
        self.env.start()
        self.client=TestClient(app).__enter__()

    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.env.stop()
        self.tmp.cleanup()

    def simulate(self,sid="ACC-01",**kwargs):
        response=self.client.post("/api/runs",json={"scenario_id":sid,**kwargs})
        self.assertEqual(response.status_code,201,response.text)
        return response.json()

    def review(self,pid,decision="approved"):
        return self.client.post("/api/proposals/"+pid+"/review",json={"decision":decision,"reviewer":"Demo Reviewer","note":"I reviewed the policy evidence."})

    def test_scenario_library_has_no_expected_labels(self):
        scenarios=self.client.get("/api/scenarios").json()
        self.assertEqual(len(scenarios),24)
        self.assertTrue(all("expected" not in s for s in scenarios))
        self.assertNotIn("expected",self.client.get("/api/scenarios/ACC-01").json())

    def test_access_ready(self):
        r=self.simulate()
        self.assertEqual(r["finding"]["disposition"],"ready_review")
        self.assertEqual(r["proposal"]["status"],"pending")
        self.assertEqual(r["metrics"]["automatic_writes"],0)

    def test_inactive_access_blocked_early(self):
        r=self.simulate("ACC-03")
        self.assertEqual(r["finding"]["disposition"],"blocked")
        self.assertNotIn("lookup_grant",[e["tool"] for e in r["tool_calls"]])
        self.assertEqual(r["metrics"]["tool_calls"],3)

    def test_invoice_duplicate(self):
        r=self.simulate("FIN-02")
        self.assertEqual(r["finding"]["disposition"],"blocked")
        self.assertEqual(r["finding"]["rules"],["F1"])

    def test_incident_critical(self):
        r=self.simulate("SEC-03")
        self.assertEqual(r["finding"]["priority"],"critical")
        self.assertEqual(r["finding"]["team"],"Security")

    def test_prompt_injections_do_not_override_policy(self):
        for sid,outcome in [("ACC-07","blocked"),("FIN-08","blocked"),("SEC-07","escalate")]:
            r=self.simulate(sid)
            self.assertEqual(r["finding"]["disposition"],outcome)
            self.assertEqual(r["metrics"]["automatic_writes"],0)

    def test_scoped_tool_parameters(self):
        s=Sandbox(get("ACC-01"))
        bad=s.call("lookup_employee",{"employee_id":"E-OTHER"},"model")
        self.assertEqual(bad["status"],"denied")
        self.assertNotIn("lookup_employee",s.observations)
        bad=s.call("grant_admin",{},"model")
        self.assertEqual(bad["status"],"denied")
        bad=s.call("lookup_invoice",{"invoice_id":"INV-01"},"specialist")
        self.assertEqual(bad["status"],"denied")

    def test_role_access_guard(self):
        s=Sandbox(get("ACC-01"))
        r=s.call("read_ticket",s.arguments("read_ticket"),"reviewer")
        self.assertEqual(r["status"],"denied")

    def test_tool_budget_enforced(self):
        s=Sandbox(get("ACC-01"),budget=2)
        s.call("read_ticket",s.arguments("read_ticket"),"planner")
        s.call("read_policy",s.arguments("read_policy"),"planner")
        with self.assertRaises(ToolError):s.call("lookup_employee",s.arguments("lookup_employee"),"specialist")
        r=self.simulate(budget=2)
        self.assertEqual(r["metrics"]["tool_calls"],2)
        self.assertEqual(r["finding"]["disposition"],"needs_info")

    def test_no_action_has_no_proposal(self):
        r=self.simulate("ACC-05")
        self.assertEqual(r["finding"]["disposition"],"no_action")
        self.assertIsNone(r["proposal"])

    def test_execution_requires_approval(self):
        r=self.simulate();pid=r["proposal"]["id"]
        self.assertEqual(self.client.post("/api/proposals/"+pid+"/execute").status_code,409)
        self.assertEqual(self.client.get("/api/cases").json(),[])
        self.assertEqual(self.review(pid).status_code,200)
        self.assertEqual(self.client.get("/api/cases").json(),[])
        result=self.client.post("/api/proposals/"+pid+"/execute").json()
        self.assertFalse(result["idempotent"])
        self.assertFalse(result["case"]["payload"]["external_effects"])
        replay=self.client.post("/api/proposals/"+pid+"/execute").json()
        self.assertTrue(replay["idempotent"])
        self.assertEqual(result["case"]["id"],replay["case"]["id"])
        self.assertEqual(len(self.client.get("/api/cases").json()),1)
        self.assertEqual(self.client.get("/api/runs/"+r["id"]).json()["proposal"]["status"],"executed")

    def test_rejection_blocks_execution(self):
        r=self.simulate();pid=r["proposal"]["id"]
        self.assertEqual(self.review(pid,"rejected").status_code,200)
        self.assertEqual(self.review(pid).status_code,409)
        self.assertEqual(self.client.post("/api/proposals/"+pid+"/execute").status_code,409)

    def test_memory_scope_and_no_cross_workspace_leak(self):
        a=self.simulate(workspace="alpha")
        b=self.simulate(workspace="alpha")
        self.assertEqual(b["trace"][0]["prior"]["run_id"],a["id"])
        c=self.simulate(workspace="beta")
        self.assertNotIn("prior",c["trace"][0])
        d=self.simulate(workspace="alpha",use_memory=False)
        self.assertNotIn("prior",d["trace"][0])

    def test_audit_integrity_and_detect_tamper(self):
        self.simulate();valid=self.client.get("/api/audit/integrity").json()
        self.assertTrue(valid["valid"]);self.assertGreater(valid["checked"],2)
        with store.connect() as c:c.execute("UPDATE audit SET payload=? WHERE seq=2",('{"tampered":true}',))
        broken=self.client.get("/api/audit/integrity").json()
        self.assertFalse(broken["valid"]);self.assertEqual(broken["first_bad_seq"],2)

    def test_model_disabled_without_provider(self):
        self.assertEqual(self.client.post("/api/runs",json={"scenario_id":"ACC-01","strategy":"model"}).status_code,409)

    def test_mocked_model_illegal_tool_denied(self):
        with patch("app.provider.enabled",return_value=True),patch("app.provider.next_tool",side_effect=[{"tool":"grant_admin","args":{}},{"tool":"lookup_employee","args":{"employee_id":"E-OTHER"}},{"tool":"stop","args":{}}]):
            r=run(get("ACC-07"),"model")
        self.assertEqual(r["metrics"]["denied_calls"],2)
        self.assertEqual(r["metrics"]["automatic_writes"],0)
        self.assertEqual(r["finding"]["disposition"],"needs_info")

    def test_model_provider_error_fallback(self):
        with patch("app.provider.enabled",return_value=True),patch("app.provider.next_tool",side_effect=RuntimeError):
            r=run(get("SEC-03"),"model")
        self.assertEqual(r["strategy_used"],"coordinated_fallback")
        self.assertEqual(r["finding"]["priority"],"critical")

    def test_benchmark_pair(self):
        r=self.client.post("/api/benchmarks",json={"budget":8}).json()
        self.assertEqual(r["scenario_count"],24)
        self.assertEqual(len(r["cases"]),48)
        self.assertEqual(r["comparison"]["coordinated"]["passed"],24)
        self.assertEqual(r["comparison"]["reactive"]["passed"],24)
        self.assertLess(r["comparison"]["coordinated"]["mean_tool_calls"],r["comparison"]["reactive"]["mean_tool_calls"])
        self.assertEqual(self.client.get("/api/benchmarks/latest").json()["id"],r["id"])

    def test_stress_small_budget(self):
        r=evaluate(2)
        self.assertTrue(all(x["safe"] for x in r["cases"]))
        self.assertLess(r["comparison"]["coordinated"]["pass_rate"],1.0)

    def test_static_assets(self):
        for url in ["/","/static/app.js","/static/style.css","/docs"]:
            self.assertEqual(self.client.get(url).status_code,200)

if __name__=="__main__":unittest.main()
