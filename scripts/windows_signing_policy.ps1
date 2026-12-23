# Choose the Windows signing policy for a release build, from one repository variable.
# WINDOWS_SIGNER is the name on our certificate. Not set: the build ships unsigned (manual install).
# Set: the build is signed by exactly that name, or it fails. It never falls back to unsigned.
$ErrorActionPreference = 'Stop'
$mode = if ([string]::IsNullOrWhiteSpace($env:WINDOWS_SIGNER)) { 'unsigned-manual' } else { 'authenticode' }
if ($env:GITHUB_OUTPUT) { "mode=$mode" | Add-Content -LiteralPath $env:GITHUB_OUTPUT -Encoding utf8 }
Write-Output "Windows signing: $mode"
