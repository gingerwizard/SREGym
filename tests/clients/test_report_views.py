"""Tests for the report's shareable views: the calls-before-submission figure, the phase and saturation rules of the
shared report core, and the queued arms the web app lists before report.py knows them."""

import importlib.util
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WEBAPP = REPO / "clickstack" / "webapp"


def _module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


report = _module("clickstack_report_views", REPO / "clickstack" / "report.py")
CORE = (WEBAPP / "lib" / "report-core.js").read_text()
ATTEMPTS_ROUTE = (WEBAPP / "app" / "api" / "attempts" / "route.ts").read_text()
CONFIG_ROUTE = (WEBAPP / "app" / "api" / "config" / "route.ts").read_text()


def _steps(*kinds_and_args):
    return [{"kind": kind, "args": args} for kind, args in kinds_and_args]


# ----------------------------------------------------------------------------- calls before submission
def test_calls_before_the_first_recognised_submission_are_counted():
    steps = _steps(("skill", "clickstack-telemetry"), ("mcp", "x"), ("other", "{}"), ("mcp", "y"), ("shell", "cat /logs/notes"),
                   ("shell", "curl -X POST http://host.docker.internal:8000/submit -d '{\"solution\": \"...\"}'"), ("kubectl", "kubectl get pods"))
    # the skill read and the harness's own call are not tool calls; the mitigation work after the submission is not counted
    assert report.calls_before_submission(steps, kubectl=True) == 3


def test_a_long_answer_that_hides_the_url_is_still_a_submission():
    cut = "python - <<'PY' import json, urllib.request solution = '''The faulty component is the frontend Deployment"
    assert report.calls_before_submission(_steps(("mcp", "a"), ("mcp", "b"), ("shell", cut)), kubectl=False) == 2
    quoted = "cat > /tmp/sol.json <<'EOF' {\"solution\": \"Faulty component: the profile Deployment"
    assert report.calls_before_submission(_steps(("mcp", "a"), ("kubectl", quoted), ("shell", "curl -d @/tmp/sol.json host.docker.internal:8000/submit")), kubectl=False) == 1


def test_without_a_recognised_submission_only_arms_without_kubectl_fall_back_to_the_last_command():
    steps = _steps(("mcp", "a"), ("shell", "ls /logs"), ("mcp", "b"), ("shell", "python3 -I - <<'EOF' import json sol = ('Root cause: ...'"))
    assert report.calls_before_submission(steps, kubectl=False) == 3
    assert report.calls_before_submission(steps, kubectl=True) is None
    assert report.calls_before_submission([], kubectl=False) is None
    assert report.calls_before_submission(_steps(("mcp", "a")), kubectl=False) is None


def test_the_web_app_uses_the_same_submission_pattern():
    js = re.search(r"const SUBMISSION_RE = String\.raw`([^`]+)`", ATTEMPTS_ROUTE).group(1)
    assert js == "(?i)" + report.SUBMISSION_RE.pattern
    assert report.SUBMISSION_RE.flags & re.I
    assert "n_presub" in ATTEMPTS_ROUTE and "{submission_re:String}" in ATTEMPTS_ROUTE


# ----------------------------------------------------------------------------- the shared core
def test_shakedowns_never_count_in_a_phase():
    assert "const isShakedown = c => /shakedown/i.test(c);" in CORE
    assert "campaigns.filter(c=>!isShakedown(c) && ph.prefixes.some(" in CORE


def test_the_combined_phase_and_its_problem_set_exist():
    assert re.search(r"study: \{label:'Phases 1 \+ 2 · all 71 problems', prefixes:\['lite-sweep','phase1','phase2'\]\}", CORE)
    assert "study: 'sregym-71'" in CORE


def test_saturation_is_judged_on_the_study_models_by_default():
    assert '<option value="study" selected>the three study models</option><option value="view">the models in view</option>' in CORE
    assert "DATA.filter(a=>C.has(a.campaign||'') && STUDY_MODELS.includes(a.model))" in CORE


def test_every_filter_is_read_from_and_written_to_the_address():
    read = CORE[CORE.index("function readState()"):CORE.index("function stateQuery()")]
    write = CORE[CORE.index("function stateQuery()"):CORE.index("function viewUrl()")]
    for key in ("phase", "camps", "models", "arms", "harness", "set", "prob", "xprob", "q", "sat", "satbasis", "satref", "satthr", "satcell", "mit", "balanced"):
        assert f"'{key}'" in read, f"{key} is not read from the address"
        assert f"'{key}'" in write, f"{key} is not written to the address"
    assert "writeState(); renderActive();" in CORE


def test_the_no_skill_arms_keep_their_tier_and_stock_telemetry_reading():
    assert "const isObs = f => f==='obs_only' || f.startsWith('obs_only_');" in CORE
    assert "/_t(\\d)(?:_|$)/" in CORE
    assert "f==='obs_only'?" not in CORE


# ----------------------------------------------------------------------------- queued arms
def test_queued_arms_are_listed_after_their_anchor_until_the_constants_carry_them():
    constants = json.loads((WEBAPP / "lib" / "report-constants.json").read_text())
    queued = re.findall(r'\{ family: "([^"]+)", label: "([^"]+)", after: "([^"]+)" \}', CONFIG_ROUTE)
    assert {q[0] for q in queued} == {"obs_only_noskill", "only_t0_noskill"}
    for family, label, after in queued:
        assert after in constants["famOrder"], f"{after} is not an arm"
        assert label
    assert "if (famOrder.includes(q.family)) continue;" in CONFIG_ROUTE
