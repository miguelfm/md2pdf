# Instala md2pdf e todo o que precisa. Nun PowerShell normal, sen administrador:
#
#   powershell -ExecutionPolicy Bypass -File scripts\windows\02-user.ps1
#
# Se faltan programas, pide permiso e lanza 01-system.ps1. Podese repetir: so
# instala o que falte. -NoMermaid aforra Node.js e o navegador que usa Mermaid.
# -WithMermaid xa non fai falta; admitese porque aparecia nas instrucions.
param([switch]$NoMermaid, [switch]$WithMermaid)
. (Join-Path $PSScriptRoot 'common.ps1')

$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
if (-not (Test-Path (Join-Path $repo 'install-md2pdf.py'))) { throw "Non se atopa o repositorio: $repo" }
$policies = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System'
$account = [Security.Principal.WindowsIdentity]::GetCurrent().User
$alwaysElevated = $policies.EnableLUA -eq 0 -or $account.IsWellKnown('AccountAdministratorSid')
if ((Test-Administrator) -and -not $alwaysElevated) {
    throw 'Executa este script nun PowerShell normal, sen administrador: xa pide el o permiso cando fai falta.'
}

function Get-Missing {
    Get-MissingComponents | Where-Object { -not ($NoMermaid -and $_ -eq 'nodejs') }
}

function Install-System([string[]]$Names) {
    # A ventana de administrador non ve as unidades de rede desta conta
    $local = Join-Path $env:TEMP 'md2pdf-instalador'
    New-Item -ItemType Directory -Path $local -Force | Out-Null
    Copy-Item (Join-Path $PSScriptRoot '*.ps1') $local -Force
    $script = Join-Path $local '01-system.ps1'
    $log = Join-Path $local '01-system.log'
    Write-Host "Falta: $($Names -join ', '). Instalase noutra ventana, que pide permiso de administrador."
    Write-Host 'Pode tardar bastante se hai que instalar TeX Live.'
    try {
        $process = Start-Process powershell.exe -Verb RunAs -Wait -PassThru -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -Only $($Names -join ',') -Log `"$log`""
        if ($process.ExitCode -ne 0) { Write-Warning "Algo fallou. O detalle esta en $log" }
    } catch {
        Write-Warning "Non se instalou nada: $_"
    }
}

$missing = @(Get-Missing)
if ($missing) {
    Install-System $missing
    $missing = @(Get-Missing)
}
$python = Find-Python
if (-not $python) { throw 'Sen Python 3.10 ou posterior non se pode instalar md2pdf.' }

[Environment]::SetEnvironmentVariable('PYTHONUTF8', '1', 'User')
$env:PYTHONUTF8 = '1'
$browser = Test-Path "$env:USERPROFILE\.cache\puppeteer\chrome-headless-shell"
if (-not $NoMermaid -and -not ($browser -and (Get-Command mmdc.cmd -ErrorAction SilentlyContinue))) {
    Write-Host "`nInstalando Mermaid e o navegador co que debuxa..."
    # Desde npm 12, sen --allow-scripts non baixa o navegador, e non da erro
    try { Invoke-Checked 'npm.cmd' @('install', '-g', '--allow-scripts=puppeteer', '@mermaid-js/mermaid-cli') } catch { Write-Warning "$_" }
    Update-Path
    if (-not (Get-Command mmdc.cmd -ErrorAction SilentlyContinue)) { $missing += 'mermaid-cli' }
}

# Copia md2pdf, crea o seu entorno de Python, pon no PATH o que faga falta e
# comprobao todo convertendo scripts\proba.md aos tres formatos.
& $python (Join-Path $repo 'install-md2pdf.py') --check
$works = $LASTEXITCODE -eq 0
if ($missing) { Write-Warning "Quedou sen instalar: $($missing -join ', '). Repite este script para tentalo de novo." }
if (-not $works -or $missing) { exit 1 }
Write-Host 'Abre outro terminal para usar md2pdf desde calquera cartafol.'
