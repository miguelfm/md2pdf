# O que comparten 01-system.ps1 e 02-user.ps1. Os tres van sen tiles: Windows
# PowerShell le os .ps1 na codificacion ANSI do sistema, non en UTF-8.
$ErrorActionPreference = 'Stop'

# Que hai que instalar, como se sabe que esta (o programa ou unha comprobacion) e
# o seu nome en winget. TeX Live non esta en winget: ten o seu propio instalador.
# vcredist son as bibliotecas de Visual C++: precisaas PyMuPDF e non as trae Python.
$components = @(
    @{ Name = 'vcredist';   Program = "$env:WINDIR\System32\msvcp140.dll"; Package = 'Microsoft.VCRedist.2015+.x64' },
    @{ Name = 'python';     Test = { Find-Python };     Package = 'Python.Python.3.14' },
    @{ Name = 'pandoc';     Program = 'pandoc.exe';     Package = 'JohnMacFarlane.Pandoc' },
    @{ Name = 'graphviz';   Program = 'dot.exe';        Package = 'Graphviz.Graphviz' },
    @{ Name = 'd2';         Program = 'd2.exe';         Package = 'Terrastruct.D2' },
    @{ Name = 'nodejs';     Program = 'node.exe';       Package = 'OpenJS.NodeJS.LTS' },
    @{ Name = 'sumatrapdf'; Program = 'SumatraPDF.exe'; Package = 'SumatraPDF.SumatraPDF' },
    @{ Name = 'texlive';    Test = { Test-TexLive } }
)

# O que usan md2pdf.latex e o preambulo e non trae un TeX Live basico. E a mesma
# lista de md2pdf/programs.py e docs/INSTALL_WINDOWS.md (tests/test_installer.py).
$texPackages = 'attachfile2 booktabs caption embedfile enumitem float fontawesome5 footnotehyper framed fvextra hyphen-english hyphen-galician hyphen-spanish koma-script lineno lua-ul luacolor lualatex-math luatexbase microtype multirow needspace pdfcol pdfcrop polyglossia ragged2e setspace stix2-otf tcolorbox tikzfill unicode-math upquote xurl'

# Versions fixas: a API de GitHub, que diria cal e a ultima, admite so 60
# consultas por hora desde o mesmo enderezo, e unha aula enteira comparteo.
$github = 'https://github.com'
$fonts = @(
    @{ File = 'SourceSans3-Regular';    Url = "$github/adobe-fonts/source-sans/releases/download/3.052R/TTF-source-sans-3.052R.zip" },
    @{ File = 'SourceSerif4-Regular';   Url = "$github/adobe-fonts/source-serif/releases/download/4.005R/source-serif-4.005_Desktop.zip" },
    @{ File = 'SourceCodePro-Regular';  Url = "$github/adobe-fonts/source-code-pro/releases/download/2.042R-u/1.062R-i/1.026R-vf/TTF-source-code-pro-2.042R-u_1.062R-i.zip" },
    @{ File = 'JetBrainsMono-Regular';  Url = "$github/JetBrains/JetBrainsMono/releases/download/v2.304/JetBrainsMono-2.304.zip" }
)

function Test-Administrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Invoke-Logged([string]$Command, [string[]]$Arguments) {
    # Lanzado sen mais, nin a saida nin os erros chegarian ao rexistro. Con
    # 'Stop', calquera aviso do programa seria un fallo. As linas sen palabras son
    # de barras de progreso, e as de RemoteException, linas baleiras de erros.
    $ErrorActionPreference = 'Continue'
    & $Command @Arguments 2>&1 | ForEach-Object { "$_" } | Where-Object { $_ -match '[a-z]{3}' -and $_ -notlike '*.RemoteException' } | Out-Host
}

function Invoke-Checked([string]$Command, [string[]]$Arguments, [int[]]$Success = 0) {
    Invoke-Logged $Command $Arguments
    if ($Success -notcontains $LASTEXITCODE) { throw "$Command fallou: $LASTEXITCODE" }
}

function Update-Path {
    # O PATH que veria un terminal novo, mais os cartafoles dos programas que
    # non se engaden a el, como fai md2pdf/programs.py.
    $entries = @([Environment]::GetEnvironmentVariable('PATH', 'Machine'), [Environment]::GetEnvironmentVariable('PATH', 'User'))
    foreach ($pattern in "$env:ProgramFiles\Graphviz*\bin", "$env:SystemDrive\texlive\*\bin\windows", "$env:APPDATA\npm", "$env:ProgramFiles\SumatraPDF", "$env:LOCALAPPDATA\SumatraPDF") {
        $entries += @(Get-Item $pattern -ErrorAction SilentlyContinue | Sort-Object FullName | Select-Object -Last 1 | ForEach-Object FullName)
    }
    $env:PATH = $entries -join ';'
}

function Find-Python {
    # Sen Python, python.exe e o alias que abre a Microsoft Store. O da propia
    # Store tampouco vale: garda os ficheiros onde os demais programas non os ven.
    $ErrorActionPreference = 'Continue'
    foreach ($python in @(Get-Command python.exe -All -ErrorAction SilentlyContinue)) {
        if ($python.Source -like '*\WindowsApps\*') { continue }
        & $python.Source -c 'import sys; sys.exit(sys.version_info < (3, 10) or sys.maxsize < 2**32)' *> $null
        if ($LASTEXITCODE -eq 0) { return $python.Source }
    }
}

function Test-TexLive {
    # O formato e o derradeiro que fai o instalador: sen el, quedou a medias
    @(Get-Command tlmgr.bat, kpsewhich.exe -ErrorAction SilentlyContinue).Count -eq 2 -and (& kpsewhich.exe --engine=luahbtex lualatex.fmt)
}

function Test-Component($Component) {
    Update-Path
    if ($Component.Test) { [bool](& $Component.Test) } else { [bool](Get-Command $Component.Program -ErrorAction SilentlyContinue) }
}

function Get-MissingTexPackages {
    $installed = @(& tlmgr.bat info --only-installed --data name)
    $texPackages.Split(' ') | Where-Object { $installed -notcontains $_ }
}

function Get-MissingComponents {
    # O que non atopa a conta que executa isto
    foreach ($component in $components) {
        if (-not (Test-Component $component)) { $component.Name }
    }
    if ((Get-Command tlmgr.bat -ErrorAction SilentlyContinue) -and (Get-MissingTexPackages)) { 'tex-packages' }
    if ($fonts | Where-Object { -not (Test-Path "$env:WINDIR\Fonts\$($_.File).*") }) { 'fonts' }
}
