-- latex-passes.lua — Aforra as pasadas de LaTeX que non cambiarían nada
--
-- Cada pasada le os ficheiros auxiliares que deixou a anterior (índice,
-- referencias) e escribe os seus. Se escribe o mesmo que leu, a seguinte daría o
-- mesmo resultado, sexa un PDF ou un erro. Pandoc non o mira (se hai índice, fai
-- sempre tres), así que as que sobran rematan aquí, antes de cargar paquetes e
-- fontes. A primeira pode partir dos da conversión anterior (aux_files.py).

-- Pandoc compila nun cartafol aparte, que LuaTeX di desde a versión 1.18
local dir = status.output_directory
for i, option in ipairs(arg) do
  if not dir and option:find('^%-%-?output%-directory$') then dir = arg[i + 1] end
end
if not dir then return end

-- Cambian aínda que non cambie nada do que se ve
local IRRELEVANT = {
  '[^\n]*\\mdpdfTocCache[^\n]*\n',      -- o ancho do índice que mediu toc-width.lua
  '[^\n]*@lastmaxnumwidth[^\n]*\n',     -- de KOMA-Script, que só o le con dynnumwidth
  'srcline={%d*},srcfile={%x*}',        -- de bookmark, para as súas mensaxes
}
local NOT_READ = { tex = true, log = true, pdf = true, final = true }

local base = dir .. '/' .. tex.jobname .. '.'

local function read(extension)
  local file = io.open(base .. extension, 'rb')
  if not file then return '' end
  local text = file:read('a')
  file:close()
  return text
end

local function auxiliaries()
  local texts = {}
  for name in lfs.dir(dir) do
    local extension = name:sub(1, #tex.jobname + 1) == tex.jobname .. '.'
      and name:sub(#tex.jobname + 2)
    if extension and not NOT_READ[extension] then
      local text = read(extension)
      for _, pattern in ipairs(IRRELEVANT) do text = text:gsub(pattern, '') end
      table.insert(texts, extension .. '\n' .. text)
    end
  end
  table.sort(texts)
  return table.concat(texts, '\n')
end

-- Pandoc só mira a última pasada, que é esta: ten que dicir e devolver o mesmo
local last = read('final')
if last ~= '' then
  texio.write('term and log', '\n' .. last)
  os.exit(last:find('Output written on', 1, true) and 0 or 1)
end

-- Aínda non hai PDF: o índice que se vai ler pode ser doutra conversión
mdpdf_first_run = not lfs.attributes(base .. 'pdf')

local before = auxiliaries()
luatexbase.add_to_callback('wrapup_run', function()     -- os ficheiros xa están pechados
  if auxiliaries() == before then
    local file = io.open(base .. 'final', 'wb')
    if file then file:write(read('log')):close() end
  end
end, 'md2pdf: pasada definitiva')
