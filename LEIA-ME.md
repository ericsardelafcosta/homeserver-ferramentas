# homeserver-ferramentas

Espelho público e automático de duas ferramentas da pasta `claude/ferramentas/` de um repositório privado de referência de um servidor doméstico. Não edite aqui: cada mudança lá é copiada para cá sozinha.

- `checar-bloco.py`: confere um bloco de comandos antes de colar no terminal (só biblioteca padrão do Python 3). `python3 -I checar-bloco.py [--onde servidor|pc|script|auto] <arquivo|->` responde `OK` ou `linha N: <padrão>: <motivo>`; `--listar` mostra os padrões.
- `teste_checar_bloco.py`: testes (`python3 -I -B teste_checar_bloco.py`, com os dois arquivos na mesma pasta).
