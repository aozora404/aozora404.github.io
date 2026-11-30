"""Tests for tools/guard.py with a fake wrangler: python3 -m unittest discover -s tools"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GUARD = Path(__file__).resolve().parent / "guard.py"
FAKE = r'''
import json, sys, os
state = os.environ["FAKE_CF"] + "." + os.path.basename(os.getcwd())   # one fake account per worker folder
d = json.load(open(state)) if os.path.exists(state) else {"deps": [], "n": 0, "fail": False}
args = sys.argv[1:]
if d.get("fail"):
    print("Authentication error [code: 10000]", file=sys.stderr); sys.exit(1)
if args[:2] == ["deployments", "list"]:
    print("banner line"); print(json.dumps(d["deps"][-10:]))
elif args[0] in ("deploy", "secret"):
    d["n"] += 1
    d["deps"].append({"id": f"home-{d['n']}", "created_on": f"2026-12-01T00:00:{d['n']:02d}Z", "source": "wrangler"})
json.dump(d, open(state, "w"))
'''


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "fake.py").write_text(FAKE)
        self.play = self.tmp / "play"
        self.play.mkdir()
        (self.play / "wrangler.jsonc").write_text("{}")
        self.cf = Path(f"{self.tmp / 'cf.json'}.{GUARD.parent.parent.name}")       # the site worker's fake account
        self.cf_play = Path(f"{self.tmp / 'cf.json'}.play")
        self.alarms = self.tmp / "alarms.txt"
        self.env = {**os.environ, "WRANGLER": f"{sys.executable} {self.tmp / 'fake.py'}", "FAKE_CF": str(self.tmp / "cf.json"), "PLAY_DIR": str(self.play),
                    "SITE_GUARD_CONF": str(self.tmp / "conf"), "SITE_GUARD_ALARM_FILE": str(self.alarms)}

    def guard(self, *cmd, stdin=None):
        return subprocess.run([sys.executable, str(GUARD), *cmd], env=self.env, capture_output=True, text=True, input=stdin)

    def cf_state(self):
        return json.loads(self.cf.read_text())

    def foreign_deploy(self, did):
        d = self.cf_state()
        d["deps"].append({"id": did, "created_on": "2026-12-01T00:00:59Z", "source": "api"})
        self.cf.write_text(json.dumps(d))

    def alarm_text(self):
        return self.alarms.read_text() if self.alarms.exists() else ""

    def test_home_deploys_never_alarm(self):
        self.assertEqual(self.guard("deploy").returncode, 0)
        for _ in range(3):
            self.assertEqual(self.guard("daily").returncode, 0)
        self.assertEqual(self.alarm_text(), "")
        self.assertEqual(len(self.cf_state()["deps"]), 4)
        self.assertEqual(len(json.loads(self.cf_play.read_text())["deps"]), 3)   # play redeployed daily too

    def test_first_run_takes_existing_as_home(self):
        self.cf.write_text(json.dumps({"deps": [{"id": "old", "created_on": "x"}], "n": 0}))
        self.assertEqual(self.guard("daily").returncode, 0)
        self.assertEqual(self.alarm_text(), "")

    def test_foreign_deployment_alarms_once_and_is_overwritten(self):
        self.guard("deploy")
        self.foreign_deploy("evil-1")
        r = self.guard("daily")
        self.assertEqual(r.returncode, 0)
        self.assertIn("blocker: Website: Cloudflare shows deployment(s) home did not make: evil-1", self.alarm_text())
        self.assertTrue(self.cf_state()["deps"][-1]["id"].startswith("home-"))   # redeployed after the alarm
        self.guard("daily")
        self.assertEqual(self.alarm_text().count("blocker:"), 1)                   # not repeated every day

    def test_key_rotation_is_home_s(self):
        self.guard("deploy")
        self.assertEqual(self.guard("secret", stdin="k3y\n").returncode, 0)    # a secret change is a deployment
        self.guard("daily")
        self.assertEqual(self.alarm_text(), "")

    def test_baseline_then_daily(self):
        self.cf.write_text(json.dumps({"deps": [{"id": "first", "created_on": "x"}], "n": 0}))
        self.assertEqual(self.guard("baseline").returncode, 0)
        self.guard("daily")
        self.assertEqual(self.alarm_text(), "")

    def test_play_worker_is_guarded_separately(self):
        # play existed before the guard knew it: its old deployments are home's, not an alarm
        self.cf_play.write_text(json.dumps({"deps": [{"id": "play-old", "created_on": "x"}], "n": 0}))
        self.assertEqual(self.guard("--worker", "play", "secret", "HOME_KEY", stdin="edge\n").returncode, 0)
        self.assertEqual(self.guard("daily").returncode, 0)
        self.assertEqual(self.alarm_text(), "")
        d = json.loads(self.cf_play.read_text())
        d["deps"].append({"id": "evil-play", "created_on": "2026-12-01T00:00:59Z", "source": "api"})
        self.cf_play.write_text(json.dumps(d))
        self.guard("daily")
        self.assertIn("blocker: Tabletop play address: Cloudflare shows deployment(s) home did not make: evil-pla",
                      self.alarm_text())
        self.assertNotIn("Website: Cloudflare", self.alarm_text())        # the site itself is clean
        self.assertEqual(self.guard("--worker", "nope", "deploy").returncode, 2)

    def test_failure_raises_a_question(self):
        self.guard("deploy")
        d = self.cf_state(); d["fail"] = True; self.cf.write_text(json.dumps(d))
        r = self.guard("daily")
        self.assertEqual(r.returncode, 1)
        self.assertIn("question: Website guard could not check or redeploy", self.alarm_text())
        self.assertIn("Authentication error", self.alarm_text())


if __name__ == "__main__":
    unittest.main()
