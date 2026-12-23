<#
.SYNOPSIS
Builds the image, starts a throwaway staging stack, runs one OCR smoke test, and reports memory and time (OPS-01).

.DESCRIPTION
The stack has its own project name, random secrets that live only in this process, its own volumes and its own port, so
it never touches a real staging stack. Its containers, networks and volumes are removed at the end, by project name;
the image stays, for the next run. Windows PowerShell 5.1 or PowerShell 7, on Windows or Linux.

.EXAMPLE
deploy\build-smoke.ps1 -ApiMemory 512m -ApiCpus 0.5     # the Render profile
.EXAMPLE
deploy\build-smoke.ps1 -SkipBuild                       # no memory limit, with the image already built
.EXAMPLE
deploy\build-smoke.ps1 -NoCache                         # a timed rebuild from nothing
#>
param(
    [string]$ApiMemory = '0',
    [string]$ApiCpus = '0',
    [int]$HttpPort = 18080,
    [int]$HttpsPort = 18443,
    [string]$Project = 'accordai-smoke',
    [string]$Image = 'accordai-api:smoke',
    [double]$MinFreeMemoryGB = 1.5,
    [double]$MinFreeDiskGB = 5,
    [switch]$SkipBuild,
    [switch]$NoCache,
    [switch]$KeepRunning
)
$ErrorActionPreference = 'Stop'
# The end of this script deletes the project's volumes, so only smoke projects are allowed.
if ($Project -notlike 'accordai-smoke*') { throw 'Project must start with accordai-smoke.' }

$compose = Join-Path $PSScriptRoot 'compose.yaml'
$onWindows = [IO.Path]::DirectorySeparatorChar -eq '\'

function New-Secret {
    $bytes = New-Object byte[] 36
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    $random.GetBytes($bytes)
    $random.Dispose()
    [Convert]::ToBase64String($bytes)
}

function Invoke-Compose {
    & docker compose -p $Project -f $compose @args
    if ($LASTEXITCODE -ne 0) { throw "docker compose $($args[0]) failed with exit code $LASTEXITCODE." }
}

if ($onWindows) {
    $freeMemory = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB
    $freeDisk = (Get-PSDrive ($env:SystemDrive[0])).Free / 1GB
} else {
    $freeMemory = [double]((Get-Content /proc/meminfo | Where-Object { $_ -like 'MemAvailable*' }) -replace '\D') / 1MB
    $freeDisk = (Get-PSDrive /).Free / 1GB
}
'Free before: {0:N1} GB memory, {1:N1} GB disk' -f $freeMemory, $freeDisk
if ($freeMemory -lt $MinFreeMemoryGB -or $freeDisk -lt $MinFreeDiskGB) {
    throw "Not enough room (needs $MinFreeMemoryGB GB memory and $MinFreeDiskGB GB disk). Nothing was started."
}

# Every ACCORDAI_ variable is set here, or cleared, so nothing from the shell or a settings file reaches the test.
$before = @{}
Get-ChildItem Env:ACCORDAI_* | ForEach-Object { $before[$_.Name] = $_.Value; Remove-Item "Env:$($_.Name)" }
$settings = @{
    ACCORDAI_IMAGE = $Image; ACCORDAI_API_MEMORY = $ApiMemory; ACCORDAI_API_CPUS = $ApiCpus
    ACCORDAI_HTTP_PORT = "$HttpPort"; ACCORDAI_HTTPS_PORT = "$HttpsPort"
    ACCORDAI_FRONTEND_ORIGINS = "https://localhost:$HttpsPort"
    ACCORDAI_DB_PASSWORD = New-Secret; ACCORDAI_AUTH_SECRET = New-Secret; ACCORDAI_TOTP_KEY = New-Secret
}
$settings.GetEnumerator() | ForEach-Object { Set-Item "Env:$($_.Key)" $_.Value }

$clock = [Diagnostics.Stopwatch]::StartNew()
$failed = $true
try {
    if (-not $SkipBuild) {
        if ($NoCache) { Invoke-Compose build --no-cache --pull api } else { Invoke-Compose build api }
        'Build: {0:N0} s' -f $clock.Elapsed.TotalSeconds
    }
    $started = $clock.Elapsed.TotalSeconds
    Invoke-Compose up -d --quiet-pull --wait --wait-timeout 300
    'Start, with migrations: {0:N0} s' -f ($clock.Elapsed.TotalSeconds - $started)

    # From this machine, through the published port and the proxy. The certificate is Caddy's own.
    $curl = if ($onWindows) { 'curl.exe' } else { 'curl' }
    $status = & $curl --insecure --silent --output ([IO.Path]::GetTempFileName()) --write-out '%{http_code}' "https://localhost:$HttpsPort/api/ready"
    if ($status -ne '200') { throw "https://localhost:$HttpsPort/api/ready answered $status." }

    & docker compose -p $Project -f $compose run --rm --no-deps smoke
    $smoke = $LASTEXITCODE

    $api = (& docker compose -p $Project -f $compose ps -q api)
    'API container: ' + (& docker inspect $api --format 'memory limit {{.HostConfig.Memory}} bytes, CPU {{.HostConfig.NanoCpus}} nano, OOM killed {{.State.OOMKilled}}, restarts {{.RestartCount}}')
    'Kernel, with file cache: ' + ((& docker exec $api sh -c 'echo max=$(cat /sys/fs/cgroup/memory.max) peak=$(cat /sys/fs/cgroup/memory.peak); grep oom /sys/fs/cgroup/memory.events') -join ' ')
    if ($smoke -ne 0) { throw 'The smoke test failed (see the SMOKE line above).' }
    'Total: {0:N0} s' -f $clock.Elapsed.TotalSeconds
    $failed = $false
} finally {
    if ($failed) { & docker compose -p $Project -f $compose logs --no-color --tail 60 migrate api proxy }
    if (-not $KeepRunning) { & docker compose -p $Project -f $compose --profile smoke --profile tools down --volumes }
    $settings.Keys | ForEach-Object { Remove-Item "Env:$_" -ErrorAction SilentlyContinue }
    $before.GetEnumerator() | ForEach-Object { Set-Item "Env:$($_.Key)" $_.Value }
}
if ($KeepRunning) { "Still running. To remove it with its volumes: docker compose -p $Project down --volumes" }
