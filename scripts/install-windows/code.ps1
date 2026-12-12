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
# Microsoft's Visual C++ runtime, which the user's PC fetches from Microsoft as it installs: Atlas
# carries none of it. onnxruntime (which markitdown's file-type check loads) imports msvcp140.dll
# and msvcp140_1.dll, which Python doesn't bring and a PC without the runtime installed lacks;
# Python brings vcruntime140.dll and vcruntime140_1.dll. The address is the x64 permalink on
# Microsoft's "Latest supported Visual C++ Redistributable downloads" page. It always serves the
# newest, so what it serves is checked by Microsoft's signature and a version floor, not a hash.
$RuntimeUrl = "https://aka.ms/vc14/vc_redist.x64.exe"
$RuntimeFiles = @("msvcp140.dll", "msvcp140_1.dll")
# Microsoft: a program needs a runtime at least as new as the build tools that built it, and since
# 14.40 (Visual Studio 2022 17.10) a program's std::mutex crashes on an older msvcp140. A Python
# home whose copy is older gets Microsoft's newest; raising this refreshes every install's copy.
$RuntimeFloor = [version]"14.40"
# Microsoft Root Certificate Authority 2010 and 2011, the roots Microsoft's own files chain to.
$MicrosoftRoots = @("3B1EFD3A66EA28B16697394703A72CA340A05BD5", "8F43288AD272F3103B6FB1428485EA3014C0BCFE")

function Invoke-Atlas([string[]]$Arguments, [switch]$Secret) {
  return Invoke-Program $script:Atlas $Arguments -Directory $script:AtlasHome -Secret:$Secret `
    -Environment @{ ATLAS_HOME = $script:AtlasHome; PYTHONUTF8 = "1"; PATH = "$(Get-GitFolder);$env:Path" }
}

function Invoke-Uv([string]$Directory, [string[]]$Arguments, [string]$ProjectEnvironment = "") {
  $dir = $script:InstallDir
  $projEnv = if ($ProjectEnvironment) { $ProjectEnvironment } else { $null }
  return Invoke-Program $script:Uv $Arguments -Directory $Directory -Environment @{
    VIRTUAL_ENV = $null; UV_PROJECT_ENVIRONMENT = $projEnv
    UV_CACHE_DIR = "$dir\cache"; UV_PYTHON_INSTALL_DIR = "$dir\python"
    UV_PYTHON = $Python; UV_PYTHON_PREFERENCE = "only-managed"; UV_PYTHON_INSTALL_BIN = "0"
    UV_PYTHON_INSTALL_REGISTRY = "0"; UV_NO_CONFIG = "1"; UV_NO_PROGRESS = "1"
  }
}

function Get-BundledGit {
  $git = "$($script:InstallDir)\git\$GitVersion\cmd\git.exe"
  if (Test-Path -PathType Leaf -LiteralPath $git) { return $git }
  return ""
}

function Invoke-BundledGit([string]$Git, [string[]]$Arguments, [switch]$Secret) {
  $gitArgs = @("-c", "core.hooksPath=/dev/null", "-c", "advice.detachedHead=false") + $Arguments
  return Invoke-Program $Git $gitArgs -Secret:$Secret -Environment @{ GIT_TERMINAL_PROMPT = "0" }
}

function Test-GitSource([string]$Source) {
  if (Test-Path -PathType Container -LiteralPath $Source) {
    return (Test-Path -LiteralPath "$Source\.git") -or (Test-Path -PathType Leaf -LiteralPath "$Source\HEAD")
  }
  return ($Source -match '^(?:https?://|ssh://|git@|file://)') -or ($null -ne (Get-ArchiveUrl $Source ""))
}

function Initialize-CodeGit([string]$Git, [string]$Code, [string]$Source) {
  New-Folder $Code
  if (-not (Test-Path -LiteralPath "$Code\.git")) {
    if ((Invoke-BundledGit $Git @("-C", $Code, "init", "-q")).Code -ne 0) { return $false }
  }
  if ((Invoke-BundledGit $Git @("-C", $Code, "remote", "get-url", "origin")).Code -eq 0) {
    return (Invoke-BundledGit $Git @("-C", $Code, "remote", "set-url", "origin", $Source)).Code -eq 0
  }
  return (Invoke-BundledGit $Git @("-C", $Code, "remote", "add", "origin", $Source)).Code -eq 0
}

function Fetch-CodeCommit([string]$Git, [string]$Code, [string]$Ref) {
  $isSha = $Ref -cmatch '^[0-9a-f]{40}\z'
  if ($isSha -and (Invoke-BundledGit $Git @("-C", $Code, "cat-file", "-e", "$Ref^{commit}")).Code -eq 0) {
    return $Ref
  }
  $fetchRef = if ($Ref) { $Ref } else { "HEAD" }
  if ((Invoke-BundledGit $Git @("-C", $Code, "fetch", "--depth", "1", "origin", $fetchRef)).Code -ne 0) {
    return ""
  }
  if ($isSha -and (Invoke-BundledGit $Git @("-C", $Code, "cat-file", "-e", "$Ref^{commit}")).Code -eq 0) {
    return $Ref
  }
  $rev = Invoke-BundledGit $Git @("-C", $Code, "rev-parse", "FETCH_HEAD")
  if ($rev.Code -eq 0) { return $rev.Out.Trim() }
  return ""
}

function Initialize-CodeGitHead([string]$Code, [string]$Source, [string]$Ref) {
  $git = Get-BundledGit
  if (-not $git -or -not (Test-GitSource $Source)) {
    Remove-Folder "$Code\.git"
    return
  }
  if (-not (Initialize-CodeGit $git $Code $Source)) {
    Remove-Folder "$Code\.git"
    return
  }
  $fetched = Fetch-CodeCommit $git $Code $Ref
  if (-not $fetched -or (Invoke-BundledGit $git @("-C", $Code, "reset", "--mixed", "-q", $fetched)).Code -ne 0) {
    Remove-Folder "$Code\.git"
  }
}

function Update-CodeWithGit([string]$Code, [string]$Source, [string]$Ref) {
  $git = Get-BundledGit
  if (-not $git -or -not (Test-Path -LiteralPath "$Code\pyproject.toml") -or -not (Test-GitSource $Source)) {
    return $false
  }
  if (-not (Test-Path -LiteralPath "$Code\.git")) { return $false }
  $head = Invoke-BundledGit $git @("-C", $Code, "rev-parse", "--verify", "HEAD")
  if ($head.Code -ne 0) { return $false }
  $script:PrevHead = $head.Out.Trim()
  if (-not (Initialize-CodeGit $git $Code $Source)) {
    $script:PrevHead = ""
    return $false
  }
  $targetCommit = Fetch-CodeCommit $git $Code $Ref
  if (-not $targetCommit) {
    $script:PrevHead = ""
    return $false
  }
  if ((Invoke-BundledGit $git @("-C", $Code, "cat-file", "-e", "$($targetCommit):pyproject.toml")).Code -ne 0) {
    $at = if ($Ref) { " at $Ref" } else { "" }
    Fail 6 "$Source$at has no Atlas code (no pyproject.toml)."
  }
  $script:SkipChrome = Test-CanSkipChrome $git $Code $script:PrevHead $targetCommit
  if ($script:SkipChrome) { Stop-EngineTask } else { Stop-Tasks }
  $script:InPhase2 = $true
  if ((Invoke-BundledGit $git @("-C", $Code, "checkout", "-q", "--force", "--detach", $targetCommit)).Code -ne 0) {
    Fail 6 "couldn't check out Atlas's code at $targetCommit."
  }
  Say-Note "Atlas $($targetCommit.Substring(0, 7))"
  return $true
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
  $ref = $script:Ref
  if (-not $ref -and (Get-ArchiveUrl $source) -eq (Get-ArchiveUrl $DefaultSource)) { $ref = $script:Pasted }
  if ($script:Update -and (Update-CodeWithGit $code $source $ref)) { return }
  $next = "$($script:InstallDir)\code-next"
  Remove-Folder $next
  New-Folder $next
  $commit = ""
  $fetched = "$next\tree"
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
  $script:SeedRef = if ($commit) { $commit } else { $ref }
  if (Get-BundledGit) {
    $script:NeedsGitSeed = $false
    Initialize-CodeGitHead $code $source $script:SeedRef
  } else {
    $script:NeedsGitSeed = $true
  }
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
  $syncArgs = @("sync", "--locked", "--no-dev", "--extra", "claude", "--no-binary-package", "claude-agent-sdk")
  $synced = $false
  if ($script:Update) {
    $synced = (Invoke-Uv $script:Code @("sync", "--offline", "--locked", "--no-dev", "--extra", "claude", "--no-binary-package", "claude-agent-sdk")).Code -eq 0
  }
  if (-not $synced -and (Invoke-Uv $script:Code $syncArgs).Code -ne 0) {
    Fail 7 "couldn't install Atlas's packages."
  }
  $script:Atlas = "$($script:Code)\.venv\Scripts\atlas.exe"
  if (-not (Test-Path $script:Atlas)) { Fail 7 "the packages installed, but $($script:Atlas) isn't there." }
  Add-VcRuntime
  Get-Git
  Initialize-CodeGitHead $script:Code $script:Source $script:SeedRef
}

# The runtime files put from Microsoft's download into each Python home where either is missing,
# isn't Microsoft's x64 file or is older than the floor: Windows looks in the running program's
# own folder before System32, so every package's library finds them, whether the PC has the
# runtime installed or not, and no admin rights are needed. Python's own vcruntime140 files are kept.
function Add-VcRuntime {
  $homes = @(Get-ChildItem -Directory "$($script:InstallDir)\python" -ErrorAction SilentlyContinue |
    Where-Object { -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -and (Test-Path "$($_.FullName)\python.exe") })
  $lacking = @($homes | Where-Object {
    $pythonHome = $_.FullName
    @($RuntimeFiles | Where-Object { Get-RuntimeFileProblem "$pythonHome\$_" $RuntimeFloor }).Count -gt 0
  })
  if ($lacking.Count -eq 0) { return }
  $scratch = "$($script:InstallDir)\python\.fetching-runtime"
  Remove-Folder $scratch
  New-Folder $scratch
  try {
    $problem = Get-VcRuntime $scratch
    if ($problem) { Fail 7 "couldn't get the Visual C++ runtime from Microsoft: $problem." }
    foreach ($pythonHome in $lacking) {
      foreach ($name in $RuntimeFiles) { Copy-Item -Force "$scratch\runtime\$name" $pythonHome.FullName }
    }
  } finally {
    Remove-Folder $scratch
  }
}

# Microsoft's redistributable downloaded into $Scratch and the runtime files taken out of it into
# $Scratch\runtime without running it, each checked as Microsoft's at the floor or newer. Returns
# nothing once they are there, else what went wrong.
function Get-VcRuntime([string]$Scratch) {
  $bundle = "$Scratch\vc_redist.x64.exe"
  $problem = Save-Runtime $bundle
  if ($problem) { return $problem }
  if (-not (Test-Microsoft $bundle)) { return "what $RuntimeUrl served doesn't carry Microsoft's signature, so none of it was kept" }
  Add-Log "Microsoft's redistributable $(Get-FileVersion $bundle) from $RuntimeUrl`n"
  $problem = Expand-Bundle $bundle "$Scratch\bundle"
  if ($problem) { return $problem }
  $problem = Expand-RuntimeFiles "$Scratch\bundle" "$Scratch\runtime"
  if ($problem) { return $problem }
  foreach ($name in $RuntimeFiles) {
    $problem = Get-RuntimeFileProblem "$Scratch\runtime\$name" $RuntimeFloor
    if ($problem) { return $problem }
  }
  return ""
}

# Microsoft's redistributable saved at $Path, or why not. Microsoft's address is https, so a
# download that ends at plain http is refused before its signature is even read.
function Save-Runtime([string]$Path) {
  for ($try = 1; $try -le 3; $try++) {
    try {
      $response = [Net.WebRequest]::Create($RuntimeUrl).GetResponse()
      try {
        if ($response.ResponseUri.Scheme -eq "http") {
          return "the download came from $($response.ResponseUri.AbsoluteUri), which isn't https, so none of it was kept"
        }
        $file = [IO.File]::Create($Path)
        try { $response.GetResponseStream().CopyTo($file) } finally { $file.Dispose() }
        return ""
      } finally { $response.Close() }
    } catch {
      Add-Log "download of $RuntimeUrl, try $($try): $($_.Exception.Message)`n"
    }
  }
  return "it didn't download from $RuntimeUrl"
}

# Why $Path isn't Microsoft's x64 runtime file of its name at $Floor or newer, or nothing when it
# is. Microsoft's x86 build passes for the rest, and x64 Python can't load it.
# Windows reports a catalog's signature for any file whose hash a catalog on the PC lists, so one
# is taken too. A catalog also vouches for the third parties' drivers Windows ships; the name and
# maker tell Microsoft's runtime from them. They come from the file's version resource, which
# either signature covers.
function Get-RuntimeFileProblem([string]$Path, [version]$Floor) {
  $name = Split-Path -Leaf $Path
  if (-not (Test-Path -LiteralPath $Path)) { return "Microsoft's redistributable has no $name" }
  if (-not (Test-Microsoft $Path -OrCatalog)) { return "the $name in Microsoft's redistributable doesn't carry Microsoft's signature" }
  $info = [Diagnostics.FileVersionInfo]::GetVersionInfo($Path)
  if ($info.OriginalFilename -ne $name -or $info.CompanyName -ne "Microsoft Corporation") {
    return "the $name in Microsoft's redistributable is $($info.CompanyName)'s $($info.OriginalFilename)"
  }
  $version = Get-FileVersion $Path
  if ($version -lt $Floor) { return "Microsoft's $name is $version, older than the $Floor Atlas needs" }
  $machine = Get-Machine $Path
  if ($machine -ne 0x8664) { return "Microsoft's $name is built for machine 0x$('{0:X4}' -f $machine), not x64" }
  return ""
}

# The processor a program file is built for: its PE header's Machine field.
function Get-Machine([string]$Path) {
  $file = [IO.File]::OpenRead($Path)
  try {
    $reader = New-Object IO.BinaryReader $file
    $file.Position = 0x3C
    $file.Position = $reader.ReadInt32() + 4
    return $reader.ReadUInt16()
  } finally { $file.Dispose() }
}

# A file's version from its version resource, 0.0.0.0 when it has none.
function Get-FileVersion([string]$Path) {
  $info = [Diagnostics.FileVersionInfo]::GetVersionInfo($Path)
  return New-Object Version $info.FileMajorPart, $info.FileMinorPart, $info.FileBuildPart, $info.FilePrivatePart
}

# Whether $Path carries in itself a valid Authenticode signature that chains to one of Microsoft's
# roots, or with -OrCatalog has one from a Windows catalog. A catalog chains there too, and vouches
# for third parties' drivers Windows ships.
function Test-Microsoft([string]$Path, [switch]$OrCatalog) {
  $signature = Get-AuthenticodeSignature -LiteralPath $Path
  $types = if ($OrCatalog) { @("Authenticode", "Catalog") } else { @("Authenticode") }
  if ($signature.Status -ne "Valid" -or $types -notcontains $signature.SignatureType) {
    Add-Log "$Path has no valid signature Atlas takes: $($signature.Status), $($signature.SignatureType)`n"
    return $false
  }
  $chain = New-Object Security.Cryptography.X509Certificates.X509Chain
  $chain.ChainPolicy.RevocationMode = "NoCheck"
  [void]$chain.Build($signature.SignerCertificate)
  $root = $chain.ChainElements[$chain.ChainElements.Count - 1].Certificate
  if ($MicrosoftRoots -contains $root.Thumbprint) { return $true }
  Add-Log "$Path is signed under $($root.Subject), not Microsoft's root`n"
  return $false
}

# The redistributable is a WiX Burn bundle whose packages are cabinets inside it; its own /layout
# copies only the bundle itself. Burn's .wixburn section gives the stub's size, the engine's
# original signature and each container's size. The first container (Burn's manifest) follows
# the stub; the attached ones follow that signature, as Burn itself finds them. Unpacks the
# first into $Folder\ux and the next into $Folder\attached with Windows's expand.exe.
function Expand-Bundle([string]$Bundle, [string]$Folder) {
  $bytes = [IO.File]::ReadAllBytes($Bundle)
  $pe = [BitConverter]::ToInt32($bytes, 0x3C)
  $sections = [BitConverter]::ToUInt16($bytes, $pe + 6)
  $table = $pe + 24 + [BitConverter]::ToUInt16($bytes, $pe + 20)
  $burn = -1
  for ($i = 0; $i -lt $sections; $i++) {
    if ([Text.Encoding]::ASCII.GetString($bytes, $table + 40 * $i, 8).TrimEnd([char]0) -eq ".wixburn") {
      $burn = [BitConverter]::ToInt32($bytes, $table + 40 * $i + 20)
    }
  }
  $unknown = "Microsoft's redistributable isn't the Burn bundle Atlas knows how to unpack"
  if ($burn -lt 0 -or [BitConverter]::ToUInt32($bytes, $burn) -ne 0x00F14300) { return $unknown }
  $stub = [BitConverter]::ToUInt32($bytes, $burn + 24)
  $signatureEnd = [BitConverter]::ToUInt32($bytes, $burn + 32) + [BitConverter]::ToUInt32($bytes, $burn + 36)
  $format = [BitConverter]::ToUInt32($bytes, $burn + 40)
  $containers = [BitConverter]::ToUInt32($bytes, $burn + 44)
  if ($format -ne 1 -or $containers -lt 2 -or $signatureEnd -eq 0) { return $unknown }
  $places = @(
    @{ Name = "ux"; Offset = $stub; Size = [BitConverter]::ToUInt32($bytes, $burn + 48) },
    @{ Name = "attached"; Offset = $signatureEnd; Size = [BitConverter]::ToUInt32($bytes, $burn + 52) })
  foreach ($place in $places) {
    if ($place.Offset + $place.Size -gt $bytes.Length -or
      [Text.Encoding]::ASCII.GetString($bytes, $place.Offset, 4) -ne "MSCF") { return $unknown }
    $cab = "$Folder\$($place.Name).cab"
    New-Folder "$Folder\$($place.Name)"
    $stream = [IO.File]::Create($cab)
    try { $stream.Write($bytes, $place.Offset, $place.Size) } finally { $stream.Dispose() }
    $result = Invoke-Program "$env:SystemRoot\System32\expand.exe" @("-F:*", $cab, "$Folder\$($place.Name)")
    if ($result.Code -ne 0) { return "expand.exe couldn't unpack Microsoft's redistributable" }
  }
  return ""
}

# $RuntimeFiles from the x64 runtime package in an unpacked bundle ($Bundle\ux, $Bundle\attached)
# into $Folder. Burn's manifest names each attached payload; the package's MSI names each file's
# key in its cabinet, read through Windows Installer's own COM object, which installs nothing; and
# expand.exe takes those files out of the cabinet. msiexec's administrative install would do the
# same, but it waits on any other install and shows a dialog for an argument it can't read.
function Expand-RuntimeFiles([string]$Bundle, [string]$Folder) {
  try {
    $manifest = [xml][IO.File]::ReadAllText("$Bundle\ux\0")
  } catch {
    Add-Log "couldn't read Burn's manifest: $($_.Exception.Message)`n"
    return "Microsoft's redistributable has no manifest Atlas can read"
  }
  $payloads = @($manifest.BurnManifest.Payload | Where-Object { $_.Packaging -eq "embedded" -and $_.Container -ne "WixUXContainer" })
  $msi = @($payloads | Where-Object { (Split-Path -Leaf $_.FilePath) -eq "vc_runtimeMinimum_x64.msi" })
  if ($msi.Count -ne 1) { return "Microsoft's redistributable has no x64 runtime package" }
  $package = Split-Path $msi[0].FilePath
  $cab = @($payloads | Where-Object { (Split-Path $_.FilePath) -eq $package -and $_.FilePath -like "*.cab" })
  if ($cab.Count -ne 1) { return "Microsoft's x64 runtime package has no single cabinet" }
  $keys = Get-MsiFileKeys "$Bundle\attached\$($msi[0].SourcePath)"
  if (-not $keys) { return "Windows Installer couldn't read Microsoft's runtime package" }
  New-Folder $Folder
  foreach ($name in $RuntimeFiles) {
    if (-not $keys[$name]) { return "Microsoft's x64 runtime package has no $name" }
    $result = Invoke-Program "$env:SystemRoot\System32\expand.exe" @("-F:$($keys[$name])", "$Bundle\attached\$($cab[0].SourcePath)", $Folder)
    if ($result.Code -ne 0 -or -not (Test-Path -LiteralPath "$Folder\$($keys[$name])")) {
      return "expand.exe couldn't take $name out of Microsoft's runtime package"
    }
    Move-Item -LiteralPath "$Folder\$($keys[$name])" "$Folder\$name"
  }
  return ""
}

# Each file's long name to its key in an MSI's File table, read through Windows Installer's COM
# object, or nothing when it can't be read. Every COM object is released before it returns: until
# then the database holds the MSI open, and its folder can't be removed.
function Get-MsiFileKeys([string]$Msi) {
  $keys = @{}
  $held = New-Object Collections.ArrayList
  try {
    $installer = New-Object -ComObject WindowsInstaller.Installer
    [void]$held.Add($installer)
    $database = $installer.GetType().InvokeMember("OpenDatabase", "InvokeMethod", $null, $installer, @($Msi, 0))
    [void]$held.Add($database)
    $view = $database.GetType().InvokeMember("OpenView", "InvokeMethod", $null, $database, @("SELECT ``File``, ``FileName`` FROM ``File``"))
    [void]$held.Add($view)
    [void]$view.GetType().InvokeMember("Execute", "InvokeMethod", $null, $view, $null)
    while ($row = $view.GetType().InvokeMember("Fetch", "InvokeMethod", $null, $view, $null)) {
      [void]$held.Add($row)
      $name = ($row.GetType().InvokeMember("StringData", "GetProperty", $null, $row, 2) -split '\|')[-1]
      $keys[$name] = $row.GetType().InvokeMember("StringData", "GetProperty", $null, $row, 1)
    }
    [void]$view.GetType().InvokeMember("Close", "InvokeMethod", $null, $view, $null)
  } catch {
    Add-Log "couldn't read $($Msi): $($_.Exception.Message)`n"
    $keys = $null
  } finally {
    for ($i = $held.Count - 1; $i -ge 0; $i--) { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($held[$i]) }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
  }
  return $keys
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

# The TypeScript and React types the Canvas compiler checks a Canvas with (typescript,
# @types/react, csstype), pinned by desktop\bun.lock. Atlas runs without them; it makes no Canvas.
function Get-CanvasCompiler {
  $helper = "$($script:Code)\scripts\install_canvas_compiler.py"
  $lock = "$($script:Code)\desktop\bun.lock"
  if (-not (Test-Path -LiteralPath $helper) -or -not (Test-Path -LiteralPath $lock)) { return }
  $python = "$($script:Code)\.venv\Scripts\python.exe"
  if (-not (Test-Path -LiteralPath $python)) { return }
  $ran = Invoke-Program $python @("-I", $helper, "--code", $script:Code, "--with-playwright") -Environment @{ PYTHONUTF8 = "1" }
  if ($ran.Code -ne 0) {
    Say-Note "Atlas couldn't download its Canvas compiler packages, so it can't make a Canvas yet. Run this again to try once more."
  }
}

# The self-hosted Web UI (desktop\web\dist) and Canvas runtime (desktop\out\canvas\runtime.js),
# installed from a local bundle, a pre-built -From folder, Esoteria's signed web feed, or
# (with -Web / ATLAS_WEB_BUILD=1) a local Bun build.
function Get-WebBundle {
  if ($script:NoWeb) { return }
  $helper = "$($script:Code)\scripts\install_web_bundle.py"
  if (-not (Test-Path -LiteralPath $helper)) { return }
  $python = "$($script:Code)\.venv\Scripts\python.exe"
  if (-not (Test-Path -LiteralPath $python)) { return }
  $argsList = @($helper, "--code", $script:Code, "--bun-dir", "$($script:InstallDir)\bun")
  if (Test-Path -PathType Container -LiteralPath $script:Source) {
    $argsList += @("--from-source", $script:Source)
  }
  if ($script:WebBuild) { $argsList += "--build" }
  $ran = Invoke-Program $python $argsList -Environment @{ PYTHONUTF8 = "1" }
  if ($ran.Code -eq 0) {
    $script:WebReady = $true
  } elseif ($ran.Code -eq 2) {
    Fail 1 "the Atlas web bundle failed signature or digest verification, so it wasn't installed."
  }
}

# The `atlas` command a terminal runs: a wrapper in <installDir>\bin that sets PYTHONUTF8=1 and
# calls the install's atlas.exe, added once to this user's PATH.
function Install-Command {
  $bin = "$($script:InstallDir)\bin"
  New-Folder $bin
  $shim = "@echo off`r`nsetlocal`r`nset PYTHONUTF8=1`r`n`"$($script:Atlas)`" %*`r`n"
  Write-Text "$bin\atlas.cmd" $shim
  if ($env:ATLAS_INSTALL_NO_PATH) { return }
  $current = [Environment]::GetEnvironmentVariable("Path", "User")
  $parts = @()
  if ($current) { $parts = @($current -split ";" | Where-Object { $_ }) }
  $present = @($parts | Where-Object { $_.TrimEnd("\") -ieq $bin.TrimEnd("\") }).Count -gt 0
  if (-not $present) {
    $updated = (@($parts) + $bin) -join ";"
    try {
      [Environment]::SetEnvironmentVariable("Path", $updated, "User")
      Say-Note "Added $bin to your PATH. Open a new terminal to use the atlas command."
    } catch {
      Add-Log "couldn't add $bin to User PATH: $($_.Exception.Message)`n"
    }
  }
}

function Uninstall-Command {
  if ($env:ATLAS_INSTALL_NO_PATH) { return }
  $bin = "$($script:InstallDir)\bin".TrimEnd("\")
  $current = [Environment]::GetEnvironmentVariable("Path", "User")
  if (-not $current) { return }
  $parts = @($current -split ";" | Where-Object { $_ -and ($_.TrimEnd("\") -ine $bin) })
  $updated = $parts -join ";"
  if ($updated -ne $current) {
    try { [Environment]::SetEnvironmentVariable("Path", $updated, "User") }
    catch { Add-Log "couldn't remove $bin from User PATH: $($_.Exception.Message)`n" }
  }
}
