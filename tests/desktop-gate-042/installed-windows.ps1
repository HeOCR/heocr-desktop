$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$gate = Join-Path $env:GITHUB_WORKSPACE 'tests/desktop-gate-042'
$results = Join-Path $env:GITHUB_WORKSPACE 'gate-results'
New-Item -ItemType Directory -Force $results | Out-Null
$oldMsi = Join-Path $env:RUNNER_TEMP 'heocr-041.msi'
$download = 'https://github.com/HeOCR/heocr-desktop/releases/download/v0.4.1/HeOCR-0.4.1-windows-x64.msi'
Invoke-WebRequest $download -OutFile $oldMsi
if ((Get-FileHash $oldMsi).Hash.ToLowerInvariant() -ne '0b58cc308bf757e14cd674c4191607a83a7f3275b8cdd3082cfcfa55f7f5afd3') { throw '0.4.1 artifact hash mismatch' }
$newMsi = (Get-ChildItem candidate-msi -Filter *.msi -File).FullName
if (@($newMsi).Count -ne 1) { throw 'Expected a single candidate MSI' }
$state = [ordered]@{baselineHash=(Get-FileHash $oldMsi).Hash; candidateHash=(Get-FileHash $newMsi).Hash; phases=[ordered]@{}; problems=@()}
$stateFile = Join-Path $results 'install-and-startup.json'
function Save-State { $state | ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 $stateFile }
function MSI-Property($File, $Key) {
    $installer = New-Object -ComObject WindowsInstaller.Installer
    $db = $installer.GetType().InvokeMember('OpenDatabase','InvokeMethod',$null,$installer,@($File,0))
    $query = 'SELECT `Value` FROM `Property` WHERE `Property` = ''' + $Key + ''''
    $view = $db.GetType().InvokeMember('OpenView','InvokeMethod',$null,$db,@($query))
    $null = $view.GetType().InvokeMember('Execute','InvokeMethod',$null,$view,$null)
    $record = $view.GetType().InvokeMember('Fetch','InvokeMethod',$null,$view,$null)
    return $record.GetType().InvokeMember('StringData','GetProperty',$null,$record,1)
}
function Run-MSI($Operation, $InputFile, $Phase) {
    $log = Join-Path $results "$Phase.msi.log"
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $p = Start-Process msiexec.exe -ArgumentList "$Operation `"$InputFile`" /qn /norestart /l*v `"$log`"" -WindowStyle Hidden -Wait -PassThru
    $state.phases[$Phase] = @{exit=$p.ExitCode; seconds=$timer.Elapsed.TotalSeconds}
    Save-State
    return ($p.ExitCode -in @(0,3010))
}
function Get-App {
    $roots = @($env:ProgramFiles, (Join-Path $env:LOCALAPPDATA 'Programs'), (Join-Path $env:LOCALAPPDATA 'HeOCR'))
    foreach ($base in $roots) {
        if (Test-Path $base) {
            $matches = @(Get-ChildItem $base -Filter HeOCR.exe -File -Recurse -ErrorAction SilentlyContinue |
                Where-Object { Test-Path (Join-Path $_.DirectoryName 'app_packages') })
            if ($matches.Count -gt 0) { return $matches[0].FullName }
        }
    }
    return $null
}
function Hidden-Launch($Exe, $Mode, $Output, $TimeoutSeconds) {
    Remove-Item Env:HEOCR_DESKTOP_SMOKE, Env:HEOCR_DESKTOP_WINDOW_CHECK -ErrorAction SilentlyContinue
    Set-Item "Env:$Mode" $Output
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $p = Start-Process $Exe -WindowStyle Hidden -PassThru
    $peak = 0
    while (-not $p.HasExited) {
        $p.Refresh()
        if (-not $p.HasExited) { $peak = [Math]::Max($peak, $p.PeakWorkingSet64) }
        if ($timer.Elapsed.TotalSeconds -gt $TimeoutSeconds) { Stop-Process -Id $p.Id -Force; throw 'Hidden app timed out' }
        Start-Sleep -Milliseconds 50
    }
    Remove-Item "Env:$Mode"
    return @{exit=$p.ExitCode; seconds=$timer.Elapsed.TotalSeconds; peak_working_set_bytes=$peak}
}
$oldCode = MSI-Property $oldMsi 'ProductCode'
$newCode = MSI-Property $newMsi 'ProductCode'
$state.baselineVersion = MSI-Property $oldMsi 'ProductVersion'
$state.candidateVersion = MSI-Property $newMsi 'ProductVersion'
$state.baselineUpgradeCode = MSI-Property $oldMsi 'UpgradeCode'
$state.candidateUpgradeCode = MSI-Property $newMsi 'UpgradeCode'
$state.productCodes = @($oldCode, $newCode)
$state.sameUpgradeCode = $state.baselineUpgradeCode -eq $state.candidateUpgradeCode
if (-not $state.sameUpgradeCode) { $state.problems += 'Different MSI UpgradeCodes' }
if ($state.baselineVersion -ne '0.4.1' -or $state.candidateVersion -ne '0.4.2') { throw 'Wrong MSI ProductVersion' }
$env:HEOCR_DESKTOP_LANG = 'en'
$env:HEOCR_SMOKE_MODEL = 'heb'
$env:OMP_NUM_THREADS = '1'
$env:OMP_THREAD_LIMIT = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUTF8 = '1'
$env:APPDATA = Join-Path $env:RUNNER_TEMP 'heocr-gate-settings'
try {
    if (-not (Run-MSI '/i' $oldMsi 'install-041')) { throw '0.4.1 MSI install failed' }
    $oldExe = Get-App
    if (-not $oldExe) { throw '0.4.1 executable missing after install' }
    $oldSettings = Join-Path $env:APPDATA 'HeOCR/settings.json'
    New-Item -ItemType Directory -Force (Split-Path $oldSettings) | Out-Null
    '{"language":"he"}' | Set-Content -Encoding utf8 -NoNewline $oldSettings
    $state.phases['startup-041'] = Hidden-Launch $oldExe 'HEOCR_DESKTOP_WINDOW_CHECK' (Join-Path $results 'window-041.json') 180
    if ($state.phases['startup-041'].exit -ne 0) { $state.problems += '0.4.1 hidden startup' }
    python "$gate/probe.py" --app (Split-Path $oldExe) --baseline --output "$results/probe-041.json"
    if ($LASTEXITCODE -ne 0) { $state.problems += '0.4.1 app API benchmark' }
    if (-not (Run-MSI '/i' $newMsi 'upgrade-042')) {
        $state.problems += 'Upgrade directly over 0.4.1 failed'
        $null = Run-MSI '/x' $oldCode 'remove-041-after-upgrade-failure'
        if (-not (Run-MSI '/i' $newMsi 'clean-install-042')) { throw '0.4.2 clean install also failed' }
    }
    $newExe = Get-App
    if (-not $newExe) { throw '0.4.2 executable missing after install' }
    $state.sameExecutablePath = $oldExe -eq $newExe
    $state.olderUninstallEntryPresent = @("HKCU:/Software/Microsoft/Windows/CurrentVersion/Uninstall/$oldCode", "HKLM:/Software/Microsoft/Windows/CurrentVersion/Uninstall/$oldCode", "HKLM:/Software/WOW6432Node/Microsoft/Windows/CurrentVersion/Uninstall/$oldCode") | Where-Object { Test-Path $_ } | Measure-Object | Select-Object -ExpandProperty Count
    if (-not $state.sameExecutablePath -or ($oldCode -ne $newCode -and $state.olderUninstallEntryPresent -ne 0)) { $state.problems += 'MSI did not replace the earlier install in place' }
    $state.settingsPreserved = (Get-Content $oldSettings -Raw | ConvertFrom-Json).language -eq 'he'
    if (-not $state.settingsPreserved) { $state.problems += 'Upgrade lost settings' }
    $state.phases['startup-042'] = Hidden-Launch $newExe 'HEOCR_DESKTOP_WINDOW_CHECK' (Join-Path $results 'window-042.json') 180
    if ($state.phases['startup-042'].exit -ne 0) { $state.problems += '0.4.2 hidden startup' }
    Copy-Item -Recurse "$env:GITHUB_WORKSPACE/desktop-source/tests/fixtures" "$results/smoke-input"
    $state.phases['packaged-smoke-042'] = Hidden-Launch $newExe 'HEOCR_DESKTOP_SMOKE' (Join-Path $results 'smoke-input') 900
    if ($state.phases['packaged-smoke-042'].exit -ne 0) { $state.problems += '0.4.2 packaged smoke' }
    python "$gate/probe.py" --app (Split-Path $newExe) --pins "$env:GITHUB_WORKSPACE/desktop-source/tesseract/pins.json" --cli-source "$env:GITHUB_WORKSPACE/cli-source/src" --output "$results/probe-042.json"
    if ($LASTEXITCODE -ne 0) { $state.problems += '0.4.2 app API, format or CLI parity probe' }
} finally {
    if (-not (Run-MSI '/x' $newCode 'uninstall-042')) { $state.problems += '0.4.2 uninstall returned an error' }
    $state.uninstallExecutableAbsent = -not [bool](Get-App)
    if (-not $state.uninstallExecutableAbsent) { $state.problems += 'An installed HeOCR executable remains after uninstall' }
    Save-State
}
if ($state.problems.Count) { $state.problems | ForEach-Object { Write-Host $_ }; exit 1 }
