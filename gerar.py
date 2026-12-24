"""Gera o perfil do GitHub: busca os dados na API e desenha os SVGs. Só biblioteca padrão."""
import datetime as dt, hashlib, html, json, math, os, pathlib, sys, urllib.request
from zoneinfo import ZoneInfo

RAIZ = pathlib.Path(__file__).parent
CFG = json.loads((RAIZ / "perfil.json").read_text("utf-8"))
LETRAS = json.loads((RAIZ / "fontes/letras.json").read_text("utf-8"))
SAIDA = RAIZ / "assets"
HOJE = dt.datetime.now(ZoneInfo("America/Sao_Paulo")).date()
MES = "jan fev mar abr mai jun jul ago set out nov dez".split()

FUNDO, PAINEL, LINHA, ASFALTO = "#141413", "#1D1C1A", "#34312C", "#2A2825"
AREIA, CINZA, LARANJA = "#F2E8D8", "#A79E90", "#FF6A2B"
ROXO, VERDE, AMARELO = "#B987FF", "#45D39A", "#FFC93C"   # código de cores da cronometragem
PNEUS = ["#FF4B4B", AMARELO, "#F5F5F5", VERDE, "#4C9BFF"]  # macio, médio, duro, intermediário, chuva

# ---------------------------------------------------------------- dados
REPOS = "repositories(first:100,orderBy:{field:PUSHED_AT,direction:DESC}%s){nodes{nameWithOwner pushedAt primaryLanguage{name}}}"
PESSOA = """query($u:String!){user(login:$u){contributionsCollection{contributionCalendar{weeks{contributionDays{date contributionCount}}}}
 %s}}""" % (REPOS % ",ownerAffiliations:OWNER,isFork:false")
ORG = "query($u:String!){organization(login:$u){%s}}" % (REPOS % "")
FUSO = ZoneInfo("America/Sao_Paulo")

def codigo(repo):
    """Nome embaralhado: perfil.json é público e não deve listar repositório privado."""
    return hashlib.sha256(repo.encode()).hexdigest()[:12]

def api(consulta, login, token):
    req = urllib.request.Request("https://api.github.com/graphql",
        json.dumps({"query": consulta, "variables": {"u": login}}).encode(),
        {"Authorization": "Bearer " + token, "User-Agent": "perfil"})
    r = json.load(urllib.request.urlopen(req, timeout=30))
    if r.get("errors"):
        raise RuntimeError("API do GitHub: " + "; ".join(e["message"] for e in r["errors"]))
    return next(iter(r["data"].values()))

def buscar():
    if "--local" in sys.argv:                    # só para prévia; o arquivo nunca vai para o repositório
        return json.loads((RAIZ / "dados-locais.json").read_text("utf-8"))
    dia = lambda q: dt.datetime.fromisoformat(q.replace("Z", "+00:00")).astimezone(FUSO).date().isoformat() if q else ""
    u = api(PESSOA, CFG["usuario"], os.environ["TOKEN"])
    nos = [(n, True) for n in u["repositories"]["nodes"]]
    if os.environ.get("TOKEN_ORG"):              # opcional: sem ele, os projetos da organização saem sem data
        try: nos += [(n, False) for n in api(ORG, CFG["organizacao"], os.environ["TOKEN_ORG"])["repositories"]["nodes"]]
        except Exception as e: print(f"::warning::Organização não lida: {e}")
    return {"dias": {d["date"]: d["contributionCount"]
                     for w in u["contributionsCollection"]["contributionCalendar"]["weeks"] for d in w["contributionDays"]},
            "repos": [{"nome": n["nameWithOwner"], "push": dia(n["pushedAt"]),
                       "lingua": (n["primaryLanguage"] or {}).get("name") if minha else None} for n, minha in nos]}

def analisar(d):
    dias = sorted((dt.date.fromisoformat(k), v) for k, v in d["dias"].items())
    semanas = [(dias[i][0], sum(v for _, v in dias[i:i + 7])) for i in range(0, len(dias), 7)]
    val = [v for _, v in dias]
    seq, i = 0, len(val) - 1
    if val[i] == 0: i -= 1                       # o dia de hoje ainda está correndo
    while i >= 0 and val[i]: seq, i = seq + 1, i - 1
    n, cortes = len(semanas), [0, len(semanas) // 3, 2 * len(semanas) // 3, len(semanas)]
    setores = []
    for s in range(3):
        a, b = cortes[s], cortes[s + 1]
        setores.append({"a": a, "b": b, "total": sum(v for _, v in semanas[a:b]),
                        "de": semanas[a][0], "ate": (semanas[b][0] - dt.timedelta(1)) if b < n else dias[-1][0]})
    topo = max(s["total"] for s in setores)
    melhor = setores[0]["total"]
    for s in setores:                            # roxo = melhor de todos; verde = melhorou; amarelo = o resto
        s["cor"] = ROXO if s["total"] == topo else VERDE if s["total"] > melhor else AMARELO
        melhor = max(melhor, s["total"])
    linguas = {}
    for r in d["repos"]:
        if r["lingua"]: linguas[r["lingua"]] = linguas.get(r["lingua"], 0) + 1
    push = {codigo(r["nome"]): r["push"] for r in d["repos"] if r["push"]}
    grid = []
    for p in CFG["projetos"]:
        ds = [push[x] for x in p["repos"] if x in push]
        grid.append({**p, "dias": (HOJE - dt.date.fromisoformat(max(ds))).days if ds else None})
    grid.sort(key=lambda p: 9999 if p["dias"] is None else max(p["dias"], 0))
    dia_top = max(dias, key=lambda x: x[1])
    return {"semanas": semanas, "setores": setores, "total": sum(val), "ativos": sum(v > 0 for v in val),
            "top": dia_top, "seq": seq, "linguas": sorted(linguas.items(), key=lambda x: -x[1])[:5], "grid": grid}

# ---------------------------------------------------------------- desenho
f1 = lambda x: f"{x:.1f}".rstrip("0").rstrip(".")
milhar = lambda n: f"{n:,}".replace(",", ".")
plural = lambda n, s, p: f"{n} {s if n == 1 else p}"
usadas = set()                                   # letras do SVG que está sendo montado

def compor(s, fonte):
    """Posição de cada letra (em milésimos do corpo) e a largura total, com os ajustes de par da fonte."""
    g, pares, x, saida = LETRAS[fonte]["glifos"], LETRAS[fonte]["pares"], 0, []
    for i, c in enumerate(s):
        if c not in g: c = "-"
        if i: x += pares.get(s[i - 1] + c, 0)
        saida.append((c, x)); x += g[c][0]
    return saida, x

def larg(s, tam, fonte="texto"):
    return compor(s, fonte)[1] * tam / 1000

def t(x, y, s, tam=15, cor=AREIA, fonte="texto", anc="start"):
    """Texto como desenho: o GitHub não carrega fonte de fora, e assim fica igual em todo aparelho."""
    letras, w = compor(s, fonte)
    x -= {"start": 0, "middle": .5, "end": 1}[anc] * w * tam / 1000
    o = ""
    for c, dx in letras:
        if LETRAS[fonte]["glifos"][c][1]:
            usadas.add((fonte, c)); o += f'<use href="#{fonte[:2]}{ord(c)}" x="{dx}"/>'
    return f'<g transform="translate({f1(x)} {f1(y)}) scale({tam / 1000:.4f})" fill="{cor}">{o}</g>'

def quebrar(s, tam, lim, fonte="texto"):
    linhas, atual = [], ""
    for p in s.split():
        if atual and larg(atual + " " + p, tam, fonte) > lim: linhas.append(atual); atual = p
        else: atual = (atual + " " + p).strip()
    return linhas + [atual]

def svg(nome, w, h, corpo, titulo, css="", raio=14):
    defs = "".join(f'<path id="{f[:2]}{ord(c)}" d="{LETRAS[f]["glifos"][c][1]}"/>' for f, c in sorted(usadas)); usadas.clear()
    (SAIDA / f"{nome}.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{html.escape(titulo)}">'
        f'<title>{html.escape(titulo)}</title><style>{css}@media(prefers-reduced-motion:reduce){{*{{animation:none!important}}}}</style><defs>{defs}</defs>'
        f'<rect width="{w}" height="{h}" rx="{raio}" fill="{FUNDO}"/>{corpo}</svg>', "utf-8")

def curva(p, fechada=False):
    n, s = len(p), f"M{f1(p[0][0])} {f1(p[0][1])}"
    g = (lambda i: p[i % n]) if fechada else (lambda i: p[max(0, min(n - 1, i))])
    for i in range(n if fechada else n - 1):
        a, b, c, d = g(i - 1), g(i), g(i + 1), g(i + 2)
        s += "C" + " ".join(f1(v) for v in (b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6,
                                            c[0] - (d[0] - b[0]) / 6, c[1] - (d[1] - b[1]) / 6, c[0], c[1]))
    return s + ("Z" if fechada else "")

def pista(m, cx, cy, rx, ry):
    """O ano vira um circuito: cada semana é um ponto, e semana com mais commits abre mais a curva."""
    v = [x for _, x in m["semanas"]]; n = len(v)
    suave = [(v[i - 1] + 2 * v[i] + v[(i + 1) % n]) / 4 for i in range(n)]
    topo = math.log1p(max(suave)) or 1
    pts = []
    for i, x in enumerate(suave):
        r = .40 + .60 * (math.log1p(x) / topo) ** 1.7
        a = -math.pi / 2 + 2 * math.pi * i / n
        pts.append((r * math.cos(a), r * math.sin(a)))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]      # encaixa a pista na caixa, seja qual for o traçado
    mx, my = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    ex, ey = 2 * rx / (max(xs) - min(xs)), 2 * ry / (max(ys) - min(ys))
    pts = [(cx + (x - mx) * ex, cy + (y - my) * ey) for x, y in pts]
    cam = curva(pts, True)
    o = f'<path d="{cam}" fill="none" stroke="{LINHA}" stroke-width="17" stroke-linejoin="round"/><path d="{cam}" fill="none" stroke="{ASFALTO}" stroke-width="13" stroke-linejoin="round"/>'
    for s in m["setores"]:
        o += f'<path d="{curva(pts[s["a"]:s["b"]] + [pts[s["b"] % n]])}" fill="none" stroke="{s["cor"]}" stroke-width="2.2" stroke-linecap="round" opacity=".85"/>'
    x, y = pts[0]
    for i in range(3):
        for j in range(4):
            o += f'<rect x="{f1(x - 5 + i * 3.4)}" y="{f1(y - 7 + j * 3.5)}" width="3.4" height="3.5" fill="{AREIA if (i + j) % 2 else FUNDO}"/>'
    o += f'<path class="rastro" pathLength="1000" d="{cam}"/><path class="carro" pathLength="1000" d="{cam}"/>'
    css = (f'.rastro,.carro{{fill:none;stroke-linecap:round;stroke:{LARANJA}}}'
           '.rastro{stroke-width:5;opacity:.45;stroke-dasharray:46 954;animation:v 16s linear infinite}'
           '.carro{stroke-width:10;stroke-dasharray:.1 999.9;stroke-dashoffset:-45;animation:c 16s linear infinite}'
           '@keyframes v{to{stroke-dashoffset:-1000}}@keyframes c{to{stroke-dashoffset:-1045}}')
    return o, css

def cabecalho(m):
    alt = f'{" ".join(CFG["nome"])}. {CFG["frase"]} {"; ".join(CFG["papeis"])}.'
    leg = "Meu ano em forma de pista: quanto mais atividade na semana, mais a curva abre."
    p, css = pista(m, 632, 170, 182, 122)
    o = t(40, 58, CFG["chapeu"], 16, LARANJA)
    o += t(37, 138, CFG["nome"][0], 88, AREIA, "titulo") + t(37, 214, CFG["nome"][1], 88, AREIA, "titulo")
    fr = quebrar(CFG["frase"], 19, 370); d = 25 * (len(fr) - 1)
    o += "".join(t(40, 256 + 25 * i, l, 19) for i, l in enumerate(fr))
    o += "".join(t(40, 286 + d + 21 * i, s, 15, CINZA) for i, s in enumerate(CFG["papeis"]))
    o += p + "".join(t(632, 318 + d + 18 * i, l, 13.5, CINZA, anc="middle") for i, l in enumerate(quebrar(leg, 13.5, 330)))
    svg("cabecalho", 860, 356 + d, o, alt, css)
    fr = quebrar(CFG["frase"], 18.5, 352); d = 25 * (len(fr) - 1)
    p, css = pista(m, 200, 442 + d, 160, 104)
    o = t(24, 46, CFG["chapeu"], 17, LARANJA)
    o += t(22, 120, CFG["nome"][0], 86, AREIA, "titulo") + t(22, 194, CFG["nome"][1], 86, AREIA, "titulo")
    o += "".join(t(24, 234 + 25 * i, l, 18.5) for i, l in enumerate(fr)) + "".join(t(24, 264 + d + 22 * i, s, 16, CINZA) for i, s in enumerate(CFG["papeis"]))
    o += p + "".join(t(200, 588 + d + 20 * i, l, 15, CINZA, anc="middle") for i, l in enumerate(quebrar(leg, 15, 330)))
    svg("cabecalho-m", 400, 632 + d, o, alt, css)
    return alt

def telemetria(m):
    nums = [(milhar(m["total"]), "contribuições em 12 meses"), (str(m["ativos"]), "dias ativos"),
            (milhar(m["top"][1]), f'recorde, em {m["top"][0].day} de {MES[m["top"][0].month - 1]}'),
            (str(m["seq"]), "dias seguidos, agora")]
    alt = "Telemetria: " + "; ".join(f"{a} {b}" for a, b in nums) + "."
    sem, topo = m["semanas"], max(v for _, v in m["semanas"]) or 1
    def tracado(x0, x1, y0, y1, tl):
        n = len(sem); X = lambda i: x0 + (x1 - x0) * i / (n - 1); Y = lambda v: y1 - (y1 - y0) * v / topo
        o = ""
        for k, s in enumerate(m["setores"]):
            xa, xb = X(s["a"]), X(min(s["b"], n - 1))
            pts = [(X(i), Y(sem[i][1])) for i in range(s["a"], min(s["b"] + 1, n))]
            linha = "M" + "L".join(f"{f1(a)} {f1(b)}" for a, b in pts)
            o += f'<path d="{linha}L{f1(pts[-1][0])} {f1(y1)}L{f1(xa)} {f1(y1)}Z" fill="{s["cor"]}" opacity=".13"/>'
            o += f'<path class="tr" pathLength="100" style="animation-delay:{k * .7}s" d="{linha}" fill="none" stroke="{s["cor"]}" stroke-width="2.4" stroke-linejoin="round"/>'
            o += f'<rect x="{f1(xa)}" y="{f1(y1 + 9)}" width="{f1(xb - xa - 5)}" height="4" rx="2" fill="{s["cor"]}"/>'
            de, ate = MES[s["de"].month - 1], MES[s["ate"].month - 1]
            o += t(xa, y1 + 36, f"Setor {k + 1}", tl + 2, AREIA, "titulo") + t(xa, y1 + 36 + tl * 1.35, f"{de} a {ate}", tl, CINZA)
            o += t(xb - 20, y1 + 38, milhar(s["total"]), tl + 7, s["cor"], "titulo", "end")
        i = max(range(n), key=lambda i: sem[i][1]); lado = "end" if X(i) > (x0 + x1) / 2 else "start"
        o += t(X(i) + (-10 if lado == "end" else 10), y0 + 5, f"{topo} numa semana", tl, CINZA, anc=lado)
        return o
    css = ".tr{stroke-dasharray:100;animation:d 1.1s ease-out backwards}@keyframes d{from{stroke-dashoffset:100}to{stroke-dashoffset:0}}"
    o = "".join(t(40 + 200 * i, 74, a, 50, AREIA, "titulo") + t(40 + 200 * i, 98, b, 14.5, CINZA) for i, (a, b) in enumerate(nums))
    svg("telemetria", 860, 340, o + tracado(40, 820, 130, 262, 14.5), alt, css)
    o = "".join(t(24 + 184 * (i % 2), 66 + 92 * (i // 2), a, 48, AREIA, "titulo") + "".join(t(24 + 184 * (i % 2), 88 + 92 * (i // 2), b, 14.5, CINZA)) for i, (a, b) in enumerate(nums))
    svg("telemetria-m", 400, 420, o + tracado(24, 376, 222, 338, 15), alt, css)
    return alt

def quando(d):
    if d is None: return "em pista", CINZA
    if d <= 0: return "hoje", ROXO
    if d <= 7: return plural(d, "dia", "dias"), VERDE
    if d < 60: return plural(d, "dia", "dias"), AMARELO
    if d < 365: return plural(d // 30, "mês", "meses"), CINZA
    return plural(d // 365, "ano", "anos"), CINZA

titulo_grid = lambda g: "Primeira fila" if len(g) == 2 else "Grid de largada"

def grid(m):
    g = m["grid"]
    alt = "Grid de projetos: " + " ".join(f'{i + 1}. {p["nome"]}: {p["texto"]}' for i, p in enumerate(g))
    o = t(40, 52, titulo_grid(g), 30, AREIA, "titulo") + t(820, 50, "último push", 14.5, CINZA, anc="end")
    y = 72
    for i, p in enumerate(g):
        q, c = quando(p["dias"])
        o += f'<rect x="24" y="{y}" width="812" height="66" rx="8" fill="{PAINEL}"/><rect x="24" y="{y}" width="5" height="66" rx="2.5" fill="{c}"/>'
        o += t(62, y + 45, str(i + 1), 34, CINZA, "titulo", "middle") + t(96, y + 30, p["nome"], 24, AREIA, "titulo") + t(96, y + 52, p["texto"], 15, CINZA)
        o += t(816, y + 33, q, 24, c, "titulo", "end") + t(816, y + 52, p["stack"], 14, CINZA, anc="end")
        y += 74
    svg("grid", 860, y + 16, o, alt)
    o, y = t(24, 48, titulo_grid(g), 30, AREIA, "titulo"), 66
    for i, p in enumerate(g):
        q, c = quando(p["dias"]); ls = quebrar(p["texto"], 16, 306); h = 66 + 21 * len(ls)
        o += f'<rect x="12" y="{y}" width="376" height="{h}" rx="8" fill="{PAINEL}"/><rect x="12" y="{y}" width="5" height="{h}" rx="2.5" fill="{c}"/>'
        o += t(38, y + 36, str(i + 1), 30, CINZA, "titulo", "middle") + t(62, y + 34, p["nome"], 26, AREIA, "titulo") + t(374, y + 34, q, 23, c, "titulo", "end")
        o += "".join(t(62, y + 57 + 21 * k, l, 16, AREIA) for k, l in enumerate(ls)) + t(62, y + 57 + 21 * len(ls), p["stack"], 15, CINZA)
        y += h + 10
    svg("grid-m", 400, y + 8, o, alt)
    return alt

def pneu(cx, cy, r, cor, txt):
    c = 2 * math.pi * r * .80
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#0B0B0A" stroke="{LINHA}" stroke-width="2"/>'
            f'<circle class="pn" style="transform-origin:{cx}px {cy}px" cx="{cx}" cy="{cy}" r="{f1(r * .80)}" fill="none" stroke="{cor}" stroke-width="{f1(r * .11)}" stroke-dasharray="{f1(c * .39)} {f1(c * .11)}"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{f1(r * .58)}" fill="{PAINEL}"/>' + t(cx, cy + r * .24, txt, r * .72, AREIA, "titulo", "middle"))

def pneus(m):
    L = m["linguas"]
    alt = "Repositórios por linguagem principal: " + ", ".join(f"{a} {b}" for a, b in L) + ". Ferramentas: " + ", ".join(CFG["ferramentas"]) + "."
    css = ".pn{animation:g 14s linear infinite}@keyframes g{to{transform:rotate(360deg)}}"
    o = t(40, 52, "Jogo de pneus", 30, AREIA, "titulo") + t(820, 50, "repositórios por linguagem", 14.5, CINZA, anc="end")
    passo = 780 / max(len(L), 1)
    for i, (a, b) in enumerate(L):
        cx = f1(40 + passo * (i + .5)); cx = float(cx)
        o += pneu(cx, 128, 46, PNEUS[i], str(b)) + t(cx, 200, a, 17, AREIA, anc="middle")
    o += t(430, 240, "No box: " + ", ".join(CFG["ferramentas"]), 15, CINZA, anc="middle")
    svg("pneus", 860, 264, o, alt, css)
    o = t(24, 48, "Jogo de pneus", 30, AREIA, "titulo") + t(24, 72, "repositórios por linguagem", 15, CINZA)
    for i, (a, b) in enumerate(L):
        cx, cy = (72 + 128 * i, 136) if i < 3 else (136 + 128 * (i - 3), 266)
        o += pneu(cx, cy, 42, PNEUS[i], str(b)) + t(cx, cy + 66, a, 17, AREIA, anc="middle")
    base = 366 if len(L) > 3 else 236
    ls = quebrar("No box: " + ", ".join(CFG["ferramentas"]), 15.5, 352)
    o += "".join(t(200, base + 21 * k, l, 15.5, CINZA, anc="middle") for k, l in enumerate(ls))
    svg("pneus-m", 400, base + 21 * len(ls), o, alt, css)
    return alt

def botoes():
    for l in CFG["links"]:
        o = f'<rect x="1" y="1" width="148" height="50" rx="10" fill="{PAINEL}" stroke="{LINHA}"/>' + t(75, 34.5, l["rotulo"], 24, AREIA, "titulo", "middle")
        svg("link-" + l["id"], 150, 52, o, l["rotulo"], raio=10)

def leiame(alts):
    b = ["<!-- Gerado por gerar.py. Edite perfil.json, não este arquivo. -->"]
    for n, a in alts:
        b.append(f'<picture>\n  <source media="(max-width: 700px)" srcset="assets/{n}-m.svg">\n  <img src="assets/{n}.svg" width="100%" alt="{html.escape(a)}">\n</picture>\n')
    b.append('<p align="center">\n' + "\n".join(f'  <a href="{l["url"]}"><img src="assets/link-{l["id"]}.svg" width="23%" alt="{l["rotulo"]}"></a>' for l in CFG["links"]) + "\n</p>\n")
    b.append(f'<p align="center"><sub>Desenhado em Python e atualizado todo dia pelo GitHub Actions. Última volta: {HOJE:%d/%m/%Y}.</sub></p>\n')
    (RAIZ / "README.md").write_text("\n".join(b), "utf-8")

if __name__ == "__main__":
    SAIDA.mkdir(exist_ok=True)
    m = analisar(buscar())
    leiame([("cabecalho", cabecalho(m)), ("telemetria", telemetria(m)), ("grid", grid(m)), ("pneus", pneus(m))])
    botoes()
    print(f'{m["total"]} contribuições, {m["ativos"]} dias ativos, sequência de {m["seq"]}')
