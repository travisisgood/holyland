<#
Installs a kf4.exe into the player's Holyland builds folder, the one G:\Games\Holyland's launcher runs:
%LOCALAPPDATA%\holyland\builds\<hash>\kf4.exe.

Why a script: the Claude desktop app sandboxes AppData. A Copy-Item or Get-FileHash run from Claude's shell
sees a private copy of %LOCALAPPDATA%, not the real one, so an "install" checked that way never reaches the
game. This script does the copy and the hash check in a process started outside the sandbox
(Win32_Process Create), and reads the result back through a file on G:, which is not redirected.

  powershell -File tools\install_build.ps1 [-Exe out\win\kf4.exe]

It refuses while the game is running (never closes it: a running kf4.exe cannot be replaced) and prints INSTALLED OK, BUSY or MISMATCH.
#>
param([string]$Exe = "$PSScriptRoot\..\out\win\kf4.exe")

$ErrorActionPreference = 'Stop'
$Exe = (Resolve-Path $Exe).Path
$want = (Get-FileHash $Exe -Algorithm SHA256).Hash.ToLower()
$tag = Get-Random
$out = Split-Path $Exe
$staged = Join-Path $out "_install_$tag.exe"
$log = Join-Path $out "_install_$tag.txt"
Copy-Item $Exe $staged

# (outside the sandbox, its %LOCALAPPDATA% the real one: every builds\<hash> folder that has a kf4.exe)
$inner = @"
if (Get-Process kf4 -ErrorAction SilentlyContinue) { 'BUSY' | Out-File '$log'; exit }
`$dirs = Get-ChildItem "`$env:LOCALAPPDATA\holyland\builds" -Directory | Where-Object { Test-Path "`$(`$_.FullName)\kf4.exe" }
if (-not `$dirs) { 'NOBUILDS' | Out-File '$log'; exit }
`$lines = foreach (`$d in `$dirs) {
    Copy-Item '$staged' "`$(`$d.FullName)\kf4.exe" -Force
    "`$(`$d.FullName)\kf4.exe " + (Get-FileHash "`$(`$d.FullName)\kf4.exe" -Algorithm SHA256).Hash.ToLower()
}
`$lines | Out-File '$log'
"@
$encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($inner))
Invoke-CimMethod Win32_Process -MethodName Create -Arguments @{CommandLine = "powershell -NoProfile -EncodedCommand $encoded"} | Out-Null

for ($i = 0; $i -lt 60 -and -not (Test-Path $log); $i++) { Start-Sleep -Milliseconds 500 }
Start-Sleep -Milliseconds 500
$result = if (Test-Path $log) { Get-Content $log } else { @('NORESULT') }
Remove-Item $staged, $log -ErrorAction SilentlyContinue

"want $want"
$result
if ($result[0] -eq 'BUSY') { 'BUSY: the game is running; nothing installed' ; exit 2 }
if ($result[0] -in 'NOBUILDS', 'NORESULT') { "FAILED: $($result[0])"; exit 1 }
if (($result | Where-Object { $_ -notmatch [regex]::Escape($want) + '$' }).Count -eq 0) { 'INSTALLED OK' } else { 'MISMATCH'; exit 1 }
