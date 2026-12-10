# The user's profile (client.json, the Vault's key in keys.env) and the install's own settings.

$EsoteriaApps = @(
  "GOOGLE_DESKTOP_CLIENT_ID",
  "GOOGLE_DESKTOP_CLIENT_SECRET",
  "MS_DESKTOP_CLIENT_ID",
  "SLACK_DESKTOP_CLIENT_ID",
  "LINEAR_DESKTOP_CLIENT_ID",
  "ATLAS_GITHUB_DESKTOP_CLIENT_ID"
)

# Prints yes when the profile's database (its path the one argument) holds anything sealed with
# the Vault's key, no when it doesn't or doesn't exist yet: install.sh's VAULT_SEALED_CHECK.
$VaultSealedCheck = 'import sqlite3, sys; from pathlib import Path; from atlas.store import vault; db = Path(sys.argv[1]); print("yes" if db.exists() and vault.holds_sealed(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) else "no")'

# client.json's field $Name, or another client file's ($File), or nothing: self_hosted reads as
# true or false.
function Get-ClientField([string]$Name, [string]$File = $script:Client) {
  try { $value = (Get-Content -Raw -Encoding UTF8 $File | ConvertFrom-Json).$Name } catch { return "" }
  if ($null -eq $value) { return "" }
  if ($value -is [bool]) { return ([string]$value).ToLowerInvariant() }
  return [string]$value
}

# Whether client file $File names this PC's own engine: self-hosted, at a loopback address, as
# atlas connect and the desktop tell it (tests/this_computer_addresses.json). One at another
# address is the app's choice of Atlas on another computer. .NET reads 127.1, one number, hex or
# leading zeros as 127.0.0.1 where the others don't, so an IPv4 host counts only as it is written.
function Test-NamesThisEngine([string]$File) {
  if ((Get-ClientField "self_hosted" $File) -ne "true") { return $false }
  $address = Get-ClientField "server_url" $File
  try { $hostName = ([Uri]$address).DnsSafeHost } catch { return $false }
  $ip = $null
  if ($address -match '^[a-z][a-z0-9+.-]*://(?:[^@/?#]*@)?\[') {
    return [Net.IPAddress]::TryParse($hostName, [ref]$ip) -and [Net.IPAddress]::IsLoopback($ip)
  }
  if ($address -notmatch '^[a-z][a-z0-9+.-]*://(?:[^@/?#]*@)?([^:/?#]*)') { return $false }
  $written = $Matches[1]
  return $written -eq "localhost" -or ([Net.IPAddress]::TryParse($written, [ref]$ip) -and $ip.ToString() -eq $written -and [Net.IPAddress]::IsLoopback($ip))
}

# Points client file $File at this engine's $Address; its token and other fields stay.
function Set-ClientAddress([string]$File, [string]$Address) {
  try {
    $fields = Get-Content -Raw -Encoding UTF8 $File | ConvertFrom-Json
    $fields.server_url = $Address
    Write-Text "$File.install" ($fields | ConvertTo-Json -Depth 20)
    Move-Item -Force "$File.install" $File
  } catch { Fail 1 "couldn't point $File at $Address." }
}

# The profile: made self-hosted the first time; one that exists keeps its data and keys. While the
# app here uses Atlas on another computer, client.json is that one's and stays, and the app keeps
# this PC's own aside in client-here.json, which follows this engine instead. EngineClient names
# the file that holds this engine's token. The same rule as install.sh's.
# Restricts an ATLAS_HOME folder or secret file to the current user's SID and SYSTEM so profiles
# outside %USERPROFILE% don't inherit world-readable permissions.
function Seal-PrivatePath([string]$Path, [switch]$Directory) {
  if (-not (Test-Path -LiteralPath $Path)) { return }
  try {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
  } catch { return }
  if (-not $sid) { return }
  $grant = if ($Directory) { "*$($sid):(OI)(CI)F" } else { "*$($sid):F" }
  $system = if ($Directory) { "*S-1-5-18:(OI)(CI)F" } else { "*S-1-5-18:F" }
  Invoke-Program "icacls.exe" @($Path, "/inheritance:r", "/grant:r", $grant, "/grant:r", $system) | Out-Null
}

function Set-UpProfile {
  $home_ = $script:AtlasHome
  Say-Step profile "Setting up your Atlas profile in $home_"
  $existed = Test-Path -PathType Container -LiteralPath $home_
  New-Folder $home_
  if (-not ($script:Update -and $existed)) {
    Seal-PrivatePath $home_ -Directory
  }
  $address = "http://127.0.0.1:$($script:Port)"
  $client = $script:Client
  $clientHere = "$home_\client-here.json"
  $clientThere = Test-Path $client
  if ($clientThere -and (Test-NamesThisEngine $client)) {
    $script:EngineClient = $client
    Say-Note "Kept your profile: the app on this computer already connects to this engine."
    if ((Get-ClientField "server_url") -ne $address) {
      Set-ClientAddress $client $address
      Say-Note "The app now connects to $address."
    }
  } elseif ($clientThere -and (Get-ClientField "self_hosted") -eq "true" -and (Test-Path $clientHere)) {
    $script:EngineClient = $clientHere
    Set-ClientAddress $clientHere $address
    $script:AppOnAnother = $true
    Say-Note "Kept your profile. The app on this computer uses Atlas on another computer ($(Get-ClientField "server_url")); Settings $Arrow Where Atlas runs $Arrow Use this PC switches it to this one."
  } elseif ($clientThere -and ((Get-ClientField "self_hosted") -ne "true" -or (Test-Path "$home_\token.sha256"))) {
    Say-Note "Kept your profile. The app on this computer still connects to $(Get-ClientField "server_url")."
    $script:AppElsewhere = $true
  } elseif (Test-Path "$home_\token.sha256") {
    Say-Note "Kept your profile, which already has a token; the app needs client.json to connect."
    $script:AppElsewhere = $true
  } else {
    if ((Invoke-Atlas @("setup", "--address", $address)).Code -ne 0) { Fail 1 "couldn't set up the profile." }
    $script:EngineClient = $client
    Say-Note "Made a new profile; the app on this computer connects to $address."
  }
}

# The Vault's key, made once in the profile's key file (keys.env) and never replaced: what the
# Vault seals, and the sign-in files in credentials\, open only with it. The same rule as
# install.sh's, which makes none for a profile that lost its key (Assert-NothingSealed).
function New-VaultKey {
  $keys = "$($script:AtlasHome)\keys.env"
  $before = ""
  if (Test-Path $keys) { $before = [IO.File]::ReadAllText($keys) }
  if ($before -match '(?m)^ATLAS_VAULT_KEY=.') { return }
  Assert-NothingSealed $keys
  $bytes = New-Object byte[] 32
  (New-Object Security.Cryptography.RNGCryptoServiceProvider).GetBytes($bytes)
  $line = "ATLAS_VAULT_KEY=" + ([Convert]::ToBase64String($bytes) -replace '\+', '-' -replace '/', '_') + "`n"
  if ($before -and -not $before.EndsWith("`n")) { $line = "`n" + $line }
  try { [IO.File]::AppendAllText($keys, $line, $script:Utf8) }
  catch { Fail 1 "couldn't make your Vault's key in $keys." }
  Seal-PrivatePath $keys
  Say-Note "Made your Vault's key in $keys. Keep a copy: what your Vault holds opens only with it."
}

# The IDs of Esoteria's desktop apps carried by the signed app, kept in keys.env where the engine
# reads them. Each given name replaces its own line; every other line stays.
function Set-EsoteriaApps {
  $given = [ordered]@{}
  foreach ($name in $EsoteriaApps) {
    $value = [Environment]::GetEnvironmentVariable($name)
    if (-not $value) { continue }
    if ($value -cmatch '^[A-Za-z0-9._~-]+$') {
      $given[$name] = $value
    } else {
      Add-Content -Path $script:Log -Value "Left out $($name): a key file cannot hold it."
    }
  }
  if ($given.Count -eq 0) { return }
  $keys = "$($script:AtlasHome)\keys.env"
  $before = if (Test-Path $keys) { [IO.File]::ReadAllText($keys) } else { "" }
  $lines = New-Object System.Collections.Generic.List[string]
  $placed = @{}
  if ($before) {
    foreach ($raw in ($before -split "`r?`n")) {
      if ($raw -eq "" -and $lines.Count -gt 0) { continue }
      $idx = $raw.IndexOf("=")
      $name = if ($idx -ge 0) { $raw.Substring(0, $idx) } else { $raw }
      if ($given.Contains($name)) {
        if ($placed.ContainsKey($name)) { continue }
        $placed[$name] = $true
        $lines.Add("$name=$($given[$name])")
      } elseif ($raw -ne "") {
        $lines.Add($raw)
      }
    }
  }
  foreach ($name in $given.Keys) {
    if (-not $placed.ContainsKey($name)) {
      $lines.Add("$name=$($given[$name])")
    }
  }
  $after = ($lines -join "`n") + "`n"
  if ($after -ceq $before) { return }
  try {
    Write-Text "$keys.tmp" $after
    Move-Item -Force "$keys.tmp" $keys
    Seal-PrivatePath $keys
  } catch { Fail 1 "couldn't keep Esoteria's app IDs in $keys." }
  Add-Content -Path $script:Log -Value ("Kept " + ($given.Keys -join " ") + " in keys.env.")
}

# A profile whose credentials\ holds sealed sign-ins, or whose database holds what the Vault
# seals (a saved login, the user's own model key, a subscription's token, a secret), lost the key
# they were sealed with (restored on a new PC without it): a new key would open none of them.
function Assert-NothingSealed([string]$Keys) {
  $home_ = $script:AtlasHome
  $files = $null
  if (Test-Path -PathType Container "$home_\credentials") {
    $files = Select-String -Path "$home_\credentials\*.json" -SimpleMatch '"sealed"' -List -ErrorAction SilentlyContinue
  }
  if (-not $files) {
    $checked = Invoke-Program "$($script:Code)\.venv\Scripts\python.exe" @("-I", "-c", $VaultSealedCheck, "$home_\atlas.db") -Environment @{ PYTHONUTF8 = "1" }
    $said = if ($checked.Code -eq 0) { $checked.Out.Trim() } else { "" }
    if ($said -eq "no") { return }
    if ($said -ne "yes") { Fail 1 "couldn't read $home_\atlas.db to check what your Vault holds, so no new Vault key was made." }
  }
  Fail 1 "$home_ holds sign-ins or Vault items sealed with a Vault key this computer doesn't have, so no new key was made. Put your old key back: add the line ATLAS_VAULT_KEY=<your old key> to $Keys and run this again."
}

function Read-Settings {
  $script:SavedSource = ""; $script:SavedRef = ""; $script:SavedPort = ""
  $script:SavedBrowser = ""; $script:SavedChromePort = ""; $script:SavedListen = ""
  $script:SavedAtBoot = ""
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
      "listen" { $script:SavedListen = $value }
      "at_boot" { $script:SavedAtBoot = $value }
    }
  }
}

# Lines end in LF alone, as install.sh writes them and the app reads them.
# App-driven runs (-Machine) pin the app's commit with -Ref; keep SavedRef so manual runs follow main.
function Write-Settings {
  $keptRef = if ($script:Machine) { $script:SavedRef } else { $script:Ref }
  $text = "source=$($script:Source)`nref=$keptRef`nport=$($script:Port)`nbrowser=$($script:Browser)`nlisten=$($script:Listen)`n"
  if ($script:ChromePort) { $text += "chrome_port=$($script:ChromePort)`n" }
  if ($script:AtBoot -eq "yes") { $text += "at_boot=yes`n" }
  Write-Text "$($script:InstallDir)\settings" $text
}
