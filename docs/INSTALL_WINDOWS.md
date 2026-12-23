# Installing md2pdf on Windows 11

This guide covers the PDF, HTML, and DOCX conversion environment on Windows 11. HTML and DOCX do not require LaTeX, but the assisted scripts below install a full PDF-capable environment.

## Assisted installation

Requirements: Windows 11, PowerShell, internet access, and an administrator account or its credentials. Nothing else has to be installed beforehand.

Clone the repository, or download and extract its ZIP, wherever you like. From its root directory, in a **normal PowerShell**, not an elevated one:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\windows\02-user.ps1
```

If something is missing, Windows asks for permission once and a second window installs it for every account of the computer. Then the script goes on by itself. On a clean Windows 11 with a fast connection, everything takes about five minutes and 2.5 GB of disk space:

1. **Programs**, through [winget](https://learn.microsoft.com/windows/package-manager/winget/), the package manager of Windows 11: Python, Pandoc, Graphviz, D2, Node.js, SumatraPDF, and the Visual C++ runtime. Whatever your account can already use is left as it is, however it was installed.
2. **TeX Live**, which is not in winget, with its own installer: the basic scheme and, through `tlmgr`, the packages that md2pdf uses, and the static **fonts** Source Sans 3, Source Serif 4, Source Code Pro, and JetBrains Mono from their official releases. md2pdf uses Source Code Pro for monospaced text; JetBrains Mono is there for your own configurations.
3. **Mermaid CLI** through npm, for your account, with the browser that it uses.
4. **md2pdf** itself, with `install-md2pdf.py`: it creates a private Python environment with the optional libraries, adds to your `PATH` what is missing from it, and converts [scripts/proba.md](../scripts/proba.md), which has one diagram of each kind, into PDF, DOCX, and HTML to check that everything works.

Open a new terminal afterwards. You can delete the downloaded repository: the installation does not depend on it.

Add `-NoMermaid` to do without Node.js and Mermaid, which take half of that space. Edge then draws the [SVG images](README.md#svg-images), about 2 s each the first time, instead of the browser of Mermaid, which is much faster. Run the script again whenever you want: it only installs what is missing, so it also repairs an incomplete installation or one made with an older version of the scripts.

### Which command to use in each terminal

| Terminal | Command |
|---|---|
| PowerShell, `cmd`, `make`, scripts | `md2pdf`, or `md2pdf.cmd` where the extension is required |
| Git Bash | `md2pdf`; `md2pdf.cmd` also works, except with file names that contain `&` |

The launchers are `%LOCALAPPDATA%\md2pdf\md2pdf.cmd` and, for Git Bash, `%LOCALAPPDATA%\md2pdf\bin\md2pdf`.

### If something fails

- The script ends with the list of what could not be installed, and md2pdf is installed anyway. Run it again to retry.
- The output of the elevated window is kept in `%TEMP%\md2pdf-instalador\01-system.log`.
- `Executa este script nun PowerShell normal`: the terminal is elevated. Open one that is not; the script asks for permission when it needs it.
- Download failures: check network and proxy access to winget (`cdn.winget.microsoft.com` and the site of each program), CTAN, GitHub, npm, and PyPI.
- `winget non funciona`: some customized Windows images do not include it. Install [App Installer](https://aka.ms/getwinget) from Microsoft and run the script again.
- `This operation is disabled by Group Policy`, in `01-system.log`: the organization that manages the computer does not allow winget. Its administrator has to allow it, or install the programs.
- Without administrator credentials, the programs cannot be installed. If Python and Pandoc are already there, md2pdf is installed with whatever is available.
- `01-system.ps1` can also be run on its own, in an administrator PowerShell, for example to prepare a classroom computer for all its accounts. Each person then runs `02-user.ps1`.
- TeX Live is frozen every spring. If yours is from a previous year, its packages come from the [TeX Live archive](https://www.tug.org/historic/).

## Manual installation

The following steps explain the components individually. They are an alternative to the assisted setup.

### 1. Base software

In **PowerShell as Administrator**:

```powershell
foreach ($id in 'Microsoft.VCRedist.2015+.x64', 'Python.Python.3.14', 'JohnMacFarlane.Pandoc', 'Graphviz.Graphviz', 'Terrastruct.D2', 'SumatraPDF.SumatraPDF') {
    winget install --id $id --exact --source winget --scope machine
}
```

`--scope machine` installs for every account; without it, only the administrator who installs some of these programs can use them. PyMuPDF, one of the Python libraries, needs the Visual C++ runtime. Graphviz and D2 draw their respective diagrams. SumatraPDF is useful for previewing because it can reload a regenerated PDF without holding a blocking file lock.

Do not use the Python from the Microsoft Store: it keeps its files where other programs cannot see them, and the installer refuses it.

The Graphviz installer leaves `dot` out of the `PATH`. md2pdf looks for it in its usual directory, and `install-md2pdf.py` adds that directory to your `PATH`.

[SVG images](README.md#svg-images) need nothing else: Microsoft Edge draws them, or the browser that Mermaid CLI installs.

### 2. TeX Live

In an administrator PowerShell:

```powershell
curl.exe -L -o "$env:TEMP\install-tl.zip" https://mirror.ctan.org/systems/texlive/tlnet/install-tl.zip
tar.exe -xf "$env:TEMP\install-tl.zip" -C $env:TEMP
& (Get-Item "$env:TEMP\install-tl-*\install-tl-windows.bat") -no-gui -no-interaction -scheme basic -no-doc-install -no-src-install
```

Leave out the options after `-no-interaction` for the complete TeX Live, which includes every package but takes several GB and much longer. Reopen the terminal afterward and verify:

```powershell
lualatex --version
tlmgr --version
```

### 3. TeX packages

Run system-wide TeX package installation from an administrator PowerShell. A full TeX Live already includes everything. On a smaller one, this list completes `scheme-basic`; it was obtained by recording every file LuaLaTeX opens for a document that uses all md2pdf features:

```powershell
tlmgr install attachfile2 booktabs caption embedfile enumitem float fontawesome5 footnotehyper framed fvextra hyphen-english hyphen-galician hyphen-spanish koma-script lineno lua-ul luacolor lualatex-math luatexbase microtype multirow needspace pdfcol pdfcrop polyglossia ragged2e setspace stix2-otf tcolorbox tikzfill unicode-math upquote xurl
```

For a missing `xxx.sty`, search its owning package and install it:

```powershell
tlmgr search --global --file xxx.sty
tlmgr install package-name
```

To inspect or update installed packages:

```powershell
tlmgr update --list
tlmgr update --all
```

### 4. Node.js and Mermaid CLI — optional

Mermaid CLI (`mmdc`) renders Mermaid fences. Without it, blocks remain code with a warning; strict mode fails. To install, use administrator PowerShell for Node.js:

```powershell
winget install --id OpenJS.NodeJS.LTS --exact --source winget --scope machine
```

Reopen a normal terminal, then install the user-facing renderer:

```powershell
npm install -g --allow-scripts=puppeteer @mermaid-js/mermaid-cli
mmdc --version
```

Puppeteer/Chromium download and first-run behavior depend on the installed Mermaid package. Rendering can require a substantial browser download; md2pdf also uses that browser for [SVG images](README.md#svg-images). Drawn diagrams are kept in `%LOCALAPPDATA%\md2pdf\cache\diagrams`.

### 5. Fonts

Install static fonts **for all users** so LuaLaTeX can find them. Download Source Serif 4, Source Sans 3, and Source Code Pro:

```powershell
Start-Process "https://fonts.google.com/specimen/Source+Serif+4"
Start-Process "https://fonts.google.com/specimen/Source+Sans+3"
Start-Process "https://fonts.google.com/specimen/Source+Code+Pro"
```

JetBrains Mono is optional for custom font configurations:

```powershell
Start-Process "https://www.jetbrains.com/lp/mono/"
```

Extract each ZIP, select the static `.ttf` files (often in `static/`; JetBrains uses `fonts/ttf/`), then choose **Show more options → Install for all users**. Avoid assuming variable-font files at the archive root are the static set. Windows Settings → Personalization → Fonts offers another installation interface; confirm that the intended all-user installation is available to LuaLaTeX.

An administrator PowerShell alternative, with paths adjusted to your extracted archives:

```powershell
$downloads = "$env:USERPROFILE\Downloads"

Get-ChildItem "$downloads\Source_Serif_4\static", "$downloads\Source_Sans_3\static", "$downloads\Source_Code_Pro\static", "$downloads\JetBrainsMono\fonts\ttf" -Filter "*.ttf" -ErrorAction SilentlyContinue | ForEach-Object {
    Copy-Item $_.FullName "C:\Windows\Fonts\" -Force
    New-ItemProperty -Path "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts" -Name "$($_.BaseName) (TrueType)" -Value $_.Name -PropertyType String -Force | Out-Null
    Write-Host "Installed $($_.Name)"
}
```

Archive directory names can differ. Inspect them before using the command. Refresh LuaLaTeX's cache:

```powershell
luaotfload-tool --update --force
luaotfload-tool --find="Source Serif 4"
luaotfload-tool --find="Source Sans 3"
luaotfload-tool --find="Source Code Pro"
```

Each lookup should report a found font. md2pdf prefers Source Sans 3 / Source Sans Pro for sans, Source Serif 4 / Source Serif Pro for serif, and currently selects Source Code Pro for mono. STIX Two Math is provided by the TeX `stix2-otf` package.

### 6. Check the environment

```powershell
echo '# Test' | pandoc --pdf-engine=lualatex -V "mainfont=Source Serif 4" -V "sansfont=Source Sans 3" -V "monofont=Source Code Pro" -V fontsize=13pt -s -o test.pdf 2>&1
```

A successful conversion checks the basic Pandoc/LuaLaTeX/font setup. It is not a full test of every md2pdf filter.

### 7. Install md2pdf

Keep the **complete checkout**, including the `md2pdf/` package, templates, preamble, theme, syntax definition, Lua filters, and installer. The installer stops if any file is missing. For example:

```powershell
cd C:\Users\YourUser\Projects\md2pdf
python install-md2pdf.py
```

If the Python you use lacks any of the optional libraries, the installer creates a private environment with all of them in `%LOCALAPPDATA%\md2pdf\venv`. It also adds to the `PATH` of your account the launcher directories and those of Graphviz, TeX Live, npm, and SumatraPDF if they are missing. Use `--no-path` to leave the `PATH` alone, and `--check` to convert a sample document at the end.

If files were downloaded individually with unwanted `.txt` extensions, restore their repository names before installing; cloning or extracting a repository ZIP avoids that problem.

Reopen the terminal:

```powershell
md2pdf --help
```

### 8. Convert and preview

```powershell
md2pdf document.md --lang en
Start-Process sumatrapdf document.pdf
```

The first compilation can be slower while LuaLaTeX builds font caches. SumatraPDF can refresh the view when the file is regenerated.

### 9. Everyday use

```powershell
# Default PDF
md2pdf notes.md --lang en

# Separate PDF title page
md2pdf notes.md --lang en --titlepage

# Disable callouts or decimal alignment
md2pdf notes.md --lang en --no-callouts
md2pdf notes.md --lang en --no-decimal-align

# Multiple files or an explicit output
md2pdf *.md --lang en
md2pdf notes.md --lang en -o output.pdf

# Self-contained HTML and editable Word output
md2pdf notes.md --lang en -e html
md2pdf notes.md --lang en -e docx
```

The document-language default remains Galician (`gl`). `--lang en` does not translate your text or all built-in labels/messages.

## Troubleshooting

### `No counter 'none' defined`

This can occur with newer Pandoc/longtable combinations. The current `md2pdf.latex` contains the project's compatibility fix. Update the checkout and reinstall all assets:

```powershell
python install-md2pdf.py
```

### Missing special characters / `UnicodeEncodeError`

A legacy Windows console encoding such as cp1252 cannot represent every Unicode character; md2pdf then writes `?` in its messages, and the documents are not affected. To see the messages in full, enable Python UTF-8 mode for the user, then reopen the terminal:

```powershell
[Environment]::SetEnvironmentVariable("PYTHONUTF8", "1", "User")
```

### Graphviz diagrams at full width, or `UnicodeDecodeError` from `pdfinfo`

Cairo 1.18 in Graphviz for Windows stores the page of a diagram in a compressed object stream, so md2pdf cannot read its size directly. It measures it with PyMuPDF and, failing that, with Poppler's `pdfinfo`. `pdfinfo` writes the creation date with the localized time zone in the ANSI code page (`Hora estándar romance` in cp1252), which Python's UTF-8 mode cannot decode. Before the fix, a reader thread printed `UnicodeDecodeError: 'utf-8' codec can't decode byte 0xe1` and the diagram silently fell back to the full text width. Update the checkout and reinstall:

```powershell
python install-md2pdf.py
```

The installer provides PyMuPDF. Install the `pdfcrop` TeX package from an administrator PowerShell, so that diagrams are cropped as on Linux:

```powershell
tlmgr install pdfcrop
```

### `File 'xxx.sty' not found`

Search/install the owning package with `tlmgr`; for `ragged2e.sty`:

```powershell
tlmgr install ragged2e
```

### `Font 'Source ...' not found`

Confirm an all-user static-font installation and refresh the font cache:

```powershell
luaotfload-tool --update --force
luaotfload-tool --find="Source Serif 4"
```

### `Permission denied` when writing a PDF

Some PDF viewers lock files. Close the document or use a viewer such as SumatraPDF that permits replacement.

### `Error producing PDF`, but a file exists

A nonempty file alone does **not** establish that the build is valid. Inspect the error, check that the file was freshly generated, open it, and review its pages before distributing it. A `Missing character` message can indicate unsupported emoji or unavailable glyphs.

### `TeX capacity exceeded` or a hung build

A recursive `p{}` redefinition such as `\newcolumntype{p}[1]{...p{#1}}` can loop with LuaLaTeX/fontspec/polyglossia. Do not add it to the preamble; the table filter handles top alignment.

md2pdf stops a conversion after ten minutes. Change the limit with `--timeout`, in seconds.

### `Undefined control sequence`

Check the reported command, document structure, and whether the expected preamble/filter assets are installed. Reinstall after updating the checkout. An unclosed source block can also cause misleading downstream LaTeX errors.

### `md2pdf`, `dot`, `lualatex`, or another command is not found

A terminal, or an editor such as VS Code, keeps the `PATH` it had when it was opened. Close it and open it again after installing something.

md2pdf itself does not depend on that: it also reads the current `PATH` of the system and of your account, and looks for Graphviz, TeX Live, and npm programs in their usual directories. If it still reports that one is missing, run the installer again; it lists what it finds and how to install the rest:

```powershell
python install-md2pdf.py --check
```

### `curl` rejects `-L`

Windows PowerShell may alias `curl` to `Invoke-WebRequest`. Call the native executable explicitly:

```powershell
curl.exe -L -o archive.zip "https://example.com/archive.zip"
```

### `No hyphenation patterns were loaded for` Galician

The default language is Galician; install its patterns even if you are testing the default command:

```powershell
tlmgr install hyphen-galician
```

### Administrator operations

Use Windows+X → **Terminal (Admin)**, or `Start-Process powershell -Verb RunAs`. Font and system-wide TeX installation require elevation; user setup and the md2pdf launcher should normally run as your usual user.

To inspect the current PowerShell session's package-install commands:

```powershell
Get-History | Where-Object { $_.CommandLine -like "tlmgr install*" }
```

For deliberate maintenance, review the changes requested by your package manager:

```powershell
winget upgrade --all
tlmgr update --all
```

Older versions of the installation scripts used Chocolatey. Its programs keep working, and the scripts leave them alone. To move one to winget, remove it with `choco uninstall` and run `02-user.ps1` again.

## Differences from Arch Linux

| Component | Arch Linux | Windows 11 |
|---|---|---|
| Package manager | `pacman` | winget; `tlmgr` for TeX |
| TeX | Distribution packages | TeX Live plus `tlmgr` |
| Mermaid | `mermaid-cli` | Node.js plus npm Mermaid CLI |
| Graphviz, D2 | `graphviz`, `d2` | winget `Graphviz.Graphviz`, `Terrastruct.D2` |
| SVG images | Browser or `librsvg` | Edge, already installed |
| Fonts | System font packages | Static font files installed for all users |
| Current code font | Source Code Pro | Source Code Pro |
| Math font | `otf-stix` | `stix2-otf` |
| PDF preview | Okular / Zathura / Evince | SumatraPDF |
| Launcher | `~/.local/bin/md2pdf` | `%LOCALAPPDATA%\md2pdf\md2pdf.cmd` |
| Shell | Bash / Fish / Zsh | PowerShell |
| `curl` | Usually the native executable | Use `curl.exe` to bypass the PowerShell alias |

## TeX distribution choice

The documented Windows workflow uses **TeX Live**, matching the project's tested setup. Other distributions, including MiKTeX, are not covered by these installation steps. Package names, update policies, and administrator requirements differ.

## Other renderers and validation

The installer reports missing components and pins the Python interpreter in the launchers. Run it again after changing or removing that Python. See [DIAGRAMS.md](DIAGRAMS.md) for validation levels, caching, and strict mode, and [VEGA-LITE.md](VEGA-LITE.md) for chart data restrictions. Damaged cache entries are regenerated automatically.

## Uninstall

```powershell
python install-md2pdf.py --remove
```

It removes the program, its private Python environment, its cache, and its `PATH` entries. The programs stay; remove those you do not need in **Settings → Apps** or with `winget uninstall`. TeX Live has its own uninstaller, `C:\texlive\2026\tlpkg\installer\uninst.bat`.
