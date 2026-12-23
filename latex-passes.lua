-- latex-passes.lua — Aforra as pasadas de LaTeX que non cambiarían nada
--
-- Cada pasada le os ficheiros auxiliares que deixou a anterior (índice,
-- referencias) e escribe os seus. Pandoc non mira se fai falta outra: se hai
-- índice, fai sempre tres. Cando unha vai ler o mesmo que leu a anterior, o PDF
-- que hai xa é o definitivo, e remata aquí, antes de cargar paquetes e fontes.

-- Pandoc compila nun cartafol temporal, que LuaTeX di desde a versión 1.18
local dir = status.output_directory
for i, option in ipairs(arg) do
  if not dir and option:find('^%-%-?output%-directory$') then dir = arg[i + 1] end
end
if not dir then return end

-- Cambian na segunda pasada sen que cambie o documento: o ancho do índice que
-- xa mediu toc-width.lua, e un de KOMA-Script que só se le con dynnumwidth.
local IRRELEVANT = { '\\mdpdfTocCache[^\n]*\n', '[^\n]*@lastmaxnumwidth[^\n]*\n' }
local NOT_READ = { tex = true, log = true, pdf = true, passes = true, warnings = true }

local base = dir .. '/' .. tex.jobname .. '.'

local function read(extension)
  local file = io.open(base .. extension, 'rb')
  if not file then return '' end
  local text = file:read('a')
  file:close()
  return text
end

local function write(extension, text)
  local file = io.open(base .. extension, 'wb')
  if file then file:write(text):close() end
end

local extensions = {}
for name in lfs.dir(dir) do
  local extension = name:sub(1, #tex.jobname + 1) == tex.jobname .. '.'
    and name:sub(#tex.jobname + 2)
  if extension and not NOT_READ[extension] then table.insert(extensions, extension) end
end
table.sort(extensions)

local state = {}
for _, extension in ipairs(extensions) do
  local text = read(extension)
  for _, pattern in ipairs(IRRELEVANT) do text = text:gsub(pattern, '') end
  table.insert(state, extension .. '\n' .. text)
end
state = md5.sumhexa(table.concat(state, '\n'))

if read('passes') == state then
  -- Os avisos sácaos Pandoc do que di a última pasada, que é esta
  texio.write('term and log', '\n' .. read('warnings'))
  os.exit(0)
end
os.remove(base .. 'passes')

-- Só conta unha pasada que rematase o PDF: se falla, Pandoc fai igual as demais,
-- e teñen que fallar tamén.
luatexbase.add_to_callback('wrapup_run', function()      -- o rexistro xa está pechado
  local log = read('log')
  if log:find('Output written on', 1, true) then
    write('warnings', log)
    write('passes', state)
  end
end, 'md2pdf: datos para a pasada seguinte')
