# The Atlas desktop app on Windows: downloaded from its release feed for this PC's chip
# (x64 or arm64), checked against the feed's SHA-512 digest, and installed silently for this user.

$WindowsAppFeeds = "https://downloads.esoteria.ai/atlas/stable/win32"
$WindowsReleasesUrl = "https://github.com/esoteria-hq/atlas/releases"

function Get-Sha512Base64([string]$Path) {
  $stream = [IO.File]::OpenRead($Path)
  try { $hash = [Security.Cryptography.SHA512]::Create().ComputeHash($stream) } finally { $stream.Dispose() }
  return [Convert]::ToBase64String($hash)
}

function Find-WindowsApp {
  foreach ($place in @(
    "$env:LOCALAPPDATA\Programs\Atlas\Atlas.exe",
    "$env:LOCALAPPDATA\Programs\atlas-desktop\Atlas.exe"
  )) {
    if (Test-Path -LiteralPath $place) { return $place }
  }
  return ""
}

function Get-WindowsApp {
  $existing = Find-WindowsApp
  if ($existing) {
    $script:AppPlace = $existing
    return
  }
  if ($script:NoApp -or $script:AppOnAnother) { return }
  $feedBase = $env:ATLAS_WINDOWS_APP_FEED
  if ($feedBase -eq "none") { return }
  if (-not $feedBase) { $feedBase = $WindowsAppFeeds }
  $feedBase = $feedBase.TrimEnd("/")
  $chip = if ($script:OnArm) { "arm64" } else { "x64" }
  $feedUrl = "$feedBase/$chip"

  Say-Step app "Downloading the Atlas app"
  $scratch = "$($script:InstallDir)\tmp-app"
  Remove-Folder $scratch
  New-Folder $scratch
  try {
    $manifest = "$scratch\latest.yml"
    if (Save-Download "$feedUrl/latest.yml" $manifest) {
      $lines = Get-Content -LiteralPath $manifest -ErrorAction SilentlyContinue
      $name = ""
      $sum = ""
      foreach ($line in $lines) {
        if (-not $name -and $line -match '^path:\s*(.+?)\s*$') {
          $name = $Matches[1].Trim('"', "'")
        } elseif (-not $sum -and $line -match '^sha512:\s*(.+?)\s*$') {
          $sum = $Matches[1].Trim('"', "'")
        }
      }
      # Only a plain filename beside the feed, never a path elsewhere.
      if ($name -match '[/\\]' -or $name.StartsWith(".")) { $name = "" }
      if ($name -and $sum) {
        $installer = "$scratch\Atlas-setup.exe"
        if (Save-Download "$feedUrl/$name" $installer) {
          if ((Get-Sha512Base64 $installer) -cne $sum) {
            Remove-Folder $scratch
            Fail 1 "the Atlas app downloaded from $feedUrl/$name does not match its feed digest, so it was not installed. The engine is installed; try again later."
          }
          $ran = Invoke-Program $installer @("/S") -Seconds 300
          if ($ran.Code -eq 0) {
            $installed = Find-WindowsApp
            if ($installed) { $script:AppPlace = $installed }
          }
        }
      }
    }
  } finally {
    Remove-Folder $scratch
  }
  if (-not $script:AppPlace) {
    Say-Note "The app didn't download; get it from $WindowsReleasesUrl (or $feedUrl/Atlas-latest.exe)."
  }
}
