-- small-table.lua
-- Xestión avanzada da paxinación de táboas:
--   1. Táboas pequenas (≤ THRESHOLD filas): convértense a tabular + \Needspace
--      para garantir que son indivisibles e nunca rompen entre páxinas. Tamén
--      as dunha columna de columns.lua, teñan as filas que teñan.
--   2. Táboas grandes (> THRESHOLD filas, con pé, ou que non caben nunha
--      páxina): mantéñense como longtable, con dúas melloras esenciais para a
--      lectura:
--      - Estratexia A (evitar orfas e viúvas): as primeiras 4 filas e a
--        penúltima fila protéxense con \\* para impedir cortes prematuros
--        (1-3 filas) na primeira páxina ou deixar 1 soa fila na última. Se son
--        tan altas que non caben nunha páxina, protéxense menos.
--      - Estratexia B (cabeceira repetida sutil): se a táboa continúa
--        na seguinte páxina, a cabeceira de columnas repítese de maneira
--        sutil (cursiva, peso normal e tonalidade suave de cor), sen engadir
--        filas adicionais de texto nin pés de páxina que saturen a páxina.
--
-- PROBLEMA ORIXINAL:
--   longtable usa dúas pasadas para xestionar saltos de páxina.
--   Calquera \Needspace externo desincroniza ese mecanismo e produce
--   cabeceiras duplicadas (a cabeceira repítese na páxina seguinte
--   cando a táboa non necesitaba partir).
--
-- SOLUCIÓN:
--   Só táboas que con certeza caben nunha páxina (≤ THRESHOLD filas)
--   se converten a tabular + \Needspace. O resto mantense como longtable
--   e parte naturalmente entre páxinas sen problemas.
--
-- Nada do que se declara indivisible pode pasar dunha páxina: LaTeX non o
-- partiría, e o que sobrase quedaría fóra do papel. Por iso, ademais das filas,
-- mírase a altura estimada (MAX_BLOCK_LINES): unha rúbrica de cinco filas con
-- parágrafos nas celas xa non cabe.
--
-- O zebra striping xestiónao \AtBeginEnvironment{tabular/longtable}
-- da preamble (non este filtro).

local THRESHOLD = 6
local MIN_FIRST_ROWS = 4
-- Altura máxima dun bloque indivisible, en liñas do corpo. Unha páxina ten 40;
-- o resto é marxe para o erro da estimación.
local MAX_BLOCK_LINES = 32

local function body_rows(tbl)
  local rows = pandoc.List({})
  for _, body in ipairs(tbl.bodies) do rows:extend(body.body) end
  return rows
end

local function make_subtle_head(head_str)
  -- Cabeceiras con formato de auto-table-widths: cambiamos a negriña e a cor
  -- forte de sección por peso normal, cursiva e unha tonalidade máis suave (65%).
  local res = head_str:gsub('\\textsf{\\bfseries\\color{heading%-section}{}', '\\textsf{\\mdseries\\itshape\\color{heading-section!65}{}')
  if res ~= head_str then
    return res
  end
  -- Se tiña \textbf ou \bfseries sen cor heading-section
  res = head_str:gsub('\\textbf{', '\\textit{'):gsub('\\bfseries', '\\mdseries\\itshape')
  if res ~= head_str then
    return res
  end
  -- Cabeceira en texto plano (ex. sen auto-table-widths): estilar cela a cela
  local out = {}
  for line in (head_str .. '\n'):gmatch('([^\n]*)\n') do
    if line:find('&') and (line:find('\\\\') or line:find('\\tabularnewline')) then
      local term = line:find('\\tabularnewline') and '\\tabularnewline' or '\\\\'
      local p = line:find(term, 1, true)
      local row_content = line:sub(1, p - 1)
      local row_end = line:sub(p)
      local parts = {}
      for cell in (row_content .. '&'):gmatch('(.-)&') do
        local tr = cell:gsub('^%s+', ''):gsub('%s+$', '')
        table.insert(parts, string.format('\\textsf{\\mdseries\\itshape\\color{heading-section!65}{%s}}', tr))
      end
      table.insert(out, table.concat(parts, ' & ') .. row_end)
    else
      table.insert(out, line)
    end
  end
  return table.concat(out, '\n')
end

-- `protected`: filas do comezo que levan \\*; `penult`: a penúltima, se tamén.
local function enhance_longtable(latex, protected, penult)
  local b_start, b_end = latex:find('\\begin{longtable}')
  if not b_start then return latex end

  -- Atopamos peche da definición de columnas de \begin{longtable}...{...}
  local col_open = latex:find('{', b_end)
  if not col_open then return latex end

  local depth = 1
  local idx = col_open + 1
  while depth > 0 and idx <= #latex do
    local c = latex:sub(idx, idx)
    if c == '{' then depth = depth + 1
    elseif c == '}' then depth = depth - 1 end
    idx = idx + 1
  end
  local col_close = idx - 1

  local before_head = latex:sub(1, col_close)
  local rest = latex:sub(col_close + 1)

  local endhead_pos, endhead_end = rest:find('\\endhead')
  if not endhead_pos then return latex end

  local head_part = rest:sub(1, endhead_pos - 1)
  local after_endhead = rest:sub(endhead_end + 1)

  local new_head = ''
  local firsthead_pos, firsthead_end = head_part:find('\\endfirsthead')
  if firsthead_pos then
    -- Táboa con caption: Pandoc xa xerou \endfirsthead
    local first_part = head_part:sub(1, firsthead_pos - 1)
    local second_part = head_part:sub(firsthead_end + 1)
    local subtle_second = make_subtle_head(second_part)
    new_head = first_part .. '\\endfirsthead\n' .. subtle_second .. '\\endhead'
  else
    -- Táboa sen caption: cabeceira repetida sutil
    local trimmed_head = head_part:gsub('^%s+', ''):gsub('%s+$', '')
    local subtle_trimmed = make_subtle_head(trimmed_head)
    new_head = '\n' .. trimmed_head .. '\n\\endfirsthead\n' .. subtle_trimmed .. '\n\\endhead'
  end

  -- Non se engade \endfoot: a táboa parte limpamente sen fila de pé na páxina anterior
  -- («continúa na seguinte páxina…»), aforrando espazo vertical e evitando cortes prematuros.

  -- Estratexia A: Protexer as primeiras filas con \\* (mínimo antes de romper)
  -- e a penúltima fila (evitar viúvas).
  local endlastfoot_pos, endlastfoot_end = after_endhead:find('\\endlastfoot')
  local foot_part = ''
  local body_part = after_endhead
  if endlastfoot_end then
    foot_part = after_endhead:sub(1, endlastfoot_end)
    body_part = after_endhead:sub(endlastfoot_end + 1)
  end

  local row_idx = 0
  local lines = {}
  local minipages = 0       -- os \\\\ de dentro dunha cela non pechan a fila

  for line in (body_part .. '\n'):gmatch('([^\n]*)\n') do
    local l = line
    minipages = minipages + select(2, l:gsub('\\begin{minipage}', ''))
      - select(2, l:gsub('\\end{minipage}', ''))
    if minipages == 0 and l:match('\\\\%s*$') and not l:match('\\\\%*%s*$') then
      row_idx = row_idx + 1
      if row_idx <= protected or row_idx == penult then
        l = l:gsub('\\\\(%s*)$', '\\\\*%1')
      end
    end
    table.insert(lines, l)
  end
  local enhanced_body = table.concat(lines, '\n')

  return before_head .. new_head .. foot_part .. enhanced_body
end

local function longtable_to_tabular(latex, reserve, caption)
  local state   = 'start'
  local head    = {}
  local foot    = {}
  local body    = {}
  local notes   = {}
  local colspec = nil

  for line in (latex .. '\n'):gmatch('([^\n]*)\n') do
    if state == 'start' then
      local cs = line:match('\\begin{longtable}%b[]{(.+)}')
              or line:match('\\begin{longtable}{(.+)}')
      if cs then
        colspec = cs
        state   = 'head'
      end
    elseif state == 'head' then
      if line:match('\\endhead') then
        state = 'foot'
      else
        table.insert(head, line)
      end
    elseif state == 'foot' then
      if line:match('\\endlastfoot') then
        state = 'body'
      elseif line:match('%S') then
        table.insert(foot, line)
      end
    elseif state == 'body' then
      if line:match('\\end{longtable}') then
        state = 'done'
      else
        table.insert(body, line)
      end
    elseif line:match('%S') and not line:match('^}%s*$') then
      -- Desde Pandoc 3.12 as notas ao pé das celas van detrás da táboa
      -- (\\pandocfootnotetext); a chave soa pecha o grupo de \\LTcaptype.
      table.insert(notes, line)
    end
  end

  if not colspec then return nil end

  local out = {}
  if reserve then
    table.insert(out, string.format('\\Needspace{%d\\baselineskip}', reserve))
  end
  if caption then table.insert(out, caption) end
  table.insert(out, string.format('\\noindent\\begin{tabular}{%s}', colspec))
  for _, l in ipairs(head)  do table.insert(out, l) end
  for _, l in ipairs(body)  do table.insert(out, l) end
  for _, l in ipairs(foot)  do table.insert(out, l) end
  table.insert(out, '\\end{tabular}')
  for _, l in ipairs(notes) do table.insert(out, l) end
  local result = table.concat(out, '\n')
  -- Un \\footnote normal pérdese dentro dun tabular
  if result:find('\\footnote{', 1, true) then
    result = '\\begin{savenotes}\n' .. result .. '\n\\end{savenotes}'
  end
  return result
end

-- As táboas dunha columna (columns.lua) van nunha minipage, onde longtable
-- non funciona. Convértense sempre a tabular, tamén as longas, que alí non
-- poden partir, e as que teñen pé, que leva \captionof. A marca pona o
-- primeiro pase deste filtro, porque despois os divs xa non se ven.
local COLUMN_MARK = 'md2pdf-column'

local function mark_column_tables(div)
  if not div.classes:includes('column') then return nil end
  return div:walk({
    Table = function(tbl)
      tbl.attributes[COLUMN_MARK] = '1'
      return tbl
    end,
  })
end

local function has_caption(tbl)
  return tbl.caption and tbl.caption.long and #tbl.caption.long > 0
end

local function column_caption(tbl)
  if not has_caption(tbl) then return nil, tbl end
  local text = pandoc.write(pandoc.Pandoc(tbl.caption.long), 'latex')
  text = text:gsub('^%s+', ''):gsub('%s+$', '')
  local caption = '\\captionof{table}{' .. text .. '}'
  if tbl.identifier ~= '' then
    caption = caption .. '\\label{' .. tbl.identifier .. '}'
  end
  -- Sen pé nin identificador, Pandoc escribe a longtable sen \caption nin
  -- \endfirsthead, que longtable_to_tabular non sabería quitar.
  tbl = tbl:clone()
  tbl.caption = { long = {} }
  tbl.identifier = ''
  return caption, tbl
end

-- Separa os inlines polos seus saltos de liña. Unha negra ou unha ligazón que
-- colla varias liñas repítese en cada unha.
local function split_lines(inlines)
  local lines = { pandoc.Inlines({}) }
  for _, inline in ipairs(inlines) do
    if inline.t == 'LineBreak' then
      table.insert(lines, pandoc.Inlines({}))
    elseif inline.content and inline.t ~= 'Note' then
      for i, part in ipairs(split_lines(inline.content)) do
        if i > 1 then table.insert(lines, pandoc.Inlines({})) end
        local piece = inline:clone()
        piece.content = part
        lines[#lines]:insert(piece)
      end
    else
      lines[#lines]:insert(inline)
    end
  end
  return lines
end

local LINE_TEMPLATE = { AlignCenter = '\\hfil#\\hfil', AlignRight = '\\hfil#' }

-- Cun salto de liña nunha cela, Pandoc reparte a páxina en columnas iguais,
-- aínda que a táboa sexa pequena, e pon as liñas sempre á esquerda. Se as
-- columnas non levan ancho propio (os das que non caben pónllos
-- auto-table-widths.lua), amoréanse aquí as liñas, co aliñamento da cela.
local function stack_cell_lines(tbl)
  local rows = pandoc.List(tbl.head.rows):clone()
  for _, body in ipairs(tbl.bodies) do
    rows:extend(body.head)
    rows:extend(body.body)
  end
  rows:extend(tbl.foot.rows)
  local function raw(text) return pandoc.RawInline('latex', text) end
  for _, row in ipairs(rows) do
    local column = 1
    for _, cell in ipairs(row.cells) do
      local align = tostring(cell.alignment)
      if align == 'AlignDefault' then align = tostring(tbl.colspecs[column][1]) end
      column = column + cell.col_span
      local block = cell.contents[1]
      local lines = #cell.contents == 1 and block.t == 'Plain' and split_lines(block.content) or {}
      if #lines > 1 then
        local content = pandoc.Inlines({
          raw('\\vtop{\\ialign{\\strut' .. (LINE_TEMPLATE[align] or '#\\hfil') .. '\\cr ') })
        for _, line in ipairs(lines) do
          content:extend(line)
          content:insert(raw('\\cr '))
        end
        content:insert(raw('}}'))
        cell.contents = { pandoc.Plain(content) }
      end
    end
  end
  return tbl
end

local function table_latex(tbl)
  local natural = true
  for _, spec in ipairs(tbl.colspecs) do natural = natural and not spec[2] end
  if natural then tbl = stack_cell_lines(tbl:clone()) end
  return pandoc.write(pandoc.Pandoc({ tbl }), 'latex')
end

-- `reserve`: liñas que reserva a propia táboa, se non vai detrás dun título ou
-- dun parágrafo que as reserve por ela.
local function convert_small_table(tbl, reserve)
  local caption = nil
  if tbl.attributes[COLUMN_MARK] then
    caption, tbl = column_caption(tbl)
    tbl.attributes[COLUMN_MARK] = nil
  end
  local result = longtable_to_tabular(table_latex(tbl), reserve, caption)
  return result and pandoc.RawBlock('latex', result)
end

-- ── Altura estimada ───────────────────────────────────────────
-- As medidas son as do modelo por defecto (A4, marxes de 22 mm, corpo de
-- 13 pt e táboas en \small con arraystretch 1.5), en \baselineskip do corpo
-- (18,8 pt): unha fila dunha liña ocupa 25,7 pt e cada liña máis, 17,1 pt.
-- Desde a última liña do texto anterior ata a cabeceira da táboa van uns
-- 98 pt. Cada carácter da cela ocupa de media uns 5 pt. É unha estimación: se
-- se pasa, o título salta antes do necesario.
local TEXT_WIDTH_PT = 470
local TABCOLSEP_PT = 6
local CHAR_WIDTH_PT = 5.0
-- O código das celas vai en Source Code Pro de 11,8 pt: 7,1 pt por carácter,
-- medido no PDF. Contalo coma o texto deixaba as filas de código nunha liña.
local CODE_CHAR_WIDTH_PT = 7.1
local HEADING_LINES = 5
local ROW_LINES = 1.4
local EXTRA_LINE = 0.9
local CAPTION_LINES = 1.5

-- Liñas dunha cela: repártense as palabras enteiras no ancho da columna,
-- porque auto-table-widths axusta as columnas estreitas á palabra máis longa.
-- O ancho de cada p{} é a súa fracción de \linewidth menos os \tabcolsep
-- entre columnas.
-- auto-table-widths converte o código das celas en LaTeX en bruto. Para
-- medilo quítanse as ordes e as chaves. O argumento de \color non é texto:
-- a cabeceira leva \color{heading-section}, e contado coma unha palabra facía
-- partir as cabeceiras das columnas estreitas.
local function latex_text(s)
  s = s:gsub('\\embedfile%b[]%b{}', ''):gsub('\\mdattachfile%b{}%b{}{', '')
  s = s:gsub('\\color%b{}', '')
  s = s:gsub('\\discretionary%b{}%b{}%b{}', '')
  s = s:gsub('\\[%a@]+%*?', '')
  return (s:gsub('[{}]', ''))
end

-- Ancho en pt de cada palabra da cela: o texto a CHAR_WIDTH_PT por carácter
-- e o código, que auto-table-widths converte en \texttt, a CODE_CHAR_WIDTH_PT.
-- Un salto de liña vai como false, tamén o de cada parágrafo, elemento de lista
-- ou liña de código dunha táboa de grella.
local function cell_words(cell)
  local words = {}
  local function add(text, char_width)
    for word in text:gmatch('%S+') do
      table.insert(words, (utf8.len(word) or #word) * char_width)
    end
  end
  local function new_line()
    if #words > 0 then table.insert(words, false) end
  end
  cell.contents:walk({
    traverse = 'topdown',
    Plain = new_line,
    Para = new_line,
    CodeBlock = function(code)
      for line in (code.text .. '\n'):gmatch('(.-)\n') do
        new_line()
        add(line, CODE_CHAR_WIDTH_PT)
      end
    end,
    Str = function(str) add(str.text, CHAR_WIDTH_PT) end,
    LineBreak = function() table.insert(words, false) end,
    Code = function(code) add(code.text, CODE_CHAR_WIDTH_PT) end,
    RawInline = function(raw)
      if raw.format:match('latex') then
        local is_code = raw.text:match('\\texttt') ~= nil
        add(latex_text(raw.text), is_code and CODE_CHAR_WIDTH_PT or CHAR_WIDTH_PT)
      end
    end,
  })
  return words
end

local function cell_lines(cell, width, ncols)
  -- Columnas de ancho natural: o texto só parte nos saltos explícitos.
  local avail = math.huge
  if type(width) == 'number' and width > 0 then
    avail = width * (TEXT_WIDTH_PT - 2 * TABCOLSEP_PT * (ncols - 1))
  end
  local lines, used = 1, 0
  for _, word in ipairs(cell_words(cell)) do
    local w = word or 0
    if not word then
      lines = lines + 1
      used = 0
    elseif used > 0 and used + CHAR_WIDTH_PT + w > avail then
      lines = lines + 1
      used = 0
    elseif used > 0 then
      used = used + CHAR_WIDTH_PT
    end
    -- Unha palabra máis longa ca a columna parte (as rutas, nas barras).
    while used + w > avail do
      lines = lines + 1
      w = w - (avail - used)
      used = 0
    end
    used = used + w
  end
  return lines
end

-- Liñas de máis dunha fila: as da cela máis alta, sen contar a primeira.
local function extra_lines(row, colspecs)
  local k = 1
  for j, cell in ipairs(row.cells) do
    local spec = colspecs[j]
    k = math.max(k, cell_lines(cell, spec and spec[2], #colspecs))
  end
  return k - 1
end

local function row_lines(row, colspecs)
  return ROW_LINES + EXTRA_LINE * extra_lines(row, colspecs)
end

-- Reserva dunha táboa pequena: unha liña por fila e cinco para a cabeceira e
-- as separacións, máis as liñas que suman as filas cuxas celas parten. Sen
-- esas liñas, unha táboa de filas con dúas liñas non cabía na reserva: o
-- título ou o parágrafo que a presenta quedaba ao pé da páxina, e o tabular,
-- indivisíbel, pasaba enteiro á seguinte.
local function small_table_lines(tbl)
  local rows, extra = body_rows(tbl), 0
  for _, row in ipairs(tbl.head.rows) do extra = extra + extra_lines(row, tbl.colspecs) end
  for _, row in ipairs(rows) do extra = extra + extra_lines(row, tbl.colspecs) end
  return #rows + 5 + math.ceil(EXTRA_LINE * extra)
end

-- O comezo indivisible dunha longtable: cantas filas levan \\* e cantas liñas
-- ocupa ata o primeiro corte posible, que vén despois da fila seguinte á última
-- protexida. Esas liñas resérvanse antes do título que preceda á táboa; se non,
-- quedaría só ao final da páxina: \longtable desactiva \if@nobreak, \LT@start
-- deixa un \penalty\z@ despois do título, e LaTeX corta entre os dous.
-- Devolve tamén a penúltima fila, se se pode protexer.
local function first_chunk(tbl)
  local rows = body_rows(tbl)
  local function height(i) return rows[i] and row_lines(rows[i], tbl.colspecs) or 0 end
  local lines = HEADING_LINES + (has_caption(tbl) and CAPTION_LINES or 0) + height(1)
  for _, row in ipairs(tbl.head.rows) do lines = lines + row_lines(row, tbl.colspecs) end

  local wanted = math.min(MIN_FIRST_ROWS, math.max(1, #rows - 2))
  local protected = 0
  while protected < wanted and lines + height(protected + 2) <= MAX_BLOCK_LINES do
    lines = lines + height(protected + 2)
    protected = protected + 1
  end

  local penult = nil
  if #rows >= 6 then
    -- Se segue ás protexidas, a táboa enteira é un só bloque
    local block = protected + 1 >= #rows - 1 and lines or height(#rows - 1)
    if block + height(#rows) <= MAX_BLOCK_LINES then penult = #rows - 1 end
  end
  return protected, math.ceil(lines), penult
end

local function is_small(tbl)
  -- Nunha columna, que é unha minipage, a táboa non pode partir
  if tbl.attributes[COLUMN_MARK] then return true end
  -- Táboas con pé: quedan como longtable. \caption e \label só funcionan
  -- alí; dentro dun tabular fóra de float, \caption dá «\caption outside
  -- float». Nunha columna, o pé vai con \captionof.
  return not has_caption(tbl) and #body_rows(tbl) <= THRESHOLD
    and small_table_lines(tbl) <= MAX_BLOCK_LINES
end

-- Parágrafo de entrada: remata en «:» e presenta a táboa seguinte. Como en
-- keep-with-next.lua, que trata os bloques de código e as listas, a reserva
-- vai antes do parágrafo e inclúe as súas liñas estimadas.
local LEAD_IN_CHARS_PER_LINE = 85
local LEAD_IN_GAP = 2

local function is_lead_in(block)
  if not block or (block.t ~= 'Para' and block.t ~= 'Plain') then
    return false
  end
  -- O texto enteiro, para recoñecer tamén «**Erros habituais:**».
  return pandoc.utils.stringify(block):match(':%s*$') ~= nil
end

local function lead_in_lines(block)
  local text = pandoc.utils.stringify(block)
  local chars = utf8.len(text) or #text
  return math.max(1, math.ceil(chars / LEAD_IN_CHARS_PER_LINE))
end

-- Trátase a secuencia de bloques, non cada Table illadamente, porque unha táboa
-- pequena situada xusto despois dunha cabeceira debe reservar espazo ANTES da
-- cabeceira. Se a reserva se introduce entre ambos, pode ocorrer isto:
--
--   cabeceira          <- cabe porque pasa o \Needspace propio da sección
--   [salto de páxina]  <- o \Needspace da táboa xa non cabe
--   táboa
--
-- Para Header + Table consecutivos, a reserva conxunta colócase antes do Header
-- e a táboa convértese a tabular sen un segundo \needspace. As táboas pequenas
-- que non seguen inmediatamente a unha cabeceira conservan o comportamento
-- anterior.
--
-- Se a táboa é grande, segue como longtable, e a reserva antes do Header cobre
-- só o primeiro bloque indivisible (first_chunk). Esta reserva vai antes
-- do título, non entre o título e a táboa, que é onde se desincronizaría a
-- longtable.
local function is_centering_prefix(block)
  return block
    and block.t == 'RawBlock'
    and block.format == 'latex'
    and block.text:match('^\\begingroup\\centering\\setlength{\\LTleft}{\\fill}\\setlength{\\LTright}{\\fill}%s*$')
end

local function is_group_suffix(block)
  return block
    and block.t == 'RawBlock'
    and block.format == 'latex'
    and block.text:match('^\\par\\endgroup%s*$')
end

-- Cabeceiras consecutivas (sección + subsección + táboa): a reserva ponse
-- antes da primeira cabeceira da serie, sumando tres liñas por cada cabeceira
-- anterior. Se se puxese só antes da última, o salto quedaría entre elas.
local LINES_PER_EXTRA_HEADER = 3
-- O rótulo de actividade que md2pdf pon antes da primeira cabeceira de nivel
-- 2 vai nun bloque en bruto con esta marca e ocupa unhas seis liñas base.
local ACTIVITY_LABEL_MARK = '^%% md2pdf:activity%-label'
local ACTIVITY_LABEL_LINES = 6

local function insert_needspace(out, needed)
  local pos = #out + 1
  -- Non sobe por riba dun título de nivel 1: con --shift-heading-level-by=-1
  -- é o título do documento, e Pandoc só o toma como tal se é o primeiro
  -- bloque. Unha reserva antes del deixaba o documento sen \title.
  -- Tampouco queda entre o rótulo de actividade e a cabeceira que o segue:
  -- sobe por riba del e suma as súas liñas.
  while pos > 1 do
    local prev = out[pos - 1]
    if prev.t == 'Header' and prev.level > 1 then
      needed = needed + LINES_PER_EXTRA_HEADER
    elseif prev.t == 'RawBlock' and prev.text:match(ACTIVITY_LABEL_MARK) then
      needed = needed + ACTIVITY_LABEL_LINES
    else
      break
    end
    pos = pos - 1
  end
  out:insert(pos, pandoc.RawBlock('latex',
    string.format('\\Needspace{%d\\baselineskip}', needed)))
end

-- A táboa que empeza en blocks[i] e os bloques que ocupa: tres se vai entre os
-- dous que a centran (auto-table-widths.lua).
local function table_at(blocks, i)
  local first, second = blocks[i], blocks[i + 1]
  if first and first.t == 'Table' then return first, 1 end
  if is_centering_prefix(first) and second and second.t == 'Table'
     and is_group_suffix(blocks[i + 2]) then
    return second, 3
  end
  return nil, 0
end

local function convert_tables(blocks)
  local out, i = pandoc.List:new(), 1
  while blocks[i] do
    -- O título ou o parágrafo que presenta a táboa vai con ela
    local lead = (blocks[i].t == 'Header' or is_lead_in(blocks[i])) and blocks[i] or nil
    local first = lead and i + 1 or i
    local tbl, size = table_at(blocks, first)
    if not tbl then
      out:insert(blocks[i])
      i = i + 1
    else
      local small = is_small(tbl)
      local protected, chunk_lines, penult = first_chunk(tbl)
      if lead then
        -- A reserva vai antes do parágrafo e das cabeceiras que o precedan:
        -- entre eles e a táboa deixaría o corte que se quere evitar, e
        -- desincronizaría a longtable.
        local needed = small and small_table_lines(tbl) or chunk_lines
        if lead.t ~= 'Header' then
          -- HEADING_LINES conta a separación que deixa un título; despois dun
          -- parágrafo quedan dúas liñas.
          needed = needed + lead_in_lines(lead) - (small and 0 or HEADING_LINES - LEAD_IN_GAP)
        end
        -- O título do documento (nivel 1) ten que seguir sendo o primeiro bloque
        if lead.t ~= 'Header' or lead.level > 1 then insert_needspace(out, needed) end
        out:insert(lead)
      end
      -- Sen nada que protexer diante, o tabular salta enteiro se non cabe: a
      -- reserva non suma as filas que parten, porque só adiantaría o salto e
      -- deixaría a páxina medio baleira.
      local converted = small
        and convert_small_table(tbl, not lead and #body_rows(tbl) + 5 or nil)
        or pandoc.RawBlock('latex', enhance_longtable(table_latex(tbl), protected, penult))
      if size == 3 then out:insert(blocks[first]) end
      out:insert(converted)
      if size == 3 then out:insert(blocks[first + 2]) end
      i = first + size
    end
  end
  return out
end

if not FORMAT:match('latex') then return {} end
return {
  { Div = mark_column_tables },
  { Blocks = convert_tables },
}
