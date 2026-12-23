-- callouts-docx.lua — Callouts (::: note, ::: tip…) na saída DOCX
--
-- En Word non hai caixas de cor: o callout vai nun bloque co estilo «Callout»,
-- que empeza por unha etiqueta en negra. Pandoc crea o estilo se non existe;
-- para darlle bordo ou fondo, defíneo en reference.docx.

local LABELS = {
  note = '📝 Nota:', tip = '💡 Consello:', warning = '⚠️ Atención:',
  danger = '⛔ Perigo:', info = 'ℹ️ Información:', task = '🎯 Tarefa:',
}

-- Os mesmos nomes valen en callouts.lua e html.lua.
local ALIASES = {
  nota = 'note', consello = 'tip', atencion = 'warning', perigo = 'danger',
  tarefa = 'task', taskbox = 'task', task_box = 'task',
}

-- «Atención» e «task-box» → atencion, taskbox. string.lower só coñece ASCII.
local function normalize(class)
  return (class:lower():gsub('ó', 'o'):gsub('Ó', 'o'):gsub('[^%a_]', ''))
end

function Div(div)
  for _, class in ipairs(div.classes) do
    local key = normalize(class)
    local kind = ALIASES[key] or key
    if LABELS[kind] then
      local blocks = pandoc.Blocks({ pandoc.Para(pandoc.Strong(LABELS[kind])) })
      blocks:extend(div.content)
      if kind == 'task' then
        blocks:insert(pandoc.Para(pandoc.Emph('[Espazo para a resposta da tarefa]')))
      end
      return pandoc.Div(blocks, pandoc.Attr(div.identifier, {}, { ['custom-style'] = 'Callout' }))
    end
  end
end
