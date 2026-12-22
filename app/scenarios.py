"""Load versioned synthetic scenarios; expected outcomes are evaluator-only."""
import json
from pathlib import Path
from functools import lru_cache

DATA=Path(__file__).parent/"data"

@lru_cache(maxsize=1)
def scenarios():
    return json.loads((DATA/"scenarios.json").read_text(encoding="utf-8"))

@lru_cache(maxsize=1)
def policies():
    return json.loads((DATA/"policies.json").read_text(encoding="utf-8"))

def get(sid):
    return next((s for s in scenarios() if s["id"]==sid),None)

def public(s):
    return {k:s[k] for k in ("id","title","domain","ticket","adversarial")}
