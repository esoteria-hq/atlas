# The user's profile (client.json, the Vault's key in keys.env) and the install's own settings.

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
function Set-UpProfile {
  $home_ = $script:AtlasHome
  Say-Step profile "Setting up your Atlas profile in $home_"
  New-Folder $home_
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
# Vault seals opens only with it. The same rule as install.sh's.
function New-VaultKey {
  $keys = "$($script:AtlasHome)\keys.env"
  $before = ""
  if (Test-Path $keys) { $before = [IO.File]::ReadAllText($keys) }
  if ($before -match '(?m)^ATLAS_VAULT_KEY=.') { return }
  $bytes = New-Object byte[] 32
  (New-Object Security.Cryptography.RNGCryptoServiceProvider).GetBytes($bytes)
  $line = "ATLAS_VAULT_KEY=" + ([Convert]::ToBase64String($bytes) -replace '\+', '-' -replace '/', '_') + "`n"
  if ($before -and -not $before.EndsWith("`n")) { $line = "`n" + $line }
  try { [IO.File]::AppendAllText($keys, $line, $script:Utf8) }
  catch { Fail 1 "couldn't make your Vault's key in $keys." }
  Say-Note "Made your Vault's key in $keys. Keep a copy: what your Vault holds opens only with it."
}

function Read-Settings {
  $script:SavedSource = ""; $script:SavedRef = ""; $script:SavedPort = ""
  $script:SavedBrowser = ""; $script:SavedChromePort = ""; $script:SavedListen = ""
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
    }
  }
}

# Lines end in LF alone, as install.sh writes them and the app reads them.
function Write-Settings {
  $text = "source=$($script:Source)`nref=$($script:Ref)`nport=$($script:Port)`nbrowser=$($script:Browser)`nlisten=$($script:Listen)`n"
  if ($script:ChromePort) { $text += "chrome_port=$($script:ChromePort)`n" }
  Write-Text "$($script:InstallDir)\settings" $text
}
