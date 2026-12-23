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

function Install-Chocolatey {
    Update-Path
    if (Get-Command choco.exe -ErrorAction SilentlyContinue) { return }
    Write-Host 'Instalando Chocolatey, o xestor de paquetes...'
    # A orde de https://chocolatey.org/install
    Invoke-Expression ((New-Object Net.WebClient).DownloadString('https://community.chocolatey.org/install.ps1')) | Out-Host
    Update-Path
}

function Install-Component($Component) {
    Install-Chocolatey
    $options = @($Component.Options | Where-Object { $_ })
    foreach ($force in @(), '--force') {
        # 1641 e 3010: instalado, pero pide reiniciar
        Invoke-Checked 'choco.exe' (@('install') + $Component.Packages + @('-y', '--no-progress') + $options + $force) @(0, 1641, 3010)
        Update-Path
        $found = if ($Component.Program) { Get-Command $Component.Program -ErrorAction SilentlyContinue } else { Find-Python }
        # Se se desinstalou a man, Chocolatey segue crendo que esta
        if ($found) { return }
    }
    throw "Chocolatey non deu erro, pero non se atopa $($Component.Name)"
}

function Install-TexPackages {
    $install = @('install') + $texPackages.Split(' ')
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
foreach ($name in @($components.Name) + 'tex-packages', 'fonts') {
    # Os paquetes de TeX van sempre detras dun TeX Live acabado de instalar
    if ($wanted -notcontains $name -and -not ($name -eq 'tex-packages' -and $wanted -contains 'texlive')) { continue }
    Write-Host "`n== $name" -ForegroundColor Cyan
    if ($name -eq 'texlive') { Write-Host 'TeX Live pode tardar bastante.' }
    # Que falle un non debe deixar sen instalar os demais
    try {
        switch ($name) {
            'tex-packages' { Install-TexPackages }
            'fonts' { Install-Fonts }
            default { Install-Component ($components | Where-Object Name -eq $name) }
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
