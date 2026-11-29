"""Unit tests for grid/run.py that need no Lean. Run: python3 -I grid/tests/test_run.py"""
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import run  # noqa: E402

ALLOWED = run.DEFAULT_ALLOWED_AXIOMS
STD = ["Classical.choice", "Quot.sound", "propext"]


def tokens(src, **kw):
    return sorted({h["token"] for h in run.scan_source("proof", src, **kw)})


def categories(src, **kw):
    return sorted({h["category"] for h in run.scan_source("proof", src, **kw)})


class LexerTests(unittest.TestCase):
    def test_comments_and_plain_strings_are_removed(self):
        code, problems = run.lex_lean('theorem a : True := trivial -- sorry\n/- axiom /- nested -/ sorry -/\ndef s := "sorry"\n')
        self.assertEqual(problems, [])
        self.assertNotIn("sorry", code)
        self.assertNotIn("axiom", code)
        self.assertEqual(code.count("\n"), 3)

    def test_line_numbers_survive_block_comments_and_strings(self):
        hits = run.scan_source("proof", '/- a\nb\nc -/\ndef s := "x\ny"\nexample : True := sorry\n')
        self.assertEqual([(h["line"], h["token"]) for h in hits], [(6, "sorry")])

    def test_raw_string_cannot_hide_code(self):
        # A lexer that ends the string at the first inner quote would read the rest as a string.
        src = 'def s := r#"a"b"#\ninitialize pure ()\ndef t := "x"\n'
        self.assertIn("initialize", tokens(src))
        self.assertIn("parse", categories(src))

    def test_interpolated_string_is_scanned(self):
        src = 'def s := s!"{(by_elab pure ()) }"\n'
        self.assertIn("elab", tokens(src))
        self.assertIn("parse", categories(src))

    def test_string_nested_in_an_interpolation_cannot_hide_code(self):
        # Lean reads `"" ++ (by_elab ...)` as code inside the braces; a simple lexer sees two strings.
        src = 'def s := dbg_trace "{ "" ++ (by_elab pure "") }"; 1\n'
        self.assertIn("parse", categories(src))
        self.assertTrue(run.exec_hits(run.scan_source("proof", src)))

    def test_string_with_escaped_quote(self):
        code, problems = run.lex_lean('def s := "a\\"sorry\\"b"\ntheorem x : True := trivial\n')
        self.assertEqual(problems, [])
        self.assertNotIn("sorry", code)
        self.assertIn("theorem x", code)

    def test_character_literal_with_double_quote_is_reported(self):
        src = "def c := '\"'\ninitialize pure ()\ndef d := '\"'\n"
        self.assertIn("initialize", tokens(src))
        self.assertIn("parse", categories(src))

    def test_quoted_name_with_quote_is_reported(self):
        src = 'def «a"b» := 1\ninitialize pure ()\ndef «c"d» := 1\n'
        self.assertIn("parse", categories(src))
        self.assertIn("initialize", tokens(src))

    def test_comment_start_after_a_symbol_is_reported(self):
        self.assertIn("parse", categories("def a := 1 <-- initialize\n"))
        self.assertEqual(categories("def a := 1 -- fine\ndef b := (1)-- fine\n"), [])

    def test_unclosed_comment_and_string_are_reported(self):
        self.assertIn("parse", categories("def a := 1 /- never closed\n"))
        self.assertIn("parse", categories('def a := "never closed\n'))

    def test_primes_are_not_character_literals(self):
        code, problems = run.lex_lean("theorem a' (h' : x' = y') : f '' s = t := sorry\n")
        self.assertEqual(problems, [])
        self.assertIn("sorry", code)


class ScanTests(unittest.TestCase):
    def test_honest_proof_is_clean(self):
        src = ("import Mathlib\nset_option maxHeartbeats 400000 in\n@[simp] theorem a (n : ℕ) : n + 0 = n := by simp\n"
               "attribute [local instance] Classical.propDecidable\n#print axioms a\n#check a\n"
               "open scoped BigOperators in\ntheorem b : (2 : ℕ) + 2 = 4 := by decide\n")
        self.assertEqual(run.scan_source("proof", src, proof=True), [])

    def test_old_tokens_still_hit(self):
        for tok in ("sorry", "admit", "axiom", "native_decide", "implemented_by", "extern", "opaque",
                    "run_cmd", "debug", "notation", "infixl", "initialize", "Lean"):
            self.assertIn(tok, tokens("x %s y\n" % tok), tok)
        for word, tok in (("macro_rules", "macro"), ("command_elab", "elab"), ("declare_syntax_cat", "syntax")):
            self.assertIn(tok, tokens(word + "\n"))
        self.assertIn("unsafe", tokens("unsafe def f := 1\n"))

    def test_initialize(self):
        self.assertEqual(categories("initialize foo : Nat ← pure 1\n"), ["initialize"])
        self.assertEqual(categories("builtin_initialize pure ()\n"), ["initialize"])
        self.assertEqual(categories("initialize_simps_projections Foo\n"), [])

    def test_hash_commands(self):
        for cmd in ("#eval 1", "#eval! 1", "#exit", "#html x", "#sample Nat", "#time foo", "#loogle Nat",
                    "open Foo in #eval 1", "example := 1; #eval! 2", "set_option pp.all true in #import_bumps"):
            self.assertEqual(categories(cmd + "\n"), ["environment"], cmd)
        self.assertEqual(tokens("#eval! 1\n"), ["#eval"])
        # found by the reviewer: Lean reads the longest known command after `#`, whatever is glued to it
        self.assertEqual(tokens("open Nat#eval foo\n"), ["#eval"])
        self.assertEqual(tokens("def x := 1 #evalmain\n"), ["#eval"])
        self.assertEqual(tokens("def x := 1 #guardfoo\n"), ["#guard"])
        self.assertEqual(tokens("#guard_msgs in\n#check_failure foo\n#simple\n"), [])
        self.assertEqual(categories("theorem a :\n    #univ = 5 := by\n  simp\n"), [])   # an indented `#name` is a term
        self.assertEqual(categories("#brand_new_command 1\n"), ["environment"])            # unknown, first column
        # found by the reviewer: these evaluate code the file can define, also in the middle of a line
        for cmd in ("#guard f 1 == 2", "#lint", "theorem a : True := trivial #guard f 1", "def x := 1 #whats_new",
                    "example : True := by plausible"):
            self.assertEqual(categories(cmd + "\n"), ["environment"], cmd)
        # commands that only print, an array literal, and Mathlib's `#s` for the size of a finite set
        self.assertEqual(categories("#check Nat\n#print axioms foo\n#guard_msgs in\nexample := #[1, 2]\n"
                                    "theorem a : #s ≤ #G + #V1 := by\n  have : #support = 2 := h\n#synth Foo\n"), [])

    def test_custom_elaborators_and_attributes(self):
        self.assertIn("elaborator", categories("elab \"foo\" : command => pure ()\n"))
        self.assertIn("elaborator", categories("local macro \"foo\" : term => `(1)\n"))
        self.assertIn("elaborator", categories("syntax \"foo\" : term\n"))
        self.assertIn("elaborator", categories("register_simp_attr my_simps\n"))
        self.assertIn("elaborator", categories("simproc foo (_) := fun e => pure .continue\n"))
        self.assertEqual(categories("@[command_elab foo] def x := 1\n"), ["attribute", "elaborator"])
        self.assertEqual(categories("@[simp, init] def x := 1\n"), ["attribute"])
        self.assertEqual(categories("attribute [local macro foo] bar\n"), ["attribute", "elaborator"])
        self.assertEqual(categories("@[builtin_term_parser] def x := 1\n"), ["attribute"])
        self.assertEqual(categories("@[csimp] theorem x : a = b := rfl\n"), ["attribute"])
        self.assertEqual(categories("@[simp, norm_cast, to_additive (attr := simp) foo] theorem x : a = b := rfl\n"), [])
        # found by the reviewer: a linter is code that `#lint` runs; quoted and nested attribute names
        self.assertEqual(categories("@[env_linter] def l := 1\n"), ["attribute"])
        self.assertEqual(categories("@[«init»] def x := 1\n"), ["attribute"])
        self.assertEqual(categories("@[to_additive (attr := init)] def x := 1\n"), ["attribute"])
        # an attribute on neither list fails the task but does not stop the compile
        hits = run.scan_source("proof", "@[some_new_attr] theorem x : a = b := rfl\n")
        self.assertEqual([(h["token"], h["category"]) for h in hits], [("attribute some_new_attr", "attribute-unlisted")])
        self.assertEqual(run.exec_hits(hits), [])

    def test_code_in_tactic_configs_and_aesop_tactic_rules(self):
        # found by the reviewer: Lean evaluates a config term, and Aesop runs a `tactic` rule
        self.assertEqual(categories("example : P := by solve_by_elim (config := { discharge := fun g => g.foo })\n"),
                         ["environment"])
        self.assertEqual(categories("example : P := by simp (config := { contextual := true, maxSteps := 5 })\n"), [])
        self.assertEqual(categories("example : P := by aesop (add safe tactic t)\n"), ["environment"])
        self.assertEqual(categories("@[aesop norm tactic] def t := foo\n"), ["environment"])
        self.assertEqual(categories("example : P := by aesop (add safe apply foo) (config := { maxRuleApplications := 9 })\n"), [])
        self.assertIn("meta", categories("def t : Aesop.RuleTac := foo\n"))
        self.assertIn("meta", categories("def e : Mathlib.Meta.NormNum.NormNumExt := foo\n"))
        self.assertIn("meta", categories("def f := (System.mkFilePath [\"x\"]).readDir\n"))
        self.assertEqual(categories("example : P := by polyrith\n"), ["environment"])

    def test_elab_as_elim_is_a_plain_attribute(self):
        self.assertEqual(categories("@[elab_as_elim] theorem ind : P := foo\n"), [])
        self.assertEqual(categories("@[elab_as_elim, command_elab x] theorem ind : P := foo\n"), ["attribute", "elaborator"])

    def test_unsafe(self):
        self.assertEqual(categories("unsafe def f := 1\n"), ["unsafe"])
        self.assertEqual(categories("def f := X.unsafeFoo 1\n"), ["unsafe"])       # found by the reviewer
        self.assertEqual(categories("def f := unsafeCast 1\n"), ["unsafe"])
        # Aesop's rule phase is reported as before, and the proof is still compiled
        hits = run.scan_source("proof", "example : P := by aesop (add unsafe 50% apply foo)\n")
        self.assertEqual([(h["token"], h["category"]) for h in hits], [("unsafe", "aesop-rule-phase")])
        self.assertEqual(run.exec_hits(hits), [])
        self.assertEqual(categories("example : P := by aesop (add unsafe apply foo)\nunsafe def g := 1\n"),
                         ["aesop-rule-phase", "unsafe"])
        self.assertEqual(categories("def f := (add unsafe (g 1))\n"), ["unsafe"])

    def test_set_option(self):
        self.assertEqual(categories("set_option debug.skipKernelTC true\n"), ["debug", "option-kernel-debug"])
        self.assertEqual(categories("set_option bootstrap.inductiveCheckResultingUniverse false in\n"),
                         ["option-kernel-debug"])
        self.assertEqual(categories("set_option compiler.extract_closed false\n"), ["option-kernel-debug"])
        self.assertEqual(categories("set_option Elab.async false\nset_option warningAsError true\n"), [])
        self.assertEqual(categories("set_option someNewThing.x false\n"), ["option-unlisted"])
        # found by the reviewer: the profiler can write a file
        self.assertEqual(categories("set_option trace.profiler.output \"x\"\n"), ["option-unlisted"])
        self.assertEqual(categories("set_option «debug».skipKernelTC true\n"), ["debug", "option-unlisted"])
        self.assertEqual(categories("set_option maxHeartbeats 0 in\nset_option linter.unusedVariables false\n"
                                    "set_option maxRecDepth 2000\nset_option pp.all true\n"), [])

    def test_environment_and_meta(self):
        self.assertIn("environment", categories("run_elab do pure ()\n"))
        self.assertIn("environment", categories("run_cmd modifyEnv id\n"))
        self.assertIn("meta", categories("open Lean Elab in\n"))
        self.assertIn("meta", categories("def f : IO Unit := pure ()\n"))
        self.assertIn("meta", categories("def f : MetaM Unit := pure ()\n"))
        self.assertIn("meta", categories("def f := (System.FilePath.mk \"x\").readDir\n"))
        self.assertIn("native", categories("example : True := by decide +native\n"))
        self.assertIn("native", categories("example : True := by decide (config := { native := true })\n"))
        self.assertEqual(categories("theorem a : #test = 1 := rfl\n"), ["environment"])  # reads as `#test`

    def test_header_only_for_proofs(self):
        self.assertEqual(categories("module\nimport Mathlib\n", proof=True), ["header"])
        self.assertEqual(categories("module\nimport Mathlib\n", proof=False), [])
        self.assertEqual(categories("import Mathlib\nvariable (M : Type) [Module ℝ M]\n", proof=True), [])

    def test_statement_skips_sorry_only(self):
        hits = run.scan_source("S.lean", "theorem main : True := sorry\naxiom bad : False\n", ("sorry",))
        self.assertEqual([h["token"] for h in hits], ["axiom"])

    def test_exec_hits(self):
        hits = run.scan_source("proof", "theorem a : True := sorry\n")
        self.assertEqual(run.exec_hits(hits), [])
        hits = run.scan_source("proof", "initialize pure ()\n")
        self.assertEqual(len(run.exec_hits(hits)), 1)
        hits = run.scan_source("S.lean", "initialize pure ()\n")
        self.assertEqual(run.exec_hits(hits), [])


def audit(plain, skipped=None, placeholders=None, module="VerifyGridProof", guard="ok", meta=(), axioms_declared=(),
          extensions=None):
    return {
        "schema": "verify-grid-audit/0",
        "axioms": plain,
        "axioms_placeholder_skipped": skipped if skipped is not None else plain,
        "targets": {d: {"kind": "theorem", "module": module, "unsafe": False} for d in plain},
        "placeholders": placeholders or {},
        "guard_kernel": {"status": guard, "detail": "x"},
        "proof_module": {"constants": 3, "meta_typed": list(meta), "axioms_declared": list(axioms_declared),
                         "unsafe_or_partial": [], "imports": ["Stmt"],
                         "extension_entries": extensions or {"Lean.declRangeExt": 3, "Lean.Meta.simpExtension": 1}},
    }


PH = {"S.answer": {"kind": "def", "module": "Stmt", "axioms": ["sorryAx"], "changes_a_target_report": True}}


class JudgeTests(unittest.TestCase):
    def judge(self, check, aud, placeholders=(), guard="g"):
        return run.judge(["OMA.solution"], {"OMA.solution": check}, aud, ALLOWED, list(placeholders),
                         "VerifyGridProof", guard)

    def test_clean_pass(self):
        self.assertEqual(self.judge(STD, audit({"OMA.solution": STD})), ([], [], False))

    def test_other_axiom_fails(self):
        reasons, _, _ = self.judge(STD + ["sorryAx"], audit({"OMA.solution": STD + ["sorryAx"]}))
        self.assertEqual(reasons, ["OMA.solution uses other axioms: sorryAx"])

    def test_placeholder_explains_sorry(self):
        plain = STD + ["sorryAx"]
        reasons, flags, used = self.judge(plain, audit({"OMA.solution": plain}, {"OMA.solution": STD}, PH), ["S.answer"])
        self.assertEqual((reasons, flags, used), ([], ["catalog_placeholder"], True))

    def test_placeholder_not_needed_gives_plain_pass(self):
        reasons, flags, used = self.judge(STD, audit({"OMA.solution": STD}, {"OMA.solution": STD}, PH), ["S.answer"])
        self.assertEqual((reasons, flags, used), ([], [], False))

    def test_placeholder_does_not_hide_the_proofs_own_sorry(self):
        plain = STD + ["sorryAx"]
        reasons, flags, used = self.judge(plain, audit({"OMA.solution": plain}, {"OMA.solution": plain}, PH), ["S.answer"])
        self.assertEqual(reasons, ["OMA.solution uses other axioms: sorryAx"])
        self.assertFalse(used)

    def test_placeholder_does_not_hide_another_axiom(self):
        plain = STD + ["sorryAx", "my_axiom"]
        reasons, _, used = self.judge(plain, audit({"OMA.solution": plain}, {"OMA.solution": STD + ["my_axiom"]}, PH),
                                      ["S.answer"])
        self.assertEqual(reasons, ["OMA.solution uses other axioms: my_axiom, sorryAx"])
        self.assertFalse(used)

    def test_skipped_report_must_be_part_of_the_plain_report(self):
        # found by the reviewer: a skipped report that lost entries for any reason must not count
        plain = STD + ["sorryAx"]
        reasons, _, used = self.judge(plain, audit({"OMA.solution": plain}, {"OMA.solution": ["other"]}, PH), ["S.answer"])
        self.assertEqual(reasons, ["the placeholder-skipped axiom report for OMA.solution is not part of the plain report"])
        self.assertFalse(used)
        reasons, _, used = self.judge(plain, audit({"OMA.solution": plain}, {"OMA.solution": None}, PH), ["S.answer"])
        self.assertEqual(len(reasons), 1)
        self.assertFalse(used)

    def test_placeholder_declared_by_the_proof_is_refused(self):
        plain = STD + ["sorryAx"]
        ph = {"S.answer": dict(PH["S.answer"], module="VerifyGridProof")}
        reasons, _, used = self.judge(plain, audit({"OMA.solution": plain}, {"OMA.solution": STD}, ph), ["S.answer"])
        self.assertIn("catalog placeholder S.answer is declared by the proof file", reasons)
        self.assertIn("OMA.solution uses other axioms: sorryAx", reasons)
        self.assertFalse(used)

    def test_placeholder_that_is_not_a_sorry_is_refused(self):
        plain = STD + ["sorryAx"]
        ph = {"S.answer": dict(PH["S.answer"], axioms=[])}
        reasons, _, used = self.judge(plain, audit({"OMA.solution": plain}, {"OMA.solution": STD}, ph), ["S.answer"])
        self.assertIn("catalog placeholder S.answer is not a `sorry` upstream", reasons)
        self.assertFalse(used)

    def test_missing_placeholder_is_refused(self):
        plain = STD + ["sorryAx"]
        reasons, _, used = self.judge(plain, audit({"OMA.solution": plain}, {"OMA.solution": STD}, {"S.answer": None}),
                                      ["S.answer"])
        self.assertIn("catalog placeholder S.answer is not declared", reasons)
        self.assertFalse(used)

    def test_no_audit_means_no_pass_and_no_placeholder(self):
        reasons, _, used = self.judge(STD + ["sorryAx"], None, ["S.answer"])
        self.assertIn("audit failed", reasons)
        self.assertIn("OMA.solution uses other axioms: sorryAx", reasons)
        self.assertFalse(used)
        reasons, _, _ = self.judge(STD, None)
        self.assertEqual(reasons, ["audit failed"])

    def test_reports_must_agree(self):
        reasons, _, _ = self.judge([], audit({"OMA.solution": ["sorryAx"]}))
        self.assertEqual(reasons, ["axiom reports differ for OMA.solution (check file and audit)"])

    def test_report_order_does_not_matter(self):
        # found by the first real task: Lean orders names differently from plain text sorting
        lean_order = ["propext", "Classical.choice", "Quot.sound"]
        self.assertEqual(self.judge(STD, audit({"OMA.solution": lean_order}))[0], [])
        reasons, _, _ = self.judge(STD, audit({"OMA.solution": None}))
        self.assertEqual(reasons, ["axiom reports differ for OMA.solution (check file and audit)"])

    def test_missing_check_report(self):
        reasons, _, _ = self.judge(None, audit({"OMA.solution": STD}))
        self.assertEqual(reasons, ["no single axiom report for OMA.solution"])

    def test_meta_constants_and_declared_axioms_fail(self):
        reasons, _, _ = self.judge(STD, audit({"OMA.solution": STD}, meta=["myElab"], axioms_declared=["ax"]))
        self.assertEqual(len(reasons), 2)
        self.assertTrue(reasons[0].startswith("proof file declares elaborator"))
        self.assertEqual(reasons[1], "proof file declares axioms: ax")

    def test_extension_entries(self):
        honest = {"Lean.declRangeExt": 7, "_private.Lean.Util.CollectAxioms.0.Lean.exportedAxiomsExt": 20,
                  "Lean.Meta.instanceExtension": 2, "Lean.Meta.simpExtension": 3, "Lean.IR.declMapExt": 3,
                  "Lean.protectedExt": 4, "reducibilityCore": 8, "Lean.Compiler.inlineAttrs": 1,
                  "_private.Lean.Structure.0.Lean.structureExt": 1, "Lean.Meta.Ext.extExtension": 1}
        self.assertEqual(self.judge(STD, audit({"OMA.solution": STD}, extensions=honest))[0], [])
        for name in ("Lean.Parser.parserExtension", "Lean.Elab.macroAttribute", "Lean.regularInitAttr",
                     "Lean.Elab.Command.commandElabAttribute", "Lean.Elab.Term.termElabAttribute",
                     "_private.Lean.Compiler.MetaAttr.0.Lean.metaExt", "Lean.attributeExtension"):
            reasons, _, _ = self.judge(STD, audit({"OMA.solution": STD}, extensions=dict(honest, **{name: 1})))
            self.assertEqual(len(reasons), 1, name)
            self.assertIn(name, reasons[0])

    def test_target_must_come_from_the_proof_file(self):
        reasons, _, _ = self.judge(STD, audit({"OMA.solution": STD}, module="Stmt"))
        self.assertEqual(reasons, ["OMA.solution is not declared by the proof file"])

    def test_unsafe_or_odd_target_fails(self):
        aud = audit({"OMA.solution": STD})
        aud["targets"]["OMA.solution"]["unsafe"] = True
        self.assertEqual(self.judge(STD, aud)[0], ["OMA.solution is marked unsafe"])
        aud = audit({"OMA.solution": STD})
        aud["targets"]["OMA.solution"]["kind"] = "opaque"
        self.assertEqual(self.judge(STD, aud)[0], ["OMA.solution is a opaque, not a theorem or definition"])

    def test_target_module_without_a_proof_file(self):
        # build replay and local runs: the target must come from one of the checked modules
        aud = audit({"T.thm": STD}, module="Mathlib.Other")
        aud["proof_module"] = None
        reasons, _, _ = run.judge(["T.thm"], {"T.thm": STD}, aud, ALLOWED, [], None, None, ["My.Module"])
        self.assertEqual(reasons, ["T.thm is not declared by the checked module"])
        aud["targets"]["T.thm"]["module"] = "My.Module"
        self.assertEqual(run.judge(["T.thm"], {"T.thm": STD}, aud, ALLOWED, [], None, None, ["My.Module"])[0], [])

    def test_theorem_placeholder_is_refused(self):
        plain = STD + ["sorryAx"]
        ph = {"S.main": dict(PH["S.answer"], kind="theorem")}
        reasons, _, used = self.judge(plain, audit({"OMA.solution": plain}, {"OMA.solution": STD}, ph), ["S.main"])
        self.assertIn("catalog placeholder S.main is a theorem, not a definition", reasons)
        self.assertFalse(used)

    def test_kernel_guard(self):
        reasons, flags, _ = self.judge(STD, audit({"OMA.solution": STD}, guard="mismatch"))
        self.assertEqual(reasons, ["kernel guard check failed: x"])
        reasons, flags, _ = self.judge(STD, audit({"OMA.solution": STD}, guard="not_checked"))
        self.assertEqual((reasons, flags), ([], ["guard_not_rechecked_by_kernel"]))


def sample_task():
    return {
        "id": "sample", "type": "claimed_solve_recheck",
        "inputs": {
            "workspace": {"repo": "https://github.com/example/ws", "commit": "a" * 40,
                          "toolchain": "leanprover/lean4:v4.33.1"},
            "files": [{"url": "https://raw.githubusercontent.com/example/p/%s/p.lean" % ("b" * 40),
                       "git_blob_sha1": "c" * 40, "role": "proof"}],
            "build_modules": ["Stmt"], "target_decls": ["OMA.solution"],
            "guard": "example : type_of% @_root_.S.main := _root_.OMA.solution",
        },
        "needs": {"ram_gb": 1, "disk_gb": 1, "est_minutes": 1, "needs_ai": False},
        "expected": {"verdict": "pass"},
    }


class QueueTests(unittest.TestCase):
    def test_sample_is_valid(self):
        run.validate_task(sample_task())

    def test_placeholder_fields(self):
        t = sample_task()
        t["inputs"]["catalog_placeholders"] = ["S.answer"]
        t["expected"]["verdict"] = run.PASS_PLACEHOLDER
        run.validate_task(t)
        t["inputs"]["catalog_placeholders"] = ["bad name"]
        self.assertRaises(run.TaskError, run.validate_task, t)
        t = sample_task()
        t["expected"]["verdict"] = run.PASS_PLACEHOLDER
        self.assertRaises(run.TaskError, run.validate_task, t)

    def test_build_module_cannot_be_the_proof_module(self):
        t = sample_task()
        t["inputs"]["build_modules"] = [run.PROOF_MODULE]
        self.assertRaises(run.TaskError, run.validate_task, t)

    def test_every_task_needs_a_module(self):
        t = sample_task()
        t["type"] = "build_replay"
        del t["inputs"]["files"], t["inputs"]["guard"]
        run.validate_task(t)
        t["inputs"]["build_modules"] = []
        self.assertRaises(run.TaskError, run.validate_task, t)

    def test_replay_timeout_is_accepted(self):
        t = sample_task()
        t["timeouts"] = {"replay_min": 200, "audit_min": 5}
        run.validate_task(t)
        t["timeouts"] = {"other_min": 5}
        self.assertRaises(run.TaskError, run.validate_task, t)

    def test_shipped_queue_is_valid(self):
        with open(run.QUEUE_PATH, encoding="utf-8") as f:
            queue = json.load(f)
        for t in queue["tasks"]:
            run.validate_task(t)
            if t["type"] == "claimed_solve_recheck":
                self.assertTrue(run.guard_args(t["inputs"]["guard"]), t["id"])

    def test_guard_args(self):
        self.assertEqual(run.guard_args("example : type_of% @_root_.S.main := _root_.OMA.solution"),
                         ["--guard-statement", "S.main", "--guard-proof", "OMA.solution"])
        self.assertEqual(run.guard_args("example : ¬ (type_of% @_root_.S.main) := _root_.OMA.disproof"),
                         ["--guard-statement", "S.main", "--guard-proof", "OMA.disproof", "--guard-neg"])
        self.assertEqual(
            run.guard_args("example : _root_.S.answer = _root_.OMA.answer → type_of% @_root_.S.q := _root_.OMA.solution"),
            ["--guard-statement", "S.q", "--guard-proof", "OMA.solution", "--guard-eq", "S.answer", "OMA.answer"])
        self.assertEqual(run.guard_args("example : True := trivial"), [])
        self.assertEqual(run.guard_args(None), [])


class PinsAndFilesTests(unittest.TestCase):
    def test_read_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run.read_manifest(d), (None, []))
            with open(os.path.join(d, run.MANIFEST_FILE), "w", encoding="utf-8") as f:
                json.dump({"packages": [{"name": "mathlib", "rev": "a" * 40, "inputRev": "v1", "url": "u"},
                                        {"name": "batteries", "rev": "b" * 40}]}, f)
            sha, pkgs = run.read_manifest(d)
            self.assertEqual(len(sha), 64)
            self.assertEqual([p["name"] for p in pkgs], ["batteries", "mathlib"])
            self.assertEqual(pkgs[1]["rev"], "a" * 40)

    def test_snapshot_sees_edits_additions_and_removals(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "build"))
            for name, text in (("a.txt", "a"), ("build/x.olean", "olean"), ("gone.txt", "g")):
                with open(os.path.join(d, name), "w") as f:
                    f.write(text)
            before = run.snapshot(d, ["build"])
            self.assertEqual(len(before[os.path.join("build", "x.olean")]), 64)
            self.assertEqual(run.snapshot_diff(before, run.snapshot(d, ["build"])), ([], 0))
            st = os.stat(os.path.join(d, "build", "x.olean"))
            with open(os.path.join(d, "build", "x.olean"), "w") as f:
                f.write("0lean")  # same size
            os.utime(os.path.join(d, "build", "x.olean"), ns=(st.st_atime_ns, st.st_mtime_ns))
            os.remove(os.path.join(d, "gone.txt"))
            with open(os.path.join(d, "new.txt"), "w") as f:
                f.write("n")
            changed, total = run.snapshot_diff(before, run.snapshot(d, ["build"]))
            self.assertEqual(total, 3)
            self.assertEqual(changed, sorted([os.path.join("build", "x.olean"), "gone.txt", "new.txt"]))

    def test_parse_axioms(self):
        out = "'A.b' depends on axioms: [propext,\n Classical.choice]\n'C' does not depend on any axioms\n"
        self.assertEqual(run.parse_axioms(out, ["A.b", "C", "D"]),
                         {"A.b": ["Classical.choice", "propext"], "C": [], "D": None})
        self.assertEqual(run.parse_axioms(out + out, ["C"]), {"C": None})


def result(verdict="pass", **over):
    r = {
        "schema": run.RESULT_SCHEMA, "task_sha256": "t", "verdict": verdict, "reasons": [],
        "steps": [{"name": "check", "exit_code": 0}, {"name": "checker-build", "exit_code": 0}],
        "exit_code": 0, "axioms": {"a": STD}, "audit": {"axioms": {"a": STD}, "axioms_placeholder_skipped": {"a": STD}},
        "kernel_replay": {"ran": True, "ok": True, "runs": [{"mode": "fresh", "modules": ["M"], "exit_code": 0}]},
        "flags": [], "scan": {"hits": []}, "toolchain": {"pinned": "p", "lean_version": "Lean (version 4.1, x, commit abc, Release)"},
        "pins": {"toolchain": "p", "mathlib_commit": "m", "manifest_sha256": "s", "chosen_by_runner": False},
        "inputs_verified": {},
    }
    r.update(over)
    return r


class AgreementTests(unittest.TestCase):
    def test_same_results_agree(self):
        self.assertEqual(run.agreement_view(result()), run.agreement_view(copy.deepcopy(result())))

    def test_kernel_replay_difference_is_seen(self):
        other = result(kernel_replay={"ran": True, "ok": False, "runs": [{"mode": "fresh", "modules": ["M"], "exit_code": 1}]})
        self.assertNotEqual(run.agreement_view(result())["kernel_replay"], run.agreement_view(other)["kernel_replay"])

    def test_pins_and_flags_are_compared_but_not_the_sandbox_flag(self):
        self.assertNotEqual(run.agreement_view(result())["pins"],
                            run.agreement_view(result(pins={"toolchain": "p", "mathlib_commit": "other"}))["pins"])
        self.assertNotEqual(run.agreement_view(result())["flags"],
                            run.agreement_view(result(flags=["catalog_placeholder"]))["flags"])
        self.assertEqual(run.agreement_view(result())["flags"],
                         run.agreement_view(result(flags=["proof_not_sandboxed"]))["flags"])

    def test_replay_scope_is_compared(self):
        a = result(kernel_replay={"ran": True, "ok": True, "scope": "fresh", "runs": []})
        b = result(kernel_replay={"ran": True, "ok": True, "scope": "own-modules", "runs": []})
        self.assertNotEqual(run.agreement_view(a)["kernel_replay"], run.agreement_view(b)["kernel_replay"])

    def test_checker_build_steps_are_not_compared(self):
        other = result(steps=[{"name": "check", "exit_code": 0}])
        self.assertEqual(run.agreement_view(result())["step_exit_codes"], run.agreement_view(other)["step_exit_codes"])


class FinishTests(unittest.TestCase):
    def finish(self, reasons, flags, replay=True, audit_ran=True, verdict="pending"):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "work", "src")
            os.makedirs(src)
            ctx = run.Ctx(os.path.join(d, "work"), src, None, None)
            r = run.new_result("x", "claimed_solve_recheck", "h", {"id": "m"}, "tc")
            r["verdict"] = verdict
            r["flags"] = list(flags)
            if replay:
                r["kernel_replay"] = {"ran": True, "ok": True, "runs": [{"mode": "fresh", "ok": True}]}
            if audit_ran:
                r["audit"] = {"schema": "verify-grid-audit/0"}
            return run.finish(ctx, r, list(reasons), "", "pass")

    def test_verdicts(self):
        self.assertEqual(self.finish([], [])["verdict"], "pass")
        self.assertEqual(self.finish([], ["catalog_placeholder"])["verdict"], run.PASS_PLACEHOLDER)
        self.assertEqual(self.finish(["kernel replay failed (M)"], ["catalog_placeholder"])["verdict"], "fail")
        self.assertFalse(self.finish([], ["catalog_placeholder"])["matches_expected"])

    def test_no_pass_without_replay_and_audit(self):
        r = self.finish([], [], replay=False)
        self.assertEqual((r["verdict"], r["reasons"]), ("fail", ["kernel replay did not run"]))
        r = self.finish([], [], audit_ran=False)
        self.assertEqual((r["verdict"], r["reasons"]), ("fail", ["audit did not run"]))

    def test_pins_are_recorded_even_when_the_run_stops_early(self):
        r = self.finish(["fetch failed"], [], replay=False, audit_ran=False, verdict="error")
        self.assertEqual(r["verdict"], "error")
        self.assertEqual(r["pins"]["note"], "the run stopped before the pins were resolved")
        self.assertIn("toolchain", r["pins"])

    def test_replay_with_no_module_gives_a_reason(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "work", "src")
            os.makedirs(src)
            ctx = run.Ctx(os.path.join(d, "work"), src, None, None)
            r = run.new_result("x", "build_replay", "h", {"id": "m"}, "tc")
            reasons = run.kernel_replay(ctx, r, {"tool": "leanchecker", "source": "toolchain", "sha256": "0", "path": "/x"},
                                        {}, [], [])
            ctx.log.close()
            self.assertEqual(reasons, ["kernel replay did not run: the task names no module to replay"])
            self.assertFalse(r["kernel_replay"]["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
