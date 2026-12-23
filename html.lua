-- html.lua — Adaptacións semánticas para a saída HTML de md2pdf.
--
-- Mantén o Markdown como fonte común e deixa a presentación ao CSS:
--   * callouts ::: tip / warning / ... → divs con clases semánticas
--   * texto alternativo das figuras a partir do seu pé
--   * contedor con desprazamento para as táboas
--
-- A numeración e as referencias póñense antes, en figure-captions.lua.
--
-- O resaltado de liñas hl="..." non precisa transformación aquí: Pandoc
-- conserva o atributo como data-hl e md2pdf.html aplícao despois con JS.

local stringify = pandoc.utils.stringify

local CALL_OUTS = {
  note = { label = 'Nota', kind = 'note' },
  nota = { label = 'Nota', kind = 'note' },
  tip = { label = 'Consello', kind = 'tip' },
  consello = { label = 'Consello', kind = 'tip' },
  warning = { label = 'Atención', kind = 'warning' },
  ['atención'] = { label = 'Atención', kind = 'warning' },
  atencion = { label = 'Atención', kind = 'warning' },
  danger = { label = 'Crítico', kind = 'danger' },
  perigo = { label = 'Crítico', kind = 'danger' },
  info = { label = 'Info', kind = 'info' },
  task = { label = 'Tarefa', kind = 'task', is_task = true },
  tarefa = { label = 'Tarefa', kind = 'task', is_task = true },
  taskbox = { label = 'Tarefa', kind = 'task', is_task = true },
  ['task-box'] = { label = 'Tarefa', kind = 'task', is_task = true },
  ['task_box'] = { label = 'Tarefa', kind = 'task', is_task = true },
}

local callout_no = 0

local function has_class(el, wanted)
  for _, cls in ipairs(el.classes or {}) do
    if cls == wanted then return true end
  end
  return false
end

local function callouts_enabled(meta)
  local value = meta['md2pdf-callouts']
  if value == nil then return true end
  return stringify(value):lower() ~= 'false'
end

local function transform_callout(div)
  if has_class(div, 'callout') then return div end

  local style = nil
  for _, cls in ipairs(div.classes) do
    -- ::: Nota / ::: Atención: string.lower só baixa ASCII, abonda aquí
    -- porque os acentos das claves xa van en minúscula.
    local key = cls:lower()
    if CALL_OUTS[key] then
      style = CALL_OUTS[key]
      break
    end
  end
  if not style then return nil end

  callout_no = callout_no + 1
  div.classes:insert('callout')
  div.classes:insert('callout-' .. style.kind)
  div.attributes['role'] = style.is_task and 'region' or 'note'

  local title_id
  if div.identifier and div.identifier ~= '' then
    title_id = div.identifier .. '-title'
  else
    title_id = 'md2pdf-callout-' .. tostring(callout_no) .. '-title'
  end
  div.attributes['aria-labelledby'] = title_id

  local title = pandoc.Div(
    { pandoc.Plain({ pandoc.Str(style.label) }) },
    pandoc.Attr(title_id, { 'callout-title' })
  )
  div.content:insert(1, title)

  if style.is_task then
    local raw_id = (div.identifier and div.identifier ~= '') and div.identifier
                   or (div.attributes['id'] and div.attributes['id'] ~= '' and div.attributes['id'])
    if not raw_id then
      raw_id = 'task-' .. tostring(callout_no)
    end
    local field_id = raw_id:gsub('_', '-'):gsub('[^%w%-]', '-')
    local input_id = field_id .. '-input'
    local height = div.attributes['height'] or '7em'
    if height:match('^%d+$') then
      height = height .. 'px'
    end
    local placeholder = div.attributes['placeholder'] or 'Escribe aquí a túa resposta...'
    placeholder = placeholder:gsub('"', '&quot;')
    local snippet = string.format(
      '<div class="task-box-wrapper"><textarea class="task-box-input" id="%s" data-task-id="%s" style="height: %s;" placeholder="%s"></textarea></div>',
      input_id, field_id, height, placeholder
    )
    div.content:insert(pandoc.RawBlock('html', snippet))
  end

  return div
end

local function fill_empty_figure_alt(fig, description)
  if not description or description == '' then return fig end
  return fig:walk({
    Image = function(img)
      if stringify(img.caption or {}) == '' then
        img.caption = pandoc.Inlines({ pandoc.Str(description) })
      end
      if not img.attributes['role'] or img.attributes['role'] == '' then
        img.attributes['role'] = 'img'
      end
      if not img.attributes['aria-label'] or img.attributes['aria-label'] == '' then
        img.attributes['aria-label'] = description
      end
      return img
    end
  })
end

-- O texto do pé, sen o «Figura N.» que pon figure-captions.lua.
local function caption_text(caption)
  local text
  pandoc.Div(caption.long):walk({
    Span = function(span)
      if span.classes:includes('caption-text') then text = stringify(span) end
    end,
  })
  return text or stringify(caption.long)
end

local function transform_figure(fig)
  return fill_empty_figure_alt(fig, caption_text(fig.caption))
end

-- O scroll horizontal pertence ao contedor, non ao elemento <table>. Así
-- consérvase a semántica nativa da táboa e obtense un comportamento
-- responsive limpo en pantallas estreitas.
local function transform_table(tbl)
  return pandoc.Div({ tbl }, pandoc.Attr('', { 'table-wrapper' }))
end

function Pandoc(doc)
  return doc:walk({
    Div = callouts_enabled(doc.meta) and transform_callout or nil,
    Figure = transform_figure,
    Table = transform_table,
  })
end
