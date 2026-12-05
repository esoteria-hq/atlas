# Atlas's code and what it runs on: uv, the code from its source, Python and its packages, the
# Visual C++ runtime and git, each in Atlas's own folder.

# Atlas's engine side is x64 on every PC, an ARM one included: four of the engine's packages
# (onnxruntime, cryptography, httptools, claude-agent-sdk) have no build for Windows on ARM, and
# Windows 11 runs x64 programs on ARM. So uv, Python and its packages, git, the Visual C++ runtime
# and Chrome for Testing are each x64's build, and uv is told the x64 Python by name.
$UvVersion = "0.11.2"
$UvSha256 = "171b7ccda1bbd562da6babeffcf533a1c6cc7862cf998da826e1db534fc43e48"
$Python = "cpython-3.12-windows-x86_64-none"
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

function Invoke-Atlas([string[]]$Arguments, [switch]$Secret) {
  return Invoke-Program $script:Atlas $Arguments -Directory $script:AtlasHome -Secret:$Secret `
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
  $problem = Get-PinnedZip $url $UvSha256 $scratch
  if ($problem) { Fail 1 "couldn't get uv: $problem." }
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
# has no git; a folder is copied as it is. Pasted with no ref, Atlas's own repository is fetched
# at the commit its installer was, so the code and the installer are one version.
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
  $ref = $script:Ref
  # Atlas's own repository by any address GitHub takes for it (.git, a trailing /) is pinned too.
  if (-not $ref -and (Get-ArchiveUrl $source) -eq (Get-ArchiveUrl $DefaultSource)) { $ref = $script:Pasted }
  $at = ""
  if ($ref) { $at = " at $ref" }
  if (Test-Path -PathType Container -LiteralPath $source) {
    if (-not (Copy-Tree $source $fetched)) { Fail 6 "couldn't copy Atlas's code from $source." }
  } else {
    $url = Get-ArchiveUrl $source $ref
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
  $problem = Get-PinnedZip $RuntimeUrl $RuntimeSha256 $scratch
  if ($problem) { Fail 7 "couldn't get the Visual C++ runtime: $problem." }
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
  $problem = Get-PinnedZip $GitUrl $GitSha256 $scratch
  if ($problem) { Fail 7 "couldn't get git: $problem." }
  Move-Item "$scratch\unpacked" $folder
  Remove-Folder $scratch
}

function Get-GitFolder { return "$($script:InstallDir)\git\$GitVersion\cmd" }
