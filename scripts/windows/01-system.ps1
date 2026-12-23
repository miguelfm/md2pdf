# Instala para todo o equipo os programas, os paquetes de TeX e as fontes que
# precisa md2pdf. Executao 02-user.ps1 cando falta algo. Tamen se pode executar
# so, nun PowerShell como administrador, e repetir: non reinstala o que xa esta.
param([string]$Only, [string]$Log)
. (Join-Path $PSScriptRoot 'common.ps1')
if (-not (Test-Administrator)) {
    throw 'Este script precisa un PowerShell como administrador. O normal e executar 02-user.ps1, que pide o permiso e lanza este.'
}
if ($Log) { Start-Transcript -LiteralPath $Log -Force | Out-Null }
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$ProgressPreference = 'SilentlyContinue'    # a barra de progreso retarda moito as descargas

function Invoke-Winget([string[]]$Arguments) {
    Invoke-Logged 'winget.exe' ($Arguments + '--exact', '--source', 'winget', '--accept-source-agreements', '--disable-interactivity')
}

function Initialize-Winget {
    # Ven con Windows, pero cada conta ten que rexistralo. A que da o permiso pode
    # non ter iniciado sesion nunca neste equipo, e enton non ten nin winget nin o
    # seu catalogo, que el so non se da instalado.
    Update-Path
    if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
        Write-Host 'Preparando winget, o xestor de paquetes de Windows...'
        Add-AppxPackage -RegisterByFamilyName -MainPackage Microsoft.DesktopAppInstaller_8wekyb3d8bbwe
        Update-Path
    }
    Invoke-Winget 'search', '--id', $components[0].Package
    if ($LASTEXITCODE -ne 0) {
        Add-AppxPackage -Path 'https://cdn.winget.microsoft.com/cache/source.msix'
    }
}

function Install-Package($Component) {
    foreach ($force in @(), '--force') {
        # Sen --scope machine, algun instalariase so para a conta que da permiso
        Invoke-Winget (@('install', '--id', $Component.Package, '--scope', 'machine', '--silent', '--accept-package-agreements') + $force)
        $code = $LASTEXITCODE
        # O que di o codigo non abonda: se se borrou a man, winget segue crendo que esta
        if (Test-Component $Component) { return }
    }
    throw "winget rematou con $code e non se atopa $($Component.Name)"
}

function Install-TexLive {
    $work = Join-Path $env:TEMP "md2pdf-texlive-$PID"
    New-Item -ItemType Directory -Path $work -Force | Out-Null
    try {
        Invoke-WebRequest 'https://mirror.ctan.org/systems/texlive/tlnet/install-tl.zip' -OutFile "$work\install-tl.zip" -UseBasicParsing
        # Expand-Archive tarda varios minutos con tantos ficheiros
        Invoke-Checked "$env:WINDIR\System32\tar.exe" @('-xf', "$work\install-tl.zip", '-C', $work)
        # O basico; o resto do que usa md2pdf ponoo Install-TexPackages
        @('selected_scheme scheme-basic', 'instopt_adjustpath 1', 'tlpdbopt_desktop_integration 0', 'tlpdbopt_file_assocs 0', 'tlpdbopt_install_docfiles 0', 'tlpdbopt_install_srcfiles 0', 'tlpdbopt_w32_multi_user 1') | Set-Content "$work\md2pdf.profile" -Encoding ASCII
        $installer = (Get-Item "$work\install-tl-*\install-tl-windows.bat").FullName
        Invoke-Logged $installer @('-no-gui', '-profile', "$work\md2pdf.profile")
        if (-not (Test-Component ($components | Where-Object Name -eq 'texlive'))) { throw "O instalador de TeX Live rematou con $LASTEXITCODE" }
    } finally {
        Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Install-TexPackages {
    $install = @('install') + (Get-MissingTexPackages)
    # tlmgr.bat remata con 0 ainda que falle: hai que mirar que quedou instalado.
    # Cada intento vai a un espello distinto, e algun pode estar a medio actualizar.
    foreach ($attempt in 1..2) {
        Invoke-Logged 'tlmgr.bat' @('update', '--self')
        Invoke-Logged 'tlmgr.bat' $install
        if (-not (Get-MissingTexPackages)) { return }
    }
    # Un TeX Live doutro ano xa non admite os paquetes actuais, so os do seu arquivo
    $year = (Get-Command tlmgr.bat).Source -replace '^.*\\texlive\\(\d+)\\.*$', '$1'
    Invoke-Logged 'tlmgr.bat' (@('--repository', "https://ftp.math.utah.edu/pub/tex/historic/systems/texlive/$year/tlnet-final") + $install)
    $missing = Get-MissingTexPackages
    if ($missing) { throw "tlmgr non instalou: $($missing -join ', ')" }
}

function Install-Fonts {
    $work = Join-Path $env:TEMP "md2pdf-fontes-$PID"
    New-Item -ItemType Directory -Path $work -Force | Out-Null
    try {
        foreach ($item in $fonts) {
            if (Test-Path "$env:WINDIR\Fonts\$($item.File).*") { continue }
            $archive = Join-Path $work "$($item.File).zip"
            Invoke-WebRequest $item.Url -OutFile $archive -UseBasicParsing
            $expanded = Join-Path $work $item.File
            Expand-Archive -LiteralPath $archive -DestinationPath $expanded -Force
            # As fontes variables confunden a LuaLaTeX
            $files = @(Get-ChildItem $expanded -Recurse -File | Where-Object { $_.Extension -in '.ttf', '.otf' -and $_.FullName -notmatch '(?i)(variable|[\\/]VF[\\/]|\[)' })
            if ($files.Extension -contains '.ttf') { $files = @($files | Where-Object Extension -eq '.ttf') }
            if (-not $files.Count) { throw "Non hai fontes en $($item.Url)" }
            foreach ($font in $files) {
                # Unha fonte en uso esta bloqueada e non se pode copiar enriba dela
                $target = Join-Path "$env:WINDIR\Fonts" $font.Name
                if (-not (Test-Path -LiteralPath $target)) { Copy-Item -LiteralPath $font.FullName -Destination $target }
                $kind = if ($font.Extension -eq '.ttf') { 'TrueType' } else { 'OpenType' }
                New-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts' -Name "$($font.BaseName) ($kind)" -Value $font.Name -PropertyType String -Force | Out-Null
            }
            Write-Host "Instaladas $($files.Count) fontes: $($item.File)"
        }
    } finally {
        Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
    }
}

$wanted = if ($Only) { $Only.Split(',') } else { @(Get-MissingComponents) }
$failed = @()
$packages = @($components | Where-Object { $_.Package -and $wanted -contains $_.Name })
if ($packages) {
    try { Initialize-Winget } catch {
        Write-Host "ERRO: winget non funciona: $_`nInstala o Instalador de aplicacion de Microsoft: https://aka.ms/getwinget" -ForegroundColor Red
        $failed = @($packages.Name)
    }
}
foreach ($name in @($components.Name) + 'tex-packages', 'fonts') {
    # Os paquetes de TeX van sempre detras dun TeX Live acabado de instalar
    if ($wanted -notcontains $name -and -not ($name -eq 'tex-packages' -and $wanted -contains 'texlive')) { continue }
    if ($failed -contains $name -or ($name -eq 'tex-packages' -and $failed -contains 'texlive')) { continue }
    Write-Host "`n== $name" -ForegroundColor Cyan
    # Que falle un non debe deixar sen instalar os demais
    try {
        switch ($name) {
            'texlive' { Install-TexLive }
            'tex-packages' { Install-TexPackages }
            'fonts' { Install-Fonts }
            default { Install-Package ($components | Where-Object Name -eq $name) }
        }
    } catch {
        Write-Host "ERRO: $_" -ForegroundColor Red
        $failed += $name
    }
}
if ($Log) { Stop-Transcript | Out-Null }
if ($failed) {
    Write-Host "`nNon se puido instalar: $($failed -join ', ')" -ForegroundColor Red
    exit 1
}
Write-Host "`nTodo instalado. Se non o lanzou 02-user.ps1, executao agora nun PowerShell normal."
