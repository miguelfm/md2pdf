-- raw-html.lua — O HTML que vai mesturado co Markdown
--
-- 1. <br> pasa a ser un salto de liña de Pandoc. Os escritores LaTeX e DOCX
--    descartan o HTML en bruto, pero saben compoñer un salto, tamén dentro das
--    celas das táboas. En HTML queda como está. Ten que ir antes de
--    auto-table-widths.lua, que mide as celas liña a liña, e de
--    small-table.lua, que as converte en LaTeX.
--
-- 2. Avisa do que vai desaparecer. O que se le coma unha etiqueta non sae en
--    ningún formato, aínda que quen escribe quixese citala:
--      - `List<String>` sen acentos graves queda en «List»;
--      - `<?php` sen eles traga todo ata o seguinte «>», aínda que estea varios
--        parágrafos máis adiante;
--      - unha etiqueta que se abre e non se pecha, como «a etiqueta <table>»;
--      - no PDF e no DOCX, tampouco saen <img>, <iframe> e semellantes.

local IS_HTML = FORMAT:match('html') ~= nil
local MAX_SHOWN = 60
-- pandoc.log existe desde Pandoc 3.2
local log_warn = pandoc.log and pandoc.log.warn
  or function(message) io.stderr:write('[WARNING] ' .. message .. '\n') end

local function set(names)
  local result = {}
  for name in names:gmatch('%S+') do result[name] = true end
  return result
end

-- Elementos que envolven texto: a etiqueta non sae, pero o texto si.
local PAIRED = set([[
  a abbr address article aside b bdi bdo blockquote body button caption center
  cite code colgroup data datalist dd del details dfn dialog div dl dt em
  fieldset figcaption figure font footer form h1 h2 h3 h4 h5 h6 head header html
  i ins kbd label legend li main map mark menu meter nav ol optgroup option
  output p picture pre progress q s samp section select slot small span strong
  sub summary sup table tbody td template tfoot th thead time title tr u ul var
]])
local VOID = set('area base br col hr link meta param source track wbr')
-- Contido que só existe en HTML.
local ONLY_HTML = set([[
  audio canvas embed iframe img input math object script style svg textarea video
]])

local lost = {}         -- o que desaparece, na orde do documento
local balance = {}      -- aperturas menos peches de cada elemento
local first_tag = {}    -- primeira apertura de cada elemento
local order = {}

local function excerpt(text)
  text = text:gsub('%s+', ' ')
  if (utf8.len(text) or #text) <= MAX_SHOWN then return text end
  return text:sub(1, utf8.offset(text, MAX_SHOWN + 1) - 1) .. '…'
end

local function count(name, tag)
  if not balance[name] then
    balance[name] = 0
    first_tag[name] = tag
    table.insert(order, name)
  end
  if tag:match('^</') then
    balance[name] = balance[name] - 1
  elseif not tag:match('/>$') then
    balance[name] = balance[name] + 1
  end
end

local function is_lost(tag, name)
  if tag:match('^<%?') then return true end
  if tag:match('^</') or PAIRED[name] or VOID[name] then return false end
  -- Os fillos dun <svg> ou <math> van co seu pai, do que xa se avisa.
  if (balance.svg or 0) > 0 or (balance.math or 0) > 0 then return false end
  if ONLY_HTML[name] then return not IS_HTML end
  return not name:find('-', 1, true)    -- <meu-widget> envolve o seu texto
end

local function is_break(inline)
  return inline.t == 'RawInline' and inline.format:match('^html')
    and inline.text:match('^<[bB][rR]%s*/?>$')
end

local function is_space(inline)
  return inline and (inline.t == 'Space' or inline.t == 'SoftBreak')
end

-- Os espazos que rodean o <br> sobran: na liña nova sairían como sangría.
local function convert_breaks(inlines)
  if IS_HTML or not inlines:find_if(is_break) then return nil end
  local result = pandoc.Inlines({})
  for _, inline in ipairs(inlines) do
    local last = result[#result]
    if is_break(inline) then
      if is_space(last) then result:remove() end
      result:insert(pandoc.LineBreak())
    elseif not (is_space(inline) and last and last.t == 'LineBreak') then
      result:insert(inline)
    end
  end
  return result
end

local function check(raw)
  if not raw.format:match('^html') then return nil end
  local text = raw.text
  if text:match('^%s*<!') then return nil end    -- comentarios e DOCTYPE

  -- A primeira etiqueta di que é o elemento; as outras só se contan, porque
  -- un bloque pode traer enteiros <svg>, <script> ou unha táboa.
  local first = true
  for tag in text:gmatch('<[^>]*>?') do
    local name = (tag:match('^</?(%a[%w:-]*)') or ''):lower()
    if first and is_lost(tag, name) then table.insert(lost, excerpt(text)) end
    if PAIRED[name] or ONLY_HTML[name] then count(name, tag) end
    first = false
  end
  return nil
end

local function report()
  for _, name in ipairs(order) do
    if PAIRED[name] and balance[name] > 0 then
      table.insert(lost, excerpt(first_tag[name]))
    end
  end
  local seen = {}
  for _, text in ipairs(lost) do
    if not seen[text] then
      seen[text] = true
      log_warn('non sae no documento, porque se le coma HTML: ' .. text
        .. ' (se é código, vai entre acentos graves)')
    end
  end
end

return {
  { traverse = 'topdown', Inlines = convert_breaks, RawInline = check, RawBlock = check },
  { Pandoc = function() report() end },
}
