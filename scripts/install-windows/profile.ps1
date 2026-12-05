# The user's profile (client.json, the Vault's key in keys.env) and the install's own settings.

# client.json's field $Name, or nothing: self_hosted reads as true or false.
function Get-ClientField([string]$Name) {
  try { $value = (Get-Content -Raw -Encoding UTF8 $script:Client | ConvertFrom-Json).$Name } catch { return "" }
  if ($null -eq $value) { return "" }
  if ($value -is [bool]) { return ([string]$value).ToLowerInvariant() }
  return [string]$value
}

# The profile: made self-hosted the first time; one that exists keeps its data and keys.
function Set-UpProfile {
  $home_ = $script:AtlasHome
  Say-Step profile "Setting up your Atlas profile in $home_"
  New-Folder $home_
  $address = "http://127.0.0.1:$($script:Port)"
  if (Test-Path $script:Client) {
    if ((Get-ClientField "self_hosted") -eq "true") {
      Say-Note "Kept your profile: the app on this computer already connects to this engine."
      if ((Get-ClientField "server_url") -ne $address) {
        try {
          $fields = Get-Content -Raw -Encoding UTF8 $script:Client | ConvertFrom-Json
          $fields.server_url = $address
          Write-Text "$($script:Client).install" ($fields | ConvertTo-Json -Depth 20)
          Move-Item -Force "$($script:Client).install" $script:Client
        } catch { Fail 1 "couldn't point $($script:Client) at $address." }
        Say-Note "The app now connects to $address."
      }
    } else {
      Say-Note "Kept your profile. The app on this computer still connects to $(Get-ClientField "server_url")."
      $script:AppElsewhere = $true
    }
  } elseif (Test-Path "$home_\token.sha256") {
    Say-Note "Kept your profile, which already has a token; the app needs client.json to connect."
    $script:AppElsewhere = $true
  } else {
    if ((Invoke-Atlas @("setup", "--address", $address)).Code -ne 0) { Fail 1 "couldn't set up the profile." }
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
  $script:SavedBrowser = ""; $script:SavedChromePort = ""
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
    }
  }
}

# Lines end in LF alone, as install.sh writes them and the app reads them.
function Write-Settings {
  $text = "source=$($script:Source)`nref=$($script:Ref)`nport=$($script:Port)`nbrowser=$($script:Browser)`n"
  if ($script:ChromePort) { $text += "chrome_port=$($script:ChromePort)`n" }
  Write-Text "$($script:InstallDir)\settings" $text
}
