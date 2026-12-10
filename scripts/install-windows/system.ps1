# Whether install.ps1 can install on this computer, and its lock: one install at a time.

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

function Get-LockPid([string]$LockDir) {
  $pidFile = "$LockDir\pid"
  $value = Get-Content -LiteralPath $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $value) {
    Start-Sleep -Milliseconds 100
    $value = Get-Content -LiteralPath $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1
  }
  if ($value) {
    $trimmed = $value.Trim()
    if ($trimmed -match '^\d+$') { return [int]$trimmed }
  }
  return $null
}

function Write-LockPid([string]$LockDir) {
  $tmp = "$LockDir\pid.$PID"
  Write-Text $tmp "$PID"
  Move-Item -Force -LiteralPath $tmp -Destination "$LockDir\pid"
}

function Test-InstallLockActive {
  $installLock = "$($script:InstallDir)\.lock"
  if (-not (Test-Path -LiteralPath $installLock)) { return $false }
  $installer = Get-LockPid $installLock
  if ($null -eq $installer) { return $true }
  return $null -ne (Get-Process -Id $installer -ErrorAction SilentlyContinue)
}

function Stop-Prewarm {
  $prewarmLock = "$($script:InstallDir)\.prewarm.lock"
  if (Test-Path -LiteralPath $prewarmLock) {
    $prewarmPid = Get-LockPid $prewarmLock
    if ($null -ne $prewarmPid -and $prewarmPid -ne $PID -and (Get-Process -Id $prewarmPid -ErrorAction SilentlyContinue)) {
      Invoke-Program "taskkill.exe" @("/T", "/F", "/PID", [string]$prewarmPid) | Out-Null
      for ($try = 0; $try -lt 20 -and (Get-Process -Id $prewarmPid -ErrorAction SilentlyContinue); $try++) {
        Start-Sleep -Milliseconds 100
      }
    }
    Remove-Item -Path "$($script:InstallDir)\code\.git\index.lock" -Force -ErrorAction SilentlyContinue
    Remove-Item -Path "$($script:InstallDir)\code\.git\*.lock" -Force -ErrorAction SilentlyContinue
    try { Remove-Folder $prewarmLock } catch { Add-Log "couldn't remove $($prewarmLock): $($_.Exception.Message)`n" }
  }
  try { Remove-Folder "$($script:InstallDir)\.prewarm" } catch { Add-Log "couldn't remove .prewarm: $($_.Exception.Message)`n" }
}

function Take-Lock {
  $lock = "$($script:InstallDir)\.lock"
  try {
    New-Item -ItemType Directory -Path $lock -ErrorAction Stop | Out-Null
  } catch {
    $other = Get-LockPid $lock
    if ($null -ne $other -and (Get-Process -Id $other -ErrorAction SilentlyContinue)) {
      Fail 5 "another Atlas install is running (process $other); try again when it ends."
    }
    Remove-Folder $lock
    try { New-Item -ItemType Directory -Path $lock -ErrorAction Stop | Out-Null }
    catch { Fail 1 "couldn't lock $($script:InstallDir)." }
  }
  $script:LockDir = $lock
  Write-LockPid $lock
  Stop-Prewarm
}

function Release-Lock {
  if ($script:LockDir) {
    Remove-Folder $script:LockDir
    $script:LockDir = $null
  }
}

function Take-PrewarmLock {
  if (Test-InstallLockActive) { return $false }
  $lock = "$($script:InstallDir)\.prewarm.lock"
  try {
    New-Item -ItemType Directory -Path $lock -ErrorAction Stop | Out-Null
  } catch {
    $other = Get-LockPid $lock
    if ($null -ne $other -and (Get-Process -Id $other -ErrorAction SilentlyContinue)) { return $false }
    try { Remove-Folder $lock } catch { return $false }
    try { New-Item -ItemType Directory -Path $lock -ErrorAction Stop | Out-Null }
    catch { return $false }
  }
  $script:PrewarmLockDir = $lock
  Write-LockPid $lock
  if (Test-InstallLockActive) {
    Release-PrewarmLock
    return $false
  }
  return $true
}

function Release-PrewarmLock {
  if ($script:PrewarmLockDir) {
    try { Remove-Folder $script:PrewarmLockDir } catch { Add-Log "couldn't remove $($script:PrewarmLockDir): $($_.Exception.Message)`n" }
    $script:PrewarmLockDir = $null
  }
}
