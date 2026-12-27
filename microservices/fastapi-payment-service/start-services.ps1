# Starts product-service, order-service, customer-service and iam-service, each in its own minimized window with a small heap.
# Close a window to stop that service. Nexus is needed only for the first build.
#   powershell -ExecutionPolicy Bypass -File microservices/fastapi-payment-service/start-services.ps1
param(
    [string]$IamDatabase = 'db_oauth2',
    [switch]$Check   # Only show what would start.
)
$ErrorActionPreference = 'Stop'
$logs = Join-Path $env:TEMP 'istad-services'
New-Item -ItemType Directory -Force $logs | Out-Null
$started = @()
$root = (Resolve-Path "$PSScriptRoot/../..").Path
$java = Get-ChildItem "$HOME/.gradle/jdks/*25*/bin/java.exe" -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
if (-not $java) { $java = 'java' }   # Needs Java 25 on PATH.

function Test-Port([int]$Port) {
    [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}
if (-not (Test-Port 9543)) { throw 'PostgreSQL (ite-postgres) is not running on port 9543. Start Docker first.' }

foreach ($service in @(@{ Name = 'product-service'; Port = 8085 }, @{ Name = 'order-service'; Port = 9094 },
        @{ Name = 'customer-service'; Port = 9091 })) {
    $name = $service.Name
    if (Test-Port $service.Port) { "$name is already running"; continue }
    $jar = "microservices/$name/$name-main/build/libs/$name-main-1.0.0.jar"
    if (-not (Test-Path "$root/$jar")) { throw "Build first: ./gradlew -p microservices :${name}:$name-main:bootJar" }
    "Starting $name on port $($service.Port)"
    if (-not $Check) {
        Start-Process $java -ArgumentList '-Xmx256m', '-XX:+UseSerialGC', '-jar', $jar -WorkingDirectory $root -WindowStyle Minimized -RedirectStandardOutput "$logs/$name.log"
        $started += @{ Name = $name; Port = $service.Port }
    }
}

if (Test-Port 9000) { 'iam-service is already running' }
else {
    "Starting iam-service on port 9000 with database $IamDatabase"
    # Its pages compile at runtime, which works from source but not from the packaged jar.
    $env:GG_JTE_TEMPLATELOCATION = "$root/microservices/iam-service/iam-web/src/main/jte"
    $env:GG_JTE_CLASSDIRECTORY = "$root/microservices/iam-service/build/jte-classes"
    $env:SPRING_DATASOURCE_URL = "jdbc:postgresql://localhost:9543/$IamDatabase"
    $env:JAVA_TOOL_OPTIONS = '-Xmx256m -XX:+UseSerialGC'
    if (-not $Check) {
        Start-Process "$root/gradlew.bat" -ArgumentList '--offline', '-p', 'microservices', ':iam-service:iam-main:bootRun', '--console=plain' -WorkingDirectory $root -WindowStyle Minimized -RedirectStandardOutput "$logs/iam-service.log"
        $started += @{ Name = 'iam-service'; Port = 9000 }
    }
}
if ($Check) { return }

$deadline = (Get-Date).AddMinutes(3)
$failed = $false
foreach ($service in $started) {
    $log = "$logs/$($service.Name).log"
    while (-not (Test-Port $service.Port)) {
        $stopped = Select-String -Path $log -Pattern 'Application run failed|BUILD FAILED' -Quiet -ErrorAction SilentlyContinue
        if ($stopped -or (Get-Date) -gt $deadline) {
            $failed = $true
            Write-Host "FAILED  $($service.Name). Full log: $log" -ForegroundColor Red
            Select-String -Path $log -Pattern 'Caused by:|error:' | Select-Object -Last 1 | ForEach-Object { Write-Host "  $($_.Line)" }
            break
        }
        Start-Sleep 1
    }
    if (Test-Port $service.Port) { Write-Host "READY   $($service.Name)" -ForegroundColor Green }
}
if ($failed) { exit 1 }
'All services are ready. Open http://localhost:3000'
