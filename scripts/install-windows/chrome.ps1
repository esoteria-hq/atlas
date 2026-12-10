# Atlas's own Chrome on this PC: which Chrome it runs, its port and its task, and exit 10 with the
# words for what to do when it can't start.

$DefaultChromePort = 8791
$ChromeVersion = "158.0.8127.88"
# Chrome for Testing's win64 zip (measured 2026-12-03).
$ChromeSha256 = "fda73ca9ffc7f02c5c85165cb472152540a76a7cecd8ec11314ea781e4454109"
$GoogleChromeCommand = "winget install --exact --id Google.Chrome"
$ChromeBlockedWords = "Atlas can't browse the web yet: the Chrome Atlas downloads can't start on this PC. Install Google Chrome with this command:"
$ChromeCantStartWords = "Atlas can't browse the web yet: Atlas's Chrome can't start on this PC. Chrome said:"
$ChromeTaskDescription = "Atlas's own Chrome, started when you sign in and kept running (scripts/install.ps1)"

# What Atlas's Chrome's task runs: the service runner's command for cloud-computer.
function Get-ChromeCommand {
  $atlasChrome = "$($script:AtlasHome)\atlas-chrome"
  return @("--log", "$($script:InstallDir)\logs\chrome.log", "--cwd", $atlasChrome, "--",
    "$($script:Code)\cloud_computer\.venv\Scripts\cloud-computer.exe", "serve", "--this-computer",
    "--data-dir", $atlasChrome, "--key-hash-file", "$atlasChrome\key.sha256",
    "--port", [string]$script:ChromePort, "--chrome", $script:Chrome)
}

# How long one trial start may take. Chrome for Testing's first start under an ARM PC's x64
# emulation takes about 10 s and later ones about 5 s, but now and then the first one sticks: on
# GitHub's windows-11-arm, 2 of 10 fresh installs' first starts went idle and never finished in
# 4 minutes, and the start after each took 3 s (measured 2026-12-07).
$ChromeTrialSeconds = 60

# Whether Chrome $Chrome starts with its sandbox on: headless, on a throwaway profile, tried once
# more when the first try doesn't finish in time, since waiting longer doesn't help a stuck start.
# When it doesn't, ChromeSaid is the line it stopped on.
function Test-ChromeStarts([string]$Chrome) {
  $script:ChromeSaid = ""
  $result = Invoke-ChromeTrial $Chrome
  if ($result.Code -eq -1) { $result = Invoke-ChromeTrial $Chrome }
  if ($result.Code -eq 0) { return $true }
  $fatal = @($result.Err -split "`r?`n" | Where-Object { $_ -match '^\[[^\]]*:FATAL:[^\]]*\] *(.*)' } | ForEach-Object { $Matches[1] })
  if ($fatal.Count -gt 0) { $said = $fatal[-1] }
  elseif ($result.Code -eq -1) { $said = "it didn't finish within a minute" }
  else { $said = "it stopped with exit code $($result.Code)" }
  $said = $said -replace "`t", " "
  $script:ChromeSaid = $said.Substring(0, [Math]::Min(300, $said.Length))
  return $false
}

function Invoke-ChromeTrial([string]$Chrome) {
  $trial = Join-Path ([IO.Path]::GetTempPath()) ("atlas-chrome-trial-" + [guid]::NewGuid().ToString("N"))
  New-Folder $trial
  $result = Invoke-Program $Chrome @("--headless", "--no-first-run", "--user-data-dir=$trial\profile",
    "--dump-dom", "about:blank") -Seconds $ChromeTrialSeconds
  Remove-Item -LiteralPath $trial -Recurse -Force -ErrorAction SilentlyContinue
  return $result
}

function Get-GoogleChrome {
  $places = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe")
  return @($places | Where-Object { Test-Path -PathType Leaf $_ })
}

function Test-SamePath([string]$Left, [string]$Right) {
  if (-not $Left -or -not $Right) { return $false }
  try {
    return [IO.Path]::GetFullPath($Left).TrimEnd("\") -ieq [IO.Path]::GetFullPath($Right).TrimEnd("\")
  } catch {
    return $Left.TrimEnd("\") -ieq $Right.TrimEnd("\")
  }
}

# Sets Chrome to the Chrome the service runs: an installed Google Chrome that starts, else Chrome
# for Testing, fetched once, that starts. When that one can't start either and no Google Chrome
# is installed, ChromeBlocked says to install it (the PC's security settings may let a program
# installed for everyone start where one in the user's own folders can't).
function Get-Chrome {
  $script:Chrome = ""
  $runningChrome = ""
  $chromeOurs = $script:ChromePort -and ((Get-ChromeAt ([int]$script:ChromePort)) -eq "ours")
  if ($chromeOurs) {
    $serving = Get-ServiceChrome
    if ($serving -and (Test-Path -PathType Leaf -LiteralPath $serving)) {
      $runningChrome = $serving
    }
  }
  $installed = Get-GoogleChrome
  foreach ($place in $installed) {
    if (($chromeOurs -and (Test-SamePath $place $runningChrome)) -or (Test-ChromeStarts $place)) {
      $script:Chrome = $place
      return $true
    }
  }
  $script:ChromeSaid = ""
  $folder = "$($script:InstallDir)\chrome\$ChromeVersion"
  $script:Chrome = "$folder\chrome-win64\chrome.exe"
  if (-not (Test-Path $script:Chrome) -and -not (Get-ChromeForTesting $folder)) { return $false }
  if (($chromeOurs -and (Test-SamePath $script:Chrome $runningChrome)) -or (Test-ChromeStarts $script:Chrome)) { return $true }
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
  $url = "https://storage.googleapis.com/chrome-for-testing-public/$ChromeVersion/win64/chrome-win64.zip"
  $kept = $false
  $problem = Get-PinnedZip $url $ChromeSha256 $scratch
  if ($problem) {
    Say-Note "Couldn't get Chrome for Testing: $problem."
  } else {
    Invoke-Program "icacls.exe" @("$scratch\unpacked", "/grant", "*S-1-15-2-1:(OI)(CI)(RX)",
      "*S-1-15-2-2:(OI)(CI)(RX)", "/T", "/Q") | Out-Null
    Move-Item "$scratch\unpacked" $Folder
    $kept = Test-Path $script:Chrome
  }
  Remove-Folder $scratch
  if (-not $kept) { Remove-Folder $Folder }
  return $kept
}

# Whether a program takes connections on 127.0.0.1:$Port. Windows takes about 2 s to refuse one
# where nothing listens, so a second's wait without a connection means nothing is there.
function Test-Listening([int]$Port) {
  $client = New-Object Net.Sockets.TcpClient
  try { return $client.ConnectAsync("127.0.0.1", $Port).Wait(1000) } catch { return $false } finally { $client.Close() }
}

# What answers on 127.0.0.1:$Port, as install.sh's chrome_at: "ours" when this profile's own
# Atlas's Chrome does, "none" with nothing listening there, else "other". Ours has this profile's
# key and its /activity answers 200 to that key and 401 to no key and to a wrong one, as every
# Atlas's Chrome refuses a caller without its key. Another user's Atlas's Chrome refuses this key, a
# program that answers every request with 200 gives no 401, one that takes any key takes the wrong
# one, and one that answers no HTTP within 5 s gives neither.
function Get-ChromeAt([int]$Port) {
  if (-not (Test-Listening $Port)) { return "none" }
  $key = Get-Content -Raw "$($script:AtlasHome)\credentials\atlas-chrome.key" -ErrorAction SilentlyContinue
  if ($key) { $key = $key.Trim() }
  $url = "http://127.0.0.1:$Port/activity"
  if ($key -and (Get-Status $url $key) -eq 200 -and (Get-Status $url "") -eq 401 -and
    (Get-Status $url "not-$key") -eq 401) { return "ours" }
  return "other"
}

# Sets ChromePort as install.sh's choose_chrome_port does: this install's port from before, else
# 8791, or while that is the engine's port or any program but this profile's own Chrome listens
# there, the next one.
function Select-ChromePort {
  $wanted = $DefaultChromePort
  if ($script:SavedChromePort) { $wanted = [int]$script:SavedChromePort }
  $engine = [int]$script:Port
  $port = $wanted
  while ($port -lt $wanted + 100 -and ($port -eq $engine -or (Get-ChromeAt $port) -eq "other")) { $port++ }
  $script:ChromePort = $port
  if ($wanted -eq $engine) { Say-Note "Atlas's engine has port $wanted, so Atlas's Chrome listens on $port." }
  elseif ($port -ne $wanted) { Say-Note "Another program on this computer has port $wanted, so Atlas's Chrome listens on $port." }
}

# Up once this profile's own Atlas's Chrome answers on its port (Get-ChromeAt), so a program that
# took the port first never passes for it.
function Wait-Chrome {
  for ($try = 0; $try -lt 200; $try++) {
    if ((Get-ChromeAt $script:ChromePort) -eq "ours") { return $true }
    Start-Sleep -Milliseconds 150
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

# Under -Update, Chrome can stay alive untouched when browser is enabled, cloud_computer/ has no
# changes between PrevHead and TargetCommit, our Chrome already answers on its port, and its
# Scheduled Task XML already matches the decoupled cloud_computer\.venv pythonw command.
function Test-CanSkipChrome([string]$Git, [string]$Code, [string]$PrevHead, [string]$TargetCommit) {
  if ($script:Browser -ne "yes") { return $false }
  if (-not $PrevHead -or -not $TargetCommit) { return $false }
  if (-not (Test-Path -PathType Leaf -LiteralPath "$Code\cloud_computer\.venv\Scripts\cloud-computer.exe")) { return $false }
  if (-not (Test-Path -PathType Leaf -LiteralPath "$Code\cloud_computer\.venv\Scripts\pythonw.exe")) { return $false }
  if ((Invoke-BundledGit $Git @("-C", $Code, "diff", "--quiet", $PrevHead, $TargetCommit, "--", "cloud_computer", "scripts/install-windows/chrome.ps1")).Code -ne 0) { return $false }
  $port = if ($script:SavedChromePort) { [int]$script:SavedChromePort } else { $DefaultChromePort }
  if ($port -eq [int]$script:Port) { return $false }
  if ((Get-ChromeAt $port) -ne "ours") { return $false }
  $configPath = "$($script:AtlasHome)\config.yaml"
  if (-not (Test-Path -PathType Leaf -LiteralPath $configPath)) { return $false }
  $configText = Get-Content -Raw -LiteralPath $configPath -ErrorAction SilentlyContinue
  if (-not $configText -or $configText -notmatch "(?m)^atlas_chrome:\s*['`"]?http://127\.0\.0\.1:$port['`"]?\s*$") { return $false }
  $serving = Get-ServiceChrome
  if (-not $serving -or -not (Test-Path -PathType Leaf -LiteralPath $serving)) { return $false }
  $prevChrome = $script:Chrome
  $prevPort = $script:ChromePort
  $script:Chrome = $serving
  $script:ChromePort = $port
  $unchanged = Test-TaskXmlUnchanged "chrome" $ChromeTaskDescription "$($script:AtlasHome)\atlas-chrome" (Get-ChromeCommand)
  if (-not $unchanged) {
    $script:Chrome = $prevChrome
    $script:ChromePort = $prevPort
    return $false
  }
  return $true
}

function Start-AtlasChrome {
  Say-Step chrome "Setting up Atlas's own Chrome on this computer"
  Select-ChromePort
  Write-Settings
  $ok = ((Invoke-Uv "$($script:Code)\cloud_computer" @("sync", "--locked", "--no-dev")).Code -eq 0) -and
    (Test-Path "$($script:Code)\cloud_computer\.venv\Scripts\cloud-computer.exe") -and
    (Get-Chrome) -and
    ((Invoke-Atlas @("chrome", "set-up", "--port", [string]$script:ChromePort)).Code -eq 0) -and
    (Register-Task "chrome" $ChromeTaskDescription `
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
