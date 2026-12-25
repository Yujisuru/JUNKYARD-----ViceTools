# Unpacks a zip the way Windows' own "Extract all" does, and compares every file with the zip. For the checks on GitHub:
#   powershell -File tools\windows\like_explorer.ps1 <zip> <folder>
# 0.21.1 and 0.21.2 were packed with an encoder that Explorer doesn't read right: it left python312.dll out without a word.
param([string]$zip, [string]$to)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = (Resolve-Path $zip).Path
New-Item -ItemType Directory -Force $to | Out-Null
$to = (Resolve-Path $to).Path
$shell = New-Object -ComObject Shell.Application
$shell.NameSpace($to).CopyHere($shell.NameSpace($zip).Items(), 0x614)
$bad = @(); $n = 0; $sha = [Security.Cryptography.SHA256]::Create()
$z = [IO.Compression.ZipFile]::OpenRead($zip)
foreach ($e in $z.Entries) {
  if ($e.FullName.EndsWith("/")) { continue }
  $n++
  $f = Join-Path $to ($e.FullName -replace "/", "\")
  for ($i = 0; $i -lt 20 -and !(Test-Path -LiteralPath $f); $i++) { if ($bad.Count) { break }; Start-Sleep 1 }  # Explorer goes on in the background
  if (!(Test-Path -LiteralPath $f)) { $bad += "missing: " + $e.FullName; continue }
  $a = $e.Open(); $want = [BitConverter]::ToString($sha.ComputeHash($a)); $a.Dispose()
  $b = [IO.File]::OpenRead($f); $have = [BitConverter]::ToString($sha.ComputeHash($b)); $b.Dispose()
  if ($want -ne $have) { $bad += "differs: " + $e.FullName }
}
$z.Dispose()
"$n files in the zip, $($bad.Count) not whole after Explorer unpacked it"
$bad | Select-Object -First 20
if ($bad.Count -or !$n) { exit 1 }
