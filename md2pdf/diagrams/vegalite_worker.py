"""Converte unha especificación: vegalite_worker.py ORIXE SAÍDA FORMATO TEMA ESCALA.

Lánzao vegalite.py. Non avalía código Python achegado polo documento.
"""
import json
import sys
from pathlib import Path


def main() -> None:
    import vl_convert
    source, output, fmt, theme, scale = sys.argv[1:]
    convert = getattr(vl_convert, f'vegalite_to_{fmt}')
    result = convert(
        json.loads(Path(source).read_text(encoding='utf-8')),
        allowed_base_urls=[],       # ningunha orixe externa permitida
        # A familia vai entre aspas: «Source Sans 3» sen elas non é un nome CSS
        # válido polo 3 final, e vl-convert debuxaba os textos en Times New Roman.
        config={'font': '"Source Sans 3", sans-serif'},
        **({} if theme in ('default', 'none') else {'theme': theme}),
        **({'scale': float(scale)} if fmt == 'png' else {}))
    data = result.encode() if isinstance(result, str) else result
    Path(output).write_bytes(data)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        sys.exit(str(error))
