# install.ps1's flags, its install and uninstall from start to end, and what it says to do next.

$DefaultSource = "https://github.com/esoteria-hq/atlas"
$DefaultPort = 8700
$CodexVersion = "0.172.0"
$Arrow = [char]0x203A

function Show-Usage {
  @"
Installs Atlas's engine on this PC and keeps it running.

  install.ps1 [-From <GitHub address or folder>] [-Ref <branch, tag or commit>] [-Port <n>]
              [-NoBrowser | -Browser] [-Listen <address> | -NoListen] [-AtBoot | -NoAtBoot]
              [-Update] [-NoApp] [-Web | -NoWeb] [-Machine]
  install.ps1 -Prewarm -Ref <40-hex commit> [-From <GitHub address or folder>]
  install.ps1 -Uninstall [-RemoveData] [-Machine]

  -From        where to get Atlas's code (default: $DefaultSource)
  -Ref         which version of it (default: that source's own)
  -Port        the engine's port on 127.0.0.1 (default: $DefaultPort)
  -NoBrowser   don't give Atlas its own Chrome on this PC (remembered; -Browser undoes it)
  -Listen      let the Atlas app on your other computers reach this engine at <address>, this PC's
               address on your network or Tailscale (such as 192.168.1.20), and print the
               connect code they take (remembered; -NoListen undoes it)
  -AtBoot      print an administrator PowerShell command to register a boot-time S4U task so Atlas
               starts before Windows sign-in (remembered; -NoAtBoot undoes it)
  -Update      fast incremental update of an existing install using bundled git and cached packages
  -Prewarm     fetch -Ref and warm the package cache in the background without stopping Atlas
  -NoApp       don't download the Atlas app (the app passes it)
  -Web         also build the self-hosted web UI locally with Bun if no signed bundle is available
  -NoWeb       skip installing the self-hosted web UI bundle
  -Machine     tab-separated progress lines, for a program to read
  -Uninstall   remove the engine's tasks and code; your data stays
  -RemoveData  with -Uninstall, delete your Atlas data too

install.sh's spellings (--no-browser, --listen) work too. ATLAS_HOME names the data's folder
(default: ~\.atlas), ATLAS_INSTALL_DIR the code's (default: %LOCALAPPDATA%\atlas), ATLAS_INSTALL_UV
a uv to use instead of downloading one, ATLAS_INSTALL_PARTS the folder or https:// address of this
installer's own steps (default: install-windows beside it, or pasted, GitHub's at main's commit).
"@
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
  if (-not $script:NoApp -and -not $script:AppOnAnother) {
    $elsewhere = ""
    if (-not $script:Listen) { $elsewhere = " For the app on another computer instead, run this command again with -Listen and this PC's address on your network (-Listen 192.168.1.20)." }
    if ($script:AppPlace) {
      Say-Next "Open Atlas from your Start menu (or run $($script:AppPlace)). It connects to this engine with no sign-in.$elsewhere"
    } else {
      Say-Next "Get the Atlas app for Windows from https://github.com/esoteria-hq/atlas/releases (or run it from a clone with bun run --cwd desktop dev). Once opened, it connects to this engine with no sign-in.$elsewhere"
    }
  }
  if ($script:WebReady) {
    if ($script:Listen) {
      $webHost = if ($script:Listen.Contains(":")) { "[$($script:Listen)]" } else { $script:Listen }
      Say-Next "Or open Atlas in a browser at http://$($webHost):$port/ (sign in with the connect code below)."
    } else {
      Say-Next "Or open Atlas in a browser at http://127.0.0.1:$port/ (sign in with a code from atlas connect)."
    }
  }
  if ($script:AppElsewhere) {
    Say-Next "Your profile was kept as it was, so the app doesn't connect to this engine yet. To connect it, run in PowerShell: `$env:ATLAS_HOME=$(Get-Quoted $script:AtlasHome); & $(Get-Quoted $script:Atlas) setup --address http://127.0.0.1:$port (a token from before stops working)."
  }
  if ($script:AtlasHome -ne "$env:USERPROFILE\.atlas") {
    Say-Next "Your data is in $($script:AtlasHome), so start the app with ATLAS_HOME=$($script:AtlasHome) for it to find this engine."
  }
  if (Test-ClaudeCode) {
    Say-Next "Choose a model: in Atlas, Settings $Arrow Language $Arrow Claude $Arrow Use (Claude Code is installed; run claude once to sign in if you haven't)."
  } else {
    Say-Next "Choose a model: install Claude Code (in PowerShell: irm https://claude.ai/install.ps1 | iex), run claude once to sign in, then in Atlas choose Settings $Arrow Language $Arrow Claude $Arrow Use."
  }
  Say-Next "Or your ChatGPT plan: install Codex $CodexVersion, run codex login, then Settings $Arrow Language $Arrow ChatGPT $Arrow Use."
  Say-Next "Run this command again any time to update Atlas; your data stays."
}

function Get-Quoted([string]$Text) { return "'" + $Text.Replace("'", "''") + "'" }

# The Python the engine runs on, which its environment names; a Python update moves it.
function Get-EnginePython {
  $config = Get-Content -LiteralPath "$($script:Code)\.venv\pyvenv.cfg" | Where-Object { $_ -match '^home\s*=' }
  return (($config -split "=", 2)[1].Trim()) + "\python.exe"
}

# The administrator's commands for Windows Firewall, which this installer has no rights to change:
# letting other computers reach the engine, and taking that back. Why the first removes Windows's
# own blocks, and why the rule allows private and work networks alone, is in
# docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md.
function Get-FirewallCommand {
  $rule = Get-Quoted (Get-TaskName "engine")
  $programs = Get-Quoted ([WildcardPattern]::Escape($script:InstallDir) + "\*")
  return "Get-NetFirewallApplicationFilter | Where-Object Program -like $programs | " +
    "Get-NetFirewallRule | Where-Object Action -eq Block | Remove-NetFirewallRule; " +
    "Remove-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue; " +
    "New-NetFirewallRule -Name $rule -DisplayName $rule -Direction Inbound -Program $(Get-Quoted (Get-EnginePython)) " +
    "-Protocol TCP -LocalPort $($script:Port) -Profile Private,Domain -Action Allow"
}

function Get-FirewallRemoval { return "Remove-NetFirewallRule -Name $(Get-Quoted (Get-TaskName "engine"))" }

function Say-FirewallRemoval {
  Say-Next "If an administrator let other computers reach this engine through Windows Firewall, take that back by running this in PowerShell as administrator: $(Get-FirewallRemoval)"
}

# With -Listen, the connect code the Atlas app on another computer takes (atlas connect). It is the
# key to this Atlas, so it goes to the terminal alone, never to install.log; a program reading
# -Machine lines is given the command instead. Every run with -Listen ends with the firewall
# command, as an update can move the Python it names.
function Show-ConnectCode {
  if (-not $script:Listen) { return }
  $port = $script:Port
  $hostPart = if ($script:Listen.Contains(":")) { "[$($script:Listen)]" } else { $script:Listen }
  $reached = "http://$($hostPart):$port"
  $how = "& $(Get-Quoted $script:Atlas) connect --address $reached"
  if ($script:AtlasHome -ne "$env:USERPROFILE\.atlas") { $how = "`$env:ATLAS_HOME=$(Get-Quoted $script:AtlasHome); $how" }
  if ($script:Machine) {
    Say-Next "For the Atlas app on another computer, run in PowerShell: $how and paste its code in that app."
  } else {
    Write-Host ""
    $said = Invoke-Atlas @("connect", "--address", $reached) -Secret
    if ($said.Code -eq 0) { Write-Host $said.Out.TrimEnd() }
    else { Say-Next "The connect code for your other computers waits until the app on this computer connects to this engine. Then run in PowerShell: $how" }
  }
  Say-Next "Windows Firewall keeps other computers out until an administrator lets them in: press Allow where Windows asks about Python, or run this in PowerShell as administrator: $(Get-FirewallCommand)"
}

function Invoke-PrewarmProject([string]$Git, [string]$Code, [string]$Ref, [string]$Scratch, [string]$Subdir, [string[]]$SyncArgs) {
  $prefix = if ($Subdir) { "$Subdir/" } else { "" }
  $files = @("pyproject.toml", "uv.lock", ".python-version")
  $diffPaths = @($files | ForEach-Object { "$prefix$_" })
  $diffArgs = @("-C", $Code, "diff", "--quiet", "HEAD", $Ref, "--") + $diffPaths
  if ((Invoke-BundledGit $Git $diffArgs).Code -eq 0) { return $true }
  $hasPyproj = (Invoke-BundledGit $Git @("-C", $Code, "cat-file", "-e", "$($Ref):$($prefix)pyproject.toml")).Code -eq 0
  $hasLock = (Invoke-BundledGit $Git @("-C", $Code, "cat-file", "-e", "$($Ref):$($prefix)uv.lock")).Code -eq 0
  if (-not $hasPyproj -and -not $hasLock) { return $true }
  $warmDir = if ($Subdir) { Join-Path $Scratch $Subdir } else { Join-Path $Scratch "engine" }
  New-Folder $warmDir
  foreach ($wf in $files) {
    if ((Invoke-BundledGit $Git @("-C", $Code, "cat-file", "-e", "$($Ref):$($prefix)$wf")).Code -eq 0) {
      $shown = Invoke-BundledGit $Git @("-C", $Code, "show", "$($Ref):$($prefix)$wf") -Secret
      if ($shown.Code -ne 0) { return $false }
      Write-Text (Join-Path $warmDir $wf) $shown.Out
    }
  }
  return (Invoke-Uv $warmDir ($SyncArgs + @("--no-install-project")) "$warmDir\.venv").Code -eq 0
}

function Invoke-Prewarm {
  $dir = $script:InstallDir
  $code = "$dir\code"
  $script:Code = $code
  if (-not (Test-Path -LiteralPath "$dir\.atlas-install") -or -not (Test-Path -PathType Container -LiteralPath $code)) {
    Stop-Install 0
  }
  $git = Get-BundledGit
  if (-not $git) { Stop-Install 0 }
  if (-not (Take-PrewarmLock)) { Stop-Install 0 }
  New-Folder "$dir\logs"
  $script:Log = "$dir\logs\prewarm.log"
  Write-Text $script:Log ""
  Read-Settings
  if ($script:From) {
    $source = $script:From
    if (Test-Path -PathType Container -LiteralPath $source) { $source = (Resolve-Path -LiteralPath $source).ProviderPath }
  } else {
    $source = $script:SavedSource
    if (-not $source) { $source = $DefaultSource }
  }
  $ref = $script:RefFlag
  $browser = if ($script:BrowserFlag) { $script:BrowserFlag } elseif ($script:SavedBrowser) { $script:SavedBrowser } else { "yes" }
  if (-not (Test-Path -LiteralPath "$code\.git") -or
      (Invoke-BundledGit $git @("-C", $code, "rev-parse", "--verify", "HEAD")).Code -ne 0) {
    Stop-Install 0
  }
  $prewarmedFile = "$dir\.prewarmed"
  if (Test-Path -PathType Leaf -LiteralPath $prewarmedFile) {
    $cached = Get-Content -Raw -LiteralPath $prewarmedFile -ErrorAction SilentlyContinue
    if ($cached -and $cached.Trim() -ceq $ref -and
        (Invoke-BundledGit $git @("-C", $code, "cat-file", "-e", "$ref^{commit}")).Code -eq 0) {
      Stop-Install 0
    }
  }
  if (-not (Test-GitSource $source)) { Stop-Install 1 }
  if (-not (Initialize-CodeGit $git $code $source)) { Stop-Install 1 }
  $fetched = Fetch-CodeCommit $git $code $ref
  if (-not $fetched) { Stop-Install 1 }
  $uv = if ($env:ATLAS_INSTALL_UV) { $env:ATLAS_INSTALL_UV } else { "$dir\uv\$UvVersion\uv.exe" }
  $script:Uv = $uv
  if (Test-Path -PathType Leaf -LiteralPath $uv) {
    $scratch = "$dir\.prewarm\$PID"
    Remove-Folder $scratch
    New-Folder $scratch
    $warmed = $false
    try {
      $warmed = Invoke-PrewarmProject $git $code $ref $scratch "" `
        @("sync", "--locked", "--no-dev", "--extra", "claude", "--no-binary-package", "claude-agent-sdk")
      if ($warmed -and $browser -eq "yes") {
        $warmed = Invoke-PrewarmProject $git $code $ref $scratch "cloud_computer" @("sync", "--locked", "--no-dev")
      }
    } finally {
      Remove-Folder $scratch
    }
    if (-not $warmed) { Stop-Install 1 }
  }
  Write-Text $prewarmedFile "$ref`n"
  Stop-Install 0
}

function Restore-PreviousVersion {
  $savedCode = $script:EndCode
  $git = Get-BundledGit
  $code = $script:Code
  try {
    Add-Log "`n== Rolling back to $($script:PrevHead)`n"
    Stop-EngineTask
    if ($git -and $code -and (Test-Path -LiteralPath "$code\.git")) {
      Invoke-BundledGit $git @("-C", $code, "checkout", "-q", "--force", "--detach", $script:PrevHead) | Out-Null
    }
    if ($script:Uv -and (Test-Path -LiteralPath $script:Uv)) {
      Invoke-Uv $code @("sync", "--offline", "--locked", "--no-dev", "--extra", "claude", "--no-binary-package", "claude-agent-sdk") | Out-Null
    }
    $script:Atlas = "$code\.venv\Scripts\atlas.exe"
    Start-Engine -Quiet
    foreach ($service in $script:Stopped) {
      if ($service -ne "engine" -and (Test-Task $service)) { Start-Task $service }
    }
  } catch {
    Add-Log "rollback failed: $($_.Exception.Message)`n"
  } finally {
    $script:EndCode = $savedCode
  }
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
  switch ($script:ListenGiven) {
    "yes" { $script:Listen = $script:ListenFlag }
    "no" { $script:Listen = "" }
    default { $script:Listen = $script:SavedListen }
  }
  switch ($script:AtBootGiven) {
    "yes" { $script:AtBoot = "yes" }
    "no" { $script:AtBoot = "" }
    default { $script:AtBoot = $script:SavedAtBoot }
  }
  $script:ChromePort = $script:SavedChromePort
  $script:Code = "$($script:InstallDir)\code"
  $script:Client = "$($script:AtlasHome)\client.json"
  New-Folder "$($script:InstallDir)\logs"

  Get-Uv
  Get-Code
  Get-Packages
  $script:NeedsGitSeed = $false
  Get-CanvasCompiler
  Get-WebBundle
  Install-Command
  Write-Settings
  Set-UpProfile
  New-VaultKey
  Set-EsoteriaApps
  if ($script:Browser -eq "yes") {
    if (-not $script:SkipChrome) { Start-AtlasChrome }
  } else {
    Stop-AtlasChrome
  }
  Start-Engine
  Wait-Engine
  $script:InPhase2 = $false
  if ($script:Listen) {
    Say-Note "The engine answers on $($script:Listen):$($script:Port), and on this computer at 127.0.0.1:$($script:Port)."
  } else {
    Say-Note "The engine answers on 127.0.0.1:$($script:Port)."
  }
  Get-WindowsApp
  if (-not $script:Update) { Show-NextSteps }
  Show-ConnectCode
  if ($script:AtBoot -eq "yes") {
    Say-Next "To start Atlas automatically at Windows boot before sign-in, run this in PowerShell as administrator: $(Get-BootStartCommand)"
  } elseif ($script:AtBootGiven -eq "no") {
    Say-Next "To switch Atlas back to starting at user sign-in, run this in PowerShell as administrator: $(Get-BootStartRemoval)"
  }
  if ($script:ListenGiven -eq "no") { Say-FirewallRemoval }
  Release-Lock
  if ($script:ChromeFailed) { Exit-ChromeFailed }
  if ($script:Machine) { Write-Line "done`thttp://127.0.0.1:$($script:Port)" }
  Stop-Install 0
}

function Uninstall-Atlas {
  Test-System
  $dir = $script:InstallDir
  Read-Settings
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
  Uninstall-Command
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
  if ($script:SavedListen) { Say-FirewallRemoval }
  if ($script:Machine) { Write-Line "done`tuninstalled" }
  Stop-Install 0
}

function Read-Flags([object[]]$Arguments) {
  $script:From = ""; $script:RefFlag = ""; $script:PortFlag = ""; $script:BrowserFlag = ""
  $script:ListenFlag = ""; $script:ListenGiven = ""
  $script:AtBootFlag = ""; $script:AtBootGiven = ""
  $script:NoApp = $false; $script:NoWeb = $false; $script:WebBuild = $false
  $script:Machine = $false; $script:Uninstall = $false; $script:RemoveData = $false
  $script:Prewarm = $false; $script:Update = $false
  $cloudComputer = ""
  for ($i = 0; $i -lt $Arguments.Count; $i++) {
    $flag = ([string]$Arguments[$i] -replace '^--?', '' -replace '-', '').ToLowerInvariant()
    if (-not ([string]$Arguments[$i]).StartsWith("-")) { $flag = "" }
    if ($flag -in @("from", "ref", "port", "cloudcomputer", "listen")) {
      if ($i + 1 -ge $Arguments.Count) { [Console]::Error.WriteLine((Show-Usage)); Stop-Install 2 }
      $i++
      $value = [string]$Arguments[$i]
      switch ($flag) {
        "from" { $script:From = $value }
        "ref" { $script:RefFlag = $value }
        "port" { $script:PortFlag = $value }
        "cloudcomputer" { $cloudComputer = $value }
        "listen" { $script:ListenFlag = $value; $script:ListenGiven = "yes" }
      }
      continue
    }
    switch ($flag) {
      "noapp" { $script:NoApp = $true }
      "web" { $script:WebBuild = $true; $script:NoWeb = $false }
      "noweb" { $script:NoWeb = $true; $script:WebBuild = $false }
      "nobrowser" { $script:BrowserFlag = "no" }
      "browser" { $script:BrowserFlag = "yes" }
      "nolisten" { $script:ListenGiven = "no" }
      "atboot" { $script:AtBootFlag = "yes"; $script:AtBootGiven = "yes" }
      "noatboot" { $script:AtBootFlag = "no"; $script:AtBootGiven = "no" }
      "machine" { $script:Machine = $true }
      "prewarm" { $script:Prewarm = $true }
      "update" { $script:Update = $true }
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
  if ($script:PortFlag -and ($script:PortFlag -notmatch '^[1-9][0-9]{0,4}$' -or [int]$script:PortFlag -gt 65535)) {
    [Console]::Error.WriteLine("Atlas install: -Port takes a number between 1 and 65535."); Stop-Install 2
  }
  if ($script:ListenGiven -eq "yes" -and
      $script:ListenFlag -cnotmatch '^[A-Za-z0-9][A-Za-z0-9.-]*\z' -and
      $script:ListenFlag -cnotmatch '^[0-9A-Fa-f:]*:[0-9A-Fa-f]*:[0-9A-Fa-f:]*\z') {
    [Console]::Error.WriteLine("Atlas install: -Listen takes this PC's address on your network or Tailscale, such as 192.168.1.20 or a host name, with no http:// or port.")
    Stop-Install 2
  }
  if ($cloudComputer -and $cloudComputer -ne "docker") {
    [Console]::Error.WriteLine("Atlas install: -CloudComputer takes docker."); Stop-Install 2
  }
  if ($script:RemoveData -and -not $script:Uninstall) {
    [Console]::Error.WriteLine("Atlas install: -RemoveData goes with -Uninstall."); Stop-Install 2
  }
  if ($script:Prewarm -and ($script:Uninstall -or $script:Update)) {
    [Console]::Error.WriteLine("Atlas install: -Prewarm cannot be combined with -Uninstall or -Update."); Stop-Install 2
  }
  if ($script:Prewarm -and $script:RefFlag -cnotmatch '^[0-9a-f]{40}\z') {
    [Console]::Error.WriteLine("Atlas install: -Prewarm requires -Ref with a 40-character lowercase hex commit SHA."); Stop-Install 2
  }
  if ($cloudComputer) {
    Fail 4 "the cloud computer runs in Docker on a Mac or Linux only; on Windows, Atlas browses with its own Chrome." "cloud-computer"
  }
}

# $Pasted is the commit main was on when the install was pasted, which its code is fetched at
# when no -Ref names another; it isn't remembered as the ref.
function Invoke-Main([object[]]$Arguments, [string]$Pasted = "") {
  $script:Pasted = $Pasted
  $script:EndCode = $null
  $script:Log = $null
  $script:LockDir = $null
  $script:PrewarmLockDir = $null
  $script:Stopped = @()
  $script:PrevHead = ""
  $script:SeedRef = ""
  $script:InPhase2 = $false
  $script:SkipChrome = $false
  $script:Utf8 = New-Object Text.UTF8Encoding $false
  $script:AppElsewhere = $false; $script:AppOnAnother = $false; $script:AppPlace = ""; $script:EngineClient = ""; $script:WebReady = $false
  $script:ChromeFailed = $false; $script:ChromeBlocked = $false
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
    if ($script:Uninstall) { Uninstall-Atlas }
    elseif ($script:Prewarm) { Invoke-Prewarm }
    else { Install-Atlas }
  } catch {
    if ($null -eq $script:EndCode) {
      Add-Log "$($_ | Out-String)"
      if ($script:Machine) { Write-Line "failed`t1`t$($_.Exception.Message)" }
      else { [Console]::Error.WriteLine("Atlas install: $($_.Exception.Message)") }
      $script:EndCode = 1
    }
  } finally {
    if ($null -ne $script:EndCode -and $script:EndCode -notin @(0, 9, 10)) {
      if ($script:Update -and $script:InPhase2 -and $script:PrevHead) {
        Restore-PreviousVersion
      } else {
        foreach ($service in $script:Stopped) { if (Test-Task $service) { Start-Task $service } }
      }
    }
    Release-Lock
    Release-PrewarmLock
  }
  return $script:EndCode
}
