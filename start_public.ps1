[CmdletBinding()]
param(
    [int]$StartPort = 8001,
    [switch]$NoBrowser,
    [switch]$NoClipboard,
    [switch]$Stop,
    [ValidateSet('Auto', 'Cloudflare', 'Serveo')]
    [string]$Provider = 'Auto'
)

$ErrorActionPreference = 'Stop'

$ProjectRoot = $PSScriptRoot
$BackendDir = Join-Path $ProjectRoot 'backend'
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$Cloudflared = Join-Path $env:LOCALAPPDATA 'Programs\cloudflared\cloudflared.exe'
$LogDir = Join-Path $env:TEMP 'weartrack-public'
$StateFile = Join-Path $LogDir 'state.json'
$UrlFile = Join-Path $env:TEMP 'weartrack_public_url.txt'

try {
    [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor [System.Net.SecurityProtocolType]::Tls12
} catch {
}

function Read-SharedText {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return '' }
    $stream = $null
    $reader = $null
    try {
        $stream = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
        $reader = New-Object System.IO.StreamReader($stream)
        return $reader.ReadToEnd()
    } catch {
        return ''
    } finally {
        if ($reader) { $reader.Dispose() }
        if ($stream) { $stream.Dispose() }
    }
}

function Show-ExistingState {
    if (-not (Test-Path -LiteralPath $StateFile)) { return $false }
    try {
        $state = Read-SharedText $StateFile | ConvertFrom-Json
        $waitress = Get-Process -Id ([int]$state.waitressPid) -ErrorAction SilentlyContinue
        $tunnel = Get-Process -Id ([int]$state.tunnelPid) -ErrorAction SilentlyContinue
        if ($waitress -and $tunnel) {
            Write-Host ''
            Write-Host 'Сайт уже запущен:' -ForegroundColor Green
            Write-Host $state.url -ForegroundColor Green
            try { Set-Content -LiteralPath $UrlFile -Value $state.url -Encoding ASCII } catch { }
            if (-not $NoClipboard) {
                try { Set-Clipboard -Value $state.url } catch { }
            }
            if (-not $NoBrowser) {
                try { Start-Process $state.url } catch { }
            }
            return $true
        }
    } catch {
    }
    return $false
}

if ($Stop) {
    if (Test-Path -LiteralPath $StateFile) {
        try {
            $state = Read-SharedText $StateFile | ConvertFrom-Json
            foreach ($processId in @($state.tunnelPid, $state.waitressPid)) {
                if ($processId) {
                    Stop-Process -Id ([int]$processId) -Force -ErrorAction SilentlyContinue
                }
            }
        } catch {
        }
        Remove-Item -LiteralPath $StateFile -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $UrlFile -Force -ErrorAction SilentlyContinue
        Write-Host 'Сайт и туннель остановлены.' -ForegroundColor Green
    } else {
        Write-Host 'Сохранённого запуска нет.'
    }
    exit 0
}

if (Show-ExistingState) { exit 0 }

$waitressProc = $null
$tunnelProc = $null
$envBackup = $null
$exitCode = 0
$stateWritten = $false

try {
    if (-not (Test-Path -LiteralPath $Python)) {
        throw 'Не найден .venv\Scripts\python.exe. Создайте виртуальное окружение и установите зависимости.'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $BackendDir 'manage.py'))) {
        throw 'Не найдена папка backend. Запускайте скрипт из корня проекта.'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $BackendDir '.env'))) {
        throw 'Не найден backend\.env. Скопируйте backend\.env.example в backend\.env и заполните настройки.'
    }

    if (-not (Test-Path -LiteralPath $Cloudflared)) {
        Write-Host 'cloudflared не найден. Скачиваю официальный файл Cloudflare...' -ForegroundColor Yellow
        New-Item -ItemType Directory -Path (Split-Path -Parent $Cloudflared) -Force | Out-Null
        Invoke-WebRequest -Uri 'https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe' -OutFile $Cloudflared -UseBasicParsing -TimeoutSec 300
    }

    $pg = Get-Service -Name 'postgresql-x64-17' -ErrorAction SilentlyContinue
    if (-not $pg) {
        throw 'Служба PostgreSQL postgresql-x64-17 не найдена.'
    }
    if ($pg.Status -ne 'Running') {
        Write-Host 'Запускаю службу PostgreSQL...' -ForegroundColor Yellow
        try {
            Start-Service -Name $pg.Name -ErrorAction Stop
        } catch {
            throw 'PostgreSQL не запущен. Запустите службу postgresql-x64-17 или откройте PowerShell от имени администратора.'
        }
        Start-Sleep -Seconds 2
    }

    if (-not (Test-Path -LiteralPath $LogDir)) {
        New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
    }

    $port = $null
    for ($candidate = $StartPort; $candidate -le ($StartPort + 20); $candidate++) {
        $busy = Get-NetTCPConnection -LocalPort $candidate -State Listen -ErrorAction SilentlyContinue
        if (-not $busy) {
            $port = $candidate
            break
        }
    }
    if (-not $port) {
        throw 'Не найден свободный локальный порт для сервера.'
    }

    $envBackup = @{}
    foreach ($name in @('DJANGO_DEBUG', 'DJANGO_ALLOWED_HOSTS', 'CSRF_TRUSTED_ORIGINS')) {
        $hadValue = Test-Path -LiteralPath "Env:$name"
        $oldValue = [Environment]::GetEnvironmentVariable($name, 'Process')
        $envBackup[$name] = @{ Had = $hadValue; Value = $oldValue }
    }
    $env:DJANGO_DEBUG = 'false'
    $env:DJANGO_ALLOWED_HOSTS = '127.0.0.1,localhost,.trycloudflare.com,.serveousercontent.com,serveo.net'
    $env:CSRF_TRUSTED_ORIGINS = 'https://*.trycloudflare.com,https://*.serveousercontent.com'

    $manage = Join-Path $BackendDir 'manage.py'
    Write-Host 'Проверяю миграции...' -ForegroundColor DarkGray
    & $Python $manage migrate --noinput | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw 'Не удалось применить миграции базы данных.'
    }

    $staticMarker = Join-Path $BackendDir 'staticfiles\admin\css\base.css'
    if (-not (Test-Path -LiteralPath $staticMarker)) {
        Write-Host 'Собираю статические файлы...' -ForegroundColor DarkGray
        & $Python $manage collectstatic --noinput | Out-Null
        if ($LASTEXITCODE -ne 0) {
            throw 'Не удалось собрать статические файлы.'
        }
    }

    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $waitressOut = Join-Path $LogDir "waitress-$stamp.out.log"
    $waitressErr = Join-Path $LogDir "waitress-$stamp.err.log"
    $tunnelOut = Join-Path $LogDir "tunnel-$stamp.out.log"
    $tunnelErr = Join-Path $LogDir "tunnel-$stamp.err.log"

    Write-Host "Запускаю локальный сервер на 127.0.0.1:$port..." -ForegroundColor DarkGray
    $waitressArgs = @(
        '-m', 'waitress',
        ('--listen=127.0.0.1:{0}' -f $port),
        '--threads=4',
        'weartrack.wsgi:application'
    )
    $waitressProc = Start-Process -FilePath $Python -ArgumentList $waitressArgs -WorkingDirectory $BackendDir -PassThru -WindowStyle Hidden -RedirectStandardOutput $waitressOut -RedirectStandardError $waitressErr

    $healthy = $false
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Milliseconds 500
        $waitressProc.Refresh()
        if ($waitressProc.HasExited) { break }
        try {
            $response = Invoke-WebRequest -Uri ("http://127.0.0.1:{0}/health/" -f $port) -UseBasicParsing -TimeoutSec 2
            if ($response.StatusCode -eq 200) {
                $healthy = $true
                break
            }
        } catch {
        }
    }
    if (-not $healthy) {
        $details = (Read-SharedText $waitressErr).Trim()
        if ($details) { Write-Host $details -ForegroundColor DarkRed }
        throw 'Локальный сервер не запустился. Проверьте, что PostgreSQL работает и backend\.env заполнен.'
    }

    $url = $null
    $providerUsed = $null
    $lastTunnelProblem = ''

    if ($Provider -ne 'Serveo') {
        Write-Host 'Создаю защищённый туннель Cloudflare...' -ForegroundColor DarkGray
    }
    for ($attempt = 1; $attempt -le 2 -and -not $url -and $Provider -ne 'Serveo'; $attempt++) {
        if ($attempt -gt 1) {
            Write-Host ('Повторяю создание туннеля Cloudflare (попытка {0})...' -f $attempt) -ForegroundColor Yellow
            Start-Sleep -Seconds 3
        }
        $tunnelOut = Join-Path $LogDir "tunnel-$stamp-$attempt.out.log"
        $tunnelErr = Join-Path $LogDir "tunnel-$stamp-$attempt.err.log"
        $tunnelArgs = @(
            'tunnel',
            '--url', ('http://127.0.0.1:{0}' -f $port),
            '--no-autoupdate'
        )
        $tunnelProc = Start-Process -FilePath $Cloudflared -ArgumentList $tunnelArgs -WorkingDirectory $LogDir -PassThru -WindowStyle Hidden -RedirectStandardOutput $tunnelOut -RedirectStandardError $tunnelErr

        $candidateUrl = $null
        for ($i = 0; $i -lt 120; $i++) {
            Start-Sleep -Milliseconds 500
            $tunnelProc.Refresh()
            if ($tunnelProc.HasExited) { break }
            $text = (Read-SharedText $tunnelOut) + "`n" + (Read-SharedText $tunnelErr)
            if ($text -match 'https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com') {
                $candidateUrl = $Matches[0]
                break
            }
        }
        if (-not $candidateUrl) {
            $lastTunnelProblem = (Read-SharedText $tunnelErr).Trim()
            if ($lastTunnelProblem.Length -gt 600) {
                $lastTunnelProblem = $lastTunnelProblem.Substring($lastTunnelProblem.Length - 600)
            }
            if (-not $tunnelProc.HasExited) {
                Stop-Process -Id $tunnelProc.Id -Force -ErrorAction SilentlyContinue
            }
            continue
        }

        # Сначала ждём, пока Cloudflare опубликует DNS-запись нового имени.
        # Если её нет, не начинаем HTTP-запросы (иначе Windows может закэшировать NXDOMAIN).
        $dnsOk = $false
        $hostName = ([uri]$candidateUrl).Host
        for ($i = 0; $i -lt 20; $i++) {
            try {
                $addresses = [System.Net.Dns]::GetHostAddresses($hostName)
                if ($addresses -and $addresses.Length -gt 0) {
                    $dnsOk = $true
                    break
                }
            } catch {
            }
            Start-Sleep -Milliseconds 500
        }
        if (-not $dnsOk) {
            Write-Host ('Cloudflare создал ' + $candidateUrl + ', но DNS-имя пока не опубликовано.') -ForegroundColor Yellow
            if (-not $tunnelProc.HasExited) {
                Stop-Process -Id $tunnelProc.Id -Force -ErrorAction SilentlyContinue
            }
            continue
        }

        Write-Host 'Проверяю HTTPS-ссылку снаружи...' -ForegroundColor DarkGray
        $publicOk = $false
        $lastPublicProblem = ''
        for ($i = 0; $i -lt 30; $i++) {
            $tunnelProc.Refresh()
            if ($tunnelProc.HasExited) {
                $lastPublicProblem = 'cloudflared завершился'
                break
            }
            try {
                $publicResponse = Invoke-WebRequest -Uri ($candidateUrl + '/health/') -UseBasicParsing -TimeoutSec 10
                if ($publicResponse.StatusCode -eq 200 -and $publicResponse.Content -match '"service"\s*:\s*"weartrack"') {
                    $publicOk = $true
                    break
                }
            } catch {
                $lastPublicProblem = $_.Exception.Message
            }
            Start-Sleep -Seconds 1
        }
        if ($publicOk) {
            $url = $candidateUrl
            $providerUsed = 'Cloudflare'
            break
        }
        Write-Host ('Ссылка ' + $candidateUrl + ' пока не ответила: ' + $lastPublicProblem) -ForegroundColor Yellow
        if (-not $tunnelProc.HasExited) {
            Stop-Process -Id $tunnelProc.Id -Force -ErrorAction SilentlyContinue
        }
        $lastTunnelProblem = 'public health: ' + $lastPublicProblem
    }

    if (-not $url -and $Provider -ne 'Cloudflare') {
        $sshPath = $null
        $sshCommand = Get-Command ssh.exe -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($sshCommand) { $sshPath = $sshCommand.Source }
        if ($sshPath) {
            Write-Host 'Cloudflare сейчас не выдал доступную ссылку. Пробую резервный Serveo...' -ForegroundColor Yellow
            $knownHosts = Join-Path $LogDir 'known_hosts'
            for ($attempt = 1; $attempt -le 2 -and -not $url; $attempt++) {
                $sshOut = Join-Path $LogDir "serveo-$stamp-$attempt.out.log"
                $sshErr = Join-Path $LogDir "serveo-$stamp-$attempt.err.log"
                $sshArgs = @(
                    '-T',
                    '-o', 'StrictHostKeyChecking=accept-new',
                    '-o', ("UserKnownHostsFile={0}" -f $knownHosts),
                    '-o', 'ExitOnForwardFailure=yes',
                    '-o', 'ServerAliveInterval=30',
                    '-o', 'ServerAliveCountMax=3',
                    '-R', ('80:127.0.0.1:{0}' -f $port),
                    'serveo.net'
                )
                $tunnelProc = Start-Process -FilePath $sshPath -ArgumentList $sshArgs -WorkingDirectory $LogDir -PassThru -WindowStyle Hidden -RedirectStandardOutput $sshOut -RedirectStandardError $sshErr
                $candidateUrl = $null
                for ($i = 0; $i -lt 60; $i++) {
                    Start-Sleep -Milliseconds 500
                    $tunnelProc.Refresh()
                    if ($tunnelProc.HasExited) { break }
                    $text = (Read-SharedText $sshOut) + "`n" + (Read-SharedText $sshErr)
                    if ($text -match 'https://[a-z0-9.-]+\.serveousercontent\.com') {
                        $candidateUrl = $Matches[0]
                        break
                    }
                }
                if (-not $candidateUrl) {
                    if (-not $tunnelProc.HasExited) {
                        Stop-Process -Id $tunnelProc.Id -Force -ErrorAction SilentlyContinue
                    }
                    continue
                }

                Start-Sleep -Seconds 2
                $publicOk = $false
                $lastPublicProblem = ''
                for ($i = 0; $i -lt 40; $i++) {
                    $tunnelProc.Refresh()
                    if ($tunnelProc.HasExited) {
                        $lastPublicProblem = 'ssh завершился'
                        break
                    }
                    try {
                        $publicResponse = Invoke-WebRequest -Uri ($candidateUrl + '/health/') -UseBasicParsing -TimeoutSec 15 -Headers @{ 'serveo-skip-browser-warning' = 'true' }
                        if ($publicResponse.StatusCode -eq 200 -and $publicResponse.Content -match '"service"\s*:\s*"weartrack"') {
                            $publicOk = $true
                            break
                        }
                    } catch {
                        $lastPublicProblem = $_.Exception.Message
                    }
                    Start-Sleep -Seconds 1
                }
                if ($publicOk) {
                    $url = $candidateUrl
                    $providerUsed = 'Serveo'
                    break
                }
                Write-Host ('Serveo-ссылка ' + $candidateUrl + ' пока не ответила: ' + $lastPublicProblem) -ForegroundColor Yellow
                if (-not $tunnelProc.HasExited) {
                    Stop-Process -Id $tunnelProc.Id -Force -ErrorAction SilentlyContinue
                }
                $lastTunnelProblem = 'serveo health: ' + $lastPublicProblem
            }
        } else {
            $lastTunnelProblem = 'Клиент ssh.exe не найден — резервный Serveo недоступен.'
        }
    }

    if (-not $url) {
        if ($lastTunnelProblem) { Write-Host $lastTunnelProblem -ForegroundColor DarkRed }
        throw 'Не удалось получить доступную публичную ссылку. Проверьте подключение к интернету и запустите скрипт ещё раз.'
    }

    $state = [ordered]@{
        waitressPid = [int]$waitressProc.Id
        tunnelPid = [int]$tunnelProc.Id
        url = $url
        port = $port
        provider = $providerUsed
    } | ConvertTo-Json
    Set-Content -LiteralPath $StateFile -Value $state -Encoding UTF8
    Set-Content -LiteralPath $UrlFile -Value $url -Encoding ASCII
    $stateWritten = $true

    Write-Host ''
    Write-Host '============================================================' -ForegroundColor Cyan
    Write-Host '  САЙТ WARETRACK ОПУБЛИКОВАН' -ForegroundColor Green
    Write-Host ('  {0}' -f $url) -ForegroundColor Green
    Write-Host '============================================================' -ForegroundColor Cyan
    Write-Host ('Локальный адрес: http://127.0.0.1:{0}/' -f $port)
    if ($providerUsed -eq 'Serveo') {
        Write-Host 'Резервный Serveo показывает посетителям предупреждение — нажмите «Continue to Site».' -ForegroundColor Yellow
    }
    if (-not $NoClipboard) {
        try {
            Set-Clipboard -Value $url
            Write-Host 'Ссылка скопирована в буфер обмена.' -ForegroundColor DarkGray
        } catch {
        }
    }
    Write-Host 'Не закрывайте это окно. Остановить сайт и туннель: Ctrl+C.' -ForegroundColor Yellow
    Write-Host ''

    if (-not $NoBrowser) {
        try { Start-Process $url } catch { }
    }

    while ($true) {
        Start-Sleep -Seconds 1
        $waitressProc.Refresh()
        $tunnelProc.Refresh()
        if ($waitressProc.HasExited) { throw 'Локальный сервер неожиданно остановился.' }
        if ($tunnelProc.HasExited) { throw 'Туннель неожиданно остановился.' }
    }
} catch {
    Write-Host ''
    Write-Host ('ОШИБКА: ' + $_.Exception.Message) -ForegroundColor Red
    $exitCode = 1
} finally {
    if ($tunnelProc -and -not $tunnelProc.HasExited) {
        Stop-Process -Id $tunnelProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($waitressProc -and -not $waitressProc.HasExited) {
        Stop-Process -Id $waitressProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($stateWritten -and (Test-Path -LiteralPath $StateFile)) {
        Remove-Item -LiteralPath $StateFile -Force -ErrorAction SilentlyContinue
    }
    if ($stateWritten -and (Test-Path -LiteralPath $UrlFile)) {
        Remove-Item -LiteralPath $UrlFile -Force -ErrorAction SilentlyContinue
    }
    if ($envBackup) {
        foreach ($name in $envBackup.Keys) {
            $entry = $envBackup[$name]
            if ($entry.Had) {
                [Environment]::SetEnvironmentVariable($name, [string]$entry.Value, 'Process')
            } else {
                [Environment]::SetEnvironmentVariable($name, $null, 'Process')
            }
        }
    }
}

exit $exitCode
