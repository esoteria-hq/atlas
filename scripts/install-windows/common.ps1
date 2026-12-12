# install.ps1's shared steps: what it says (its -Machine lines), how it runs a program, reads a
# local address and handles files, and the one way it fetches a pinned download.

function Stop-Install([int]$Code) {
  $script:EndCode = $Code
  throw "Atlas install ends with exit code $Code"
}

function Write-Line([string]$Line) {
  [Console]::Out.Write($Line + "`n")
  [Console]::Out.Flush()
}

function Add-Log([string]$Text) {
  if ($script:Log) { [IO.File]::AppendAllText($script:Log, $Text, $script:Utf8) }
}

function Say-Step([string]$Id, [string]$Words) {
  if ($script:Machine) { Write-Line "step`t$Id`t$Words" } else { Write-Host "==> $Words" }
  Add-Log "`n== $Words`n"
}

function Say-Note([string]$Words) {
  if ($script:Machine) { Write-Line "note`t$Words" } else { Write-Host "    $Words" }
}

function Say-Next([string]$Words) {
  if ($script:Machine) { Write-Line "next`t$Words" } else { Write-Host "  - $Words" }
}

function Fail([int]$Code, [string]$Words, [string]$Reason = "") {
  if ($script:Machine -and $Reason) {
    Write-Line "failed`t$Code`t$Words`t`t$Reason"
  } elseif ($script:Machine) {
    Write-Line "failed`t$Code`t$Words"
  } else {
    [Console]::Error.WriteLine("Atlas install: $Words")
    if ($script:Log -and (Test-Path $script:Log) -and (Get-Item $script:Log).Length -gt 0) {
      [Console]::Error.WriteLine("The last lines of $($script:Log):")
      Get-Content $script:Log -Tail 20 | ForEach-Object { [Console]::Error.WriteLine("    $_") }
    }
  }
  Stop-Install $Code
}

# One argument as a Windows program's command line parser reads it back.
function Format-Argument([string]$Argument) {
  if ($Argument -ne "" -and $Argument -notmatch '[\s"]') { return $Argument }
  return '"' + ($Argument -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
}

function Join-Arguments([string[]]$Arguments) {
  return (@($Arguments | ForEach-Object { Format-Argument $_ }) -join " ")
}

# Runs a program with no window and its input closed; what it says goes to install.log, but for
# a -Secret one's output, of which only its errors do. Returns its exit code and output, or exit
# code -1 when it ran past $Seconds (it and what it started are stopped). $Environment's names are
# set over this one's, or removed where $null.
function Invoke-Program {
  param([string]$Program, [string[]]$Arguments = @(), [hashtable]$Environment = @{},
    [string]$Directory = "", [int]$Seconds = 0, [switch]$Secret)
  $info = New-Object Diagnostics.ProcessStartInfo
  # A bare name is found on PATH, as a shell finds it; Windows itself would look in System32 first.
  if ($Program -notmatch '[\\/]') {
    $found = Get-Command $Program -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { $Program = $found.Source }
  }
  $info.FileName = $Program
  $info.Arguments = Join-Arguments $Arguments
  $info.UseShellExecute = $false
  $info.CreateNoWindow = $true
  $info.RedirectStandardInput = $true
  $info.RedirectStandardOutput = $true
  $info.RedirectStandardError = $true
  $info.StandardOutputEncoding = $script:Utf8
  $info.StandardErrorEncoding = $script:Utf8
  if ($Directory) { $info.WorkingDirectory = $Directory }
  foreach ($name in $Environment.Keys) {
    if ($null -eq $Environment[$name]) { $info.EnvironmentVariables.Remove($name) }
    else { $info.EnvironmentVariables[$name] = [string]$Environment[$name] }
  }
  Add-Log "> $(Split-Path -Leaf $Program) $($info.Arguments)`n"
  try {
    $process = [Diagnostics.Process]::Start($info)
  } catch {
    Add-Log "  couldn't start it: $($_.Exception.Message)`n"
    return @{ Code = -1; Out = ""; Err = "" }
  }
  $process.StandardInput.Close()
  $out = $process.StandardOutput.ReadToEndAsync()
  $err = $process.StandardError.ReadToEndAsync()
  $code = $null
  if ($Seconds -gt 0 -and -not $process.WaitForExit($Seconds * 1000)) {
    Invoke-Program "taskkill.exe" @("/T", "/F", "/PID", [string]$process.Id) | Out-Null
    $code = -1
  }
  $process.WaitForExit()
  if ($null -eq $code) { $code = $process.ExitCode }
  if ($Secret) { Add-Log $err.Result } else { Add-Log ($out.Result + $err.Result) }
  return @{ Code = $code; Out = $out.Result; Err = $err.Result }
}

function Save-Download([string]$Url, [string]$Path) {
  $requireHttps = $Url.StartsWith("https://", [StringComparison]::OrdinalIgnoreCase)
  for ($try = 1; $try -le 3; $try++) {
    try {
      $request = [Net.WebRequest]::Create($Url)
      $response = $request.GetResponse()
      try {
        if ($requireHttps -and $response.ResponseUri.Scheme -eq "http") {
          Add-Log "download of $Url refused: redirected to plain http ($($response.ResponseUri.AbsoluteUri))`n"
          return $false
        }
        $stream = $response.GetResponseStream()
        $out = [IO.File]::Create($Path)
        try { $stream.CopyTo($out) } finally { $out.Dispose(); $stream.Dispose() }
      } finally {
        $response.Dispose()
      }
      return $true
    } catch {
      Add-Log "download of $Url, try $($try): $($_.Exception.Message)`n"
    }
  }
  return $false
}

function Expand-Zip([string]$Zip, [string]$Folder) {
  try {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($Zip, $Folder)
    return $true
  } catch {
    Add-Log "couldn't unpack $($Zip): $($_.Exception.Message)`n"
    return $false
  }
}

# A file's SHA-256 by .NET itself. Get-FileHash is a script in Windows PowerShell's own module,
# which it can't find when PowerShell 7 started it (7 passes on its module paths), as it does on a
# PC whose terminal opens PowerShell 7.
function Get-Sha256([string]$Path) {
  $stream = [IO.File]::OpenRead($Path)
  try { $hash = [Security.Cryptography.SHA256]::Create().ComputeHash($stream) } finally { $stream.Dispose() }
  return -join ($hash | ForEach-Object { $_.ToString("x2") })
}

# The one way a pinned download is fetched: the zip at $Url, downloaded into a fresh $Scratch,
# kept only when its SHA-256 is $Sha256, and unpacked to $Scratch\unpacked. Returns nothing once
# it is unpacked, else what went wrong, for the caller to say with what it was getting.
function Get-PinnedZip([string]$Url, [string]$Sha256, [string]$Scratch) {
  Remove-Folder $Scratch
  New-Folder $Scratch
  $zip = "$Scratch\download.zip"
  if (-not (Save-Download $Url $zip)) { return "it didn't download from $Url" }
  if ((Get-Sha256 $zip) -ne $Sha256) {
    Remove-Folder $Scratch
    return "what $Url served isn't the one Atlas pins, so none of it was kept"
  }
  if (-not (Expand-Zip $zip "$Scratch\unpacked")) { return "it didn't unpack" }
  return ""
}

# The HTTP status 127.0.0.1's $Url answers, or 0 when nothing answers there.
function Get-Status([string]$Url, [string]$Token) {
  try {
    $request = [Net.WebRequest]::Create($Url)
    $request.Proxy = $null
    $request.Timeout = 5000
    if ($Token) { $request.Headers.Add("Authorization", "Bearer $Token") }
    $response = $request.GetResponse()
    $status = [int]$response.StatusCode
    $response.Close()
    return $status
  } catch {
    $problem = $_.Exception
    while ($problem -and -not ($problem -is [Net.WebException])) { $problem = $problem.InnerException }
    if ($problem -and $problem.Response) { return [int]$problem.Response.StatusCode }
    return 0
  }
}

function Write-Text([string]$Path, [string]$Text) {
  [IO.File]::WriteAllText($Path, $Text, $script:Utf8)
}

function New-Folder([string]$Path) {
  New-Item -ItemType Directory -Force -Path $Path | Out-Null
}

function Remove-Folder([string]$Path) {
  if (Test-Path -LiteralPath $Path) { Remove-Item -LiteralPath $Path -Recurse -Force }
}
