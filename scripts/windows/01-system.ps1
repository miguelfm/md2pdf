# Run in PowerShell as Administrator. Re-runnable; stops on errors.
$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Executa este script nun PowerShell como Administrador. Consulta docs/INSTALL_WINDOWS.md: instalacion semiautomatica, paso 1 (Start-Process -Verb RunAs).'
}
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
function Invoke-Checked([string]$Command, [string[]]$Arguments) {
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Command fallou: $LASTEXITCODE" }
}
function Refresh-Path {
    $env:PATH = [Environment]::GetEnvironmentVariable('PATH','Machine') + ';' + [Environment]::GetEnvironmentVariable('PATH','User')
    $texBins = @(Get-ChildItem 'C:\texlive\*\bin\windows' -Directory -ErrorAction SilentlyContinue | Sort-Object FullName -Descending)
    if ($texBins.Count) { $env:PATH = $texBins[0].FullName + ';' + $env:PATH }
}
function Test-Python {
    # Sen Python instalado, python.exe pode ser o alias que abre a Microsoft Store.
    if (-not (Get-Command python.exe -ErrorAction SilentlyContinue)) { return $false }
    $ErrorActionPreference = 'Continue'
    & python.exe -c 'import sys; sys.exit(sys.version_info < (3, 10))' *> $null
    return ($LASTEXITCODE -eq 0)
}
Refresh-Path
if (-not (Get-Command choco.exe -ErrorAction SilentlyContinue)) { throw 'Chocolatey non esta instalado.' }
foreach ($item in @(
    @{Command='pandoc.exe'; Winget='JohnMacFarlane.Pandoc'; Choco='pandoc'},
    @{Command='SumatraPDF.exe'; Winget='SumatraPDF.SumatraPDF'; Choco='sumatrapdf'}
)) {
    if (-not (Get-Command $item.Command -ErrorAction SilentlyContinue)) {
        if (Get-Command winget.exe -ErrorAction SilentlyContinue) {
            & winget.exe install --id $item.Winget --exact --source winget --silent --accept-package-agreements --accept-source-agreements
            if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne -1978335189) { throw "winget fallou: $LASTEXITCODE" }
        } else {
            Invoke-Checked 'choco.exe' @('install',$item.Choco,'-y','--no-progress')
        }
    }
}
if (-not (Test-Python)) {
    Invoke-Checked 'choco.exe' @('install','vcredist140','python','-y','--no-progress')
}
if (-not (Get-Command node.exe -ErrorAction SilentlyContinue)) {
    Invoke-Checked 'choco.exe' @('install','nodejs-lts','-y','--no-progress')
}
if (-not (Get-Command lualatex.exe -ErrorAction SilentlyContinue)) {
    Write-Host 'Instalando TeX Live. Pode tardar bastante e ocupar varios GB.'
    Invoke-Checked 'choco.exe' @('install','texlive','-y','--no-progress')
}
Refresh-Path
if (-not (Get-Command tlmgr -ErrorAction SilentlyContinue)) { throw 'Non se atopa tlmgr. Abre outro terminal e executa de novo este script.' }
Invoke-Checked 'tlmgr' @('update','--self')
# O que usan md2pdf.latex e o preambulo e non trae un TeX Live basico.
# tests/test_installer.py comproba que e a mesma lista de docs/INSTALL_WINDOWS.md.
$packages = 'attachfile2 booktabs caption embedfile enumitem float fontawesome5 footnotehyper framed fvextra hyphen-english hyphen-galician hyphen-spanish koma-script lineno lua-ul luacolor lualatex-math luatexbase microtype multirow needspace pdfcol pdfcrop polyglossia ragged2e setspace stix2-otf tcolorbox tikzfill unicode-math upquote xurl'
Invoke-Checked 'tlmgr' (@('install') + $packages.Split(' '))

# Download official release archives; install static fonts for all users.
$downloads = Join-Path $PSScriptRoot 'fonts'
New-Item -ItemType Directory -Path $downloads -Force | Out-Null
foreach ($item in @(
    @{Repo='adobe-fonts/source-serif'; Font='SourceSerif4-Regular'},
    @{Repo='adobe-fonts/source-sans'; Font='SourceSans3-Regular'},
    @{Repo='adobe-fonts/source-code-pro'; Font='SourceCodePro-Regular'},
    @{Repo='JetBrains/JetBrainsMono'; Font='JetBrainsMono-Regular'}
)) {
    $repo = $item.Repo
    if (Test-Path "$env:WINDIR\Fonts\$($item.Font).*") { Write-Host "Fonte xa instalada: $repo"; continue }
    $release = Invoke-RestMethod "https://api.github.com/repos/$repo/releases/latest" -Headers @{'User-Agent'='md2pdf-windows-setup'}
    $archives = @($release.assets | Where-Object { $_.name -match '\.zip$' -and $_.name -notmatch '(?i)(woff|variable|\bVF\b)' })
    $asset = $archives | Where-Object { $_.name -match '(?i)TTF' } | Select-Object -First 1
    if (-not $asset) { $asset = $archives | Where-Object { $_.name -match '(?i)OTF' } | Select-Object -First 1 }
    if (-not $asset) { $asset = $archives | Select-Object -First 1 }
    if (-not $asset) { throw "Non se atopou un ZIP de fontes en $repo" }
    $archive = Join-Path $downloads $asset.name
    Invoke-WebRequest $asset.browser_download_url -OutFile $archive -UseBasicParsing
    $expanded = Join-Path $downloads (($repo -replace '/','-') + '-' + $release.id)
    Expand-Archive -LiteralPath $archive -DestinationPath $expanded -Force
    $fonts = @(Get-ChildItem $expanded -Recurse -File | Where-Object { $_.Extension -in '.ttf','.otf' -and $_.FullName -notmatch '(?i)(variable|[\\/]VF[\\/]|\[)' })
    if (-not $fonts.Count) { throw "Non se atoparon fontes estaticas en $archive" }
    foreach ($font in $fonts) {
        # Unha fonte en uso esta bloqueada e non se pode copiar enriba dela.
        $target = Join-Path "$env:WINDIR\Fonts" $font.Name
        if (-not (Test-Path -LiteralPath $target)) { Copy-Item -LiteralPath $font.FullName -Destination $target }
        $suffix = if ($font.Extension -eq '.ttf') { 'TrueType' } else { 'OpenType' }
        New-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts' -Name "$($font.BaseName) ($suffix)" -Value $font.Name -PropertyType String -Force | Out-Null
    }
    Write-Host "Instaladas $($fonts.Count) fontes: $repo ($($release.tag_name))"
}
Write-Host 'Software e fontes instalados. Abre PowerShell normal e executa 02-user.ps1.'
