"""Math aur science symbols (Step 9): fractions, powers, roots, Greek, chemical equations.

Sawal ke text mein sirf seedhi si likhai (notation) hoti hai; yeh file usay teen jagah sahi shakal deti hai:
  to_html()   web page aur browser print ke liye (stacked fraction, root ki lakeer)
  to_rl()     ReportLab PDF Paragraph ki markup (sub/super, aur Unicode font)
  to_plain()  seedha text (list mein chhota karne ke liye, Urdu PDF ke liye)

Likhne ka tareeqa (MATH_SYMBOLS.md mein tafseel):
  $x^2 + 3x$   $frac{a}{b}$   $sqrt{x}$   $pi r^2$   $a <= b$   $3 times 4$      (\\( ... \\) bhi chalta hai)
  ce{H2O}      ce{2H2 + O2 -> 2H2O}      ce{Fe^3+}      ce{SO4^2-}               (chemistry)
AI ke JSON jawab mein backslash gadbad karta hai (\\f, \\t, \\n), is liye backslash ke baghair wale naam
(frac, sqrt, pi, times ...) bhi chalte hain.

Is file mein Django ka koi import nahi, is liye alag se test ho sakti hai (layout.py ki tarah).
"""
import html as _html
import re
from xml.sax.saxutils import escape as _xml_escape

# ---------------------------------------------------------------- tables
GREEK = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "zeta": "ζ", "eta": "η",
    "theta": "θ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π",
    "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ", "phi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π", "Sigma": "Σ",
    "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
}
SYMBOLS = {
    "times": "×", "div": "÷", "pm": "±", "mp": "∓", "cdot": "·", "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥",
    "ne": "≠", "neq": "≠", "approx": "≈", "equiv": "≡", "sim": "∼", "propto": "∝", "infty": "∞",
    "to": "→", "rightarrow": "→", "leftarrow": "←", "leftrightarrow": "↔", "Rightarrow": "⇒",
    "Leftrightarrow": "⇔", "rightleftharpoons": "⇌", "uparrow": "↑", "downarrow": "↓",
    "circ": "°", "degree": "°", "angle": "∠", "triangle": "△", "perp": "⊥", "parallel": "∥",
    "therefore": "∴", "because": "∵", "sum": "∑", "prod": "∏", "int": "∫", "partial": "∂", "nabla": "∇",
    "in": "∈", "notin": "∉", "subset": "⊂", "subseteq": "⊆", "supset": "⊃", "cup": "∪", "cap": "∩",
    "emptyset": "∅", "forall": "∀", "exists": "∃", "ldots": "…", "cdots": "⋯", "prime": "′",
    "lt": "<", "gt": ">", "ll": "≪", "gg": "≫", "mid": "∣", "neg": "¬", "land": "∧", "lor": "∨",
    "oplus": "⊕", "otimes": "⊗", "hbar": "ℏ", "ell": "ℓ", "quad": " ", "qquad": "  ",
}
FUNCS = {"sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "lim", "exp", "min", "max"}
# Backslash ke baghair bhi pehchane jate hain (sirf $...$ ke andar). Chhote lafz (in, to, le ...) nahi,
# kyun ke woh asal lafz ya variable ho sakte hain.
BARE = ({"alpha", "beta", "gamma", "delta", "theta", "lambda", "sigma", "omega", "pi", "mu", "phi",
         "Delta", "Omega", "Sigma", "Pi", "Theta", "Lambda"}
        | {"frac", "sqrt", "times", "div", "pm", "cdot", "infty", "degree", "angle", "triangle"})
_OPS = (("<=>", "⇔"), ("<->", "↔"), ("->", "→"), ("=>", "⇒"), ("<=", "≤"), (">=", "≥"), ("!=", "≠"),
        ("+-", "±"), ("~=", "≈"))

_SUB_CH = "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓ"
_SUB_TO = "0123456789+-=()aeox"
_SUP_CH = "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ"
_SUP_TO = "0123456789+-=()ni"
_TO_SUB = dict(zip(_SUB_TO, _SUB_CH))
_TO_SUP = dict(zip(_SUP_TO, _SUP_CH))
_TO_SUB["−"] = "₋"
_TO_SUP["−"] = "⁻"

# Jab PDF mein Unicode font na mile to yeh ASCII roop likhe jate hain (dibbe/black box se behtar).
FALLBACK = {v: k for k, v in GREEK.items()}
FALLBACK.update({"√": "sqrt", "→": "->", "←": "<-", "↔": "<->", "⇌": "<=>", "⇒": "=>", "⇔": "<=>", "≤": "<=",
                 "≥": ">=", "≠": "!=", "≈": "~", "∞": "inf", "−": "-", "⁄": "/", "∴": "so", "∵": "as",
                 "∠": "angle ", "△": "triangle ", "∑": "sum", "∏": "prod", "∫": "int", "∈": "in", "∉": "not in",
                 "⊂": "subset", "⊆": "subset", "⊃": "superset", "∪": "U", "∩": "n", "∅": "{}", "⊥": "perp",
                 "∥": "||", "∂": "d", "∇": "nabla", "≡": "==", "∼": "~", "∝": "prop", "↑": "(up)", "↓": "(down)",
                 "∓": "-+", "…": "...", "⋯": "...", "′": "'", "≪": "<<", "≫": ">>", "ℏ": "h", "ℓ": "l"})


def _needs_font(ch):
    """Helvetica (WinAnsi) mein na milne wale harf."""
    try:
        ch.encode("cp1252")
        return False
    except UnicodeEncodeError:
        return True


# ---------------------------------------------------------------- parser: math
_WORD = re.compile(r"[A-Za-z]+")
_SCRIPT = re.compile(r"[+\-−]?(?:\d+(?:\.\d+)?|[A-Za-z])")


def _add(out, text):
    """Plain text node, pichhle text node mein jod kar."""
    if not text:
        return
    if out and out[-1][0] == "t":
        out[-1] = ("t", out[-1][1] + text)
    else:
        out.append(("t", text))


def _brace_raw(s, i):
    """s[i] == '{' ho to (andar ka raw text, '}' ke baad ki jagah); warna (None, i)."""
    if s[i:i + 1] != "{":
        return None, i
    depth = 0
    for j in range(i, len(s)):
        if s[j] == "{":
            depth += 1
        elif s[j] == "}":
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
    return None, i


def parse_math(s):
    nodes, _ = _seq(s, 0, False)
    return nodes


def _seq(s, i, until_brace):
    out, n = [], len(s)
    while i < n:
        c = s[i]
        if until_brace and c == "}":
            return out, i + 1
        if c == "{":
            inner, i = _seq(s, i + 1, True)
            out.extend(inner)
        elif c == "}":
            i += 1                                   # bejaa band bracket
        elif c in "^_":
            arg, i = _script_arg(s, i + 1, c == "^")
            if c == "^" and arg == [("t", "°")]:
                _add(out, "°")                       # 30^\circ: degree ka nishan pehle se upar hota hai
            else:
                out.append(("sup" if c == "^" else "sub", arg))
        elif c == "\\":
            m = _WORD.match(s, i + 1)
            if m:
                i = _command(m.group(), s, m.end(), out)
            else:
                ch = s[i + 1:i + 2]
                _add(out, {",": " ", ";": " ", ":": " ", " ": " ", "!": ""}.get(ch, ch))
                i += 2
        elif c.isalpha():
            m = _WORD.match(s, i)
            w = m.group()
            if w in BARE or w in FUNCS or (w == "ce" and s[m.end():m.end() + 1] == "{"):
                i = _command(w, s, m.end(), out)
            else:
                _add(out, w)
                i = m.end()
        else:
            for op, sym in _OPS:
                if s.startswith(op, i):
                    _add(out, sym)
                    i += len(op)
                    break
            else:
                _add(out, c)
                i += 1
    return out, i


def _arg(s, i):
    """Command ka ek argument: {..}, \\command, ya ek harf. (nodes, nayi jagah)"""
    while i < len(s) and s[i] == " ":
        i += 1
    if i >= len(s):
        return [], i
    if s[i] == "{":
        return _seq(s, i + 1, True)
    out = []
    if s[i] == "\\":
        m = _WORD.match(s, i + 1)
        if m:
            return out, _command(m.group(), s, m.end(), out)
    _add(out, s[i])
    return out, i + 1


def _script_arg(s, i, is_sup):
    if s[i:i + 1] == "{":
        nodes, j = _seq(s, i + 1, True)
    elif s[i:i + 1] == "\\":
        nodes, j = _arg(s, i)
    else:
        m = _SCRIPT.match(s, i)
        if m:
            nodes, j = [("t", m.group())], m.end()
        elif i < len(s):
            nodes, j = [("t", s[i])], i + 1
        else:
            nodes, j = [], i
    if is_sup:                                       # charge/power ka minus: lamba ('−')
        nodes = [(n[0], n[1].replace("-", "−")) if n[0] == "t" else n for n in nodes]
    return nodes, j


def _command(name, s, i, out):
    if name in ("frac", "dfrac", "tfrac"):
        a, i = _arg(s, i)
        b, i = _arg(s, i)
        out.append(("frac", a, b))
    elif name == "sqrt":
        idx = None
        if s[i:i + 1] == "[":
            j = s.find("]", i)
            if j != -1:
                idx, i = parse_math(s[i + 1:j]), j + 1
        a, i = _arg(s, i)
        out.append(("sqrt", a, idx))
    elif name in ("overline", "bar"):
        a, i = _arg(s, i)
        out.append(("over", a))
    elif name in ("text", "textrm", "mathrm", "mathbf", "textbf", "mathit", "operatorname", "mbox", "vec", "hat",
                  "underline"):
        a, i = _arg(s, i)
        out.extend(a)
    elif name == "ce":
        raw, j = _brace_raw(s, i)
        if raw is not None:
            out.extend(parse_ce(raw))
            i = j
    elif name in ("left", "right"):
        pass
    elif name in FUNCS:
        out.append(("f", name))
    elif name in GREEK:
        _add(out, GREEK[name])
    elif name in SYMBOLS:
        _add(out, SYMBOLS[name])
    else:
        _add(out, name)
    return i


# ---------------------------------------------------------------- parser: chemistry
_DIGITS = re.compile(r"\d+")
_CE_SUP = re.compile(r"\d*[+\-−]?|[A-Za-z]")


def parse_ce(s):
    """ce{...}: element ke baad ke number neeche (H2O), ^ se charge/power, -> se teer, shuru ka number coefficient."""
    out, i, n, prev = [], 0, len(s), ""             # prev: "A" harf ya ) ], "D" subscript number, "" baqi
    while i < n:
        c = s[i]
        if s.startswith("<=>", i):
            _add(out, "⇌"); i += 3; prev = ""
        elif s.startswith("<->", i):
            _add(out, "↔"); i += 3; prev = ""
        elif s.startswith("->", i):
            _add(out, "→"); i += 2; prev = ""
        elif s.startswith("<-", i):
            _add(out, "←"); i += 2; prev = ""
        elif c in "^_":
            if s[i + 1:i + 2] == "{":
                raw, j = _brace_raw(s, i + 1)
                raw = raw if raw is not None else ""
                if raw == "" and j == i + 1:
                    j = i + 2
            else:
                m = _CE_SUP.match(s, i + 1)
                raw = m.group() if m else s[i + 1:i + 2]
                j = i + 1 + len(raw)
                if not raw:
                    j = i + 2
            if c == "^":
                raw = raw.replace("-", "−")
            if raw:
                out.append(("sup" if c == "^" else "sub", [("t", raw)]))
            i, prev = j, "D"
        elif c.isdigit():
            m = _DIGITS.match(s, i)
            if prev in ("A", "D"):
                out.append(("sub", [("t", m.group())]))
                prev = "D"
            else:
                _add(out, m.group())
                prev = ""
            i = m.end()
        elif c in "+-" and prev in ("A", "D") and (i + 1 >= n or s[i + 1] in " ,;)]}"):
            out.append(("sup", [("t", "+" if c == "+" else "−")]))
            i += 1
            prev = ""
        elif c in "{}":
            i += 1
        else:
            _add(out, c)
            prev = "A" if (c.isalpha() or c in ")]") else ""
            i += 1
    return out


# ---------------------------------------------------------------- text -> segments
def _valid_dollar(text, i, j):
    inner = text[i:j]
    return (bool(inner) and not inner[0].isspace() and not inner[-1].isspace()
            and not text[j + 1:j + 2].isdigit() and "\n\n" not in inner)


def split(text):
    """[('t', raw_text) | ('m', nodes)]: delimiters ke andar math/chemistry, baqi seedha text."""
    text = text or ""
    if "$" not in text and "\\" not in text and "ce{" not in text:
        return [("t", text)] if text else []
    segs, buf, i, n = [], [], 0, len(text)

    def flush():
        if buf:
            segs.append(("t", "".join(buf)))
            buf.clear()

    while i < n:
        c = text[i]
        if c == "\\":
            nxt = text[i + 1:i + 2]
            if nxt == "$":
                buf.append("$"); i += 2; continue
            close = {"(": "\\)", "[": "\\]"}.get(nxt)
            if close:
                j = text.find(close, i + 2)
                if j != -1:
                    flush(); segs.append(("m", parse_math(text[i + 2:j]))); i = j + 2; continue
            if text.startswith("\\ce{", i):
                raw, j = _brace_raw(text, i + 3)
                if raw is not None:
                    flush(); segs.append(("m", parse_ce(raw))); i = j; continue
            buf.append(c); i += 1; continue
        if c == "$":
            if text.startswith("$$", i):
                j = text.find("$$", i + 2)
                if j != -1 and text[i + 2:j].strip():
                    flush(); segs.append(("m", parse_math(text[i + 2:j]))); i = j + 2; continue
            j = i + 1
            while True:
                j = text.find("$", j)
                if j == -1 or text[j - 1] != "\\":
                    break
                j += 1
            if j != -1 and _valid_dollar(text, i + 1, j):
                flush(); segs.append(("m", parse_math(text[i + 1:j]))); i = j + 1; continue
            buf.append(c); i += 1; continue
        if c == "c" and text.startswith("ce{", i) and not (i and (text[i - 1].isalnum() or text[i - 1] == "_")):
            raw, j = _brace_raw(text, i + 2)
            if raw is not None:
                flush(); segs.append(("m", parse_ce(raw))); i = j; continue
        buf.append(c); i += 1
    flush()
    return segs


def has_markup(text):
    return any(k == "m" for k, _ in split(text))


# ---------------------------------------------------------------- HTML
def _h_nodes(nodes):
    out = []
    for n in nodes:
        k = n[0]
        if k in ("t", "f"):
            out.append(_html.escape(n[1]))
        elif k == "sup":
            out.append("<sup>" + _h_nodes(n[1]) + "</sup>")
        elif k == "sub":
            out.append("<sub>" + _h_nodes(n[1]) + "</sub>")
        elif k == "frac":
            out.append('<span class="mfrac"><span class="mfn">' + _h_nodes(n[1]) + '</span><span class="mfd">'
                       + _h_nodes(n[2]) + "</span></span>")
        elif k == "sqrt":
            idx = '<sup class="mix">' + _h_nodes(n[2]) + "</sup>" if n[2] else ""
            out.append('<span class="msq">' + idx + '<span class="msr">√</span><span class="msv">'
                       + _h_nodes(n[1]) + "</span></span>")
        elif k == "over":
            out.append('<span class="mov">' + _h_nodes(n[1]) + "</span>")
    return "".join(out)


def to_html(text):
    """Safe HTML (har cheez escape hoti hai). Naya line <br> ban jati hai."""
    out = []
    for kind, val in split(text):
        if kind == "t":
            out.append(_html.escape(val).replace("\r\n", "\n").replace("\n", "<br>"))
        else:
            out.append('<span class="mx" dir="ltr">' + _h_nodes(val) + "</span>")
    return "".join(out)


# ---------------------------------------------------------------- plain text
def _ok_all(ch):
    return True


def _p_nodes(nodes, ok):
    out = []
    for n in nodes:
        k = n[0]
        if k in ("t", "f"):
            out.append("".join(ch if (ord(ch) < 128 or ok(ch)) else FALLBACK.get(ch, ch) for ch in n[1]))
        elif k in ("sup", "sub"):
            inner = _p_nodes(n[1], ok)
            table = _TO_SUP if k == "sup" else _TO_SUB
            if inner and all(ch in table and ok(table[ch]) for ch in inner):
                out.append("".join(table[ch] for ch in inner))
            else:
                out.append(("^" if k == "sup" else "_") + (inner if len(inner) <= 1 else "(" + inner + ")"))
        elif k == "frac":
            a, b = _p_nodes(n[1], ok), _p_nodes(n[2], ok)
            out.append((a if len(a) <= 1 else "(" + a + ")") + "/" + (b if len(b) <= 1 else "(" + b + ")"))
        elif k == "sqrt":
            a = _p_nodes(n[1], ok)
            root = "√" if ok("√") else "sqrt"
            idx = _p_nodes(n[2], ok) if n[2] else ""
            out.append(idx + root + (a if (len(a) <= 1 and root == "√") else "(" + a + ")"))
        elif k == "over":
            out.append(_p_nodes(n[1], ok))
    return "".join(out)


def to_plain(text, ok=None):
    """Seedha text. ok(ch): font mein harf maujood hai? (na ho to ASCII roop). Default: sab theek."""
    ok = ok or _ok_all
    parts = []
    for kind, val in split(text):
        parts.append(val if kind == "t" else _p_nodes(val, ok))
    return "".join(parts)


# ---------------------------------------------------------------- ReportLab markup
_SCRIPT_RUN = re.compile("([" + _SUB_CH + "]+)|([" + _SUP_CH + "]+)")


def _rl_chars(raw, font):
    out, run = [], []

    def flush():
        if run:
            out.append('<font name="%s">%s</font>' % (font, _xml_escape("".join(run))))
            run.clear()

    for ch in raw:
        if ch == "\r":
            continue
        if ch == "\n":
            flush(); out.append("<br/>")
        elif _needs_font(ch):
            if font:
                run.append(ch)
            else:
                flush(); out.append(_xml_escape(FALLBACK.get(ch, "?")))
        else:
            flush(); out.append(_xml_escape(ch))
    flush()
    return "".join(out)


def _rl_text(raw, font):
    """Seedha text: pehle se likhe Unicode sub/superscript ko <sub>/<super> banao (Helvetica mein woh dibbe bante hain)."""
    out, pos = [], 0
    for m in _SCRIPT_RUN.finditer(raw):
        out.append(_rl_chars(raw[pos:m.start()], font))
        if m.group(1):
            out.append("<sub>" + _xml_escape(m.group(1).translate(str.maketrans(_SUB_CH, _SUB_TO))) + "</sub>")
        else:
            out.append("<super>" + _xml_escape(m.group(2).translate(str.maketrans(_SUP_CH, _SUP_TO))) + "</super>")
        pos = m.end()
    out.append(_rl_chars(raw[pos:], font))
    return "".join(out)


def _rl_nodes(nodes, font, script=False):
    out = []
    for n in nodes:
        k = n[0]
        if k in ("t", "f"):
            out.append(_rl_chars(n[1], font))
        elif k in ("sup", "sub"):
            inner = _rl_nodes(n[1], font, True)
            tag = "super" if k == "sup" else "sub"
            out.append(inner if script else "<%s>%s</%s>" % (tag, inner, tag))
        elif k == "frac":
            a, b = _p_nodes(n[1], _ok_all), _p_nodes(n[2], _ok_all)
            ra, rb = _rl_nodes(n[1], font, True), _rl_nodes(n[2], font, True)
            if not script and a.isalnum() and b.isalnum() and len(a) <= 3 and len(b) <= 3:
                out.append("<super>%s</super>/<sub>%s</sub>" % (ra, rb))
            else:
                out.append(("(%s)" if len(a) > 1 else "%s") % ra + "/" + ("(%s)" if len(b) > 1 else "%s") % rb)
        elif k == "sqrt":
            inner = _rl_nodes(n[1], font, script)
            plain = _p_nodes(n[1], _ok_all)
            root = _rl_chars("√", font)
            idx = _rl_nodes(n[2], font, True) if n[2] else ""
            if idx:
                idx = idx if script else "<super>%s</super>" % idx
            wrap = len(plain) > 1 or not font
            out.append(idx + root + ("(%s)" % inner if wrap else inner))
        elif k == "over":
            out.append(_rl_nodes(n[1], font, script))
    return "".join(out)


def to_rl(text, font=None):
    """ReportLab Paragraph ki markup. font: Unicode font ka registered naam (na ho to ASCII roop)."""
    out = []
    for kind, val in split(text):
        out.append(_rl_text(val, font) if kind == "t" else _rl_nodes(val, font))
    return "".join(out)
