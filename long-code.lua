-- long-code.lua — Código sen espazos máis longo ca a liña, só na saída LaTeX.
--
-- As liñas longas dun bloque pártense nos espazos. Unha URL, un token ou un hash
-- que non caiban nunha liña enteira non teñen ningún, e saían do papel. Nos
-- bloques que levan algún, as liñas longas pártense por calquera carácter.

-- Caracteres dunha liña de continuación: 459 pt menos a sangría, a 6,5 pt
local MAX_RUN = 66

function CodeBlock(block)
  if not FORMAT:match('latex') then return nil end
  for run in block.text:gmatch('%S+') do
    if (utf8.len(run) or #run) > MAX_RUN then
      return {
        pandoc.RawBlock('latex', '\\fvset{breaknonspaceingroup=true}'),
        block,
        pandoc.RawBlock('latex', '\\fvset{breaknonspaceingroup=false}')
      }
    end
  end
end
