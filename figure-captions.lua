-- figure-captions.lua — Figuras e táboas: identificador, número e referencias
--
--   1. Unha imaxe seguida do parágrafo «*Figura N. Texto*» é unha figura co seu
--      pé. O número escrito a man retírase, porque se pon só.
--   2. O identificador que queda como texto no pé, {#fig:x} ou {#tbl:x}, pasa
--      ao elemento.
--   3. @fig:x e @tbl:x son «figura 3» e «táboa 2», coa súa ligazón. Con
--      maiúscula, @Fig:x, «Figura 3». @tab:x equivale a @tbl:x.
--
-- En LaTeX os números ponos \caption; en HTML e DOCX, este filtro. Vai antes de
-- small-table.lua, que converte as táboas en LaTeX.

local stringify = pandoc.utils.stringify
local IS_LATEX = FORMAT:match('latex') ~= nil
local IS_HTML = FORMAT:match('html') ~= nil
-- pandoc.log existe desde Pandoc 3.2
local log_warn = pandoc.log and pandoc.log.warn
  or function(message) io.stderr:write('[WARNING] ' .. message .. '\n') end

local NOUNS = { figure = 'Figura', table = 'Táboa' }
local CAPTION_CHARS = 80  -- letras por liña dun pé de figura no PDF
local counters = { figure = 0, table = 0 }
local refs = {}           -- identificador → { target, kind, number }

-- ── Identificadores ──────────────────────────────────────────

local function reference_kind(id)
  id = id:lower()
  if id:match('^fig:') then return 'figure' end
  if id:match('^tbl:') or id:match('^tab:') then return 'table' end
  return nil
end

local function canonical(id)
  return (id:gsub('^%u', string.lower):gsub('^tab:', 'tbl:'))
end

-- Retira o identificador escrito como texto, {#fig:x}, ou nun Span, buscando
-- desde o final, e devólveo. `kind` limita a busca a un tipo de referencia.
local function take_identifier(inlines, kind)
  local function accepted(id)
    return id and id ~= '' and (not kind or reference_kind(id) == kind)
  end
  for i = #inlines, 1, -1 do
    local inline = inlines[i]
    if inline.t == 'Str' then
      local id = inline.text:match('{#([%w%-_:]+)}')
      if accepted(id) then
        local rest = inline.text:gsub('%s*{#[%w%-_:]+}%s*', '')
        if rest ~= '' then
          inlines[i] = pandoc.Str(rest)
        else
          inlines:remove(i)
          if i > 1 and inlines[i - 1].t == 'Space' then inlines:remove(i - 1) end
        end
        return id
      end
    elseif inline.t == 'Span' and accepted(inline.identifier) then
      inlines:remove(i)
      for k = #inline.content, 1, -1 do inlines:insert(i, inline.content[k]) end
      return inline.identifier
    end
  end
  return ''
end

-- ── Imaxe e parágrafo do pé → figura ─────────────────────────

local function is_image(block)
  return block and block.t == 'Para' and block.content[1]
    and block.content[1].t == 'Image'
end

local function is_caption(block)
  return block and block.t == 'Para' and block.content[1]
    and block.content[1].t == 'Emph'
    and stringify(block.content[1]):match('^Figura%s+%d+%.') ~= nil
end

local function is_raw(block)
  return block and block.t == 'RawBlock'
end

local function without_number(inlines)
  if #inlines >= 4 and inlines[1].t == 'Str' and inlines[1].text == 'Figura'
     and inlines[2].t == 'Space'
     and inlines[3].t == 'Str' and inlines[3].text:match('^%d+%.$')
     and inlines[4].t == 'Space' then
    return pandoc.Inlines({ table.unpack(inlines, 5) })
  end
  return inlines
end

local function make_figure(image_block, caption_block)
  local image = image_block.content[1]
  local caption = caption_block.content[1].content
  -- O pé límpase sempre, aínda que o identificador xa estea na imaxe
  local in_caption = take_identifier(caption)
  local id = image.identifier
  for _, candidate in ipairs({ function() return take_identifier(image_block.content) end,
                               function() return in_caption end,
                               function() return take_identifier(caption_block.content) end }) do
    if id ~= '' then break end
    id = candidate()
  end
  -- Se quedase tamén na imaxe, o HTML levaría o identificador dúas veces.
  if image.identifier == id then image.identifier = '' end
  return pandoc.Figure({ pandoc.Plain({ image }) },
    { long = { pandoc.Plain(without_number(caption)) } }, pandoc.Attr(id))
end

local function join_captions(blocks)
  local out, i = pandoc.Blocks({}), 1
  while blocks[i] do
    local image, step = nil, 1
    if is_image(blocks[i]) and is_caption(blocks[i + 1]) then
      image, step = blocks[i], 2
    elseif is_raw(blocks[i]) and is_image(blocks[i + 1]) and is_raw(blocks[i + 2])
           and blocks[i].format == blocks[i + 2].format and is_caption(blocks[i + 3]) then
      -- A imaxe dun diagrama vai entre dous bloques que a centran
      image, step = blocks[i + 1], 4
    end
    out:insert(image and make_figure(image, blocks[i + step - 1]) or blocks[i])
    i = i + step
  end
  return out
end

local function clean_table(tbl)
  local last = tbl.caption.long[#tbl.caption.long]
  if last and last.content then
    local id = take_identifier(last.content, 'table')
    if tbl.identifier == '' then tbl.identifier = id end
  end
  return tbl
end

-- ── Números ──────────────────────────────────────────────────

local function add_label(caption, label)
  local first = caption.long[1]
  if not first or not first.content then return end
  local text = first.content
  if IS_HTML then
    first.content = {
      pandoc.Span(label, pandoc.Attr('', { 'caption-label' })), pandoc.Space(),
      pandoc.Span(text, pandoc.Attr('', { 'caption-text' })),
    }
  else
    text:insert(1, pandoc.Space())
    text:insert(1, pandoc.Strong(label))
    first.content = text
  end
end

-- Na páxina dunha figura, o preámbulo garda sitio para dúas liñas de pé. Se o pé
-- ten máis, unha imaxe tan alta coma a páxina ten que deixar o que falta.
local function leave_room(figure, caption)
  local lines = math.ceil(utf8.len(caption) / CAPTION_CHARS)
  local content = figure.content[1] and figure.content[1].content
  if lines > 2 and content and content[1] and content[1].t == 'Image' then
    content:insert(1, pandoc.RawInline('latex',
      string.format('\\addtolength{\\textheight}{-%d\\baselineskip}', lines - 2)))
  end
end

-- Só leva número o que ten pé; o resto pode ser destino dunha ligazón.
local function register(kind)
  return function(element)
    local number
    local caption = stringify(element.caption.long)
    if caption ~= '' then
      counters[kind] = counters[kind] + 1
      number = counters[kind]
      if not IS_LATEX then
        add_label(element.caption, NOUNS[kind] .. ' ' .. number .. '.')
      elseif kind == 'figure' then
        leave_room(element, caption)
      end
    end
    if element.identifier ~= '' then
      refs[canonical(element.identifier)] =
        { target = element.identifier, kind = kind, number = number }
    end
    return element
  end
end

local function register_image(image)
  local kind = reference_kind(image.identifier)
  local key = canonical(image.identifier)
  if kind and not refs[key] then
    refs[key] = { target = image.identifier, kind = kind }
  end
  if IS_LATEX and image.identifier ~= '' then
    -- O escritor LaTeX descarta o identificador das imaxes: lévao un Span. Fóra
    -- do parágrafo, a áncora podería quedar na páxina anterior.
    local anchor = pandoc.Attr(image.identifier)
    image.identifier = ''
    return { pandoc.RawInline('latex', '\\leavevmode'), pandoc.Span({ image }, anchor) }
  end
end

-- Unha figura ou unha táboa escrita directamente en LaTeX, co seu \label.
local function register_labels(raw)
  if not IS_LATEX or not raw.format:match('tex$') then return end
  for id in raw.text:gmatch('\\label{([^}]+)}') do
    local kind = reference_kind(id)
    if kind then refs[canonical(id)] = { target = id, kind = kind, number = true } end
  end
end

-- ── Referencias ──────────────────────────────────────────────

local function reference(id)
  local found = refs[canonical(id)]
  if not found then
    if IS_HTML then
      -- A validación do HTML avisa destas referencias
      return pandoc.Span('@' .. id,
        pandoc.Attr('', { 'broken-crossref' }, { ['data-ref'] = id }))
    end
    log_warn('referencia sen destino: @' .. id)
    return pandoc.Str('@' .. id)
  end
  local noun = NOUNS[found.kind]
  if not id:match('^%u') then noun = noun:lower() end
  if IS_LATEX and found.number then
    return pandoc.RawInline('latex', '\\hyperref[' .. found.target .. ']{' .. noun
      .. '~\\ref*{' .. found.target .. '}}')
  end
  return pandoc.Link(noun .. (found.number and ' ' .. found.number or ''),
    '#' .. found.target, '', pandoc.Attr('', IS_HTML and { 'crossref' } or {}))
end

local function resolve(cite)
  local any = false
  for _, citation in ipairs(cite.citations) do
    any = any or reference_kind(citation.id) ~= nil
  end
  if not any then return nil end

  local out = pandoc.Inlines({})
  for i, citation in ipairs(cite.citations) do
    if i > 1 then out:extend({ pandoc.Str(','), pandoc.Space() }) end
    if #citation.prefix > 0 then
      out:extend(citation.prefix)
      out:insert(pandoc.Space())
    end
    out:insert(reference_kind(citation.id) and reference(citation.id)
      or pandoc.Str('@' .. citation.id))
    if #citation.suffix > 0 then
      if citation.suffix[1].t ~= 'Space' then out:insert(pandoc.Space()) end
      out:extend(citation.suffix)
    end
  end
  if cite.citations[1].mode == 'NormalCitation' then
    out:insert(1, pandoc.Str('('))
    out:insert(pandoc.Str(')'))
  end
  return out
end

return {
  { Blocks = join_captions, Table = clean_table },
  { Figure = register('figure'), Table = register('table') },
  { Image = register_image, RawBlock = register_labels, RawInline = register_labels },
  { Cite = resolve },
}
