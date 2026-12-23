<#
.SYNOPSIS
Loads the synthetic world into a running staging stack (OPS-01). A dry run unless -Apply is given.

.DESCRIPTION
Runs `manage.py seed-world` (docs/WORLD_DATA.md) in the stack's tools container, which has no route to the internet.
seed-world sees the stack's database as "not on this machine", so it refuses to write unless the person running this
types both -AllowRemote and -Database accordai. This script never adds them by itself. Loading any database that other
people use needs the owner's yes first.

.EXAMPLE
deploy\seed.ps1 -EnvFile C:\private\accordai-staging.env -Size demo
.EXAMPLE
deploy\seed.ps1 -EnvFile C:\private\accordai-staging.env -Size demo -Apply -AllowRemote -Database accordai
#>
param(
    [string]$EnvFile,
    [ValidateSet('demo', 'uat', 'full')][string]$Size = 'demo',
    [string]$Company,
    [string]$Roster,
    [string]$UploadSet,
    [string]$Project = 'accordai-staging',
    [string]$Database,
    [switch]$Apply,
    [switch]$Reset,
    [switch]$AllowRemote
)
$ErrorActionPreference = 'Stop'
$compose = @('compose', '-p', $Project, '-f', (Join-Path $PSScriptRoot 'compose.yaml'))
if ($EnvFile) { $compose += @('--env-file', (Resolve-Path $EnvFile).Path) }
$run = @('run', '--rm', '--no-deps')
$seed = @('python', 'services/admin/manage.py', 'seed-world', '--size', $Size)
if ($Company) { $seed += @('--company', $Company) }
if ($Roster) {
    # A private file with the team's inboxes, outside the repository; mounted read-only.
    $run += @('--volume', "$((Resolve-Path $Roster).Path):/private/roster.json:ro")
    $seed += @('--roster', '/private/roster.json')
}
if ($UploadSet) {
    # The documents people upload by hand are written here. On Linux the folder must be writable by user 10001.
    New-Item -ItemType Directory -Force $UploadSet | Out-Null
    $run += @('--volume', "$((Resolve-Path $UploadSet).Path):/upload-set")
    $seed += @('--out', '/upload-set')
}
if ($Reset) { $seed += '--reset' }
if ($Apply) { $seed += '--apply' }
if ($AllowRemote) { $seed += '--allow-remote' }
if ($Database) { $seed += @('--database', $Database) }
& docker @compose @run tools @seed
exit $LASTEXITCODE
