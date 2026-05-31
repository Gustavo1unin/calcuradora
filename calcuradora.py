
import ast
import operator
import re
import sys
import math

# Optional server dependencies (se instalar, permite rodar como servidor HTTP)
try:
    from flask import Flask, request, jsonify
    from flask_cors import CORS
    HAVE_FLASK = True
except Exception:
    HAVE_FLASK = False

# Operadores permitidos e suas funções
ALLOWED_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
}

# Funções matemáticas permitidas (para expressões como sin(x), sqrt(x))
ALLOWED_FUNCTIONS = {
    'sin': math.sin,
    'cos': math.cos,
    'tan': math.tan,
    'sqrt': math.sqrt,
    'log': math.log,
    'ln': math.log,
    'abs': abs,
    'ceil': math.ceil,
    'floor': math.floor,
}

CONSTANTS = {'pi': math.pi, 'e': math.e} 

# Substituições simples de português para operadores
REPLACEMENTS = [
    (r"\bmais\b", "+"),
    (r"\bmais um\b", "+1"),
    (r"\bmenos\b", "-"),
    (r"\bvezes\b", "*"),
    (r"\bdividido por\b", "/"),
    (r"\bdividido\b", "/"),
    (r"\bporcento\b", "%"),
    (r"\bpercento\b", "%"),
    (r"\bponto\b", "."),
    (r"\bvírgula\b", "."),
    (r"\bvirgula\b", "."),
    (r"\belevad[oa] a\b", "**"),
]


def text_to_expression(text: str) -> str:
    """Converte uma frase em português para uma expressão matemática.

    Suporta:
      - números por extenso (ex.: 'vinte e três')
      - 'elevado a', 'ao quadrado', 'ao cubo'
      - 'raiz de' e 'raiz quadrada de'
    """
    t = text.lower()
    # remover pontuação comum
    t = re.sub(r"[?¿!.,]", " ", t)
    # remover palavras comuns
    for pat in [r"\bquanto(s)? é\b", r"\bcalcule\b", r"\bquanto(s)?\b", r"\bvale(s)?\b", r"\bpor favor\b"]:
        t = re.sub(pat, " ", t)
    t = re.sub(r"\s+", " ", t).strip()

    # Converter números por extenso para dígitos (suporte básico)
    def replace_number_words(s: str) -> str:
        units = {"zero":0,"um":1,"uma":1,"dois":2,"duas":2,"três":3,"tres":3, "quatro":4,"cinco":5,"seis":6,"sete":7,"oito":8,"nove":9}
        teens = {"dez":10,"onze":11,"doze":12,"treze":13,"catorze":14,"quatorze":14,"quinze":15,"dezesseis":16,"dezassete":17,"dezessete":17,"dezoito":18,"dezenove":19}
        tens = {"vinte":20,"trinta":30,"quarenta":40,"cinquenta":50,"sessenta":60,"setenta":70,"oitenta":80,"noventa":90}
        hundreds = {"cem":100,"cento":100,"duzentos":200,"trezentos":300,"quatrocentos":400,"quinhentos":500,"seiscentos":600,"setecentos":700,"oitocentos":800,"novecentos":900}
        scales = {"mil":1000}

        words = s.split()
        i = 0
        out = []
        while i < len(words):
            if words[i] in units or words[i] in teens or words[i] in tens or words[i] in hundreds or words[i] in scales:
                # gather sequence
                j = i
                seq = []
                STOP_WORDS = set(("e", "por", "de", "dividido", "vezes", "mais", "menos", "(", ")", "elevado", "elevada", "ao", "a", "quadrado", "cubo", "raiz"))
                while j < len(words) and words[j] not in STOP_WORDS:
                    seq.append(words[j])
                    j += 1
                # parse seq
                total = 0
                current = 0
                aborted = False
                for w in seq:
                    if w in units:
                        current += units[w]
                    elif w in teens:
                        current += teens[w]
                    elif w in tens:
                        current += tens[w]
                    elif w in hundreds:
                        current += hundreds[w]
                    elif w in scales:
                        current = max(1, current) * scales[w]
                        total += current
                        current = 0
                    elif w == "e":
                        continue
                    else:
                        aborted = True
                        break
                if aborted:
                    out.extend(seq)
                else:
                    total += current
                    out.append(str(total))
                i = j
            else:
                out.append(words[i])
                i += 1
        return " ".join(out)

    t = replace_number_words(t)

    # transformar chamadas de função sem parênteses: 'sqrt 9' -> 'sqrt(9)'
    for fname in ALLOWED_FUNCTIONS.keys():
        # só envolver com parênteses quando não houver '(' imediatamente após o nome
        t = re.sub(rf"\b{fname}\b\s+(?!\()([0-9a-z().+\-*/%]+)", rf"{fname}(\1)", t)

    # tratar raízes: 'raiz de X' -> (X)**0.5
    t = re.sub(r"raiz(?: quadrada)? de ([0-9a-z().+\-*/% ]+)", r"(\1)**0.5", t)
    # tratar 'ao quadrado/cubo' e 'elevado a'
    t = re.sub(r"(\d+)\s*(?:ao )?quadrado", r"(\1)**2", t)
    t = re.sub(r"(\d+)\s*(?:ao )?cubo", r"(\1)**3", t)
    t = re.sub(r"\belevad[oa] a\b", "**", t)

    # substituir palavras por operadores
    # adicionar 'sobre' -> '/' para permitir 'pi sobre 2'
    REPLACEMENTS_LOCAL = REPLACEMENTS + [(r"\bsobre\b", "/")]
    for pat, rep in REPLACEMENTS_LOCAL:
        t = re.sub(pat, rep, t)

    # manter apenas caracteres seguros (permitir letras para nomes como sin, pi)
    t = re.sub(r"[^0-9a-z+\-*/%.()\s*]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    # tratar decimais escritos com 'vírgula' ou 'ponto' (ex.: '2 vírgula 5')
    t = re.sub(r"(\d+)\s*(?:virgula|vírgula|ponto)\s*(\d+)", r"\1.\2", t)
    # remover espaços entre tokens para formar uma expressão válida
    t = t.replace(" ", "")
    return t


class EvalVisitor(ast.NodeVisitor):
    def visit(self, node):
        # expression wrapper
        if isinstance(node, ast.Expression):
            return self.visit(node.body)
        # binary operations
        elif isinstance(node, ast.BinOp):
            left = self.visit(node.left)
            right = self.visit(node.right)
            op_type = type(node.op)
            if op_type in ALLOWED_OPERATORS:
                return ALLOWED_OPERATORS[op_type](left, right)
            raise ValueError(f"Operador não permitido: {op_type}")
        # unary operations
        elif isinstance(node, ast.UnaryOp):
            operand = self.visit(node.operand)
            op_type = type(node.op)
            if op_type in ALLOWED_OPERATORS:
                return ALLOWED_OPERATORS[op_type](operand)
            raise ValueError(f"Operador unário não permitido: {op_type}")
        # numbers
        elif isinstance(node, ast.Num):
            return node.n
        elif isinstance(node, ast.Constant):  # Python 3.8+
            if isinstance(node.value, (int, float)):
                return node.value
            raise ValueError("Constante não numérica não permitida")
        # names (constantes)
        elif isinstance(node, ast.Name):
            if node.id in CONSTANTS:
                return CONSTANTS[node.id]
            raise ValueError(f"Nome não permitido: {node.id}")
        # chamadas de função permitidas (somente nomes simples)
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                fname = node.func.id
                if fname in ALLOWED_FUNCTIONS:
                    args = [self.visit(a) for a in node.args]
                    # permitir funções com 1 ou 2 argumentos (log base)
                    return ALLOWED_FUNCTIONS[fname](*args)
            raise ValueError("Chamadas de função não permitidas ou função desconhecida")
        else:
            raise ValueError(f"Expressão não permitida: {type(node)}")


def safe_eval(expr: str):
    """Avalia uma expressão matemática de forma segura."""
    try:
        tree = ast.parse(expr, mode="eval")
        visitor = EvalVisitor()
        return visitor.visit(tree)
    except Exception as e:
        raise ValueError(f"Erro ao avaliar expressão: {e}")


def calcular(frase: str):
    expr = text_to_expression(frase)
    if not expr:
        raise ValueError("Não consegui entender a expressão.")
    return safe_eval(expr)


def repl():
    print("IA simples — calculadora (digite 'sair' para encerrar)")
    while True:
        try:
            texto = input('> ')
        except (EOFError, KeyboardInterrupt):
            print('\nSaindo...')
            break
        if texto.strip().lower() in ("sair", "fim", "exit"):
            print('Tchau!')
            break
        try:
            res = calcular(texto)
            print(res)
        except Exception as e:
            print(f"Erro: {e}")


if __name__ == '__main__':
    if len(sys.argv) > 1:
        if sys.argv[1] in ('serve', 'server'):
            if not HAVE_FLASK:
                print("Flask não está instalado. Instale via: pip install -r requirements.txt")
                sys.exit(1)
            app = Flask(__name__)
            CORS(app)

            @app.route('/health')
            def health():
                return jsonify({'ok': True})

            @app.route('/calculate', methods=['POST'])
            def calculate_api():
                data = request.get_json() or {}
                q = data.get('query') or request.form.get('query') or ''
                try:
                    res = calcular(q)
                    expr = text_to_expression(q)
                    return jsonify({'ok': True, 'query': q, 'expression': expr, 'result': res})
                except Exception as e:
                    return jsonify({'ok': False, 'error': str(e)}), 400

            print("Servidor rodando em http://127.0.0.1:5000 — endpoint POST /calculate")
            app.run()
        else:
            entrada = " ".join(sys.argv[1:])
            try:
                print(calcular(entrada))
            except Exception as e:
                print(f"Erro: {e}")
    else:
        repl()
