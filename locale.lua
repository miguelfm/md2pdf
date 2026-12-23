-- locale.lua — As clases de letras de Lua, só para ASCII tamén en Windows
--
-- lower(), %a, %s… dependen da codificación do sistema. A de Windows en español
-- (1252) fai que lower() cambie o primeiro byte de «á», «ó», «ñ»…, e «Táboa» deixa
-- de ser UTF-8. Coa local «C» as letras que non son ASCII quedan como están.
-- Coa UTF-8 de Windows, Pandoc non podería cargar os demais filtros se a súa ruta
-- ten acentos, como a dunha conta «Núñez».
--
-- Vale para o resto dos filtros, que van despois no mesmo proceso.

os.setlocale('C', 'ctype')
