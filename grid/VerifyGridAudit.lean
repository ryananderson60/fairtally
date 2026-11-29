/-
Verify Grid audit program. The runner copies this file into its work directory and starts it
with `lake env lean --run VerifyGridAudit.lean <arguments>` in a process of its own.

It imports only `Lean`. The compiled modules under audit (the pinned statement, the proof) are
read as data with `importModules` and `loadExts := false`: none of their syntax, macros,
elaborators or `initialize` blocks is loaded or run here, so the proof cannot change what this
program means. It prints one line, `<nonce> <json>`, with:

* the axioms each target depends on (same walk as `#print axioms`),
* the same report with the value of each listed catalog placeholder not looked at (its type
  still is), as tools/oma_audit.lean of lefttosolve2/open-math-agents does it,
* facts about each placeholder (where it is declared, whether it depends on `sorryAx`),
* a kernel check of the guard (`Kernel.isDefEq` on the declared types),
* the footprint of the proof module: constants whose type mentions the elaborator, parser,
  macro, attribute or IO machinery, axioms it declares, unsafe or partial constants, and the
  environment extensions it adds entries to.

Why the type is enough for Lean's own tables: Lean registers an elaborator, macro, parser,
unexpander or initializer only for a declaration whose type is, as written, the expected
constant (`Lean.Macro`, `Lean.Elab.Command.CommandElab`, `Lean.ParserDescr`, `IO _`, ...), so an
alias does not get past it, and the extension entries are a second net for those tables.
Extension points of other packages (an Aesop tactic rule, a norm_num or positivity extension)
are covered by the type check only, through the few extension types named below. Whole
namespaces such as `Mathlib.Tactic` or `Mathlib.Meta` cannot be listed: they also hold the
lemmas that `ring` and `norm_num` put into proof terms, and a statement can contain such a term
(found on ltos-arxiv-2512.20878). Nothing here sees code that ran during compilation and left
no declaration.

The runner decides the verdict; this program only reports.
-/
import Lean

open Lean

namespace VerifyGridAudit

/-- A constant whose type mentions one of these can change how later files are read or run code
when it is loaded. An honest proof file declares none. -/
def metaPrefixes : List Name :=
  [`Lean.Elab, `Lean.Parser, `Lean.ParserDescr, `Lean.TrailingParserDescr, `Lean.Macro, `Lean.MacroM,
   `Lean.PrettyPrinter, `Lean.Meta, `Lean.Core, `Lean.Environment,
   `Lean.Attribute, `Lean.AttributeImpl, `Lean.KeyedDeclsAttribute, `Lean.Option, `Lean.Unhygienic,
   `Lean.Kernel, `Lean.Compiler, `Lean.IR, `Lean.Server, `Lean.Widget, `Lean.Linter,
   `IO, `BaseIO, `EIO, `Qq, `System, `Aesop.RuleTac, `Aesop.SimpleRuleTac, `Aesop.RuleBuilder,
   `Mathlib.Meta.NormNum.NormNumExt, `Mathlib.Meta.Positivity.PositivityExt,
   `Plausible, `ProofWidgets, `Std.Internal]

def isMetaName (n : Name) : Bool :=
  metaPrefixes.any fun p => p.isPrefixOf n

structure Args where
  nonce : String := ""
  modules : Array Name := #[]
  proofMod : Option Name := none
  targets : Array Name := #[]
  skips : Array Name := #[]
  guardStmt : Option Name := none
  guardProof : Option Name := none
  guardNeg : Bool := false
  guardEq : Option (Name × Name) := none

def nameArg (s : String) : Except String Name :=
  match s.toName with
  | .anonymous => .error s!"bad name argument: {s}"
  | n => .ok n

def parseArgs : List String → Args → Except String Args
  | [], a => .ok a
  | "--nonce" :: s :: r, a => parseArgs r { a with nonce := s }
  | "--module" :: s :: r, a => do parseArgs r { a with modules := a.modules.push (← nameArg s) }
  | "--proof-module" :: s :: r, a => do parseArgs r { a with proofMod := some (← nameArg s) }
  | "--target" :: s :: r, a => do parseArgs r { a with targets := a.targets.push (← nameArg s) }
  | "--skip" :: s :: r, a => do parseArgs r { a with skips := a.skips.push (← nameArg s) }
  | "--guard-statement" :: s :: r, a => do parseArgs r { a with guardStmt := some (← nameArg s) }
  | "--guard-proof" :: s :: r, a => do parseArgs r { a with guardProof := some (← nameArg s) }
  | "--guard-neg" :: r, a => parseArgs r { a with guardNeg := true }
  | "--guard-eq" :: x :: y :: r, a => do
      parseArgs r { a with guardEq := some ((← nameArg x), (← nameArg y)) }
  | s :: _, _ => .error s!"unknown argument: {s}"

/-- The axioms `root` depends on. The value of a constant in `skip` is not looked at.

The walk has no step limit: it ends when every constant that can be reached has been visited
once, so the list is never cut short. -/
def axiomsOf (env : Environment) (skip : NameSet) (root : Name) : Array Name := Id.run do
  let mut visited : NameSet := {}
  let mut todo : Array Name := #[root]
  let mut axs : Array Name := #[]
  while todo.size > 0 do
    let c := todo.back!
    todo := todo.pop
    if visited.contains c then continue
    visited := visited.insert c
    let skipped := skip.contains c
    let mut exprs : Array Expr := #[]
    match env.find? c with
    | some (.axiomInfo v) =>
      axs := axs.push c
      exprs := #[v.type]
    | some (.defnInfo v) => exprs := if skipped then #[v.type] else #[v.type, v.value]
    | some (.thmInfo v) => exprs := if skipped then #[v.type] else #[v.type, v.value]
    | some (.opaqueInfo v) => exprs := if skipped then #[v.type] else #[v.type, v.value]
    | some (.quotInfo _) => pure ()
    | some (.ctorInfo v) => exprs := #[v.type]
    | some (.recInfo v) => exprs := #[v.type]
    | some (.inductInfo v) =>
      exprs := #[v.type]
      for ctor in v.ctors do
        unless visited.contains ctor do todo := todo.push ctor
    | none => pure ()
    for e in exprs do
      for n in e.getUsedConstants do
        unless visited.contains n do todo := todo.push n
  return axs.qsort Name.lt

def kindOf : ConstantInfo → String
  | .axiomInfo _ => "axiom"
  | .defnInfo _ => "def"
  | .thmInfo _ => "theorem"
  | .opaqueInfo _ => "opaque"
  | .quotInfo _ => "quot"
  | .inductInfo _ => "inductive"
  | .ctorInfo _ => "constructor"
  | .recInfo _ => "recursor"

def moduleOf (env : Environment) (n : Name) : Option Name := do
  let idx ← env.getModuleIdxFor? n
  env.header.moduleNames[idx.toNat]?

def names (a : Array Name) : Json :=
  Json.arr (a.map fun n => Json.str (toString n))

def optName : Option Name → Json
  | some n => Json.str (toString n)
  | none => Json.null

def defEq (env : Environment) (a b : Expr) : Bool :=
  match Kernel.isDefEq env {} a b with
  | .ok r => r
  | .error _ => false

/-- Every ordering of a short list. -/
partial def orderings : List Level → List (List Level)
  | [] => [[]]
  | l => l.foldl (init := []) fun acc x => acc ++ ((orderings (l.erase x)).map (x :: ·))

/-- Kernel check of the guard against one instance of the statement's type.
Returns (status, detail); status is "ok", "mismatch" or "not_checked". -/
def checkGuardWith (env : Environment) (a : Args) (proof : ConstantInfo) (stmtType : Expr) :
    String × String := Id.run do
  let want := if a.guardNeg then mkApp (mkConst ``Not) stmtType else stmtType
  match a.guardEq with
  | none =>
    return if defEq env proof.type want then ("ok", "") else ("mismatch", "declared type differs from the statement")
  | some (lhs, rhs) =>
    -- expected shape: `lhs = rhs → want`
    let ty := match proof.type with
      | .forallE .. => proof.type
      | t => match Kernel.whnf env {} t with
        | .ok t' => t'
        | .error _ => t
    let .forallE _ dom body _ := ty
      | return ("mismatch", "declared type is not an implication")
    if body.hasLooseBVars then
      return ("mismatch", "conclusion depends on the hypothesis")
    let dom := match dom.getAppFn with
      | .const ``Eq _ => dom
      | _ => match Kernel.whnf env {} dom with
        | .ok d => d
        | .error _ => dom
    unless dom.isAppOfArity ``Eq 3 do
      return ("mismatch", "hypothesis is not an equation")
    let (some l, some r) := (env.find? lhs, env.find? rhs)
      | return ("mismatch", "a guard declaration is missing")
    unless l.levelParams.isEmpty && r.levelParams.isEmpty do
      return ("not_checked", "the equation sides have universe parameters")
    unless defEq env dom.appFn!.appArg! (mkConst lhs) && defEq env dom.appArg! (mkConst rhs) do
      return ("mismatch", "hypothesis is not the expected equation")
    return if defEq env body want then ("ok", "") else ("mismatch", "conclusion differs from the statement")

/-- Kernel check of the guard. The proof must be exactly as universe polymorphic as the
statement: a proof with fewer universe parameters proves a weaker theorem, and the elaborated
guard in the check file would still accept it. -/
def checkGuard (env : Environment) (a : Args) : String × String := Id.run do
  let (some stmtName, some proofName) := (a.guardStmt, a.guardProof)
    | return ("not_checked", "the guard is not in a form the audit can rebuild")
  let (some stmt, some proof) := (env.find? stmtName, env.find? proofName)
    | return ("mismatch", "a guard declaration is missing")
  if stmt.levelParams.length != proof.levelParams.length then
    return ("mismatch", "the proof and the statement differ in their number of universe parameters")
  let params := proof.levelParams.map mkLevelParam
  -- the proof may name or order its universe parameters differently
  let candidates := if params.length ≤ 4 then orderings params else [params]
  let mut last : String × String := ("mismatch", "declared type differs from the statement")
  for ps in candidates do
    let r := checkGuardWith env a proof (stmt.type.instantiateLevelParams stmt.levelParams ps)
    if r.1 == "ok" then return r
    last := r
  return last

def run (a : Args) : IO Json := do
  initSearchPath (← findSysroot)
  let env ← importModules (a.modules.map fun m => { module := m, importAll := true }) {} 0
  let skip : NameSet := a.skips.foldl (fun s n => s.insert n) {}
  let mut plain : Array (String × Json) := #[]
  let mut skipped : Array (String × Json) := #[]
  let mut decls : Array (String × Json) := #[]
  for t in a.targets do
    match env.find? t with
    | none =>
      plain := plain.push (toString t, Json.null)
      skipped := skipped.push (toString t, Json.null)
      decls := decls.push (toString t, Json.null)
    | some ci =>
      plain := plain.push (toString t, names (axiomsOf env {} t))
      skipped := skipped.push (toString t, names (axiomsOf env skip t))
      decls := decls.push (toString t, Json.mkObj [
        ("kind", Json.str (kindOf ci)),
        ("module", optName (moduleOf env t)),
        ("unsafe", Json.bool ci.isUnsafe)])
  let mut placeholders : Array (String × Json) := #[]
  for p in a.skips do
    match env.find? p with
    | none => placeholders := placeholders.push (toString p, Json.null)
    | some ci =>
      let reachable := a.targets.any fun t => (axiomsOf env {} t) != (axiomsOf env (({} : NameSet).insert p) t)
      placeholders := placeholders.push (toString p, Json.mkObj [
        ("kind", Json.str (kindOf ci)),
        ("module", optName (moduleOf env p)),
        ("axioms", names (axiomsOf env {} p)),
        ("changes_a_target_report", Json.bool reachable)])
  -- Footprint of the proof module.
  let mut footprint : Json := Json.null
  if let some pm := a.proofMod then
    match env.getModuleIdx? pm with
    | none => footprint := Json.mkObj [("error", Json.str "proof module is not in the environment")]
    | some idx =>
      let md := env.header.moduleData[idx.toNat]!
      let mut metaHits : Array Name := #[]
      let mut axiomsDeclared : Array Name := #[]
      let mut unsafeDecls : Array Name := #[]
      let mut count := 0
      for n in md.constNames do
        count := count + 1
        match env.find? n with
        | none => pure ()
        | some ci =>
          if ci.type.getUsedConstants.any isMetaName then metaHits := metaHits.push n
          if ci matches .axiomInfo _ then axiomsDeclared := axiomsDeclared.push n
          if ci.isUnsafe || ci.isPartial then unsafeDecls := unsafeDecls.push n
      -- Entries the module adds to environment extensions (parser tables, macro and elaborator
      -- tables, initializers, attributes). They can exist without any new constant.
      let exts := md.entries.filterMap fun (n, es) =>
        if es.size > 0 then some (toString n, Json.num es.size) else none
      footprint := Json.mkObj [
        ("constants", Json.num count),
        ("extension_entries", Json.mkObj exts.toList),
        ("meta_typed", names (metaHits.qsort Name.lt)),
        ("axioms_declared", names (axiomsDeclared.qsort Name.lt)),
        ("unsafe_or_partial", names (unsafeDecls.qsort Name.lt)),
        ("imports", names (md.imports.map (·.module)))]
  let (gs, gd) := checkGuard env a
  return Json.mkObj [
    ("schema", Json.str "verify-grid-audit/0"),
    ("lean", Json.str Lean.versionString),
    ("axioms", Json.mkObj plain.toList),
    ("axioms_placeholder_skipped", Json.mkObj skipped.toList),
    ("targets", Json.mkObj decls.toList),
    ("placeholders", Json.mkObj placeholders.toList),
    ("guard_kernel", Json.mkObj [("status", Json.str gs), ("detail", Json.str gd)]),
    ("proof_module", footprint)]

end VerifyGridAudit

def main (args : List String) : IO UInt32 := do
  match VerifyGridAudit.parseArgs args {} with
  | .error e =>
    IO.eprintln s!"verify-grid audit: {e}"
    return 2
  | .ok a =>
    let j ← VerifyGridAudit.run a
    IO.println s!"{a.nonce} {j.compress}"
    return 0
