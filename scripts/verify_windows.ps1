# Run on a clean Windows release runner. Only 0.4.16 may use the manual unsigned path.
param([Parameter(Mandatory)][string]$Version, [switch]$Unsigned0416)
$ErrorActionPreference = 'Stop'

if ($Unsigned0416 -and $Version -cne '0.4.16') { throw 'Unsigned release is limited to 0.4.16' }
$folder = if ($Unsigned0416) { 'dist' } else { 'dist/signed' }
$policy = if ($Unsigned0416) { 'unsigned-manual' } else { 'authenticode' }

function Get-ValidSigner([string]$File) {
    $sig = Get-AuthenticodeSignature -LiteralPath $File
    if ($Unsigned0416) {
        if ($sig.Status -ne 'NotSigned') { throw "Unexpected signature status on $File" }
        return $null
    }
    if ($sig.Status -ne 'Valid' -or !$sig.SignerCertificate.Thumbprint) {
        throw "Missing or invalid Authenticode signature on $File"
    }
    return $sig.SignerCertificate.Thumbprint
}

$files = @(Get-ChildItem -LiteralPath $folder -File -Filter '*.msi')
if ($files.Count -ne 1) { throw 'Expected one MSI' }
$msi = $files[0].FullName
$signer = Get-ValidSigner $msi
$installer = New-Object -ComObject WindowsInstaller.Installer
$db = $installer.OpenDatabase($msi, 0)
$query = $db.OpenView("SELECT ``Value`` FROM ``Property`` WHERE ``Property``='ProductVersion'")
$query.Execute()
$v = [version]$Version
$expected = '{0}.{1}.{2}' -f $v.Major, $v.Minor, ($v.Build * 100 + [Math]::Max(0, $v.Revision))
if ($query.Fetch().StringData(1) -ne $expected) { throw 'Unexpected MSI product version' }

# Extract the payload before running the app. A valid outer signature alone is insufficient.
$root = (New-Item -ItemType Directory -Path build/verified-payload).FullName
$process = Start-Process -FilePath "$env:SystemRoot\System32\msiexec.exe" -Wait -PassThru `
    -ArgumentList "/a `"$msi`" /qn /norestart TARGETDIR=`"$root`""
if ($process.ExitCode -ne 0) { throw "MSI extraction failed with $($process.ExitCode)" }
# Briefcase also bundles the Python CLI as app_packages/bin/heocr.exe.
# Select the desktop entry point in INSTALLFOLDER and reject ambiguous layouts.
$apps = @(Get-ChildItem -LiteralPath $root -Recurse -File -Filter 'HeOCR.exe' |
    Where-Object { $_.Directory.Name -ieq 'HeOCR' })
if ($apps.Count -ne 1) { throw 'Expected one desktop launcher in the MSI' }
$exe = $apps[0].FullName
if ((Get-ValidSigner $exe) -ne $signer) { throw 'EXE and MSI signer mismatch' }
python scripts/smoke_app.py $exe
if ($LASTEXITCODE -ne 0) { throw 'App smoke test failed' }

New-Item -ItemType Directory -Path release | Out-Null
$name = "HeOCR-$Version-windows-x64.msi"
Copy-Item -LiteralPath $msi -Destination "release/$name"
$hash = (Get-FileHash -LiteralPath $msi -Algorithm SHA256).Hash.ToLowerInvariant()
if ((Get-FileHash -LiteralPath "release/$name").Hash -ne $hash) { throw 'MSI changed' }
"$hash  $name" | Set-Content release/SHA256SUMS-windows.txt -Encoding ascii
@{
    commit = $env:GITHUB_SHA
    run = $env:GITHUB_RUN_ID
    version = $Version
    msiSha256 = $hash
    exeSha256 = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToLowerInvariant()
    windowsSigning = $policy
    signerThumbprint = $signer
} | ConvertTo-Json | Set-Content windows-verification.json -Encoding utf8
Get-Content windows-verification.json
