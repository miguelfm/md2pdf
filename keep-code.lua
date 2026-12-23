-- keep-code.lua — Onde pode partir un bloque de código, só na saída LaTeX.
-- KeepCodeBlock mantén xuntos os curtos, e LongCodeBlock marca os que non caben
-- nunha páxina, que teñen que poder partir tamén dentro doutra caixa.
-- code-keep-lines: máximo de liñas de fonte (incluídas as baleiras).
-- Por defecto 12; 0 desactiva a protección. Como en compact-code.lua,
-- os metadatos procésanse antes dos bloques e consérvase o CodeBlock
-- para os filtros seguintes e para o resaltado do escritor de Pandoc.

local threshold = 12
-- O que cabe nunha páxina, medido no PDF: liñas e caracteres por liña. Desde a
-- segunda liña na que se parte unha longa, tres caracteres menos.
local NORMAL = { lines = 48, chars = 70 }
local COMPACT = { lines = 57, chars = 76 }
local PROPORTIONAL = { lines = 52, chars = 76 }

local function get_meta(meta)
  local value = meta['code-keep-lines']
  if value ~= nil then
    threshold = tonumber(pandoc.utils.stringify(value)) or 12
  end
  return meta
end

local function process_codeblock(block)
  if not FORMAT:match('latex') then return nil end

  local page = block.classes:includes('compact-proportional') and PROPORTIONAL
    or block.classes:includes('compact') and COMPACT or NORMAL
  local lines, printed = 0, 0
  for line in (block.text .. '\n'):gmatch('(.-)\n') do
    local rest = (utf8.len(line) or #line) - page.chars
    lines = lines + 1
    printed = printed + 1 + math.max(0, math.ceil(rest / (page.chars - 3)))
  end
  local environment = printed > page.lines and 'LongCodeBlock'
    or lines <= threshold and 'KeepCodeBlock'
  if not environment then return nil end

  return {
    pandoc.RawBlock('latex', '\\begin{' .. environment .. '}'),
    block,
    pandoc.RawBlock('latex', '\\end{' .. environment .. '}')
  }
end

return {
  { Meta = get_meta },
  { CodeBlock = process_codeblock }
}
