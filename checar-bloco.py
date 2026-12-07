#!/usr/bin/env python3
"""checar-bloco: confere a sintaxe de um bloco de comando antes de entregá-lo.

Uso:    checar-bloco [--onde servidor|pc|script|auto] <arquivo|->
        checar-bloco --listar            (padrões, motivo e origem)
Saída:  OK, ou uma linha por problema ("linha N: <padrão>: <motivo>"); código 1 se houver problema.

auto decide pelo começo do bloco: "( set +H" = servidor (bash); '[ "$(hostname)" != homeserver ]' = PC (zsh);
"#!" = script rodado como arquivo (bash ou zsh pelo shebang: sem cabeçalho, sem "( … )" e com read liberado,
porque a entrada é o terminal, não a colagem).
Conteúdo de heredoc com aspas e comentários não é conferido (exceto onde o padrão diz o contrário).
Espelho público (para o Claude do chat baixar inteiro): repositório homeserver-ferramentas, atualizado pelo post-receive.

Padrão novo: escrever uma função que recebe o Bloco e devolve [(linha, detalhe)], acrescentar um
Padrao(...) em PADROES com nome, motivo, origem e onde vale (servidor, pc, script-bash, script-zsh), e pôr um exemplo bom e um ruim em
teste_checar_bloco.py. Só biblioteca padrão: o mesmo arquivo roda no servidor e na sandbox do chat.
"""
import re
import shlex
import sys
from collections import namedtuple

# ---------------------------------------------------------------- leitura do bloco

# Classes por caractere: c código, q aspas, s dentro de aspas simples, d dentro de aspas duplas,
# # comentário, H corpo de heredoc com aspas, h corpo de heredoc sem aspas.
_HEREDOC = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|\\(\w+)|([A-Za-z0-9_.\-]+))")


class Bloco:
    def __init__(self, texto):
        self.texto = texto.replace("\r\n", "\n")
        self.n = len(self.texto)
        self.cls = ["c"] * self.n
        self.heredocs = []  # (linha do <<, quoted, linha primeira do corpo, linha última do corpo)
        self._classificar()
        self.linha_de = []
        linha = 1
        for ch in self.texto:
            self.linha_de.append(linha)
            if ch == "\n":
                linha += 1
        self.mascara = self._mascarar()

    def _classificar(self):
        t, cls, n = self.texto, self.cls, self.n
        pilha = [["N", 0]]  # N normal; P dentro de $( ) (com profundidade); D aspas duplas; B crase
        pendentes = []
        i = 0
        while i < n:
            ch = t[i]
            topo = pilha[-1]
            if topo[0] == "D":
                cls[i] = "d"
                if ch == "\\" and i + 1 < n:
                    cls[i + 1] = "d"
                    i += 2
                    continue
                if ch == '"':
                    cls[i] = "q"
                    pilha.pop()
                elif t.startswith("$(", i):
                    cls[i] = cls[i + 1] = "c"
                    pilha.append(["P", 0])
                    i += 2
                    continue
                elif ch == "`":
                    cls[i] = "c"
                    pilha.append(["B", 0])
                i += 1
                continue
            # contextos de código (N, P, B)
            cls[i] = "c"
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == "'":
                cls[i] = "q"
                fim = t.find("'", i + 1)
                fim = n if fim < 0 else fim
                for k in range(i + 1, fim):
                    cls[k] = "s"
                if fim < n:
                    cls[fim] = "q"
                i = fim + 1
                continue
            if ch == '"':
                cls[i] = "q"
                pilha.append(["D", 0])
                i += 1
                continue
            if ch == "#" and (i == 0 or t[i - 1] in " \t\n;&|()"):
                fim = t.find("\n", i)
                fim = n if fim < 0 else fim
                for k in range(i, fim):
                    cls[k] = "#"
                i = fim
                continue
            if t.startswith("$(", i):
                pilha.append(["P", 0])
                i += 2
                continue
            if ch == "`":
                if topo[0] == "B":
                    pilha.pop()
                else:
                    pilha.append(["B", 0])
                i += 1
                continue
            if topo[0] == "P":
                if ch == "(":
                    topo[1] += 1
                elif ch == ")":
                    if topo[1] == 0:
                        pilha.pop()
                    else:
                        topo[1] -= 1
            if t.startswith("<<", i) and not t.startswith("<<<", i):
                m = _HEREDOC.match(t, i)
                if m:
                    tira_tab = m.group(1) == "-"
                    com_aspas = m.group(5) is None
                    delim = next(g for g in m.group(2, 3, 4, 5) if g is not None)
                    pendentes.append((delim, com_aspas, tira_tab, i))
                    i = m.end()
                    continue
            if ch == "\n" and pendentes:
                i += 1
                for delim, com_aspas, tira_tab, pos in pendentes:
                    marca = "H" if com_aspas else "h"
                    inicio = i
                    while i < n:
                        fim = t.find("\n", i)
                        fim = n if fim < 0 else fim
                        linha = t[i:fim]
                        if (linha.lstrip("\t") if tira_tab else linha) == delim:
                            break  # a linha do delimitador fica como código
                        for k in range(i, fim):
                            cls[k] = marca
                        i = fim + 1
                    self.heredocs.append((pos, com_aspas, inicio, i))
                    i = fim + 1 if i < n else n
                pendentes = []
                continue
            i += 1

    def _mascarar(self):
        """Texto com o mesmo tamanho: conteúdo de aspas vira '_', comentário e heredoc viram espaço."""
        saida = []
        for ch, c in zip(self.texto, self.cls):
            if ch == "\n":
                saida.append("\n")
            elif c in "cq":
                saida.append(ch)
            elif c in "sd":
                saida.append("_")
            else:
                saida.append(" ")
        return "".join(saida)

    def visivel(self, classes):
        """Texto com só as classes pedidas (o resto vira espaço, quebras de linha mantidas)."""
        return "".join(ch if (c in classes or ch == "\n") else " " for ch, c in zip(self.texto, self.cls))

    def linha(self, pos):
        return self.linha_de[pos] if pos < self.n else (self.linha_de[-1] if self.n else 1)

    def linhas_significativas(self):
        """[(número, texto mascarado)] das linhas com código (sem vazias, comentários e heredocs)."""
        res = []
        for num, txt in enumerate(self.mascara.split("\n"), 1):
            if txt.strip():
                res.append((num, txt))
        return res


# ---------------------------------------------------------------- comandos simples

_SEP = re.compile(r"\|\||&&|;;|\|&|[;&|)\n]|(?<!\$)\(|(?<![$\w])\{(?=\s)|(?<=[\s;])\}")
_PALAVRAS_CHAVE = {"if", "then", "elif", "else", "fi", "do", "done", "while", "until", "for",
                   "case", "esac", "!", "time", "{", "}", "in"}
Segmento = namedtuple("Segmento", "inicio fim antes depois palavras chaves cmd")


def segmentos(b):
    """Comandos simples do bloco, pelo texto mascarado (continuações de linha juntadas)."""
    m = b.mascara.replace("\\\n", "  ")
    res = []
    pos, antes = 0, "\n"
    for sep in list(_SEP.finditer(m)) + [None]:
        fim = sep.start() if sep else len(m)
        depois = sep.group() if sep else "\n"
        trecho = b.texto[pos:fim]
        palavras_m = m[pos:fim].split()
        if palavras_m:
            chaves = []
            k = 0
            while k < len(palavras_m) and (palavras_m[k] in _PALAVRAS_CHAVE
                                           or re.match(r"^[A-Za-z_]\w*=", palavras_m[k])):
                if palavras_m[k] in _PALAVRAS_CHAVE:
                    chaves.append(palavras_m[k])
                k += 1
            try:
                palavras = shlex.split(trecho.replace("\\\n", " "), comments=False)
            except ValueError:
                palavras = trecho.split()
            cmd = palavras_m[k] if k < len(palavras_m) else ""
            res.append(Segmento(pos, fim, antes, depois, palavras, chaves, cmd))
        if sep:
            pos, antes = sep.end(), sep.group()
    return res


def _lista_e_ou(segs, idx):
    """Índices da lista a && b || c | d que contém segs[idx]."""
    ini = idx
    while ini > 0 and segs[ini].antes in ("|", "&&", "||", "|&"):
        ini -= 1
    fim = idx
    while fim < len(segs) - 1 and segs[fim].depois in ("|", "&&", "||", "|&"):
        fim += 1
    return list(range(ini, fim + 1))


def _remoto(arg):
    return bool(re.match(r"^(?:[^/\s:@]+@)?[^/\s:]+:", arg)) and not arg.startswith(("/", "~", "."))


def _args_scp(palavras):
    args, pula = [], False
    for w in palavras[1:]:
        if pula:
            pula = False
            continue
        if w.startswith("-"):
            pula = w in ("-c", "-D", "-F", "-i", "-J", "-l", "-o", "-P", "-S", "-X")
            continue
        args.append(w)
    return args


# ---------------------------------------------------------------- padrões

def p_servidor_parenteses(b):
    sig = b.linhas_significativas()
    if not sig:
        return []
    m = b.mascara.replace("\\\n", "  ")
    m = _tira_parenteses_de_case(m)
    ini = next(i for i, ch in enumerate(m) if not ch.isspace())
    if m[ini] != "(" or m.startswith("((", ini):
        return [(b.linha(ini), "o bloco não começa com '('")]
    prof = 0
    for i in range(ini, len(m)):
        if m[i] == "(":
            prof += 1
        elif m[i] == ")":
            prof -= 1
            if prof == 0:
                resto = m[i + 1:]
                ok = re.fullmatch(r"(?:\s*(?:\d*[<>]{1,2}&?\s*[^\s;&|]+|\|\s*[^\s;&|]+(?:[ \t]+[^\s;&|]+)*))*\s*", resto)
                if not ok:
                    depois = i + 1 + next(k for k, ch in enumerate(resto) if not ch.isspace())
                    return [(b.linha(depois), "há comando depois do ')' que fecha o bloco")]
                return []
    return [(sig[-1][0], "o '(' do começo não fecha no fim")]


def _tira_parenteses_de_case(m):
    def limpa(reg):
        corpo = reg.group(0)
        return re.sub(r"(\bin\b|;;&?|;&)(\s*)\(?([^()\n;]*?)\)",
                      lambda x: x.group(1) + x.group(2) + " " + x.group(3) + " ", corpo)
    return re.sub(r"\bcase\b.*?\besac\b", limpa, m, flags=re.S)


def p_servidor_set_h(b):
    segs = segmentos(b)
    primeiro = next((s for s in segs if s.cmd), None)
    if primeiro and primeiro.cmd == "set" and "+H" in b.mascara[primeiro.inicio:primeiro.fim].split():
        return []
    linha = b.linha(primeiro.inicio) if primeiro else 1
    return [(linha, "o primeiro comando dentro do '(' não é 'set +H'")]


_GUARDA_PC = re.compile(r'^\s*\[\[?\s+"\$\(hostname\)"\s+!=\s+"?homeserver"?\s+\]\]?\s*&&')


def p_pc_hostname(b):
    sig = b.linhas_significativas()
    if not sig:
        return []
    num = sig[0][0]
    if _GUARDA_PC.match(b.texto.split("\n")[num - 1]):
        return []
    return [(num, 'falta \'[ "$(hostname)" != homeserver ] &&\' na primeira linha')]


def p_zsh_exclamacao(b):
    # '!' seguido de espaço, '=' ou fim de linha não expande (medido no zsh 5.9, setopt padrão)
    t = b.texto
    return [(b.linha(k), "") for k in range(b.n)
            if t[k] == "!" and b.cls[k] in "cd" and k + 1 < b.n and t[k + 1] not in "= \t\n"]


def p_zsh_variavel_dois_pontos(b):
    vis = b.visivel("cdh")
    return [(b.linha(mt.start()), mt.group(0)) for mt in re.finditer(r"\$(?:[A-Za-z_]\w*|[0-9]):", vis)]


def p_zsh_rm_curinga(b):
    res = []
    for s in segmentos(b):
        if s.cmd == "rm":
            trecho = range(s.inicio, s.fim)
            if any(b.texto[k] in "*?" and b.cls[k] == "c" for k in trecho):
                res.append((b.linha(s.inicio), ""))
    return res


def p_scp_varios_remotos(b):
    res = []
    for s in segmentos(b):
        if s.cmd == "scp":
            remotos = [a for a in _args_scp(s.palavras) if _remoto(a)]
            if len(remotos) > 1:
                res.append((b.linha(s.inicio), "%d remotos" % len(remotos)))
    return res


def p_scp_downloads(b):
    res = []
    for s in segmentos(b):
        if s.cmd == "scp":
            args = _args_scp(s.palavras)
            if len(args) >= 2 and _remoto(args[-1]) and any("Downloads" in a for a in args[:-1]):
                res.append((b.linha(s.inicio), ""))
    return res


def p_echo_depois_de_pipe(b):
    segs = segmentos(b)
    res = []
    for i, s in enumerate(segs):
        if s.cmd == "echo" and s.antes == "||":
            lista = _lista_e_ou(segs, i)
            if any(segs[k].depois in ("|", "|&") for k in lista if k < i):
                res.append((b.linha(s.inicio), ""))
    return res


def _tem_pipefail(b):
    return bool(re.search(r"\bset\b[^\n;]*\bpipefail\b", b.mascara))


def p_pipefail_head_grep(b):
    if not _tem_pipefail(b):
        return []
    segs = segmentos(b)
    res = []
    for i, s in enumerate(segs):
        if s.antes not in ("|", "|&"):
            continue
        grep_q = s.cmd in ("grep", "egrep", "fgrep") and any(
            re.match(r"^-[A-Za-z]*q", w) or w in ("--quiet", "--silent") for w in s.palavras[1:])
        if s.cmd != "head" and not grep_q:
            continue
        lista = _lista_e_ou(segs, i)
        if any(segs[k].antes == "||" and segs[k].cmd in ("true", ":") for k in lista):
            continue
        cond = any(c in ("if", "elif", "while", "until") for c in segs[lista[0]].chaves)
        if cond:
            res.append((b.linha(s.inicio), "em if/while: trocar 'grep -q' por 'grep … >/dev/null' "
                                            "(ou 'head -1' por 'sed -n 1p'), que leem o cano todo"))
        else:
            res.append((b.linha(s.inicio), "terminar com '|| true'"))
    return res


def p_heredoc_sem_aspas(b):
    res = []
    for pos, com_aspas, ini, fim in b.heredocs:
        if com_aspas:
            continue
        for k in range(ini, min(fim, b.n)):
            if b.texto[k] in "`$\\":
                res.append((b.linha(k), "'%s' (heredoc da linha %d)" % (b.texto[k], b.linha(pos))))
                break
    return res


_IGNORA_COM_LEITOR = {"set", "cd", "true", ":"}


def _le_entrada(s, b):
    trecho = b.mascara[s.inicio:s.fim]
    if s.cmd == "read":
        if s.antes in ("|", "|&") or any(c in ("while", "until") for c in s.chaves):
            return False
        return not re.search(r"<", trecho)
    if re.match(r"^(?:\S*/)?atualizar\.sh$", s.cmd) or (
            s.cmd in ("bash", "sh") and len(s.palavras) > 1 and s.palavras[1].endswith("atualizar.sh")):
        return True
    p = s.palavras
    run = (s.cmd == "docker" and p[1:3] == ["compose", "run"]) or (s.cmd == "docker-compose" and p[1:2] == ["run"])
    if run:
        return not any(w in ("-d", "--detach") for w in p) and "</dev/null" not in trecho.replace(" ", "")
    return False


def p_le_entrada(b):
    segs = segmentos(b)
    leitores = [s for s in segs if _le_entrada(s, b)]
    if not leitores:
        return []
    sig = b.linhas_significativas()
    guarda = sig[0][0] if sig and _GUARDA_PC.match(b.texto.split("\n")[sig[0][0] - 1]) else None
    outros = [s for s in segs if s.cmd and s not in leitores and s.cmd not in _IGNORA_COM_LEITOR
              and b.linha(s.inicio) != guarda]
    if not outros:
        return []
    return [(b.linha(s.inicio), "'%s'" % s.cmd) for s in leitores]


def p_marca_ponto_e_virgula(b):
    vis = b.visivel("cqsdHh")  # vale também dentro de heredoc: é onde a linha de cron é escrita
    res = []
    for mt in re.finditer(r"\bmarca\s+\S+\s+(?:'([^'\n]*)'|\"([^\"\n]*)\")", vis):
        corpo = mt.group(1) if mt.group(1) is not None else mt.group(2)
        if ";" in corpo:
            res.append((b.linha(mt.start()), ""))
    return res


def p_teste_no_fim_de_chaves(b):
    if not (_tem_pipefail(b) or re.search(r"\btrap\b[^\n]*\bERR\b", b.mascara)):
        return []
    m = b.mascara.replace("\\\n", "  ")
    res = []
    for mt in re.finditer(r"\[\[?\s[^\n]*?\]\]?\s*&&[^;&|\n{}]*?(?:;\s*|\s*\n\s*)\}", m):
        if "||" not in mt.group(0):
            res.append((b.linha(mt.start()), ""))
    return res


Padrao = namedtuple("Padrao", "nome onde funcao motivo origem")
COLADO = ("servidor", "pc")
TODOS = ("servidor", "pc", "script-bash", "script-zsh")
PADROES = [
    Padrao("servidor-fora-de-parenteses", ("servidor",), p_servidor_parenteses,
           "bloco do servidor vai todo dentro de ( … ): set -e ou exit colado no SSH fecha a sessão",
           "instruções 10; ref-tv Shell (set -euo pipefail colado no SSH)"),
    Padrao("servidor-sem-set+H", ("servidor",), p_servidor_set_h,
           "sem 'set +H' o bash expande '!' da colagem como histórico",
           "instruções 10"),
    Padrao("pc-sem-hostname", ("pc",), p_pc_hostname,
           "sem o teste de hostname o bloco do PC roda no servidor se colado no terminal errado",
           "instruções 10"),
    Padrao("zsh-exclamacao", ("pc",), p_zsh_exclamacao,
           "'!' solto ou em aspas duplas vira histórico no zsh (event not found); "
           "use aspas simples ou [^0-9] em vez de [!0-9]",
           "instruções 10; ref-tv Shell ([!0-9])"),
    Padrao("zsh-variavel-dois-pontos", ("pc", "script-zsh"), p_zsh_variavel_dois_pontos,
           "no zsh $VAR: aplica modificador ($S:t, $S:a); escrever \"${VAR}:…\"",
           "erros 03/12 (scp $S:arquivo virou cópia local, p142)"),
    Padrao("zsh-rm-curinga", ("pc", "script-zsh"), p_zsh_rm_curinga,
           "curinga sem arquivo para o bloco no zsh (no matches found); "
           "use find ~/Downloads -maxdepth 1 -name '<nome>*' -delete",
           "erros 24/11 (rm -f ~/Downloads/<nome>*)"),
    Padrao("scp-varios-remotos", TODOS, p_scp_varios_remotos,
           "um host:arquivo por scp",
           "instruções 10"),
    Padrao("scp-downloads", TODOS, p_scp_downloads,
           "scp de ~/Downloads pode mandar a cópia velha ('nome (1)'); use enviar-servidor <nome>",
           "erros 24/11 (p88); instruções 13"),
    Padrao("echo-depois-de-pipe", TODOS, p_echo_depois_de_pipe,
           "'|| echo' depois de pipe esconde a falha do começo do cano",
           "erros 24/11 (p101)"),
    Padrao("pipefail-head-grep", TODOS, p_pipefail_head_grep,
           "com pipefail, head/grep -q fecham o cano cedo e o comando da esquerda sai com 141 (SIGPIPE)",
           "instruções 10"),
    Padrao("heredoc-sem-aspas", TODOS, p_heredoc_sem_aspas,
           "crase, $ ou \\ em heredoc sem aspas são expandidos na hora; usar <<'FIM'",
           "instruções 10"),
    Padrao("le-entrada", COLADO, p_le_entrada,
           "comando que lê a entrada (read, atualizar.sh, docker compose run) vai num bloco só dele: "
           "o resto da colagem vira resposta",
           "erros 02/12 (read -rs do Tailscale); instruções 12"),
    Padrao("marca-ponto-e-virgula", TODOS, p_marca_ponto_e_virgula,
           "dentro do marca, 'a; b' grava só o código do último: uma tarefa por linha",
           "erros 24/11 (p103); ref-infra 6"),
    Padrao("teste-no-fim-de-chaves", TODOS, p_teste_no_fim_de_chaves,
           "'[ … ] && cmd' no fim de { …; } com pipefail/trap ERR devolve falha quando o teste é falso; "
           "terminar com '|| true'",
           "ref-tv Shell"),
]


# ---------------------------------------------------------------- execução

def decidir_onde(b):
    sig = b.linhas_significativas()
    if not sig:
        return None
    primeira = b.texto.split("\n")[sig[0][0] - 1]
    inicio = b.texto.lstrip("\n")
    if inicio.startswith("#!"):
        return "script-zsh" if re.match(r"#!\S*(?:/|env\s+)zsh\b", inicio) else "script-bash"
    if _GUARDA_PC.match(primeira):
        return "pc"
    if re.match(r"^\s*\(", sig[0][1]) and not re.match(r"^\s*\(\(", sig[0][1]):
        juntas = " ".join(t for _, t in sig[:2])
        if re.match(r"^\s*\(\s*set\b[^;\n]*\+H\b", juntas):
            return "servidor"
    return None


def checar(texto, onde="auto"):
    """Devolve [(linha, nome, motivo)] ordenado; lista vazia = OK."""
    b = Bloco(texto)
    if not b.linhas_significativas():
        return []
    problemas = []
    if onde == "script":
        onde = decidir_onde(b)
        onde = onde if onde in ("script-bash", "script-zsh") else "script-bash"
    if onde == "auto":
        onde = decidir_onde(b)
        if onde is None:
            problemas.append((1, "cabecalho",
                              "não começa com '( set +H' (servidor) nem com "
                              "'[ \"$(hostname)\" != homeserver ] &&' (PC); use --onde"))
    for p in PADROES:
        if onde is not None and onde not in p.onde:
            continue
        if onde is None and p.onde != TODOS:
            continue
        for linha, detalhe in p.funcao(b):
            motivo = p.motivo + (" [%s]" % detalhe if detalhe else "")
            problemas.append((linha, p.nome, motivo))
    vistos, res = set(), []
    for item in sorted(problemas):
        if item not in vistos:
            vistos.add(item)
            res.append(item)
    return res


def main(argv):
    uso = "uso: checar-bloco [--onde servidor|pc|script|auto] <arquivo|->   |   checar-bloco --listar"
    onde, caminho = "auto", None
    args = list(argv)
    while args:
        a = args.pop(0)
        if a in ("-h", "--help"):
            print(__doc__.strip())
            return 0
        if a == "--listar":
            for p in PADROES:
                print("%s (%s): %s. Origem: %s" % (p.nome, "todos" if p.onde == TODOS else ", ".join(p.onde), p.motivo, p.origem))
            return 0
        if a == "--onde":
            if not args or args[0] not in ("servidor", "pc", "script", "auto"):
                print(uso, file=sys.stderr)
                return 2
            onde = args.pop(0)
        elif a.startswith("--onde="):
            onde = a.split("=", 1)[1]
            if onde not in ("servidor", "pc", "script", "auto"):
                print(uso, file=sys.stderr)
                return 2
        elif caminho is None:
            caminho = a
        else:
            print(uso, file=sys.stderr)
            return 2
    if caminho is None:
        print(uso, file=sys.stderr)
        return 2
    try:
        texto = sys.stdin.read() if caminho == "-" else open(caminho, encoding="utf-8").read()
    except OSError as erro:
        print("FALHOU: %s" % erro, file=sys.stderr)
        return 2
    problemas = checar(texto, onde)
    if not problemas:
        print("OK")
        return 0
    for linha, nome, motivo in problemas:
        print("linha %d: %s: %s" % (linha, nome, motivo))
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
