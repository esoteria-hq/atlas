# The two Scheduled Tasks of the user's own that keep the engine and Atlas's Chrome running, and
# starting the engine on its task.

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
# later run can read what it runs. Chrome runs from cloud_computer\.venv so engine-only updates
# never hold open handles on $code\.venv.
function Get-TaskXml([string]$Service, [string]$Words, [string]$Directory, [string[]]$Runner) {
  $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
  $runnerArguments = Join-Arguments (@("$($script:Code)\scripts\windows_service.py") + $Runner)
  $command = if ($Service -eq "chrome") { "$($script:Code)\cloud_computer\.venv\Scripts\pythonw.exe" } else { "$($script:Code)\.venv\Scripts\pythonw.exe" }
  $esc = { param($text) [Security.SecurityElement]::Escape($text) }
  return @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>$(& $esc $Words)</Description></RegistrationInfo>
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled><UserId>$(& $esc $user)</UserId></LogonTrigger>
    <TimeTrigger><StartBoundary>2026-01-01T00:00:00</StartBoundary><Enabled>true</Enabled><Repetition><Interval>PT1M</Interval></Repetition></TimeTrigger>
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
      <Command>$(& $esc $command)</Command>
      <Arguments>$(& $esc $runnerArguments)</Arguments>
      <WorkingDirectory>$(& $esc $Directory)</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"@
}

function Test-TaskXmlUnchanged([string]$Service, [string]$Words, [string]$Directory, [string[]]$Runner) {
  $file = Get-TaskFile $Service
  if (-not (Test-Task $Service) -or -not (Test-Path -LiteralPath $file)) { return $false }
  $xml = Get-TaskXml $Service $Words $Directory $Runner
  return ([IO.File]::ReadAllText($file, [Text.Encoding]::Unicode) -ceq $xml)
}

function Register-Task([string]$Service, [string]$Words, [string]$Directory, [string[]]$Runner) {
  $xml = Get-TaskXml $Service $Words $Directory $Runner
  $file = Get-TaskFile $Service
  $name = Get-TaskName $Service
  if ((Test-Task $Service) -and (Test-Path -LiteralPath $file) -and
      ([IO.File]::ReadAllText($file, [Text.Encoding]::Unicode) -ceq $xml)) {
    return ((Invoke-Program "schtasks" @("/Change", "/TN", $name, "/ENABLE")).Code -eq 0) -and
      ((Invoke-Program "schtasks" @("/Run", "/TN", $name)).Code -eq 0)
  }
  New-Folder (Split-Path $file)
  [IO.File]::WriteAllText($file, $xml, [Text.Encoding]::Unicode)
  return ((Invoke-Program "schtasks" @("/Create", "/F", "/TN", $name, "/XML", $file)).Code -eq 0) -and
    ((Invoke-Program "schtasks" @("/Run", "/TN", $name)).Code -eq 0)
}

function Get-BootStartTaskXml([string]$Service, [string]$Words, [string]$Directory, [string[]]$Runner) {
  $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
  $runnerArguments = Join-Arguments (@("$($script:Code)\scripts\windows_service.py") + $Runner)
  $esc = { param($text) [Security.SecurityElement]::Escape($text) }
  return @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>$(& $esc $Words)</Description></RegistrationInfo>
  <Triggers>
    <BootTrigger><Enabled>true</Enabled></BootTrigger>
    <LogonTrigger><Enabled>true</Enabled><UserId>$(& $esc $user)</UserId></LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author"><UserId>$(& $esc $user)</UserId><LogonType>S4U</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal>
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
}

function Get-EngineRunnerArgs {
  $home_ = $script:AtlasHome
  return @("--log", "$($script:InstallDir)\logs\engine.log", "--cwd", $home_, "--keys", "$home_\keys.env",
    "--atlas-home", $home_, "--path", (Get-GitFolder), "--", $script:Atlas, "serve", "--host", (Get-EngineHost), "--port", [string]$script:Port)
}

function Get-BootStartCommand {
  $file = Get-TaskFile "engine-boot"
  $xml = Get-BootStartTaskXml "engine" "Atlas engine (at boot)" $script:AtlasHome (Get-EngineRunnerArgs)
  New-Folder (Split-Path $file)
  [IO.File]::WriteAllText($file, $xml, [Text.Encoding]::Unicode)
  $name = Get-TaskName "engine"
  return "schtasks /Create /F /TN $(Get-Quoted $name) /XML $(Get-Quoted $file)"
}

function Get-BootStartRemoval {
  $file = Get-TaskFile "engine"
  $name = Get-TaskName "engine"
  return "schtasks /Create /F /TN $(Get-Quoted $name) /XML $(Get-Quoted $file)"
}

function Start-Task([string]$Service) {
  $name = Get-TaskName $Service
  Invoke-Program "schtasks" @("/Change", "/TN", $name, "/ENABLE") | Out-Null
  Invoke-Program "schtasks" @("/Run", "/TN", $name) | Out-Null
}

# Every program running from the install folder: the service runners, the engine, Atlas's
# Chrome's service and Chrome for Testing. Windows answers each path afresh, and with none once its
# program has ended, so each is read once: a program that ends meanwhile isn't one of these.
function Get-InstallProcesses {
  $prefix = $script:InstallDir.TrimEnd("\") + "\"
  return @(Get-Process | Where-Object { ([string]$_.Path).StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) })
}

function Get-EngineProcesses {
  $venvPrefix = "$($script:Code)\.venv\"
  $installPrefix = $script:InstallDir.TrimEnd("\") + "\"
  $chromePrefix = $installPrefix + "chrome\"
  $codePrefix = $script:Code.TrimEnd("\")
  return @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    if ($_.ProcessId -eq $PID) { return $false }
    $exe = [string]$_.ExecutablePath
    if (-not $exe) { return $false }
    if ($exe.StartsWith($venvPrefix, [StringComparison]::OrdinalIgnoreCase)) { return $true }
    if (-not $exe.StartsWith($installPrefix, [StringComparison]::OrdinalIgnoreCase)) { return $false }
    if ($exe.StartsWith($chromePrefix, [StringComparison]::OrdinalIgnoreCase)) { return $false }
    $cmd = [string]$_.CommandLine
    if (-not $cmd) { return $false }
    if ($cmd.IndexOf("cloud_computer", [StringComparison]::OrdinalIgnoreCase) -ge 0 -or
        $cmd.IndexOf("atlas-chrome", [StringComparison]::OrdinalIgnoreCase) -ge 0) {
      return $false
    }
    return ($cmd.IndexOf($codePrefix, [StringComparison]::OrdinalIgnoreCase) -ge 0) -or
      ($cmd.IndexOf("atlas", [StringComparison]::OrdinalIgnoreCase) -ge 0)
  })
}

# Disables and ends only the engine task, waiting for both $code\.venv\ shims and the real
# $InstallDir\python engine interpreter so Atlas's Chrome stays running during engine-only updates.
function Stop-EngineTask {
  if (Test-Task "engine") {
    $name = Get-TaskName "engine"
    Invoke-Program "schtasks" @("/Change", "/TN", $name, "/DISABLE") | Out-Null
    Invoke-Program "schtasks" @("/End", "/TN", $name) | Out-Null
    $script:Stopped += @("engine")
  }
  Wait-EngineStopped
}

function Wait-EngineStopped {
  for ($try = 0; $try -lt 200 -and (Get-EngineProcesses).Count -gt 0; $try++) { Start-Sleep -Milliseconds 150 }
  foreach ($process in Get-EngineProcesses) {
    Add-Log "stopping $($process.ExecutablePath) ($($process.ProcessId)), still running`n"
    Stop-Process -Id $process.ProcessId -Force -ErrorAction SilentlyContinue
  }
  for ($try = 0; $try -lt 67 -and (Get-EngineProcesses).Count -gt 0; $try++) { Start-Sleep -Milliseconds 150 }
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
  for ($try = 0; $try -lt 200 -and (Get-InstallProcesses).Count -gt 0; $try++) { Start-Sleep -Milliseconds 150 }
  foreach ($process in Get-InstallProcesses) {
    Add-Log "stopping $($process.Path) ($($process.Id)), still running`n"
    Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
  }
  for ($try = 0; $try -lt 67 -and (Get-InstallProcesses).Count -gt 0; $try++) { Start-Sleep -Milliseconds 150 }
}

# The address the engine listens on: every one of this PC's with -Listen, so other computers reach
# it, else this PC's own only.
function Get-EngineHost {
  if ($script:Listen) { return "0.0.0.0" }
  return "127.0.0.1"
}

function Start-Engine {
  param([switch]$Quiet)
  if (-not $Quiet) { Say-Step service "Starting the engine and keeping it running" }
  if (-not (Register-Task "engine" "Atlas's engine, started when you sign in and kept running (scripts/install.ps1)" $script:AtlasHome (Get-EngineRunnerArgs))) {
    if ($Quiet) { return }
    Fail 8 "Task Scheduler wouldn't start the engine ($(Get-TaskName "engine"))."
  }
}

function Add-ServiceLog([string]$Name) {
  $file = "$($script:InstallDir)\logs\$Name.log"
  if (Test-Path $file) { Add-Log ((Get-Content $file -Tail 30) -join "`n") }
}

function Wait-Engine {
  $token = ""
  if ($script:EngineClient) { $token = Get-ClientField "token" $script:EngineClient }
  for ($try = 0; $try -lt 800; $try++) {
    $status = Get-Status "http://127.0.0.1:$($script:Port)/health" $token
    if ($token -and $status -eq 401 -and -not (Test-Path (Join-Path $script:AtlasHome "token.sha256"))) {
      Say-Note "The app on this computer is signed out of this Atlas. To sign it back in, run in PowerShell: `$env:ATLAS_HOME=$(Get-Quoted $script:AtlasHome); & $(Get-Quoted $script:Atlas) setup --address http://127.0.0.1:$($script:Port)"
      return
    }
    if (($token -and $status -eq 200) -or (-not $token -and $status -ne 0)) { return }
    Start-Sleep -Milliseconds 150
  }
  Add-ServiceLog "engine"
  Fail 8 "the engine started but didn't answer on 127.0.0.1:$($script:Port) within two minutes."
}
