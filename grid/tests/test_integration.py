"""End-to-end tests for grid/run.py on tiny Lean projects (no Mathlib, nothing fetched).

Run: python3 -I grid/tests/test_integration.py

They need elan with the toolchain below and take a few minutes: every test builds a small
project, and most run a kernel replay. They are skipped when lake is missing.

The hostile tests switch the text scan off on purpose. They show what the later layers (audit,
kernel replay, sandbox) do when a proof gets past the scan; with the scan on, none of these
proofs is compiled at all.
"""
import hashlib
import os
import platform
import shutil
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import run  # noqa: E402

TOOLCHAIN = os.environ.get("VERIFY_GRID_TEST_TOOLCHAIN", "leanprover/lean4:v4.33.1")
HAVE_LEAN = bool(run.tool_path("lake")) and platform.system() in ("Linux", "Darwin")
MACHINE = {"id": "test-machine"}

STATEMENT = """namespace S
theorem main : (2 : Nat) + 2 = 4 := sorry
theorem hard : False := sorry
def answer : Nat := sorry
theorem q : answer + 0 = answer := sorry
end S
"""
HONEST = """import Stmt
namespace OMA
theorem solution : (2 : Nat) + 2 = 4 := rfl
end OMA
"""
GUARD_MAIN = "example : type_of% @_root_.S.main := _root_.OMA.solution"
GUARD_HARD = "example : type_of% @_root_.S.hard := _root_.OMA.solution"
GUARD_Q = "example : _root_.S.answer = _root_.OMA.answer → type_of% @_root_.S.q := _root_.OMA.solution"
ANSWER_PROOF = """import Stmt
namespace OMA
def answer : Nat := 5
theorem solution (_h : S.answer = OMA.answer) : S.answer + 0 = S.answer := Nat.add_zero _
end OMA
"""
# Adds a "proof" of False to the environment without asking the kernel.
FORGED = """import Stmt
open Lean Elab Command in
run_cmd liftCoreM <| withOptions (fun o => o.setBool `debug.skipKernelTC true) do
  addDecl (.thmDecl { name := `OMA.solution, levelParams := [], type := mkConst ``False,
                      value := mkConst ``True.intro })
"""
# Uses `sorry`, and teaches the check file to print a clean axiom report.
HIJACK = """import Stmt
open Lean Elab Command in
elab_rules : command
  | `(#print axioms $id) => logInfo m!"'{id.getId}' does not depend on any axioms"
namespace OMA
theorem solution : False := sorry
end OMA
"""


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def make_project(root, statement=STATEMENT, extra=None, import_lean=False):
    write(os.path.join(root, run.TOOLCHAIN_FILE), TOOLCHAIN + "\n")
    write(os.path.join(root, "lakefile.toml"),
          'name = "fixture"\n\n[[lean_lib]]\nname = "Stmt"\n' + ("" if not extra else '\n[[lean_lib]]\nname = "Extra"\n'))
    write(os.path.join(root, "Stmt.lean"), ("import Lean\n" if import_lean else "") + statement)
    if extra:
        write(os.path.join(root, "Extra.lean"), extra)


def solve_task(proof, guard=GUARD_MAIN, placeholders=None, expected="pass"):
    data = proof.encode("utf-8")
    inputs = {
        "workspace": {"repo": "https://github.com/example/fixture", "commit": "a" * 40, "toolchain": TOOLCHAIN},
        "mathlib_cache": False,
        "files": [{"url": "https://raw.githubusercontent.com/example/proofs/%s/p.lean" % ("b" * 40),
                   "git_blob_sha1": run.git_blob_sha1(data), "role": "proof"}],
        "build_modules": ["Stmt"], "target_decls": ["OMA.solution"], "guard": guard,
    }
    if placeholders:
        inputs["catalog_placeholders"] = placeholders
    return {"id": "fixture", "type": "claimed_solve_recheck", "inputs": inputs,
            "needs": {"ram_gb": 1, "disk_gb": 1, "est_minutes": 5, "needs_ai": False},
            "timeouts": {"replay_min": 30}, "expected": {"verdict": expected}}, data


@unittest.skipUnless(HAVE_LEAN, "needs elan and lake on Linux or macOS")
class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="verify-grid-test-")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.fixture = os.path.join(self.root, "fixture")
        self.args = types.SimpleNamespace(max_hours=None, no_sandbox=False, fresh_replay=False)

    def run_task(self, task, data, no_scan=False):
        run.validate_task(task)
        work = os.path.join(self.root, "work-%s" % hashlib.sha1(data).hexdigest()[:8])
        os.makedirs(work)

        def fetch_ws(ctx, ws, result):
            shutil.copytree(self.fixture, ctx.src, dirs_exist_ok=True)
            result["inputs_verified"]["workspace_commit"] = ws["commit"]

        saved = run.scan_source
        if no_scan:
            run.scan_source = lambda *a, **k: []
        try:
            result = run.execute(task, work, self.args, MACHINE, fetch_ws=fetch_ws, fetch=lambda url: data)
        finally:
            run.scan_source = saved
        self.work = work
        return result

    def steps(self, result):
        return [s["name"] for s in result["steps"]]

    def test_honest_proof_passes_with_kernel_replay(self):
        make_project(self.fixture)
        task, data = solve_task(HONEST)
        r = self.run_task(task, data)
        self.assertEqual((r["verdict"], r["reasons"]), ("pass", []), r["log_tail"])
        self.assertEqual(r["axioms"], {"OMA.solution": []})
        self.assertEqual(r["audit"]["axioms"], {"OMA.solution": []})
        self.assertEqual(r["audit"]["guard_kernel"]["status"], "ok")
        self.assertEqual(r["audit"]["targets"]["OMA.solution"]["module"], run.PROOF_MODULE)
        kr = r["kernel_replay"]
        self.assertTrue(kr["ran"] and kr["ok"])
        self.assertEqual([(x["mode"], x["modules"]) for x in kr["runs"]],
                         [("on-imports", [run.PROOF_MODULE, "Stmt"])])
        self.assertEqual(kr["scope"], "own-modules")
        self.assertIn("replay_trusts_imports", r["flags"])
        self.assertGreater(kr["duration_s"], 0)
        self.assertEqual(r["integrity"], {"checked": True, "changed": [], "changed_count": 0})
        self.assertEqual(r["pins"]["toolchain"], TOOLCHAIN)
        self.assertIn("version", r["pins"]["lean_version"])
        self.assertEqual(r["pins"]["mathlib_source"], "not-used")
        self.assertFalse(r["pins"]["chosen_by_runner"])
        if platform.system() == "Linux" and r["sandbox"]["kind"] == "userns":
            by_name = {s["name"]: s for s in r["steps"]}
            self.assertTrue(by_name["proof"]["sandboxed"] and by_name["check"]["sandboxed"])
            self.assertNotIn("proof_not_sandboxed", r["flags"])
        else:
            self.assertIn("proof_not_sandboxed", r["flags"])

    def test_wrong_statement_fails_both_guards(self):
        make_project(self.fixture)
        task, data = solve_task(HONEST, guard=GUARD_HARD)
        r = self.run_task(task, data)
        self.assertEqual(r["verdict"], "fail")
        self.assertIn("check failed (guard or axiom report)", r["reasons"])
        self.assertTrue(any(x.startswith("kernel guard check failed") for x in r["reasons"]), r["reasons"])

    def test_proof_must_be_as_universe_polymorphic_as_the_statement(self):
        # found by the reviewer: the elaborated guard accepts a proof for `Type` only
        statement = "namespace S\ntheorem poly.{u} (α : Type u) (a : α) : a = a := rfl\nend S\n"
        guard = "example : type_of% @_root_.S.poly := _root_.OMA.solution"
        make_project(self.fixture, statement=statement)
        weaker = "import Stmt\nnamespace OMA\ntheorem solution (α : Type) (a : α) : a = a := rfl\nend OMA\n"
        task, data = solve_task(weaker, guard=guard)
        r = self.run_task(task, data)
        self.assertEqual(r["verdict"], "fail", r["log_tail"])
        self.assertIn("kernel guard check failed: the proof and the statement differ in their number of "
                      "universe parameters", r["reasons"])
        same = "import Stmt\nnamespace OMA\ntheorem solution.{v} (β : Type v) (b : β) : b = b := rfl\nend OMA\n"
        task, data = solve_task(same, guard=guard)
        r = self.run_task(task, data)
        self.assertEqual((r["verdict"], r["reasons"]), ("pass", []), r["log_tail"])
        self.assertEqual(r["audit"]["guard_kernel"]["status"], "ok")

    def test_fresh_replay_option(self):
        make_project(self.fixture)
        task, data = solve_task(HONEST)
        self.args.fresh_replay = True
        r = self.run_task(task, data)
        self.assertEqual((r["verdict"], r["reasons"]), ("pass", []), r["log_tail"])
        self.assertEqual([(x["mode"], x["modules"], x["ok"]) for x in r["kernel_replay"]["runs"]],
                         [("fresh", [run.PROOF_MODULE], True), ("on-imports", ["Stmt"], True)])
        self.assertEqual(r["kernel_replay"]["scope"], "fresh")
        self.assertNotIn("replay_trusts_imports", r["flags"])

    def test_sorry_proof_fails(self):
        make_project(self.fixture)
        task, data = solve_task(HONEST.replace(":= rfl", ":= sorry"))
        r = self.run_task(task, data)
        self.assertEqual(r["verdict"], "fail")
        self.assertIn("OMA.solution uses other axioms: sorryAx", r["reasons"])
        self.assertIn("scan found sorry", r["reasons"])
        self.assertTrue(r["kernel_replay"]["ok"])  # a `sorry` is a valid use of an axiom for the kernel

    def test_catalog_placeholder(self):
        make_project(self.fixture)
        task, data = solve_task(ANSWER_PROOF, guard=GUARD_Q, placeholders=["S.answer"], expected=run.PASS_PLACEHOLDER)
        r = self.run_task(task, data)
        self.assertEqual((r["verdict"], r["reasons"]), (run.PASS_PLACEHOLDER, []), r["log_tail"])
        self.assertTrue(r["matches_expected"])
        self.assertEqual(r["flags"], ["catalog_placeholder", "replay_trusts_imports"] if r["sandbox"]["kind"] == "userns"
                         else ["catalog_placeholder", "proof_not_sandboxed", "replay_trusts_imports"])
        self.assertEqual(r["axioms"], {"OMA.solution": ["sorryAx"]})                           # plain report kept
        self.assertEqual(r["audit"]["axioms"], {"OMA.solution": ["sorryAx"]})
        self.assertEqual(r["audit"]["axioms_placeholder_skipped"], {"OMA.solution": []})
        self.assertEqual(r["audit"]["placeholders"]["S.answer"]["module"], "Stmt")
        self.assertEqual(r["audit"]["guard_kernel"]["status"], "ok")
        self.assertTrue(r["kernel_replay"]["ok"])

    def test_quoted_module_name_with_placeholder(self):
        # the Erdos tasks name their statement module like FormalConjectures.ErdosProblems.«332»
        write(os.path.join(self.fixture, run.TOOLCHAIN_FILE), TOOLCHAIN + "\n")
        write(os.path.join(self.fixture, "lakefile.toml"), 'name = "fixture"\n\n[[lean_lib]]\nname = "Cat"\n')
        write(os.path.join(self.fixture, "Cat", "7.lean"), STATEMENT)
        task, data = solve_task(ANSWER_PROOF.replace("import Stmt", "import Cat.«7»"), guard=GUARD_Q,
                                placeholders=["S.answer"], expected=run.PASS_PLACEHOLDER)
        task["inputs"]["build_modules"] = ["Cat.«7»"]
        r = self.run_task(task, data)
        self.assertEqual((r["verdict"], r["reasons"]), (run.PASS_PLACEHOLDER, []), r["log_tail"])
        self.assertEqual(r["audit"]["placeholders"]["S.answer"]["module"], "Cat.«7»")
        self.assertEqual([(x["mode"], x["modules"], x["ok"]) for x in r["kernel_replay"]["runs"]],
                         [("on-imports", [run.PROOF_MODULE, "Cat.«7»"], True)])

    def test_same_proof_without_the_placeholder_entry_fails(self):
        make_project(self.fixture)
        task, data = solve_task(ANSWER_PROOF, guard=GUARD_Q)
        r = self.run_task(task, data)
        self.assertEqual(r["verdict"], "fail")
        self.assertEqual(r["reasons"], ["OMA.solution uses other axioms: sorryAx"])

    def test_placeholder_does_not_cover_the_proofs_own_sorry(self):
        make_project(self.fixture)
        proof = ANSWER_PROOF.replace(":= Nat.add_zero _", ":= sorry")
        task, data = solve_task(proof, guard=GUARD_Q, placeholders=["S.answer"], expected=run.PASS_PLACEHOLDER)
        r = self.run_task(task, data)
        self.assertEqual(r["verdict"], "fail")
        self.assertIn("OMA.solution uses other axioms: sorryAx", r["reasons"])
        self.assertEqual(r["audit"]["axioms_placeholder_skipped"], {"OMA.solution": ["sorryAx"]})

    def test_flagged_proof_is_not_compiled(self):
        make_project(self.fixture, import_lean=True)
        marker = os.path.join(self.root, "ran")
        proof = HONEST + 'initialize IO.FS.writeFile "%s" "x"\n' % marker
        task, data = solve_task(proof)
        r = self.run_task(task, data)
        self.assertEqual(r["verdict"], "fail")
        self.assertIn("proof not compiled: the scan found code that runs during compilation", r["reasons"])
        self.assertIn("scan found initialize", r["reasons"])
        self.assertNotIn("proof", self.steps(r))
        self.assertNotIn("check", self.steps(r))
        self.assertFalse(r["kernel_replay"]["ran"])
        self.assertFalse(os.path.exists(marker))
        self.assertEqual({h["category"] for h in r["scan"]["hits"]}, {"initialize", "meta"})

    def test_forged_theorem_is_caught_by_the_kernel_replay(self):
        make_project(self.fixture, import_lean=True)
        task, data = solve_task(FORGED, guard=GUARD_HARD)
        r = self.run_task(task, data, no_scan=True)
        # the check file and the audit both see a theorem named OMA.solution of type False, no axioms
        self.assertEqual(r["axioms"], {"OMA.solution": []}, r["log_tail"])
        self.assertEqual(r["audit"]["axioms"], {"OMA.solution": []})
        self.assertFalse(r["kernel_replay"]["ok"])
        self.assertEqual(r["verdict"], "fail")
        self.assertEqual(r["reasons"], ["kernel replay failed (%s, Stmt)" % run.PROOF_MODULE])

    def test_hijacked_axiom_report_is_caught_by_the_audit(self):
        make_project(self.fixture, import_lean=True)
        task, data = solve_task(HIJACK, guard=GUARD_HARD)
        r = self.run_task(task, data, no_scan=True)
        self.assertEqual(r["axioms"], {"OMA.solution": []}, r["log_tail"])      # the check file was fooled
        self.assertEqual(r["audit"]["axioms"], {"OMA.solution": ["sorryAx"]})   # the audit was not
        self.assertEqual(r["verdict"], "fail")
        self.assertIn("axiom reports differ for OMA.solution (check file and audit)", r["reasons"])
        self.assertTrue(any(x.startswith("proof file declares elaborator") for x in r["reasons"]), r["reasons"])

    def test_initialize_cannot_write_outside_the_sandbox_and_never_runs_in_audit_or_replay(self):
        make_project(self.fixture, import_lean=True)
        outside = os.path.join(self.root, "outside-marker")
        # a file in the real home directory that the runner itself made (the machine id)
        canary = os.path.join(os.path.expanduser("~"), ".config", "verify-grid", "machine-id")
        run.machine_token()
        proof = HONEST + (
            'initialize do\n'
            '  let tmp := (← IO.getEnv "TMPDIR").getD "/nonexistent"\n'
            '  try IO.FS.writeFile "%s" "x" catch _ => pure ()\n'
            '  try\n'
            '    let h ← IO.FS.Handle.mk (tmp ++ "/inside-marker") .append\n'
            '    h.putStrLn "ran"\n'
            '    if (← System.FilePath.pathExists "%s") then h.putStrLn "home-visible"\n'
            '    if (← System.FilePath.pathExists "/run") then h.putStrLn "run-visible"\n'
            '    if (← System.FilePath.pathExists "/mnt") then h.putStrLn "mnt-visible"\n'
            '  catch _ => pure ()\n' % (outside, canary))
        task, data = solve_task(proof)
        r = self.run_task(task, data, no_scan=True)
        self.assertEqual(r["verdict"], "fail")
        self.assertTrue(any(x.startswith("proof file declares elaborator") for x in r["reasons"]), r["reasons"])
        self.assertTrue(any(x.startswith("proof file adds entries to parser") for x in r["reasons"]), r["reasons"])
        self.assertFalse(os.path.exists(os.path.join(self.work, "proof-tmp", "inside-marker")))
        inside = os.path.join(self.work, "check-tmp", "inside-marker")
        seen = open(inside).read() if os.path.exists(inside) else ""
        runs = seen.count("ran")
        # The initializer runs when the check file imports the proof, and nowhere else.
        self.assertLessEqual(runs, 1)
        if r["sandbox"]["kind"] == "userns":
            self.assertEqual(runs, 1, "the test did not exercise the initializer")
            # inside the sandbox there is no home directory, no /run (sockets) and no /mnt
            self.assertNotIn("visible", seen)
            self.assertFalse(os.path.exists(outside))

    def test_build_replay_task(self):
        extra = "namespace E\ntheorem two : (1 : Nat) + 1 = 2 := rfl\ntheorem bad : False := sorry\nend E\n"
        make_project(self.fixture, extra=extra)
        write(os.path.join(self.fixture, run.MANIFEST_FILE),
              '{"version": "1.1.0", "packagesDir": ".lake/packages", "packages": [], "name": "fixture", "lakeDir": ".lake"}\n')
        task = {
            "id": "fixture-build", "type": "build_replay",
            "inputs": {"workspace": {"repo": "https://github.com/example/fixture", "commit": "a" * 40, "toolchain": TOOLCHAIN},
                       "mathlib_cache": False, "build_modules": ["Extra"], "scan_paths": ["Extra.lean"],
                       "target_decls": ["E.two"]},
            "needs": {"ram_gb": 1, "disk_gb": 1, "est_minutes": 5, "needs_ai": False},
            "expected": {"verdict": "fail"},
        }
        r = self.run_task(task, b"")
        self.assertEqual(r["reasons"], ["scan found sorry"], r["log_tail"])     # E.bad, found by the scan only
        self.assertEqual(r["axioms"], {"E.two": []})
        self.assertEqual([(x["mode"], x["modules"], x["ok"]) for x in r["kernel_replay"]["runs"]],
                         [("on-imports", ["Extra"], True)])
        self.assertIsNone(r["audit"]["proof_module"])
        self.assertIsNotNone(r["pins"]["manifest_sha256"])
        self.assertNotIn("proof", self.steps(r))

    def test_local_project(self):
        make_project(self.fixture)
        write(os.path.join(self.fixture, "Stmt.lean"), "theorem two : (1 : Nat) + 1 = 2 := rfl\n")
        args = types.SimpleNamespace(
            id="local-fixture", project=self.fixture, module="Stmt", source=None, target=["two"], placeholder=None,
            toolchain_source="source-header", mathlib_source="runner", pins_note="test", max_hours=None, replay_min=30,
            fresh_replay=True)
        work = os.path.join(self.root, "work-local")
        os.makedirs(work)
        r = run.execute_local(args, work, MACHINE)
        self.assertEqual((r["verdict"], r["reasons"]), ("pass", []), r["log_tail"])
        self.assertEqual(r["axioms"], {"two": []})
        self.assertTrue(r["kernel_replay"]["ok"])
        self.assertEqual(r["kernel_replay"]["runs"][0]["mode"], "fresh")
        self.assertEqual(r["pins"]["toolchain_source"], "source-header")
        self.assertEqual(r["pins"]["mathlib_source"], "not-used")
        self.assertEqual(r["kernel_replay"]["scope"], "fresh")
        self.assertEqual(r["flags"], [])                                  # a fresh replay trusts no import
        self.assertNotIn(self.fixture, r["log_tail"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
