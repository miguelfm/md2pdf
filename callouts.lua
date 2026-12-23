--[[
callouts.lua — Filtro Pandoc Lua para callouts en LuaLaTeX
==========================================================
Converte divs con clase callout en bloques tcolorbox con cor e etiqueta.

Sintaxe no Markdown:
    ::: note
    Lembra que `session_start()` debe ir antes de calquera saída HTML.
    :::

    ::: warning
    Nunca almacenes contrasinais en texto plano.
    :::

    ::: tip
    Usa `password_needs_rehash()` para migrar algoritmos antigos.
    :::

    ::: danger
    Sen `session_regenerate_id(true)` o sistema é vulnerable.
    :::

Tamén se acepta a sintaxe GitHub/Obsidian (convertida en preprocesamento):
    > [!NOTE]
    > Contido da nota.

Tipos dispoñibles (insensible a maiúsculas/minúsculas):
    note / nota       → azul    — información xeral
    tip  / consello   → verde   — boas prácticas, consellos
    warning / atención / atencion → laranxa — precaución
    danger / perigo   → vermello — erros críticos, seguridade
    info              → cian    — dato técnico de referencia

Require tcolorbox no preámbulo LaTeX (md2pdf-preamble.tex):
    \usepackage{tcolorbox}
    \tcbuselibrary{skins,breakable}
--]]

-- Paleta apagada: fondo e marco de cada tipo, en RGB.
local STYLES = {
    note    = { label = 'Nota',     name = 'calloutNote',   back = '220,232,248', frame = '42,98,160' },
    tip     = { label = 'Consello', name = 'calloutTip',    back = '215,238,218', frame = '34,120,60' },
    warning = { label = 'Atención', name = 'calloutWarn',   back = '248,232,190', frame = '170,100,10' },
    danger  = { label = 'Crítico',  name = 'calloutDanger', back = '252,218,218', frame = '192,30,30' },
    info    = { label = 'Info',     name = 'calloutInfo',   back = '205,232,237', frame = '20,110,130' },
    task    = { label = 'Tarefa',   name = 'calloutTask',   back = '238,242,255', frame = '67,56,202' },
}

-- Os mesmos nomes valen en callouts-docx.lua e html.lua.
local ALIASES = {
    nota = 'note', consello = 'tip', atencion = 'warning', perigo = 'danger',
    tarefa = 'task', taskbox = 'task', task_box = 'task',
}

local task_counter = 0

-- Normaliza o nome da clase para o lookup: atención/Atención → atencion.
-- string.lower só coñece ASCII e %a non recoñece os bytes UTF-8 de «ó»,
-- así que o acento hai que substituílo ANTES de filtrar.
local function normalize(s)
    return (s:lower()
             :gsub('ó', 'o'):gsub('Ó', 'o')
             :gsub('[^%a_]', ''))
end

function Div(el)
    for _, cls in ipairs(el.classes) do
        local key   = normalize(cls)
        local kind  = ALIASES[key] or key
        local style = STYLES[kind]
        if style then
            local before = pandoc.RawBlock('latex',
                -- Gancho para --print/--night: se o preámbulo non o define
                -- (uso do filtro fóra de md2pdf), créase baleiro.
                '\\pgfkeysifdefined{/tcb/md2pdf-callout/.@cmd}{}' ..
                '{\\tcbset{md2pdf-callout/.style={}}}\n' ..
                string.format('\\definecolor{%sBack}{RGB}{%s}\n', style.name, style.back) ..
                string.format('\\definecolor{%sFrame}{RGB}{%s}\n', style.name, style.frame) ..
                string.format(
                    '\\Needspace{5\\baselineskip}' ..
                    '\\begin{tcolorbox}[enhanced, blanker, ' ..
                    'colframe=%sFrame, colback=%sBack, ' ..
                    'borderline west={3pt}{0pt}{tcbcolframe}, ' ..
                    'left=10pt, right=6pt, top=5pt, bottom=5pt, ' ..
                    'breakable, ' ..
                    'lines before break=3, ' ..
                    'enlargepage flexible=\\baselineskip, ' ..
                    'before upper={\\textbf{\\color{tcbcolframe}%s}\\par\\smallskip}, ' ..
                    -- Ao final para que md2pdf-print.tex e md2pdf-night.tex
                    -- poidan sobrescribir colframe
                    'md2pdf-callout]',
                    style.name, style.name, style.label
                )
            )
            local after = pandoc.RawBlock('latex', '\\end{tcolorbox}')

            local blocks = {}
            table.insert(blocks, before)
            if el.identifier ~= '' then
                -- O destino das ligazóns [texto](#identificador)
                table.insert(blocks, pandoc.Div(el.content, pandoc.Attr(el.identifier)))
            else
                for _, b in ipairs(el.content) do
                    table.insert(blocks, b)
                end
            end

            if kind == 'task' then
                local raw_id = (el.identifier and el.identifier ~= '') and el.identifier
                                or (el.attributes['id'] and el.attributes['id'] ~= '' and el.attributes['id'])
                if not raw_id then
                    task_counter = task_counter + 1
                    raw_id = 'task' .. tostring(task_counter)
                end
                local field_id = raw_id:gsub('_', '-'):gsub('[^%w%-]', '-')

                local height = el.attributes['height'] or '3.5cm'
                if height:match('^%d+$') then
                    height = height .. 'pt'
                elseif not height:match('^[0-9%.]+[a-zA-Z]+$') then
                    height = '3.5cm'
                end

                local form_tex = string.format(
                    '\\par\\vspace{0.4em}\\noindent\\begin{Form}%%\n' ..
                    '\\TextField[name=%s,multiline=true,width=\\linewidth,height=%s,' ..
                    'bordercolor={\\mdpdftaskborder},backgroundcolor={\\mdpdftaskbg},charsize=10.5pt]{}%%\n' ..
                    '\\end{Form}',
                    field_id, height
                )
                table.insert(blocks, pandoc.RawBlock('latex', form_tex))
            end

            table.insert(blocks, after)
            return blocks
        end
    end
end
