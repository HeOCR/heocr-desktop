# On a fresh Windows machine that didn't build the app: install the .msi as a person would, start the installed app,
# show the publisher Windows shows, and uninstall. -Unsigned as in verify_windows.ps1.
param([Parameter(Mandatory)][string]$Msi, [switch]$Unsigned)
$ErrorActionPreference = 'Stop'
$Msi = (Resolve-Path -LiteralPath $Msi).Path

function Invoke-Msi([string]$Action) {
    $log = Join-Path ([IO.Path]::GetTempPath()) 'heocr-msi.log'
    $done = Start-Process "$env:SystemRoot\System32\msiexec.exe" -Wait -PassThru -ArgumentList "$Action `"$Msi`" /qn /norestart /l*v `"$log`""
    if ($done.ExitCode -ne 0) { Get-Content -Tail 40 -LiteralPath $log; throw "msiexec $Action returned $($done.ExitCode)" }
}

Invoke-Msi '/i'
$keys = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
$listed = @(Get-ItemProperty $keys -ErrorAction SilentlyContinue | Where-Object { $_.PSObject.Properties['DisplayName'] -and $_.DisplayName -eq 'HeOCR' })
if ($listed.Count -ne 1) { throw "Expected HeOCR once in Windows' list of apps, found $($listed.Count)" }
$roots = $env:ProgramFiles, (Join-Path $env:LOCALAPPDATA 'Programs') | Where-Object { Test-Path $_ }
$apps = @(Get-ChildItem $roots -Recurse -File -Filter 'HeOCR.exe' -ErrorAction SilentlyContinue | Where-Object { $_.Directory.Name -eq 'HeOCR' })
if ($apps.Count -ne 1) { throw "Expected one installed HeOCR.exe, found $($apps.Count)" }
$exe = $apps[0].FullName

$prompt = 'Unknown publisher'
if ($Unsigned) {
    foreach ($file in $Msi, $exe) {
        if ((Get-AuthenticodeSignature -LiteralPath $file).Status -ne 'NotSigned') { throw "Unexpected signature status on $file" }
    }
} else {
    $one = & "$PSScriptRoot/check_windows_signature.ps1" -File $Msi -Signer $env:WINDOWS_SIGNER
    $two = & "$PSScriptRoot/check_windows_signature.ps1" -File $exe -Signer $env:WINDOWS_SIGNER
    if ($one -ne $two) { throw 'The installer and the installed app have different certificates' }
    $prompt = (Get-AuthenticodeSignature -LiteralPath $exe).SignerCertificate.GetNameInfo('SimpleName', $false)
}
python "$PSScriptRoot/smoke_app.py" $exe
if ($LASTEXITCODE -ne 0) { throw 'The installed app failed its smoke test' }

Invoke-Msi '/x'
if (Test-Path -LiteralPath $exe) { throw 'Uninstalling left the app behind' }
$text = "Installed, started and uninstalled: $exe`nPublisher in the installation prompt (from the signature): $prompt`nPublisher in Windows' list of apps: $($listed[0].Publisher)"
Write-Output $text
if ($env:GITHUB_STEP_SUMMARY) { $text -replace "`n", "`n`n" | Add-Content $env:GITHUB_STEP_SUMMARY }
