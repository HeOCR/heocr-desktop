# Choose the Windows signing policy for a release build. Windows ships unsigned (manual install)
# while SignPath is not configured at all. Any SignPath setting means all of it must be present,
# and the build is then signed or fails. A partial configuration fails loudly; it never falls back.
$ErrorActionPreference = 'Stop'
$vars = @($env:SIGNPATH_ORGANIZATION_ID, $env:SIGNPATH_PROJECT_SLUG, $env:SIGNPATH_SIGNING_POLICY_SLUG)
$set = @($vars | Where-Object { $_ }).Count
$token = $env:SIGNPATH_TOKEN_SET -eq 'true'
if ($set -eq 0 -and -not $token) { $mode = 'unsigned-manual' }
elseif ($set -eq 3 -and $token) { $mode = 'authenticode' }
else {
    $state = if ($token) { 'set' } else { 'missing' }
    throw "SignPath is partly configured ($set of 3 variables, API token $state). Complete it or remove it."
}
if ($env:GITHUB_OUTPUT) { "mode=$mode" | Add-Content -LiteralPath $env:GITHUB_OUTPUT -Encoding utf8 }
Write-Output "Windows signing: $mode"
