# Installs, updates or removes a Self-hosted Atlas on this Windows PC in one command, with no
# administrator rights: scripts/install.sh's contract on Windows
# (docs/adr/2026-11-29-a-self-hosted-atlas-installs-with-one-command.md):
#
#   powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.ps1 | iex"
#   powershell -ExecutionPolicy Bypass -File install.ps1 -From C:\code\atlas -NoBrowser
#
# It takes install.sh's flags in either spelling (-NoBrowser or --no-browser), never asks, keeps
# its exit codes and -Machine lines, and writes the files the app reads (.atlas-install, settings,
# the profile's client.json). The engine and Atlas's Chrome run as two Scheduled Tasks of the
# user's own, started at sign-in by scripts/windows_service.py, which starts each again whenever
# it ends; the tasks also fire every minute, which does nothing while one runs and starts it again
# if its service runner itself was stopped. Written for Windows PowerShell 5.1, which every
# Windows 10 and 11 PC has, and kept to ASCII, which it reads a file without a BOM as.
#
# Exit codes: 0 done; 1 a step failed (its lines are in install.log); 2 a flag it doesn't know;
# 3 a program it needs is missing; 4 this computer isn't one it supports, for a reason its failed
# line names (Get-CantRunHere's, administrator for a PowerShell with administrator rights where
# UAC is on, no-user-folder, or cloud-computer for --cloud-computer docker, which runs on a Mac or
# Linux only); 5 another install is running; 6 the code couldn't be fetched; 7 its packages
# couldn't be installed; 8 the engine didn't start or answer; 10 installed and running, but
# Atlas's Chrome didn't start.
#
# With -Machine, every line on stdout is tab-separated, its first field its kind:
#   step <id> <words> | note <words> | next <words> | done <engine address> |
#   failed <code> <words> [<a command that fixes it, for the user to run> [<reason>]]

# Atlas's engine side is x64 on every PC, an ARM one included: four of the engine's packages
# (onnxruntime, cryptography, httptools, claude-agent-sdk) have no build for Windows on ARM, and
# Windows 11 runs x64 programs on ARM. So uv, Python and its packages, git, the Visual C++ runtime
# and Chrome for Testing below are each x64's build, and uv is told the x64 Python by name.
$UvVersion = "0.11.2"
$UvSha256 = "171b7ccda1bbd562da6babeffcf533a1c6cc7862cf998da826e1db534fc43e48"
$Python = "cpython-3.12-windows-x86_64-none"
$DefaultSource = "https://github.com/esoteria-hq/atlas"
$DefaultPort = 8700
$DefaultChromePort = 8791
$ChromeVersion = "158.0.8127.88"
# Chrome for Testing's win64 zip (measured 2026-12-03).
$ChromeSha256 = "fda73ca9ffc7f02c5c85165cb472152540a76a7cecd8ec11314ea781e4454109"
# Git for Windows's MinGit, the git made for programs to carry: the Rolodex keeps its pages in git,
# and a PC has none.
$GitVersion = "2.56.1"
$GitUrl = "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.1/MinGit-2.56.1-64-bit.zip"
$GitSha256 = "4a92850b6e917da4fd010669b614b55dccf5b0ec333a534cc4be4700dfefdafd"
# Microsoft's Visual C++ runtime DLLs, as the msvc-runtime wheel carries them: onnxruntime (which
# markitdown's file-type check loads) needs msvcp140.dll, which Python doesn't bring and a PC
# without the runtime installed lacks. Putting them beside Python needs no admin rights.
$RuntimeUrl = "https://files.pythonhosted.org/packages/98/33/be9ef68901200813fc174a06758b4ae48ca4eb58fa783280dd879d5fd048/msvc_runtime-14.51.36231-cp312-cp312-win_amd64.whl"
$RuntimeSha256 = "89f70d1a37bb64164cdb09d02dd82d6b1400e1310be2995b4ed5a9f23efe2222"
$CodexVersion = "0.172.0"
$Arrow = [char]0x203A
$GoogleChromeCommand = "winget install --exact --id Google.Chrome"
$ChromeBlockedWords = "Atlas can't browse the web yet: the Chrome Atlas downloads can't start on this PC. Install Google Chrome with this command:"
$ChromeCantStartWords = "Atlas can't browse the web yet: Atlas's Chrome can't start on this PC. Chrome said:"

$ErrorActionPreference = "Stop"

function Show-Usage {
  @"
Installs Atlas's engine on this PC and keeps it running.

  install.ps1 [-From <GitHub address or folder>] [-Ref <branch, tag or commit>] [-Port <n>]
              [-NoBrowser | -Browser] [-NoApp] [-Machine]
  install.ps1 -Uninstall [-RemoveData] [-Machine]

  -From        where to get Atlas's code (default: $DefaultSource)
  -Ref         which version of it (default: that source's own)
  -Port        the engine's port on 127.0.0.1 (default: $DefaultPort)
  -NoBrowser   don't give Atlas its own Chrome on this PC (remembered; -Browser undoes it)
  -NoApp       don't say where to get the Atlas app (the app passes it)
  -Machine     tab-separated progress lines, for a program to read
  -Uninstall   remove the engine's tasks and code; your data stays
  -RemoveData  with -Uninstall, delete your Atlas data too

install.sh's spellings (--no-browser) work too. ATLAS_HOME names the data's folder (default:
~\.atlas), ATLAS_INSTALL_DIR the code's (default: %LOCALAPPDATA%\atlas), ATLAS_INSTALL_UV a uv to
use instead of downloading one.
"@
}

function Stop-Install([int]$Code) {
  $script:EndCode = $Code
  throw "Atlas install ends with exit code $Code"
}

function Write-Line([string]$Line) {
  [Console]::Out.Write($Line + "`n")
  [Console]::Out.Flush()
}

function Add-Log([string]$Text) {
  if ($script:Log) { [IO.File]::AppendAllText($script:Log, $Text, $script:Utf8) }
}

function Say-Step([string]$Id, [string]$Words) {
  if ($script:Machine) { Write-Line "step`t$Id`t$Words" } else { Write-Host "==> $Words" }
  Add-Log "`n== $Words`n"
}

function Say-Note([string]$Words) {
  if ($script:Machine) { Write-Line "note`t$Words" } else { Write-Host "    $Words" }
}

function Say-Next([string]$Words) {
  if ($script:Machine) { Write-Line "next`t$Words" } else { Write-Host "  - $Words" }
}

function Fail([int]$Code, [string]$Words, [string]$Reason = "") {
  if ($script:Machine -and $Reason) {
    Write-Line "failed`t$Code`t$Words`t`t$Reason"
  } elseif ($script:Machine) {
    Write-Line "failed`t$Code`t$Words"
  } else {
    [Console]::Error.WriteLine("Atlas install: $Words")
    if ($script:Log -and (Test-Path $script:Log) -and (Get-Item $script:Log).Length -gt 0) {
      [Console]::Error.WriteLine("The last lines of $($script:Log):")
      Get-Content $script:Log -Tail 20 | ForEach-Object { [Console]::Error.WriteLine("    $_") }
    }
  }
  Stop-Install $Code
}

# One argument as a Windows program's command line parser reads it back.
function Format-Argument([string]$Argument) {
  if ($Argument -ne "" -and $Argument -notmatch '[\s"]') { return $Argument }
  return '"' + ($Argument -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
}

function Join-Arguments([string[]]$Arguments) {
  return (@($Arguments | ForEach-Object { Format-Argument $_ }) -join " ")
}

# Runs a program with no window and its input closed; what it says goes to install.log. Returns
# its exit code and output, or exit code -1 when it ran past $Seconds (it and what it started are
# stopped). $Environment's names are set over this one's, or removed where $null.
function Invoke-Program {
  param([string]$Program, [string[]]$Arguments = @(), [hashtable]$Environment = @{},
    [string]$Directory = "", [int]$Seconds = 0)
  $info = New-Object Diagnostics.ProcessStartInfo
  # A bare name is found on PATH, as a shell finds it; Windows itself would look in System32 first.
  if ($Program -notmatch '[\\/]') {
    $found = Get-Command $Program -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { $Program = $found.Source }
  }
  $info.FileName = $Program
  $info.Arguments = Join-Arguments $Arguments
  $info.UseShellExecute = $false
  $info.CreateNoWindow = $true
  $info.RedirectStandardInput = $true
  $info.RedirectStandardOutput = $true
  $info.RedirectStandardError = $true
  $info.StandardOutputEncoding = $script:Utf8
  $info.StandardErrorEncoding = $script:Utf8
  if ($Directory) { $info.WorkingDirectory = $Directory }
  foreach ($name in $Environment.Keys) {
    if ($null -eq $Environment[$name]) { $info.EnvironmentVariables.Remove($name) }
    else { $info.EnvironmentVariables[$name] = [string]$Environment[$name] }
  }
  Add-Log "> $(Split-Path -Leaf $Program) $($info.Arguments)`n"
  try {
    $process = [Diagnostics.Process]::Start($info)
  } catch {
    Add-Log "  couldn't start it: $($_.Exception.Message)`n"
    return @{ Code = -1; Out = ""; Err = "" }
  }
  $process.StandardInput.Close()
  $out = $process.StandardOutput.ReadToEndAsync()
  $err = $process.StandardError.ReadToEndAsync()
  $code = $null
  if ($Seconds -gt 0 -and -not $process.WaitForExit($Seconds * 1000)) {
    Invoke-Program "taskkill.exe" @("/T", "/F", "/PID", [string]$process.Id) | Out-Null
    $code = -1
  }
  $process.WaitForExit()
  if ($null -eq $code) { $code = $process.ExitCode }
  Add-Log ($out.Result + $err.Result)
  return @{ Code = $code; Out = $out.Result; Err = $err.Result }
}

function Invoke-Atlas([string[]]$Arguments) {
  return Invoke-Program $script:Atlas $Arguments -Directory $script:AtlasHome `
    -Environment @{ ATLAS_HOME = $script:AtlasHome; PYTHONUTF8 = "1"; PATH = "$(Get-GitFolder);$env:Path" }
}

function Invoke-Uv([string]$Directory, [string[]]$Arguments) {
  $dir = $script:InstallDir
  return Invoke-Program $script:Uv $Arguments -Directory $Directory -Environment @{
    VIRTUAL_ENV = $null; UV_PROJECT_ENVIRONMENT = $null
    UV_CACHE_DIR = "$dir\cache"; UV_PYTHON_INSTALL_DIR = "$dir\python"
    UV_PYTHON = $Python; UV_PYTHON_PREFERENCE = "only-managed"; UV_PYTHON_INSTALL_BIN = "0"
    UV_PYTHON_INSTALL_REGISTRY = "0"; UV_NO_CONFIG = "1"; UV_NO_PROGRESS = "1"
  }
}

function Save-Download([string]$Url, [string]$Path) {
  for ($try = 1; $try -le 3; $try++) {
    try {
      (New-Object Net.WebClient).DownloadFile($Url, $Path)
      return $true
    } catch {
      Add-Log "download of $Url, try $($try): $($_.Exception.Message)`n"
    }
  }
  return $false
}

function Get-Sha256([string]$Path) {
  return (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLowerInvariant()
}

function Expand-Zip([string]$Zip, [string]$Folder) {
  try {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($Zip, $Folder)
    return $true
  } catch {
    Add-Log "couldn't unpack $($Zip): $($_.Exception.Message)`n"
    return $false
  }
}

# The HTTP status 127.0.0.1's $Url answers, or 0 when nothing answers there.
function Get-Status([string]$Url, [string]$Token) {
  try {
    $request = [Net.WebRequest]::Create($Url)
    $request.Proxy = $null
    $request.Timeout = 5000
    if ($Token) { $request.Headers.Add("Authorization", "Bearer $Token") }
    $response = $request.GetResponse()
    $status = [int]$response.StatusCode
    $response.Close()
    return $status
  } catch {
    $problem = $_.Exception
    while ($problem -and -not ($problem -is [Net.WebException])) { $problem = $problem.InnerException }
    if ($problem -and $problem.Response) { return [int]$problem.Response.StatusCode }
    return 0
  }
}

function Write-Text([string]$Path, [string]$Text) {
  [IO.File]::WriteAllText($Path, $Text, $script:Utf8)
}

function New-Folder([string]$Path) {
  New-Item -ItemType Directory -Force -Path $Path | Out-Null
}

function Remove-Folder([string]$Path) {
  if (Test-Path -LiteralPath $Path) { Remove-Item -LiteralPath $Path -Recurse -Force }
}

function Take-Lock {
  $lock = "$($script:InstallDir)\.lock"
  try {
    New-Item -ItemType Directory -Path $lock -ErrorAction Stop | Out-Null
  } catch {
    $other = Get-Content "$lock\pid" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($other -and (Get-Process -Id $other -ErrorAction SilentlyContinue)) {
      Fail 5 "another Atlas install is running (process $other); try again when it ends."
    }
    Remove-Folder $lock
    try { New-Item -ItemType Directory -Path $lock -ErrorAction Stop | Out-Null }
    catch { Fail 1 "couldn't lock $($script:InstallDir)." }
  }
  $script:LockDir = $lock
  Write-Text "$lock\pid" "$PID"
}

function Release-Lock {
  if ($script:LockDir) {
    Remove-Folder $script:LockDir
    $script:LockDir = $null
  }
}

# What a PowerShell with administrator rights makes belongs to the Administrators group, and Python
# gives a private folder (the profile's credentials) only SYSTEM, Administrators and its owner.
# Where UAC is on, the tasks run with the user's normal rights, in which Administrators counts for
# nothing, so the engine could read none of it. With UAC off, or as the built-in Administrator
# (whose rights UAC leaves whole by default), the tasks run with the same rights as the install.
function Test-NotElevated {
  $me = [Security.Principal.WindowsIdentity]::GetCurrent()
  if (-not ([Security.Principal.WindowsPrincipal]$me).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { return }
  $uac = Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System" -ErrorAction SilentlyContinue
  if (-not $uac -or $uac.EnableLUA -eq 0) { return }
  if ($me.User.Value.EndsWith("-500") -and $uac.FilterAdministratorToken -ne 1) { return }
  Fail 4 "this PowerShell runs with administrator rights, and Atlas installs for you alone. Open PowerShell without Run as administrator and run the command again: Atlas runs with your own rights, which can't read what an administrator's PowerShell makes." "administrator"
}

# Why a computer can't run Atlas, as its reason and words, or nothing when it can: $Os is
# Windows's name for itself, $Arch the PC's own processor, $Build Windows's build (Windows 11 is
# 22000 and later) and $PowerShell this PowerShell's version.
function Get-CantRunHere([string]$Os, [string]$Arch, [int]$Build, [version]$PowerShell) {
  if ($Os -ne "Windows_NT") { return "not-windows", "install.ps1 installs on Windows; on a Mac or Linux, run install.sh." }
  if ($Arch -eq "ARM64" -and $Build -lt 22000) {
    return "windows-10-on-arm", "Atlas needs Windows 11 on a PC with an ARM processor: its engine is an x64 program, which Windows 10 can't run on ARM. Update this PC to Windows 11, then run this again."
  }
  if ($Arch -notin @("ARM64", "AMD64")) {
    return "not-64-bit", "Atlas runs on 64-bit Windows: an Intel or AMD (x64) PC, or an ARM PC with Windows 11; this is $Arch."
  }
  if ($PowerShell.Major -lt 5) {
    return "old-powershell", "Atlas's installer needs Windows PowerShell 5.1, which Windows 10 and 11 have; this is $PowerShell."
  }
}

function Test-System {
  # A 32-bit PowerShell (the uninstaller's) reads x86, with the PC's own processor beside it.
  $arch = $env:PROCESSOR_ARCHITEW6432
  if (-not $arch) { $arch = $env:PROCESSOR_ARCHITECTURE }
  $script:OnArm = $arch -eq "ARM64"
  $cant = Get-CantRunHere $env:OS $arch ([Environment]::OSVersion.Version.Build) $PSVersionTable.PSVersion
  if ($cant) { Fail 4 $cant[1] $cant[0] }
  if (-not (Get-Command schtasks -ErrorAction SilentlyContinue)) {
    Fail 3 "Atlas needs Windows's Task Scheduler (schtasks), which this PC doesn't have."
  }
}

# uv at the version Atlas pins, in Atlas's own folder; the user's own uv is never used or changed.
function Get-Uv {
  if ($env:ATLAS_INSTALL_UV) {
    $script:Uv = $env:ATLAS_INSTALL_UV
    return
  }
  $folder = "$($script:InstallDir)\uv\$UvVersion"
  $script:Uv = "$folder\uv.exe"
  if (Test-Path $script:Uv) { return }
  Say-Step uv "Getting uv $UvVersion"
  $url = "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-x86_64-pc-windows-msvc.zip"
  $scratch = "$($script:InstallDir)\uv\.fetching"
  Remove-Folder $scratch
  New-Folder $scratch
  if (-not (Save-Download $url "$scratch\uv.zip")) { Fail 1 "couldn't download uv from $url." }
  if ((Get-Sha256 "$scratch\uv.zip") -ne $UvSha256) {
    Remove-Folder $scratch
    Fail 1 "the uv downloaded from $url isn't the one Atlas pins; nothing was installed."
  }
  if (-not (Expand-Zip "$scratch\uv.zip" "$scratch\unpacked")) { Fail 1 "couldn't unpack uv." }
  New-Folder $folder
  Move-Item "$scratch\unpacked\uv.exe" $script:Uv
  Remove-Folder $scratch
}

# The zip GitHub serves of $Source at $Ref (its default branch when none), or nothing when
# $Source isn't a GitHub repository's address.
function Get-ArchiveUrl([string]$Source, [string]$Ref) {
  if ($Source -notmatch '^(?:https://github\.com/|git@github\.com:)([\w.-]+)/([\w.-]+?)(?:\.git)?/?$') { return $null }
  $at = "HEAD"
  if ($Ref) { $at = $Ref }
  return "https://github.com/$($Matches[1])/$($Matches[2])/archive/$at.zip"
}

# Copies $From's files over $To, removing what $From doesn't have, but never a Python
# environment, a git folder or Node's packages: in $To those are the install's own, and in a
# developer's folder they aren't Atlas's code. Nor a link: the repository's one (.agents\skills)
# is for coding agents, and robocopy can't read it as a file.
function Copy-Tree([string]$From, [string]$To) {
  $result = Invoke-Program "robocopy.exe" @($From, $To, "/MIR", "/XJ", "/XD", ".venv", ".git", "node_modules",
    "__pycache__", "/NFL", "/NDL", "/NJH", "/NJS", "/NP", "/R:2", "/W:1")
  return $result.Code -lt 8
}

# The code at the source's ref, fetched first beside the code, so a fetch that fails leaves the
# running Atlas as it was. A GitHub address is fetched as GitHub's zip of that ref, since a PC
# has no git; a folder is copied as it is.
function Get-Code {
  $code = $script:Code
  $source = $script:Source
  if (Test-Path "$code\pyproject.toml") { $doing = "Updating" } else { $doing = "Getting" }
  Say-Step code "$doing Atlas's code from $source"
  $next = "$($script:InstallDir)\code-next"
  Remove-Folder $next
  New-Folder $next
  $commit = ""
  $fetched = "$next\tree"
  $at = ""
  if ($script:Ref) { $at = " at $($script:Ref)" }
  if (Test-Path -PathType Container -LiteralPath $source) {
    if (-not (Copy-Tree $source $fetched)) { Fail 6 "couldn't copy Atlas's code from $source." }
  } else {
    $url = Get-ArchiveUrl $source $script:Ref
    if (-not $url) {
      Fail 6 "on Windows Atlas gets its code from a GitHub address or a folder on this PC; $source is neither."
    }
    if (-not (Save-Download $url "$next\code.zip")) {
      Fail 6 "couldn't fetch Atlas's code from $source$at. Check the address, and that you can reach it."
    }
    if (-not (Expand-Zip "$next\code.zip" "$next\unpacked")) { Fail 6 "couldn't unpack the code fetched from $source$at." }
    $commit = Get-ZipComment "$next\code.zip"
    $top = @(Get-ChildItem -Directory "$next\unpacked")
    if ($top.Count -ne 1) { Fail 6 "the code fetched from $source$at isn't one folder." }
    Move-Item $top[0].FullName $fetched
  }
  if (-not (Test-Path "$fetched\pyproject.toml")) { Fail 6 "$source$at has no Atlas code (no pyproject.toml)." }
  Stop-Tasks
  New-Folder $code
  if (-not (Copy-Tree $fetched $code)) { Fail 6 "couldn't put the fetched code in $code." }
  Remove-Folder $next
  if ($commit) { Say-Note "Atlas $($commit.Substring(0, 7))" }
}

# GitHub writes the commit a zip holds as the zip's comment, its last 40 bytes.
function Get-ZipComment([string]$Zip) {
  $bytes = [IO.File]::ReadAllBytes($Zip)
  if ($bytes.Length -lt 40) { return "" }
  $tail = [Text.Encoding]::ASCII.GetString($bytes, $bytes.Length - 40, 40)
  if ($tail -match '^[0-9a-f]{40}$') { return $tail }
  return ""
}

function Get-Packages {
  Say-Step packages "Installing Python and Atlas's packages (the first time takes a few minutes)"
  if ($script:OnArm) { Say-Note "This PC has an ARM processor, so Atlas's engine runs as an x64 program, which Windows 11 runs on ARM." }
  if ((Invoke-Uv $script:Code @("sync", "--locked", "--no-dev", "--extra", "claude")).Code -ne 0) {
    Fail 7 "couldn't install Atlas's packages."
  }
  $script:Atlas = "$($script:Code)\.venv\Scripts\atlas.exe"
  if (-not (Test-Path $script:Atlas)) { Fail 7 "the packages installed, but $($script:Atlas) isn't there." }
  Add-VcRuntime
  Get-Git
}

# The runtime DLLs Python's home lacks, put there: Windows looks in the running program's own
# folder before System32, so every package's library finds them, whether the PC has the runtime
# installed or not. Python's own vcruntime140 files are kept.
function Add-VcRuntime {
  $homes = @(Get-ChildItem -Directory "$($script:InstallDir)\python" -ErrorAction SilentlyContinue |
    Where-Object { -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -and (Test-Path "$($_.FullName)\python.exe") })
  $lacking = @($homes | Where-Object { -not (Test-Path "$($_.FullName)\msvcp140.dll") })
  if ($lacking.Count -eq 0) { return }
  $scratch = "$($script:InstallDir)\python\.fetching-runtime"
  Remove-Folder $scratch
  New-Folder $scratch
  if (-not (Save-Download $RuntimeUrl "$scratch\runtime.zip")) { Fail 7 "couldn't download the Visual C++ runtime from $RuntimeUrl." }
  if ((Get-Sha256 "$scratch\runtime.zip") -ne $RuntimeSha256) {
    Remove-Folder $scratch
    Fail 7 "the Visual C++ runtime downloaded from $RuntimeUrl isn't the one Atlas pins; nothing of it was kept."
  }
  if (-not (Expand-Zip "$scratch\runtime.zip" "$scratch\unpacked")) { Fail 7 "couldn't unpack the Visual C++ runtime." }
  $dlls = @(Get-ChildItem "$scratch\unpacked\*.data\data\*.dll")
  foreach ($pythonHome in $lacking) {
    foreach ($dll in $dlls) {
      if (-not (Test-Path "$($pythonHome.FullName)\$($dll.Name)")) { Copy-Item $dll.FullName $pythonHome.FullName }
    }
  }
  Remove-Folder $scratch
}

# MinGit in Atlas's own folder, fetched once and checked by SHA-256. Windows finds a program the
# engine starts on the engine's own PATH, so the engine's task puts this folder first on it.
function Get-Git {
  $folder = "$($script:InstallDir)\git\$GitVersion"
  if (Test-Path "$folder\cmd\git.exe") { return }
  $scratch = "$($script:InstallDir)\git\.fetching"
  Remove-Folder $scratch
  New-Folder $scratch
  if (-not (Save-Download $GitUrl "$scratch\git.zip")) { Fail 7 "couldn't download git from $GitUrl." }
  if ((Get-Sha256 "$scratch\git.zip") -ne $GitSha256) {
    Remove-Folder $scratch
    Fail 7 "the git downloaded from $GitUrl isn't the one Atlas pins; nothing of it was kept."
  }
  if (-not (Expand-Zip "$scratch\git.zip" "$scratch\unpacked")) { Fail 7 "couldn't unpack git." }
  Move-Item "$scratch\unpacked" $folder
  Remove-Folder $scratch
}

function Get-GitFolder { return "$($script:InstallDir)\git\$GitVersion\cmd" }

# client.json's field $Name, or nothing: self_hosted reads as true or false.
function Get-ClientField([string]$Name) {
  try { $value = (Get-Content -Raw -Encoding UTF8 $script:Client | ConvertFrom-Json).$Name } catch { return "" }
  if ($null -eq $value) { return "" }
  if ($value -is [bool]) { return ([string]$value).ToLowerInvariant() }
  return [string]$value
}

# The profile: made self-hosted the first time; one that exists keeps its data and keys.
function Set-UpProfile {
  $home_ = $script:AtlasHome
  Say-Step profile "Setting up your Atlas profile in $home_"
  New-Folder $home_
  $address = "http://127.0.0.1:$($script:Port)"
  if (Test-Path $script:Client) {
    if ((Get-ClientField "self_hosted") -eq "true") {
      Say-Note "Kept your profile: the app on this computer already connects to this engine."
      if ((Get-ClientField "server_url") -ne $address) {
        try {
          $fields = Get-Content -Raw -Encoding UTF8 $script:Client | ConvertFrom-Json
          $fields.server_url = $address
          Write-Text "$($script:Client).install" ($fields | ConvertTo-Json -Depth 20)
          Move-Item -Force "$($script:Client).install" $script:Client
        } catch { Fail 1 "couldn't point $($script:Client) at $address." }
        Say-Note "The app now connects to $address."
      }
    } else {
      Say-Note "Kept your profile. The app on this computer still connects to $(Get-ClientField "server_url")."
      $script:AppElsewhere = $true
    }
  } elseif (Test-Path "$home_\token.sha256") {
    Say-Note "Kept your profile, which already has a token; the app needs client.json to connect."
    $script:AppElsewhere = $true
  } else {
    if ((Invoke-Atlas @("setup", "--address", $address)).Code -ne 0) { Fail 1 "couldn't set up the profile." }
    Say-Note "Made a new profile; the app on this computer connects to $address."
  }
}

# The Vault's key, made once in the profile's key file (keys.env) and never replaced: what the
# Vault seals opens only with it. The same rule as install.sh's.
function New-VaultKey {
  $keys = "$($script:AtlasHome)\keys.env"
  $before = ""
  if (Test-Path $keys) { $before = [IO.File]::ReadAllText($keys) }
  if ($before -match '(?m)^ATLAS_VAULT_KEY=.') { return }
  $bytes = New-Object byte[] 32
  (New-Object Security.Cryptography.RNGCryptoServiceProvider).GetBytes($bytes)
  $line = "ATLAS_VAULT_KEY=" + ([Convert]::ToBase64String($bytes) -replace '\+', '-' -replace '/', '_') + "`n"
  if ($before -and -not $before.EndsWith("`n")) { $line = "`n" + $line }
  try { [IO.File]::AppendAllText($keys, $line, $script:Utf8) }
  catch { Fail 1 "couldn't make your Vault's key in $keys." }
  Say-Note "Made your Vault's key in $keys. Keep a copy: what your Vault holds opens only with it."
}

function Get-TaskName([string]$Service) {
  if ($Service -eq "engine") { return "Atlas engine ($env:USERNAME)" }
  return "Atlas Chrome ($env:USERNAME)"
}

function Test-Task([string]$Service) {
  return (Invoke-Program "schtasks" @("/Query", "/TN", (Get-TaskName $Service))).Code -eq 0
}

function Get-TaskFile([string]$Service) { return "$($script:InstallDir)\tasks\$Service.xml" }

# A task of the user's own that runs $Command through scripts/windows_service.py at their
# sign-in, with no window and at their own rights, and is fired every minute, which starts it
# again if its service runner was stopped and does nothing while it runs. Its file is kept, so a
# later run can read what it runs.
function Register-Task([string]$Service, [string]$Words, [string]$Directory, [string[]]$Runner) {
  $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
  $runnerArguments = Join-Arguments (@("$($script:Code)\scripts\windows_service.py") + $Runner)
  $now = (Get-Date).ToString("s")
  $esc = { param($text) [Security.SecurityElement]::Escape($text) }
  $xml = @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>$(& $esc $Words)</Description></RegistrationInfo>
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled><UserId>$(& $esc $user)</UserId></LogonTrigger>
    <TimeTrigger><StartBoundary>$now</StartBoundary><Enabled>true</Enabled><Repetition><Interval>PT1M</Interval></Repetition></TimeTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author"><UserId>$(& $esc $user)</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>5</Priority>
    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd><RestartOnIdle>false</RestartOnIdle></IdleSettings>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>$(& $esc "$($script:Code)\.venv\Scripts\pythonw.exe")</Command>
      <Arguments>$(& $esc $runnerArguments)</Arguments>
      <WorkingDirectory>$(& $esc $Directory)</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"@
  $file = Get-TaskFile $Service
  New-Folder (Split-Path $file)
  [IO.File]::WriteAllText($file, $xml, [Text.Encoding]::Unicode)
  $name = Get-TaskName $Service
  return ((Invoke-Program "schtasks" @("/Create", "/F", "/TN", $name, "/XML", $file)).Code -eq 0) -and
    ((Invoke-Program "schtasks" @("/Run", "/TN", $name)).Code -eq 0)
}

function Start-Task([string]$Service) {
  $name = Get-TaskName $Service
  Invoke-Program "schtasks" @("/Change", "/TN", $name, "/ENABLE") | Out-Null
  Invoke-Program "schtasks" @("/Run", "/TN", $name) | Out-Null
}

# Every program running from the install folder: the service runners, the engine, Atlas's
# Chrome's service and Chrome for Testing.
function Get-InstallProcesses {
  $prefix = $script:InstallDir.TrimEnd("\") + "\"
  return @(Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) })
}

# Its programs hold their files open, so the code and packages change only once they have stopped.
# A task is turned off before it is ended, or its every-minute firing starts it again meanwhile.
function Stop-Tasks {
  foreach ($service in @("engine", "chrome")) {
    if (Test-Task $service) {
      $name = Get-TaskName $service
      Invoke-Program "schtasks" @("/Change", "/TN", $name, "/DISABLE") | Out-Null
      Invoke-Program "schtasks" @("/End", "/TN", $name) | Out-Null
      $script:Stopped += @($service)
    }
  }
  Wait-Stopped
}

function Wait-Stopped {
  for ($try = 0; $try -lt 30 -and (Get-InstallProcesses).Count -gt 0; $try++) { Start-Sleep 1 }
  foreach ($process in Get-InstallProcesses) {
    Add-Log "stopping $($process.Path) ($($process.Id)), still running`n"
    Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
  }
  for ($try = 0; $try -lt 10 -and (Get-InstallProcesses).Count -gt 0; $try++) { Start-Sleep 1 }
}

# What Atlas's Chrome's task runs: the service runner's command for cloud-computer.
function Get-ChromeCommand {
  $atlasChrome = "$($script:AtlasHome)\atlas-chrome"
  return @("--log", "$($script:InstallDir)\logs\chrome.log", "--cwd", $atlasChrome, "--",
    "$($script:Code)\cloud_computer\.venv\Scripts\cloud-computer.exe", "serve", "--this-computer",
    "--data-dir", $atlasChrome, "--key-hash-file", "$atlasChrome\key.sha256",
    "--port", [string]$script:ChromePort, "--chrome", $script:Chrome)
}

function Start-Engine {
  Say-Step service "Starting the engine and keeping it running"
  $home_ = $script:AtlasHome
  $runner = @("--log", "$($script:InstallDir)\logs\engine.log", "--cwd", $home_, "--keys", "$home_\keys.env",
    "--atlas-home", $home_, "--path", (Get-GitFolder), "--", $script:Atlas, "serve", "--host", "127.0.0.1", "--port", [string]$script:Port)
  if (-not (Register-Task "engine" "Atlas's engine, started when you sign in and kept running (scripts/install.ps1)" $home_ $runner)) {
    Fail 8 "Task Scheduler wouldn't start the engine ($(Get-TaskName "engine"))."
  }
}

function Add-ServiceLog([string]$Name) {
  $file = "$($script:InstallDir)\logs\$Name.log"
  if (Test-Path $file) { Add-Log ((Get-Content $file -Tail 30) -join "`n") }
}

# Up once /health answers: 200 with the token client.json holds, any answer without one.
function Wait-Engine {
  $token = ""
  if ((Test-Path $script:Client) -and -not $script:AppElsewhere) { $token = Get-ClientField "token" }
  for ($try = 0; $try -lt 120; $try++) {
    $status = Get-Status "http://127.0.0.1:$($script:Port)/health" $token
    if (($token -and $status -eq 200) -or (-not $token -and $status -ne 0)) { return }
    Start-Sleep 1
  }
  Add-ServiceLog "engine"
  Fail 8 "the engine started but didn't answer on 127.0.0.1:$($script:Port) within two minutes."
}

# Whether Chrome $Chrome starts with its sandbox on: headless, on a throwaway profile. When it
# doesn't, ChromeSaid is the line it stopped on.
function Test-ChromeStarts([string]$Chrome) {
  $script:ChromeSaid = ""
  $trial = Join-Path ([IO.Path]::GetTempPath()) ("atlas-chrome-trial-" + [guid]::NewGuid().ToString("N"))
  New-Folder $trial
  $result = Invoke-Program $Chrome @("--headless", "--no-first-run", "--user-data-dir=$trial\profile",
    "--dump-dom", "about:blank") -Seconds 60
  Remove-Item -LiteralPath $trial -Recurse -Force -ErrorAction SilentlyContinue
  if ($result.Code -eq 0) { return $true }
  $fatal = @($result.Err -split "`r?`n" | Where-Object { $_ -match '^\[[^\]]*:FATAL:[^\]]*\] *(.*)' } | ForEach-Object { $Matches[1] })
  if ($fatal.Count -gt 0) { $said = $fatal[-1] }
  elseif ($result.Code -eq -1) { $said = "it didn't finish within a minute" }
  else { $said = "it stopped with exit code $($result.Code)" }
  $said = $said -replace "`t", " "
  $script:ChromeSaid = $said.Substring(0, [Math]::Min(300, $said.Length))
  return $false
}

function Get-GoogleChrome {
  $places = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe")
  return @($places | Where-Object { Test-Path -PathType Leaf $_ })
}

# Sets Chrome to the Chrome the service runs: an installed Google Chrome that starts, else Chrome
# for Testing, fetched once, that starts. When that one can't start either and no Google Chrome
# is installed, ChromeBlocked says to install it (the PC's security settings may let a program
# installed for everyone start where one in the user's own folders can't).
function Get-Chrome {
  $script:Chrome = ""
  $installed = Get-GoogleChrome
  foreach ($place in $installed) {
    if (Test-ChromeStarts $place) { $script:Chrome = $place; return $true }
  }
  $script:ChromeSaid = ""
  $folder = "$($script:InstallDir)\chrome\$ChromeVersion"
  $script:Chrome = "$folder\chrome-win64\chrome.exe"
  if (-not (Test-Path $script:Chrome) -and -not (Get-ChromeForTesting $folder)) { return $false }
  if (Test-ChromeStarts $script:Chrome) { return $true }
  if ($installed.Count -eq 0) { $script:ChromeBlocked = $true }
  return $false
}

# Fetches Chrome for Testing into $Folder: unpacked beside it and moved in only once its zip
# matched the pinned SHA-256, so a folder that's there was checked. Chrome's sandbox runs its
# helpers as app containers, which may read only what grants them: Google Chrome's installer
# grants its own folder, and this grants this one.
function Get-ChromeForTesting([string]$Folder) {
  Say-Step chrome "Getting Chrome for Testing $ChromeVersion for Atlas (about 200 MB)"
  $chromes = "$($script:InstallDir)\chrome"
  Remove-Folder $Folder
  Get-ChildItem -Directory -Force $chromes -Filter ".fetching.*" -ErrorAction SilentlyContinue | ForEach-Object { Remove-Folder $_.FullName }
  $scratch = "$chromes\.fetching." + [guid]::NewGuid().ToString("N").Substring(0, 8)
  New-Folder $scratch
  $url = "https://storage.googleapis.com/chrome-for-testing-public/$ChromeVersion/win64/chrome-win64.zip"
  $kept = $false
  if (-not (Save-Download $url "$scratch\chrome.zip")) {
    Say-Note "Chrome didn't download from $url."
  } elseif ((Get-Sha256 "$scratch\chrome.zip") -ne $ChromeSha256) {
    Say-Note "The Chrome downloaded from $url isn't the one Atlas pins, so none of it was kept."
  } elseif (Expand-Zip "$scratch\chrome.zip" "$scratch\unpacked") {
    Invoke-Program "icacls.exe" @("$scratch\unpacked", "/grant", "*S-1-15-2-1:(OI)(CI)(RX)",
      "*S-1-15-2-2:(OI)(CI)(RX)", "/T", "/Q") | Out-Null
    Move-Item "$scratch\unpacked" $Folder
    $kept = Test-Path $script:Chrome
  }
  Remove-Folder $scratch
  if (-not $kept) { Remove-Folder $Folder }
  return $kept
}

# What port $Port's /activity answers this profile's key: 200 from its own Atlas's Chrome, another
# code from anything else there (another user's Atlas's Chrome refuses it), 0 with nothing there.
function Get-ChromeAnswer([int]$Port) {
  $key = Get-Content -Raw "$($script:AtlasHome)\credentials\atlas-chrome.key" -ErrorAction SilentlyContinue
  if ($key) { $key = $key.Trim() }
  return Get-Status "http://127.0.0.1:$Port/activity" $key
}

# Sets ChromePort as install.sh's choose_chrome_port does: this install's port from before, else
# 8791, or while that is the engine's port or something but this profile's own Chrome answers
# there, the next one.
function Select-ChromePort {
  $wanted = $DefaultChromePort
  if ($script:SavedChromePort) { $wanted = [int]$script:SavedChromePort }
  $engine = [int]$script:Port
  $port = $wanted
  while ($port -lt $wanted + 100 -and ($port -eq $engine -or (Get-ChromeAnswer $port) -notin @(0, 200))) { $port++ }
  $script:ChromePort = $port
  if ($wanted -eq $engine) { Say-Note "Atlas's engine has port $wanted, so Atlas's Chrome listens on $port." }
  elseif ($port -ne $wanted) { Say-Note "Another Atlas on this computer has port $wanted, so this one's Chrome listens on $port." }
}

function Wait-Chrome {
  for ($try = 0; $try -lt 30; $try++) {
    if ((Get-ChromeAnswer $script:ChromePort) -eq 200) { return $true }
    Start-Sleep 1
  }
  Add-ServiceLog "chrome"
  return $false
}

# The Chrome Atlas's Chrome's task names (its --chrome), or nothing when there is no task.
function Get-ServiceChrome {
  $file = Get-TaskFile "chrome"
  if (-not (Test-Task "chrome") -or -not (Test-Path $file)) { return "" }
  $arguments = [xml](Get-Content -Raw $file)
  if ($arguments.Task.Actions.Exec.Arguments -match '--chrome (?:"([^"]*)"|(\S+))') { return $Matches[1] + $Matches[2] }
  return ""
}

function Start-AtlasChrome {
  Say-Step chrome "Setting up Atlas's own Chrome on this computer"
  Select-ChromePort
  Write-Settings
  $ok = ((Invoke-Uv "$($script:Code)\cloud_computer" @("sync", "--locked", "--no-dev")).Code -eq 0) -and
    (Test-Path "$($script:Code)\cloud_computer\.venv\Scripts\cloud-computer.exe") -and
    (Get-Chrome) -and
    ((Invoke-Atlas @("chrome", "set-up", "--port", [string]$script:ChromePort)).Code -eq 0) -and
    (Register-Task "chrome" "Atlas's own Chrome, started when you sign in and kept running (scripts/install.ps1)" `
      "$($script:AtlasHome)\atlas-chrome" (Get-ChromeCommand)) -and
    (Wait-Chrome)
  if ($ok) {
    Say-Note "Atlas's Chrome runs hidden on this computer, with its own profile in $($script:AtlasHome)\atlas-chrome."
    return
  }
  $script:ChromeFailed = $true
  if ($script:ChromeBlocked) {
    Say-Note $ChromeBlockedWords
    Say-Note "    $GoogleChromeCommand"
    Say-Note "Then run this again, and Atlas uses it."
  } elseif ($script:ChromeSaid) {
    Say-Note $ChromeCantStartWords
    Say-Note "    $($script:ChromeSaid)"
    Say-Note "Fix that, then run this again."
  } else {
    Say-Note "Atlas's Chrome didn't start, so Atlas can't browse the web yet; install.log says why. Run this again to try once more."
  }
  # As install.sh: a service whose Chrome is gone is removed, and one whose Chrome is still there
  # is kept running for another try.
  $serving = Get-ServiceChrome
  if ($serving -and -not (Test-Path $serving)) { Stop-AtlasChrome }
  elseif ($serving) { Start-Task "chrome" }
}

# Its task goes, and the engine browses with no Atlas's Chrome; its profile and key stay.
function Stop-AtlasChrome {
  Remove-AtlasChrome
  if ((Invoke-Atlas @("chrome", "off")).Code -ne 0) {
    Fail 1 "couldn't point the engine away from Atlas's Chrome (atlas chrome off failed)."
  }
}

function Remove-AtlasChrome {
  if (-not (Test-Task "chrome")) { return }
  $name = Get-TaskName "chrome"
  Invoke-Program "schtasks" @("/End", "/TN", $name) | Out-Null
  Invoke-Program "schtasks" @("/Delete", "/F", "/TN", $name) | Out-Null
  Remove-Item -Force (Get-TaskFile "chrome") -ErrorAction SilentlyContinue
}

function Exit-ChromeFailed {
  if ($script:ChromeBlocked) {
    Note-ChromeCantStart "its Chrome can't start on this PC. Chrome said: $($script:ChromeSaid)" `
      "Install Google Chrome with the command Copy command copies, then run Atlas's install command again." `
      $GoogleChromeCommand
    if ($script:Machine) { Write-Line "failed`t10`t$ChromeBlockedWords`t$GoogleChromeCommand" }
  } elseif ($script:ChromeSaid) {
    Note-ChromeCantStart "its Chrome can't start. Chrome said: $($script:ChromeSaid)" `
      "Fix what Chrome said, then run Atlas's install command again."
    if ($script:Machine) { Write-Line "failed`t10`t$ChromeCantStartWords $($script:ChromeSaid)" }
  } else {
    Note-ChromeCantStart "its Chrome didn't start" "Run Atlas's install command again to try once more: install.log says why."
    if ($script:Machine) { Write-Line "failed`t10`tAtlas's Chrome didn't start, so Atlas can't browse the web yet." }
  }
  Stop-Install 10
}

function Note-ChromeCantStart([string]$Why, [string]$Fix, [string]$Run = "") {
  Invoke-Atlas @("chrome", "cant-start", "--why", $Why, "--fix", $Fix, "--run", $Run) | Out-Null
}

function Read-Settings {
  $script:SavedSource = ""; $script:SavedRef = ""; $script:SavedPort = ""
  $script:SavedBrowser = ""; $script:SavedChromePort = ""
  $file = "$($script:InstallDir)\settings"
  if (-not (Test-Path $file)) { return }
  foreach ($line in Get-Content -Encoding UTF8 $file) {
    $key, $value = $line -split "=", 2
    switch ($key) {
      "source" { $script:SavedSource = $value }
      "ref" { $script:SavedRef = $value }
      "port" { $script:SavedPort = $value }
      "browser" { $script:SavedBrowser = $value }
      "chrome_port" { $script:SavedChromePort = $value }
    }
  }
}

# Lines end in LF alone, as install.sh writes them and the app reads them.
function Write-Settings {
  $text = "source=$($script:Source)`nref=$($script:Ref)`nport=$($script:Port)`nbrowser=$($script:Browser)`n"
  if ($script:ChromePort) { $text += "chrome_port=$($script:ChromePort)`n" }
  Write-Text "$($script:InstallDir)\settings" $text
}

function Test-ClaudeCode {
  if (Get-Command claude -ErrorAction SilentlyContinue) { return $true }
  return Test-Path "$env:USERPROFILE\.local\bin\claude.exe"
}

# A profile whose chats already run on a model that works gets that said (atlas model) and no
# first install's steps.
function Show-NextSteps {
  $port = $script:Port
  $model = Invoke-Atlas @("model")
  $runsOn = ""
  if ($model.Code -eq 0) { $runsOn = $model.Out.Trim() }
  if ($runsOn) {
    if ($script:Machine) { Write-Line "note`t$runsOn" }
    else { Write-Host "`nAtlas is running on this computer at http://127.0.0.1:$port.`n$runsOn There's nothing more to do." }
    return
  }
  if (-not $script:Machine) { Write-Host "`nAtlas is running on this computer at http://127.0.0.1:$port.`n`nNext:" }
  if (-not $script:NoApp) {
    Say-Next "The Atlas app for Windows isn't out yet. Once you have it, it connects to this engine with no sign-in."
  }
  if ($script:AppElsewhere) {
    Say-Next "Your profile was kept as it was, so the app doesn't connect to this engine yet. To connect it, run in PowerShell: `$env:ATLAS_HOME='$($script:AtlasHome)'; & '$($script:Atlas)' setup --address http://127.0.0.1:$port (a token from before stops working)."
  }
  if ($script:AtlasHome -ne "$env:USERPROFILE\.atlas") {
    Say-Next "Your data is in $($script:AtlasHome), so start the app with ATLAS_HOME=$($script:AtlasHome) for it to find this engine."
  }
  if (Test-ClaudeCode) {
    Say-Next "Choose a model: in Atlas, Settings $Arrow Model $Arrow Use my Claude subscription (Claude Code is installed; run claude once to sign in if you haven't)."
  } else {
    Say-Next "Choose a model: install Claude Code (in PowerShell: irm https://claude.ai/install.ps1 | iex), run claude once to sign in, then in Atlas choose Settings $Arrow Model $Arrow Use my Claude subscription."
  }
  Say-Next "Or your ChatGPT plan: install Codex $CodexVersion, run codex login, then Settings $Arrow Model $Arrow Use my ChatGPT subscription."
  Say-Next "Run this command again any time to update Atlas; your data stays."
}

function Install-Atlas {
  Test-System
  Test-NotElevated
  New-Folder $script:InstallDir
  Write-Text "$($script:InstallDir)\.atlas-install" ""
  Take-Lock
  $script:Log = "$($script:InstallDir)\install.log"
  Write-Text $script:Log ""
  Read-Settings
  if ($script:From) {
    $script:Source = $script:From
    if (Test-Path -PathType Container -LiteralPath $script:Source) { $script:Source = (Resolve-Path -LiteralPath $script:Source).ProviderPath }
    $script:Ref = $script:RefFlag
  } else {
    $script:Source = $script:SavedSource
    if (-not $script:Source) { $script:Source = $DefaultSource }
    $script:Ref = $script:RefFlag
    if (-not $script:Ref) { $script:Ref = $script:SavedRef }
  }
  $script:Port = $script:PortFlag
  if (-not $script:Port) { $script:Port = $script:SavedPort }
  if (-not $script:Port) { $script:Port = $DefaultPort }
  $script:Browser = $script:BrowserFlag
  if (-not $script:Browser) { $script:Browser = $script:SavedBrowser }
  if (-not $script:Browser) { $script:Browser = "yes" }
  $script:ChromePort = $script:SavedChromePort
  $script:Code = "$($script:InstallDir)\code"
  $script:Client = "$($script:AtlasHome)\client.json"
  New-Folder "$($script:InstallDir)\logs"

  Get-Uv
  Get-Code
  Get-Packages
  Write-Settings
  Set-UpProfile
  New-VaultKey
  if ($script:Browser -eq "yes") { Start-AtlasChrome } else { Stop-AtlasChrome }
  Start-Engine
  Wait-Engine
  Say-Note "The engine answers on 127.0.0.1:$($script:Port)."
  Show-NextSteps
  Release-Lock
  if ($script:ChromeFailed) { Exit-ChromeFailed }
  if ($script:Machine) { Write-Line "done`thttp://127.0.0.1:$($script:Port)" }
  Stop-Install 0
}

function Uninstall-Atlas {
  Test-System
  $dir = $script:InstallDir
  Say-Step service "Stopping the engine and removing its tasks"
  foreach ($service in @("engine", "chrome")) {
    if (Test-Task $service) {
      $name = Get-TaskName $service
      Invoke-Program "schtasks" @("/Change", "/TN", $name, "/DISABLE") | Out-Null
      Invoke-Program "schtasks" @("/End", "/TN", $name) | Out-Null
      Invoke-Program "schtasks" @("/Delete", "/F", "/TN", $name) | Out-Null
    }
  }
  Wait-Stopped
  Say-Step code "Removing Atlas's code"
  if (Test-Path "$dir\.atlas-install") {
    for ($try = 1; (Test-Path -LiteralPath $dir); $try++) {
      try { Remove-Item -LiteralPath $dir -Recurse -Force }
      catch { if ($try -ge 5) { Fail 1 "couldn't remove $($dir): $($_.Exception.Message)" }; Start-Sleep 2 }
    }
  } elseif (Test-Path $dir) {
    Say-Note "Left $($dir): it isn't a folder this script made."
  }
  # The engine's browser settings (cloud_computer/browser.py; Windows has no user ID, so 0).
  if ($env:TEMP) { Remove-Folder "$env:TEMP\atlas-cloud-computer-0" }
  $home_ = $script:AtlasHome
  if ($script:RemoveData) {
    Say-Step data "Deleting your Atlas data in $home_"
    $full = [IO.Path]::GetFullPath($home_).TrimEnd("\")
    if ($full -eq [IO.Path]::GetFullPath($env:USERPROFILE).TrimEnd("\") -or $full -eq [IO.Path]::GetPathRoot($full).TrimEnd("\")) {
      Fail 1 "won't delete $home_."
    }
    Remove-Folder $home_
  } elseif (Test-Path $home_) {
    Say-Note "Your data stays in $home_. Run with -Uninstall -RemoveData to delete it."
  }
  if ($script:Machine) { Write-Line "done`tuninstalled" }
  Stop-Install 0
}

function Read-Flags([object[]]$Arguments) {
  $script:From = ""; $script:RefFlag = ""; $script:PortFlag = ""; $script:BrowserFlag = ""
  $script:NoApp = $false; $script:Machine = $false; $script:Uninstall = $false; $script:RemoveData = $false
  $cloudComputer = ""
  for ($i = 0; $i -lt $Arguments.Count; $i++) {
    $flag = ([string]$Arguments[$i] -replace '^--?', '' -replace '-', '').ToLowerInvariant()
    if (-not ([string]$Arguments[$i]).StartsWith("-")) { $flag = "" }
    if ($flag -in @("from", "ref", "port", "cloudcomputer")) {
      if ($i + 1 -ge $Arguments.Count) { [Console]::Error.WriteLine((Show-Usage)); Stop-Install 2 }
      $i++
      $value = [string]$Arguments[$i]
      switch ($flag) {
        "from" { $script:From = $value }
        "ref" { $script:RefFlag = $value }
        "port" { $script:PortFlag = $value }
        "cloudcomputer" { $cloudComputer = $value }
      }
      continue
    }
    switch ($flag) {
      "noapp" { $script:NoApp = $true }
      "nobrowser" { $script:BrowserFlag = "no" }
      "browser" { $script:BrowserFlag = "yes" }
      "machine" { $script:Machine = $true }
      "uninstall" { $script:Uninstall = $true }
      "removedata" { $script:RemoveData = $true }
      { $_ -in @("h", "help") } { Write-Host (Show-Usage); Stop-Install 0 }
      default {
        [Console]::Error.WriteLine("Atlas install: $($Arguments[$i]) is not a flag it knows.")
        [Console]::Error.WriteLine((Show-Usage))
        Stop-Install 2
      }
    }
  }
  if ($script:PortFlag -and $script:PortFlag -notmatch '^[1-9][0-9]{0,4}$') {
    [Console]::Error.WriteLine("Atlas install: -Port takes a number."); Stop-Install 2
  }
  if ($cloudComputer -and $cloudComputer -ne "docker") {
    [Console]::Error.WriteLine("Atlas install: -CloudComputer takes docker."); Stop-Install 2
  }
  if ($script:RemoveData -and -not $script:Uninstall) {
    [Console]::Error.WriteLine("Atlas install: -RemoveData goes with -Uninstall."); Stop-Install 2
  }
  if ($cloudComputer) {
    Fail 4 "the cloud computer runs in Docker on a Mac or Linux only; on Windows, Atlas browses with its own Chrome." "cloud-computer"
  }
}

function Invoke-Main([object[]]$Arguments) {
  $script:EndCode = $null
  $script:Log = $null
  $script:LockDir = $null
  $script:Stopped = @()
  $script:Utf8 = New-Object Text.UTF8Encoding $false
  $script:AppElsewhere = $false; $script:ChromeFailed = $false; $script:ChromeBlocked = $false
  $script:ChromeSaid = ""; $script:Chrome = ""; $script:ChromePort = ""
  try {
    Read-Flags $Arguments
    if ($script:Machine) { try { [Console]::OutputEncoding = $script:Utf8 } catch { Add-Log "" } }
    if (-not $env:USERPROFILE -or -not $env:LOCALAPPDATA) {
      Fail 4 "USERPROFILE or LOCALAPPDATA is not set." "no-user-folder"
    }
    $script:AtlasHome = $env:ATLAS_HOME
    if (-not $script:AtlasHome) { $script:AtlasHome = "$env:USERPROFILE\.atlas" }
    $script:InstallDir = $env:ATLAS_INSTALL_DIR
    if (-not $script:InstallDir) { $script:InstallDir = "$env:LOCALAPPDATA\atlas" }
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    if ($script:Uninstall) { Uninstall-Atlas } else { Install-Atlas }
  } catch {
    if ($null -eq $script:EndCode) {
      Add-Log "$($_ | Out-String)"
      if ($script:Machine) { Write-Line "failed`t1`t$($_.Exception.Message)" }
      else { [Console]::Error.WriteLine("Atlas install: $($_.Exception.Message)") }
      $script:EndCode = 1
    }
  } finally {
    Release-Lock
  }
  # A failed update starts again what it stopped, so the Atlas from before runs on if it can.
  if ($script:EndCode -notin @(0, 9, 10)) {
    foreach ($service in $script:Stopped) { if (Test-Task $service) { Start-Task $service } }
  }
  return $script:EndCode
}

# Everything above is only definitions. Run from a file, it exits with its code; pasted through
# iex into a PowerShell, it leaves that PowerShell open and says its code in LASTEXITCODE.
$atlasInstallEnd = Invoke-Main $args
if ([bool]{}.File) { exit $atlasInstallEnd }
$global:LASTEXITCODE = $atlasInstallEnd
