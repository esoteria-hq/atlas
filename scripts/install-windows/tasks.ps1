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

function Get-BootStartCommand {
  $file = Get-TaskFile "engine-boot"
  $runner = @("engine", $script:AtlasHome, $script:Code, (Get-EngineHost), [string]$script:Port, $script:ChromePort)
  $xml = Get-BootStartTaskXml "engine" "Atlas engine (at boot)" $script:AtlasHome $runner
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

# The address the engine listens on: every one of this PC's with -Listen, so other computers reach
# it, else this PC's own only.
function Get-EngineHost {
  if ($script:Listen) { return "0.0.0.0" }
  return "127.0.0.1"
}

function Start-Engine {
  Say-Step service "Starting the engine and keeping it running"
  $home_ = $script:AtlasHome
  $runner = @("--log", "$($script:InstallDir)\logs\engine.log", "--cwd", $home_, "--keys", "$home_\keys.env",
    "--atlas-home", $home_, "--path", (Get-GitFolder), "--", $script:Atlas, "serve", "--host", (Get-EngineHost), "--port", [string]$script:Port)
  if (-not (Register-Task "engine" "Atlas's engine, started when you sign in and kept running (scripts/install.ps1)" $home_ $runner)) {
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
  for ($try = 0; $try -lt 120; $try++) {
    $status = Get-Status "http://127.0.0.1:$($script:Port)/health" $token
    if ($token -and $status -eq 401 -and -not (Test-Path (Join-Path $script:AtlasHome "token.sha256"))) {
      Say-Note "The app on this computer is signed out of this Atlas. To sign it back in, run in PowerShell: `$env:ATLAS_HOME=$(Get-Quoted $script:AtlasHome); & $(Get-Quoted $script:Atlas) setup --address http://127.0.0.1:$($script:Port)"
      return
    }
    if (($token -and $status -eq 200) -or (-not $token -and $status -ne 0)) { return }
    Start-Sleep 1
  }
  Add-ServiceLog "engine"
  Fail 8 "the engine started but didn't answer on 127.0.0.1:$($script:Port) within two minutes."
}
