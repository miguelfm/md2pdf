-- emoji.lua — Os emojis no PDF
--
-- A letra do documento non ten emojis. No texto pasan a ser iconas de
-- FontAwesome5, vectoriais e coa cor do modo (normal, --print, --night), que
-- define md2pdf-preamble.tex. No código, onde non poden ir ordes de LaTeX, un
-- equivalente en texto.
--
-- Vai antes de auto-table-widths.lua, que mide as celas. Só actúa en LaTeX; os
-- navegadores e Word amosan os emojis.
--
-- Traballa sobre o documento xa lido por Pandoc: así non toca o destino das
-- ligazóns, os atributos, os comentarios nin as matemáticas.

if not FORMAT:match('latex') then return {} end

-- Orde da icona e texto para o código. O selector de variante (U+FE0F) que
-- levan algúns, como ⚠️, quítase antes de buscar.
local ICONS = {
  ['⚠'] = { 'iconwarning', '[!]' },   ['💡'] = { 'icontip', '(i)' },
  ['📘'] = { 'iconinfo', '(i)' },      ['❌'] = { 'iconerror', '[X]' },
  ['✅'] = { 'iconok', '[OK]' },       ['✓'] = { 'iconcheck', '[OK]' },
  ['🔴'] = { 'iconerror', '(!)' },     ['🐛'] = { 'iconbug', '[bug]' },
  ['🖥'] = { 'icondesktop', '[PC]' },  ['🌐'] = { 'iconglobe', '[Web]' },
  ['▶'] = { 'iconplay', '[>]' },      ['⏹'] = { 'iconstop', '[stop]' },
  ['📝'] = { 'iconnote', '[nota]' },   ['🔒'] = { 'iconlock', '[lock]' },
  ['🔑'] = { 'iconkey', '[key]' },     ['📂'] = { 'iconfolder', '[dir]' },
  ['📁'] = { 'iconfolder', '[dir]' },  ['🚀'] = { 'iconrocket', '[!]' },
  ['⚙'] = { 'icongear', '[cfg]' },    ['🎯'] = { 'icontarget', '[obj]' },
  ['💻'] = { 'iconpc', '[PC]' },       ['✏'] = { 'iconpencil', '[ex]' },
  ['🏆'] = { 'icontrophy', '[reto]' }, ['⛔'] = { 'iconban', '[NO]' },
}
-- Un carácter dos bloques nos que están todos eles (E2 xx xx e F0 xx xx xx).
local CANDIDATE = '[\xE2\xF0][\x80-\xBF]+'
local VARIANT = '\xEF\xB8\x8F'

-- O texto sen as variantes dos emojis coñecidos, ou nil se non leva ningún.
local function with_icons(text)
  local found = false
  text = text:gsub('(' .. CANDIDATE .. ')(' .. VARIANT .. ')', function(char, variant)
    return ICONS[char] and char or char .. variant
  end)
  for char in text:gmatch(CANDIDATE) do
    if ICONS[char] then found = true; break end
  end
  return found and text or nil
end

local function as_text(text)
  text = with_icons(text)
  return text and (text:gsub(CANDIDATE, function(char)
    return ICONS[char] and ICONS[char][2]
  end))
end

local function as_latex(text)
  text = with_icons(text)
  return text and (text:gsub(CANDIDATE, function(char)
    return ICONS[char] and '\\' .. ICONS[char][1] .. '{}'
  end))
end

-- Nas cabeceiras a icona só vale para a páxina: nos marcadores do PDF, que son
-- texto, \texorpdfstring déixaa baleira.
local function as_inlines(text, in_heading)
  text = with_icons(text)
  if not text then return nil end
  local out, pending = pandoc.Inlines({}), 1
  for start, char, stop in text:gmatch('()(' .. CANDIDATE .. ')()') do
    if ICONS[char] then
      if start > pending then out:insert(pandoc.Str(text:sub(pending, start - 1))) end
      local latex = '\\' .. ICONS[char][1] .. '{}'
      if in_heading then latex = '\\texorpdfstring{' .. latex .. '}{}' end
      out:insert(pandoc.RawInline('latex', latex))
      pending = stop
    end
  end
  if pending <= #text then out:insert(pandoc.Str(text:sub(pending))) end
  return out
end

-- O espazo que segue á icona vai con ela: solto, quedaría no marcador.
local function join_spaces(inlines)
  local out = pandoc.Inlines({})
  for _, inline in ipairs(inlines) do
    local last = out[#out]
    if inline.t == 'Space' and last and last.t == 'RawInline'
       and last.text:match('^\\texorpdfstring{\\icon%a+{}}{}$') then
      last.text = last.text:gsub('}{}$', '\\ }{}')
    else
      out:insert(inline)
    end
  end
  return out
end

local function code(element)
  local text = as_text(element.text)
  if not text then return nil end
  element.text = text
  return element
end

-- O rótulo de actividade e o LaTeX de quen escribe chegan xa en bruto.
local function raw(element)
  local text = element.format:match('tex$') and as_latex(element.text)
  if not text then return nil end
  element.text = text
  return element
end

local in_heading = {
  Str = function(str) return as_inlines(str.text, true) end,
  Code = code,
  Inlines = join_spaces,
}

-- O título e o autor imprímense e van ás propiedades do PDF.
local function metadata(meta)
  for _, key in ipairs({ 'title', 'author', 'subject', 'keywords' }) do
    local value = meta[key]
    if type(value) == 'string' and with_icons(value) then
      value = pandoc.Inlines(value)
    end
    if pandoc.utils.type(value) == 'Inlines' then
      meta[key] = pandoc.Span(value):walk(in_heading).content
    end
  end
  return meta
end

return {
  { Meta = metadata },
  { traverse = 'topdown',
    Header = function(header) return header:walk(in_heading), false end,
    Str = function(str) return as_inlines(str.text, false) end,
    Code = code, CodeBlock = code, RawInline = raw, RawBlock = raw },
}
