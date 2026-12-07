#!/usr/bin/env python3
"""Testes do checar-bloco: um exemplo bom e um ruim por padrão, mais os casos reais de claude/erros.md.

Rodar: python3 ~/referencia/claude/ferramentas/teste_checar_bloco.py
"""
import importlib.util
import os
import subprocess
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(AQUI, "checar-bloco.py")
_spec = importlib.util.spec_from_file_location("checar_bloco", SCRIPT)
cb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cb)

SRV = "( set +H\n%s\n)\n"
PC = '[ "$(hostname)" != homeserver ] && {\n%s\n}\n'


def nomes(texto, onde="auto"):
    return {nome for _, nome, _ in cb.checar(texto, onde)}


class Base(unittest.TestCase):
    def ok(self, texto, onde="auto"):
        self.assertEqual(cb.checar(texto, onde), [], texto)

    def ruim(self, texto, nome, onde="auto"):
        self.assertIn(nome, nomes(texto, onde), texto)

    def sem(self, texto, nome, onde="auto"):
        self.assertNotIn(nome, nomes(texto, onde), texto)


class Cabecalho(Base):
    def test_servidor_bom(self):
        self.ok("( set +H\nset -euo pipefail\necho OK\n)\n")
        self.ok("(\nset +H\necho OK\n) 2>&1 | saida teste\n")
        self.ok("( set +H; echo OK )")

    def test_servidor_fora_de_parenteses(self):
        self.ruim("( set +H\necho a\n)\necho fora\n", "servidor-fora-de-parenteses")
        self.ruim("set +H\necho a\n", "servidor-fora-de-parenteses", onde="servidor")
        self.ruim("( set +H\necho a\n", "servidor-fora-de-parenteses")

    def test_servidor_sem_set_h(self):
        self.ruim("(\nset -euo pipefail\necho a\n)\n", "servidor-sem-set+H", onde="servidor")
        self.sem("( set +H\necho a\n)\n", "servidor-sem-set+H")

    def test_parenteses_de_case_e_subshell(self):
        self.ok("( set +H\ncase \"$1\" in\n  a) echo A ;;\n  *) echo B ;;\nesac\nx=$(date)\n(cd /tmp && ls)\n)\n")

    def test_pc(self):
        self.ok('[ "$(hostname)" != homeserver ] && echo OK\n')
        self.ruim("echo OK\n", "pc-sem-hostname", onde="pc")

    def test_sem_cabecalho(self):
        self.ruim("echo OK\n", "cabecalho")

    def test_script_por_shebang(self):
        # arquivo rodado com 'bash arquivo': sem cabeçalho e read liberado (a entrada é o terminal)
        self.ok("#!/bin/bash\nset -euo pipefail\nread -r -p 'Continuar? ' r\necho \"$r\"\n")
        self.ruim("#!/bin/bash\nset -euo pipefail\nls | head -1\n", "pipefail-head-grep")
        self.sem("#!/bin/bash\necho \"oi!\"\n", "zsh-exclamacao")
        self.ruim("#!/usr/bin/env zsh\nscp a $S:a\n", "zsh-variavel-dois-pontos")
        self.ruim("echo oi | tail -1 || echo x\n", "echo-depois-de-pipe", onde="script")

    def test_vazio(self):
        self.ok("\n# só comentário\n")


class Zsh(Base):
    def test_exclamacao(self):
        self.ruim(PC % "ls | grep '[0-9]' | tr -d \"[!0-9]\"", "zsh-exclamacao")
        self.ruim(PC % 'echo "pronto!agora"', "zsh-exclamacao")
        self.ruim(PC % "ls [!0-9]*", "zsh-exclamacao")  # caso do ref-tv
        self.ruim(PC % 'echo "pronto!"', "zsh-exclamacao")  # medido: o zsh fica preso em dquote>

    def test_exclamacao_bom(self):
        self.ok(PC % "echo 'pronto!agora'")           # aspas simples protegem (medido no zsh)
        self.ok(PC % "[ ! -d /x ] && echo nao || true")  # '! ' não expande
        self.ok(PC % "cat <<'FIM'\nx!y\nFIM")           # heredoc com aspas: ignorado
        self.ok(PC % "# comentário com ! solto")

    def test_exclamacao_so_no_pc(self):
        self.sem(SRV % "echo 'a'; ls [!0-9]*", "zsh-exclamacao")

    def test_variavel_dois_pontos(self):
        self.ruim(PC % 'S=homeserver.exemplo.ts.net\nscp ~/x.tar $S:x.tar', "zsh-variavel-dois-pontos")
        self.ruim(PC % 'echo "$H:porta"', "zsh-variavel-dois-pontos")
        self.ok(PC % 'H=a\necho "${H}:x"')
        self.ok(PC % "echo '$H:x'")

    def test_rm_curinga(self):
        self.ruim(PC % "rm -f ~/Downloads/pacote*", "zsh-rm-curinga")  # erros 24/11
        self.ok(PC % "find ~/Downloads -maxdepth 1 -name 'pacote*' -delete")
        self.ok(PC % "rm -f ~/Downloads/'pacote*'")


class Scp(Base):
    def test_varios_remotos(self):
        self.ruim(PC % 'scp "${S}:a.txt" "${S}:b.txt" ~/Downloads/', "scp-varios-remotos")
        self.ok(PC % 'scp "${S}:a.txt" ~/Downloads/\nscp "${S}:b.txt" ~/Downloads/')

    def test_downloads_para_servidor(self):
        self.ruim(PC % 'scp ~/Downloads/pacote.zip homeserver@homeserver.exemplo.ts.net:', "scp-downloads")
        self.ok(PC % "enviar-servidor pacote.zip")
        self.ok(PC % "scp homeserver@homeserver.exemplo.ts.net:relatorio.txt ~/Downloads/")

    def test_caso_p142(self):
        # erros 03/12: scp $S:arquivo no zsh virou cópia local
        r = nomes(PC % "S=homeserver@homeserver.exemplo.ts.net\nscp ~/Downloads/p142.json $S:p142.json")
        self.assertTrue({"zsh-variavel-dois-pontos", "scp-downloads"} <= r, r)


class Canos(Base):
    def test_echo_depois_de_pipe(self):
        # erros 24/11 (p101)
        self.ruim(SRV % "docker logs app 2>&1 | tail -5 || echo FALHOU", "echo-depois-de-pipe")
        self.ok(SRV % "docker logs app >/tmp/l 2>&1 || echo FALHOU\ntail -5 /tmp/l")
        self.ok(SRV % "grep 'a|b' x || echo nada")  # pipe dentro de aspas não conta

    def test_pipefail_head_grep(self):
        self.ruim(SRV % "set -euo pipefail\nls /etc | head -3", "pipefail-head-grep")
        self.ruim(SRV % "set -euo pipefail\ndocker ps | grep -qi synapse && echo sim", "pipefail-head-grep")
        self.ok(SRV % "set -euo pipefail\nls /etc | head -3 || true")
        self.ok(SRV % "ls /etc | head -3")  # sem pipefail não importa
        self.ok(SRV % "set -euo pipefail\nhead -3 /etc/hosts")

    def test_pipefail_em_if(self):
        lin = cb.checar(SRV % "set -euo pipefail\nif docker ps | grep -q app; then echo sim; fi")
        self.assertTrue(any(n == "pipefail-head-grep" and "if/while" in m for _, n, m in lin), lin)
        self.ok(SRV % "set -euo pipefail\nif docker ps | grep app >/dev/null; then echo sim; fi")

    def test_teste_no_fim_de_chaves(self):
        # ref-tv Shell: [ -n "$X" ] && cmd no fim de { …; } com pipefail
        self.ruim(SRV % 'set -euo pipefail\n{ echo a; [ -n "$X" ] && echo b; }', "teste-no-fim-de-chaves")
        self.ok(SRV % 'set -euo pipefail\n{ echo a; [ -n "$X" ] && echo b || true; }')


class Heredoc(Base):
    def test_sem_aspas(self):
        self.ruim(SRV % "cat > /tmp/x.sh <<FIM\necho $HOME\nFIM", "heredoc-sem-aspas")
        self.ruim(SRV % "cat > /tmp/x <<EOF\nhoje `date`\nEOF", "heredoc-sem-aspas")
        self.ok(SRV % "cat > /tmp/x.sh <<'FIM'\necho $HOME `date` \\n\nFIM")
        self.ok(SRV % "cat > /tmp/x <<FIM\ntexto simples\nFIM")

    def test_conteudo_de_heredoc_ignorado(self):
        corpo = "cat > /tmp/s.sh <<'FIM'\nset -euo pipefail\nls | head -1 || echo x\nread -r a\n( ) ) (\nFIM"
        self.ok(SRV % corpo)

    def test_dois_heredocs(self):
        self.ok(SRV % "cat >a <<'A'\n$x\nA\ncat >b <<'B'\n$y\nB\necho OK")
        self.ruim(SRV % "cat >a <<'A'\n$x\nA\ncat >b <<B\n$y\nB", "heredoc-sem-aspas")

    def test_ref_editar(self):
        self.ok(SRV % "ref editar - <<'FIM_JSON'\n{\"mensagem\": \"x: y\", \"edicoes\": []}\nFIM_JSON")


class LeEntrada(Base):
    def test_read_com_outros(self):
        # erros 02/12: read -rs colado junto com a conferência
        self.ruim(SRV % "read -rs TS_CHAVE\n[ -n \"${TS_CHAVE:-}\" ] && ./aplicar.sh", "le-entrada")
        self.ok("( set +H\nread -rs TS_CHAVE\n)\n")

    def test_read_de_arquivo_ou_cano(self):
        self.ok(SRV % "while read -r l; do echo \"$l\"; done < /etc/hosts")
        self.ok(SRV % "ls | while read -r f; do echo \"$f\"; done")
        self.ok(SRV % "read -r a b < /proc/loadavg; echo \"$a\"")

    def test_atualizar(self):
        self.ruim(SRV % "cd ~/assistente && ./atualizar.sh\necho OK", "le-entrada")
        self.ok(SRV % "cd ~/assistente && ./atualizar.sh")

    def test_docker_compose_run(self):
        self.ruim(SRV % "cd ~/docker-apps/x\ndocker compose run --rm app migrate\ndocker compose up -d", "le-entrada")
        self.ok(SRV % "cd ~/docker-apps/x\ndocker compose run --rm app migrate")
        self.ok(SRV % "docker compose run -d app\ndocker ps")


class Marca(Base):
    def test_ponto_e_virgula(self):
        # erros 24/11 (p103): 'a; b' dentro do marca grava só o código do último
        linha = "30 3 * * * root /usr/local/bin/marca limpeza-midia 'limpa.sh; pinchflat-apagados.py'"
        self.ruim(SRV % ("cat > /tmp/cron <<'FIM'\n%s\nFIM" % linha), "marca-ponto-e-virgula")
        bom = "30 3 * * * root /usr/local/bin/marca limpeza-midia 'limpa.sh'"
        self.ok(SRV % ("cat > /tmp/cron <<'FIM'\n%s\nFIM" % bom))


class Linha(Base):
    def test_numero_da_linha(self):
        lin = cb.checar("( set +H\necho a\necho b\nls | tail -1 || echo x\n)\n")
        self.assertEqual([(l, n) for l, n, _ in lin], [(4, "echo-depois-de-pipe")])


class Comando(Base):
    def rodar(self, args, entrada):
        return subprocess.run([sys.executable, SCRIPT] + args, input=entrada, capture_output=True, text=True)

    def test_saida_ok(self):
        r = self.rodar(["-"], "( set +H\necho OK\n)\n")
        self.assertEqual((r.returncode, r.stdout), (0, "OK\n"))

    def test_saida_problema(self):
        r = self.rodar(["--onde", "pc", "-"], "echo oi\n")
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stdout.startswith("linha 1: pc-sem-hostname: "), r.stdout)

    def test_listar(self):
        r = self.rodar(["--listar"], "")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(len(r.stdout.strip().split("\n")), len(cb.PADROES))

    def test_uso_errado(self):
        self.assertEqual(self.rodar(["--onde", "lua", "-"], "").returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
