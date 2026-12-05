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
# Linux only); 5 another install is running; 6 the code, or this installer's own steps, couldn't
# be fetched; 7 its packages couldn't be installed; 8 the engine didn't start or answer;
# 10 installed and running, but Atlas's Chrome didn't start.
#
# With -Machine, every line on stdout is tab-separated, its first field its kind:
#   step <id> <words> | note <words> | next <words> | done <engine address> |
#   failed <code> <words> [<a command that fixes it, for the user to run> [<reason>]]
#
# Its steps are in install-windows\ beside it, a file per topic. Run from a file (the app's copy
# in its resources, a checkout) it reads them there. Pasted (irm | iex) it has no folder: it looks
# up the commit main is on once and runs install.ps1 from that commit, which reads its steps and
# the code at it, while GitHub's copy of main's install.ps1 may be minutes older.
# ATLAS_INSTALL_PARTS names another folder or https:// address for the steps
# (docs/adr/2026-12-05-the-windows-installer-is-split-by-topic-and-a-pasted-one-fetches-its-steps.md).

$ErrorActionPreference = "Stop"

$atlasInstallFile = {}.File
$atlasInstallParts = @("common", "system", "code", "profile", "tasks", "chrome", "main")
$atlasInstallRepository = "https://github.com/esoteria-hq/atlas"
$atlasInstallFiles = "https://raw.githubusercontent.com/esoteria-hq/atlas"
$atlasInstallArgs = @($args)
# A pasted copy runs the copy it fetched at main's commit with -PastedAt <that commit> first (below):
# an argument, so nothing is read from the PowerShell a paste runs in, where an earlier paste's
# variables stay. A file reads its steps beside it and takes no -PastedAt.
$atlasInstallPinned = ""
if (-not $atlasInstallFile -and $atlasInstallArgs.Count -ge 2 -and "$($atlasInstallArgs[0])" -ceq "-PastedAt" -and
    "$($atlasInstallArgs[1])" -cmatch '^[0-9a-f]{40}\z') {
  $atlasInstallPinned = "$($atlasInstallArgs[1])"
  $atlasInstallArgs = @($atlasInstallArgs | Select-Object -Skip 2)
}
$atlasInstallMachine = @($atlasInstallArgs | Where-Object { "$_" -match '^--?machine$' }).Count -gt 0
$atlasInstallEnd = 6
$atlasInstallDoing = ""
$atlasInstallRun = $null
try {
  if ($env:ATLAS_INSTALL_PARTS) {
    $atlasInstallAt = $env:ATLAS_INSTALL_PARTS
    if ($atlasInstallAt -match '://' -and $atlasInstallAt -notmatch '^https://') {
      $atlasInstallDoing = "won't read its own steps from $atlasInstallAt"
      throw "ATLAS_INSTALL_PARTS takes an https:// address or a folder"
    }
  } elseif ($atlasInstallFile) {
    $atlasInstallAt = Join-Path (Split-Path $atlasInstallFile) "install-windows"
  } elseif ($atlasInstallPinned) {
    $atlasInstallAt = "$atlasInstallFiles/$atlasInstallPinned/scripts/install-windows"
  } else {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $atlasInstallAt = "$atlasInstallRepository.git/info/refs?service=git-upload-pack"
    $atlasInstallDoing = "couldn't find the commit Atlas's main branch is on at $atlasInstallAt"
    $atlasInstallRefs = (New-Object Net.WebClient).DownloadString($atlasInstallAt)
    # Case counts: a branch named MAIN is another branch, and GitHub lists it before main. The first
    # ref's name ends in a NUL, before what GitHub can do; any other's in a newline.
    if ($atlasInstallRefs -cnotmatch '([0-9a-f]{40}) refs/heads/main[\x00\n]') { throw "GitHub's reply doesn't name it" }
    $atlasInstallCommit = $Matches[1]
    $atlasInstallAt = "$atlasInstallFiles/$atlasInstallCommit/scripts/install.ps1"
    $atlasInstallDoing = "couldn't fetch install.ps1 from $atlasInstallAt"
    $atlasInstallRun = [scriptblock]::Create((New-Object Net.WebClient).DownloadString($atlasInstallAt))
  }
  if (-not $atlasInstallRun) {
    # Each part is dot-sourced here, at the top, so what it defines is this script's own.
    foreach ($atlasInstallPart in $atlasInstallParts) {
      $atlasInstallDoing = "couldn't read its own steps from $atlasInstallAt ($atlasInstallPart.ps1)"
      if ($atlasInstallAt -match '://') {
        . ([scriptblock]::Create((New-Object Net.WebClient).DownloadString("$atlasInstallAt/$atlasInstallPart.ps1")))
      } else {
        . (Join-Path $atlasInstallAt "$atlasInstallPart.ps1")
      }
    }
  }
  $atlasInstallEnd = $null
} catch {
  $atlasInstallWhy = $_.Exception
  while ($atlasInstallWhy.InnerException) { $atlasInstallWhy = $atlasInstallWhy.InnerException }
  $atlasInstallSays = "$($atlasInstallDoing): $($atlasInstallWhy.Message.TrimEnd('.'))."
  if ($atlasInstallMachine) { [Console]::Out.Write("failed`t6`t$atlasInstallSays`n") }
  else { [Console]::Error.WriteLine("Atlas install: $atlasInstallSays") }
}

if ($atlasInstallRun) {
  # The copy at main's commit runs as a block of its own, which says its code in LASTEXITCODE.
  & $atlasInstallRun "-PastedAt" $atlasInstallCommit @atlasInstallArgs
} else {
  # Run from a file, it exits with its code; pasted through iex into a PowerShell, it leaves that
  # PowerShell open and says its code in LASTEXITCODE.
  if ($null -eq $atlasInstallEnd) { $atlasInstallEnd = Invoke-Main $atlasInstallArgs $atlasInstallPinned }
  if ($atlasInstallFile) { exit $atlasInstallEnd }
  $global:LASTEXITCODE = $atlasInstallEnd
}
