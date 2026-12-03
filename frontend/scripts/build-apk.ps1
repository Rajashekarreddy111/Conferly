$ErrorActionPreference = "Stop"

$frontendDir = Split-Path -Parent $PSScriptRoot
$repoRoot = Split-Path -Parent $frontendDir
$androidDir = Join-Path $frontendDir "android"

if (-not $env:ANDROID_HOME -and (Test-Path "$env:LOCALAPPDATA\Android\Sdk")) {
    $env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
    $env:ANDROID_SDK_ROOT = "$env:LOCALAPPDATA\Android\Sdk"
}

if (-not $env:ANDROID_HOME) {
    throw "Android SDK not found. Set ANDROID_HOME or install Android SDK."
}

# Write android/local.properties so Gradle finds the SDK without needing global env vars
$escapedSdk = $env:ANDROID_HOME.Replace("\", "\\")
Set-Content -Path (Join-Path $androidDir "local.properties") -Value "sdk.dir=$escapedSdk" -Encoding ASCII

# Determine mobile default backend URL if .env uses localhost
$envFile = Join-Path $frontendDir ".env"
$configuredBackendUrl = ""
if (Test-Path $envFile) {
    $match = Select-String -Path $envFile -Pattern '^BACKEND_URL=(.+)$' | Select-Object -First 1
    if ($match) {
        $configuredBackendUrl = $match.Matches[0].Groups[1].Value.Trim().Trim('"').Trim("'")
    }
}

if (-not $env:VITE_MOBILE_BACKEND_URL) {
    if ($configuredBackendUrl -and ($configuredBackendUrl -notmatch 'localhost|127\.0\.0\.1')) {
        $env:VITE_MOBILE_BACKEND_URL = $configuredBackendUrl
    } else {
        $lanIp = (Get-NetIPAddress -AddressFamily IPv4 |
            Where-Object { $_.InterfaceAlias -notmatch 'Loopback|vEthernet' -and $_.IPAddress -notmatch '^169\.254\.' } |
            Select-Object -First 1 -ExpandProperty IPAddress)
        if ($lanIp) {
            $env:VITE_MOBILE_BACKEND_URL = "http://${lanIp}:8000/api"
        }
    }
}

Write-Host "Using mobile fallback backend URL: $($env:VITE_MOBILE_BACKEND_URL)" -ForegroundColor Cyan

Push-Location $frontendDir
try {
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "Vite build failed." }

    # Never bundle a previously built APK inside the Android APK assets
    $distApkPreSync = Join-Path $frontendDir "dist\conferly.apk"
    if (Test-Path $distApkPreSync) {
        Remove-Item -Force $distApkPreSync
    }

    npx cap sync android
    if ($LASTEXITCODE -ne 0) { throw "Capacitor sync failed." }

    Push-Location $androidDir
    try {
        & .\gradlew.bat assembleDebug --no-daemon
        if ($LASTEXITCODE -ne 0) { throw "Gradle APK build failed." }
    } finally {
        Pop-Location
    }

    $apkSrc = Join-Path $androidDir "app\build\outputs\apk\debug\app-debug.apk"
    if (-not (Test-Path $apkSrc)) {
        throw "Expected APK not found at $apkSrc"
    }

    $publicApk = Join-Path $frontendDir "public\conferly.apk"
    $distApk = Join-Path $frontendDir "dist\conferly.apk"
    $backendStaticDir = Join-Path $repoRoot "backend\static"
    New-Item -ItemType Directory -Force -Path $backendStaticDir | Out-Null
    $backendApk = Join-Path $backendStaticDir "conferly.apk"

    Copy-Item -Path $apkSrc -Destination $publicApk -Force
    Copy-Item -Path $apkSrc -Destination $distApk -Force
    Copy-Item -Path $apkSrc -Destination $backendApk -Force

    $sizeMb = [math]::Round((Get-Item $publicApk).Length / 1MB, 2)
    Write-Host "Built Conferly Android APK ($sizeMb MB) -> $publicApk & $backendApk" -ForegroundColor Green
} finally {
    Pop-Location
}
