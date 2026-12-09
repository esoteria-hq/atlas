/-
Cloud computer terminal sandbox isolation policy
(`cloud_computer/cloud_computer/terminal_sandbox.py`).

Proves:
1. Service environment secrets never pass `clean_environment`.
2. Authenticated (userinfo or credential query) or malformed proxy URLs are refused by
   `clean_environment`, while `no_proxy` is never blocked on URL parsing.
3. `_home_bound_over` returns a mount target only for `InHome` when `sandboxed = true`.
4. Coding jobs (`_coding_job_logins`) never bind the user's all-logins descriptor (`bound = none`)
   and always set `GIT_CONFIG_GLOBAL = /dev/null`.
5. A sandboxed coding job in `InHome` always hides `HOME_FOLDERS` with tmpfs mounts.
6. `sandbox_arguments` never binds `home_folders` when running under `OldFolders`.
7. `app_arguments` refuses native apps unless a `task_id` is given and its owned `Xauthority` file
   exists.

`main` prints `table.json`, which `cloud_computer/tests/test_terminal_sandbox_proof.py` checks
against real Python execution.
-/

import Std.Tactic.BVDecide

inductive EnvVarKind where
  | proxy
  | noProxy
  | serviceSecret
  deriving Repr, DecidableEq

inductive TaskKind where
  | inHome
  | oldFolders
  deriving Repr, DecidableEq

/-- Mirrors `clean_environment` allow-list. -/
def envVarPassed (kind : EnvVarKind) : Bool :=
  match kind with
  | .proxy => true
  | .noProxy => true
  | .serviceSecret => false

/-- Mirrors `clean_environment` credential and URL-parse refusal. -/
def proxyAccepted (kind : EnvVarKind) (hasUserInfo hasCredQuery malformed : Bool) : Bool :=
  match kind with
  | .serviceSecret => false
  | .noProxy => true
  | .proxy => !(hasUserInfo || hasCredQuery || malformed)

/-- Mirrors `_home_bound_over`. -/
def homeBoundOver (task : TaskKind) (sandboxed : Bool) : Bool :=
  task == .inHome && sandboxed

/-- Mirrors `seen_logins` vs `_coding_job_logins` full-logins descriptor binding. -/
def bindsAllUserLogins (codingJob : Bool) : Bool :=
  !codingJob

/-- Mirrors `_coding_job_logins` `GIT_CONFIG_GLOBAL = os.devnull`. -/
def isolatesGitConfig (codingJob : Bool) : Bool :=
  codingJob

/-- Mirrors `_coding_job_logins` `hidden = cli_logins.HOME_FOLDERS`. -/
def hidesHomeFolders (task : TaskKind) (sandboxed codingJob : Bool) : Bool :=
  codingJob && homeBoundOver task sandboxed

/-- Mirrors `sandbox_arguments` guard on `isinstance(task, InHome)` before binding `home_folders`. -/
def sandboxBindsHomeFolders (task : TaskKind) (hasHomeFolders : Bool) : Bool :=
  task == .inHome && hasHomeFolders

/-- Mirrors `app_arguments` task ownership and Xauthority existence checks. -/
def nativeAppAllowed (hasTaskId hasAuthorityFile : Bool) : Bool :=
  hasTaskId && hasAuthorityFile

theorem serviceEnvNeverLeaks : envVarPassed .serviceSecret = false := by
  rfl

theorem authenticatedOrMalformedProxyRefused
    (userInfo credQuery malformed : Bool)
    (h : userInfo = true ∨ credQuery = true ∨ malformed = true) :
    proxyAccepted .proxy userInfo credQuery malformed = false := by
  cases userInfo <;> cases credQuery <;> cases malformed <;> simp_all [proxyAccepted]

theorem unsandboxedOrOldNeverBindsHome
    (task : TaskKind) (sandboxed : Bool)
    (h : task = .oldFolders ∨ sandboxed = false) :
    homeBoundOver task sandboxed = false := by
  cases task <;> cases sandboxed <;> simp_all [homeBoundOver]

theorem codingJobNeverSeesUserLogins :
    bindsAllUserLogins true = false ∧ isolatesGitConfig true = true := by
  exact ⟨rfl, rfl⟩

theorem sandboxedCodingJobInHomeHidesHomeFolders :
    hidesHomeFolders .inHome true true = true := by
  rfl

theorem sandboxNeverBindsHomeFoldersOnOldFolders (hasFolders : Bool) :
    sandboxBindsHomeFolders .oldFolders hasFolders = false := by
  cases hasFolders <;> rfl

theorem nativeAppRequiresOwnedTaskDisplay
    (hasTask hasAuth : Bool) (h : nativeAppAllowed hasTask hasAuth = true) :
    hasTask = true ∧ hasAuth = true := by
  cases hasTask <;> cases hasAuth <;> simp_all [nativeAppAllowed]

private def bools : List Bool := [false, true]
private def envKinds : List EnvVarKind := [.proxy, .noProxy, .serviceSecret]
private def taskKinds : List TaskKind := [.inHome, .oldFolders]
private def bstr (b : Bool) : String := if b then "true" else "false"
private def estr : EnvVarKind -> String
  | .proxy => "proxy"
  | .noProxy => "noProxy"
  | .serviceSecret => "serviceSecret"
private def tstr : TaskKind -> String
  | .inHome => "inHome"
  | .oldFolders => "oldFolders"

private def envRows : List String :=
  envKinds.flatMap fun k =>
  bools.flatMap fun u =>
  bools.flatMap fun q =>
  bools.map fun m =>
    "{\"kind\":\"" ++ estr k ++ "\",\"hasUserInfo\":" ++ bstr u ++
    ",\"hasCredQuery\":" ++ bstr q ++ ",\"malformed\":" ++ bstr m ++
    ",\"passed\":" ++ bstr (envVarPassed k) ++
    ",\"accepted\":" ++ bstr (proxyAccepted k u q m) ++ "}"

private def loginRows : List String :=
  taskKinds.flatMap fun t =>
  bools.flatMap fun s =>
  bools.map fun c =>
    "{\"task\":\"" ++ tstr t ++ "\",\"sandboxed\":" ++ bstr s ++
    ",\"codingJob\":" ++ bstr c ++
    ",\"homeBoundOver\":" ++ bstr (homeBoundOver t s) ++
    ",\"bindsAllUserLogins\":" ++ bstr (bindsAllUserLogins c) ++
    ",\"isolatesGitConfig\":" ++ bstr (isolatesGitConfig c) ++
    ",\"hidesHomeFolders\":" ++ bstr (hidesHomeFolders t s c) ++ "}"

private def sandboxRows : List String :=
  taskKinds.flatMap fun t =>
  bools.map fun hf =>
    "{\"task\":\"" ++ tstr t ++ "\",\"hasHomeFolders\":" ++ bstr hf ++
    ",\"bindsHomeFolders\":" ++ bstr (sandboxBindsHomeFolders t hf) ++ "}"

private def appRows : List String :=
  bools.flatMap fun tid =>
  bools.map fun auth =>
    "{\"hasTaskId\":" ++ bstr tid ++ ",\"hasAuthorityFile\":" ++ bstr auth ++
    ",\"allowed\":" ++ bstr (nativeAppAllowed tid auth) ++ "}"

def main : IO Unit := do
  IO.println "{"
  IO.println ("  \"env\": [\n    " ++ String.intercalate ",\n    " envRows ++ "\n  ],")
  IO.println ("  \"logins\": [\n    " ++ String.intercalate ",\n    " loginRows ++ "\n  ],")
  IO.println ("  \"sandbox\": [\n    " ++ String.intercalate ",\n    " sandboxRows ++ "\n  ],")
  IO.println ("  \"app\": [\n    " ++ String.intercalate ",\n    " appRows ++ "\n  ]")
  IO.println "}"
