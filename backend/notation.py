"""Mathematical notation from validated production expressions, not a second model."""
import ast
import math

from .expressions import Expression, ModelError


def to_tex(source: str, *, state_time: bool = False) -> str:
    allowed = {'t'} | {f'X{i}' for i in range(1, 14)} | {f'F{i}' for i in range(1, 9)}
    return expression_tex(Expression(source, allowed), state_time=state_time)


def expression_tex(expression: Expression, *, state_time: bool = False) -> str:
    def walk(n):
        if isinstance(n, ast.Constant):
            if isinstance(n.value, float) and n.value.is_integer():
                return str(int(n.value))
            value = str(n.value)
            if 'e' in value:
                mantissa, power = value.split('e')
                return mantissa + r'\cdot 10^{' + str(int(power)) + '}'
            return value
        if isinstance(n, ast.Name):
            if n.id == 't': return r'\tau'
            if n.id == 'pi': return r'\pi'
            if n.id[0] in 'XF' and n.id[1:].isdigit():
                symbol = n.id[0] + '_{' + n.id[1:] + '}'
                return symbol + '(t)' if state_time and n.id[0] == 'X' else symbol
            return n.id
        if isinstance(n, ast.UnaryOp):
            arg = walk(n.operand)
            if isinstance(n.operand, ast.BinOp): arg = r'\left(' + arg + r'\right)'
            return ('-' if isinstance(n.op, ast.USub) else '+') + arg
        if isinstance(n, ast.BinOp):
            a, b = walk(n.left), walk(n.right)
            if isinstance(n.op, ast.Div): return r'\frac{' + a + '}{' + b + '}'
            if isinstance(n.op, ast.Pow):
                scientific_constant = isinstance(n.left, ast.Constant) and r'\cdot' in a
                if isinstance(n.left, (ast.BinOp, ast.UnaryOp)) or scientific_constant:
                    a = r'\left(' + a + r'\right)'
                return '{' + a + '}^{' + b + '}'
            if isinstance(n.op, ast.Mult):
                if isinstance(n.left, ast.BinOp) and isinstance(n.left.op, (ast.Add, ast.Sub)): a = r'\left(' + a + r'\right)'
                if isinstance(n.right, ast.BinOp) and isinstance(n.right.op, (ast.Add, ast.Sub)): b = r'\left(' + b + r'\right)'
                if isinstance(n.left, ast.UnaryOp): a = r'\left(' + a + r'\right)'
                if isinstance(n.right, ast.UnaryOp): b = r'\left(' + b + r'\right)'
                return a + r'\cdot ' + b
            if isinstance(n.right, ast.UnaryOp) or (isinstance(n.op, ast.Sub) and isinstance(n.right, ast.BinOp) and isinstance(n.right.op, (ast.Add, ast.Sub))):
                b = r'\left(' + b + r'\right)'
            return a + ('+' if isinstance(n.op, ast.Add) else '-') + b
        if isinstance(n, ast.Call):
            values = ', '.join(walk(a) for a in n.args)
            if n.func.id == 'sqrt': return r'\sqrt{' + values + '}'
            if n.func.id == 'abs': return r'\left|' + values + r'\right|'
            return r'\operatorname{' + n.func.id + r'}\left(' + values + r'\right)'
        raise ValueError('Unsupported notation node')

    return walk(expression.tree)


def equation_tex(i, plus, minus):
    rhs = to_tex(plus)
    if minus.strip() != '0': rhs += r'-\left(' + to_tex(minus) + r'\right)'
    return r'S_{' + str(i) + r'}\frac{dX_{' + str(i) + r'}}{d\tau}=' + rhs


def system4_equation_tex(index, arguments):
    state = f'X_{{{index}}}'

    def function(sign, inputs):
        names = ','.join(to_tex(name, state_time=True) for name in inputs.split())
        return f'f_{{{index}}}^{{{sign}}}\\!\\left({names}\\right)'

    plus, minus = arguments
    rhs = function('+', plus) + ('-' + function('-', minus) if minus else '')
    return rf'\frac{{d{state}(t)}}{{dt}}=\frac{{1}}{{{state}^{{\max}}}}\left[{rhs}\right]'


def editable_tree(expression):
    """Validated expression as native mathematical layout, with literal ranges.

    Offsets are UTF-16, matching JS slicing even with newlines/non-ASCII spacing.
    The frontend replaces only these literals; no new executable syntax is parsed.
    """
    source = expression.source
    lines = source.splitlines(keepends=True)
    literals = []

    def offset(line, column):
        prefix = ''.join(lines[:line-1]) + lines[line-1].encode('utf8')[:column].decode('utf8')
        return len(prefix.encode('utf-16-le')) // 2

    def visit(node):
        if isinstance(node, ast.Constant):
            index = len(literals)
            start, end = offset(node.lineno, node.col_offset), offset(node.end_lineno, node.end_col_offset)
            literals.append({'start': start, 'end': end, 'text': ast.get_source_segment(source, node)})
            return {'kind': 'number', 'index': index}
        if isinstance(node, ast.Name): return {'kind': 'name', 'name': node.id}
        if isinstance(node, ast.UnaryOp): return {'kind': 'unary', 'op': '-' if isinstance(node.op, ast.USub) else '+', 'child': visit(node.operand)}
        if isinstance(node, ast.BinOp):
            symbol = {ast.Add: '+', ast.Sub: '-', ast.Mult: '*', ast.Div: '/', ast.Pow: '**'}[type(node.op)]
            return {'kind': 'binary', 'op': symbol, 'left': visit(node.left), 'right': visit(node.right)}
        return {'kind': 'call', 'name': node.func.id, 'args': [visit(n) for n in node.args]}

    return {'tree': visit(expression.tree), 'literals': literals}


def polynomial_coefficients(expression, argument):
    """Recognize exact degree <=3, never fit a different function silently."""
    if set(expression.dependencies) - {argument}:
        return None

    def add(a, b, sign=1):
        return [x + sign*y for x, y in zip(a, b)]

    def multiply(a, b):
        out = [0.] * 7
        for i, x in enumerate(a):
            for j, y in enumerate(b):
                out[i+j] += x*y
        if any(out[4:]):
            raise ValueError('Degree exceeds three')
        return out[:4]

    def visit(node):
        if isinstance(node, ast.Name) and node.id == argument:
            return [0., 1., 0., 0.]
        if not any(isinstance(n, ast.Name) and n.id == argument for n in ast.walk(node)):
            return [Expression(ast.unparse(node), set())({}), 0., 0., 0.]
        if isinstance(node, ast.UnaryOp):
            return [(-x if isinstance(node.op, ast.USub) else x) for x in visit(node.operand)]
        if isinstance(node, ast.BinOp):
            a = visit(node.left)
            if isinstance(node.op, ast.Pow):
                power = Expression(ast.unparse(node.right), set())({})
                if power not in {0, 1, 2, 3}:
                    raise ValueError('Not a cubic polynomial')
                out = [1., 0., 0., 0.]
                for _ in range(int(power)):
                    out = multiply(out, a)
                return out
            b = visit(node.right)
            if isinstance(node.op, ast.Add): return add(a, b)
            if isinstance(node.op, ast.Sub): return add(a, b, -1)
            if isinstance(node.op, ast.Mult): return multiply(a, b)
            if isinstance(node.op, ast.Div) and not any(b[1:]) and b[0] != 0:
                return [x/b[0] for x in a]
        raise ValueError('Not a cubic polynomial')

    try:
        result = visit(expression.tree)
        return list(reversed(result)) if all(map(math.isfinite, result)) else None
    except (ValueError, ModelError, ZeroDivisionError, OverflowError):
        return None


def polynomial_factor(expression, values=None):
    """Recognize the explicit product (polynomial)*(remaining factors)."""
    root = expression.tree
    if not (expression.source.startswith('(') and isinstance(root, ast.BinOp) and isinstance(root.op, ast.Mult)):
        return None
    try:
        names = set(expression.dependencies)
        first = Expression(ast.unparse(root.left), names)
        other = Expression(ast.unparse(root.right), names)
    except ModelError:
        return None
    if len(first.dependencies) != 1:
        return None
    argument = first.dependencies[0]
    if argument in other.dependencies or not other.dependencies:
        return None
    coefficients = polynomial_coefficients(first, argument)
    if coefficients is None:
        return None
    try:
        value = other(values) if values is not None else None
    except ModelError:
        value = None
    return {'argument': argument, 'source': other.source, 'tex': to_tex(other.source, state_time=values is None),
            'dependencies': other.dependencies, 'value': value, 'coefficients': coefficients,
            'reference_x': values[argument] if values is not None else None}


def polynomial_projection(expression, values=None):
    """Find a polynomial of a repeated, parenthesized input in a sum of terms."""
    if len(expression.dependencies) < 2:
        return None
    names = set(expression.dependencies)

    def summands(node):
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            yield from summands(node.left)
            yield from summands(node.right)
        else:
            yield node

    for term in summands(expression.tree):
        if not isinstance(term, ast.BinOp) or not isinstance(term.op, ast.Mult):
            continue
        arg = term.right
        if isinstance(arg, ast.BinOp) and isinstance(arg.op, ast.Pow):
            arg = arg.left
        if not isinstance(arg, ast.BinOp) or not isinstance(arg.op, (ast.Add, ast.Sub)):
            continue
        source = ast.unparse(arg)
        try:
            projected = Expression(source, names)
        except ModelError:
            continue
        if set(projected.dependencies) != names:
            continue
        pattern = ast.dump(arg)

        class ReplaceArgument(ast.NodeTransformer):
            def visit_BinOp(self, node):
                if ast.dump(node) == pattern:
                    return ast.Name(id='x', ctx=ast.Load())
                return self.generic_visit(node)

        # Keep the stored expression intact. Accept the candidate only if the
        # entire expression reduces to a polynomial in this one argument.
        try:
            tree = ReplaceArgument().visit(ast.parse(expression.source, mode='eval'))
            coefficients = polynomial_coefficients(Expression(ast.unparse(tree), {'x'}), 'x')
        except ModelError:
            continue
        if coefficients is not None:
            try:
                value = projected(values) if values is not None else None
            except ModelError:
                value = None
            variable = next(n.id for n in ast.walk(arg) if isinstance(n, ast.Name) and n.id in names)
            return {'source': source, 'tex': expression_tex(projected, state_time=True),
                    'variable': variable, 'coefficients': coefficients, 'value': value}
    return None


def signed_literal(node):
    if isinstance(node, ast.Constant):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.operand, ast.Constant):
        value = float(node.operand.value)
        return -value if isinstance(node.op, ast.USub) else value
    return None


def power_sum_polynomial(expression):
    """Read a sum with one coefficient per power and the same arguments in each sum."""
    required = set(expression.dependencies)
    if len(required) < 2:
        return None

    def addends(node):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            yield from addends(node.left)
            yield from addends(node.right)
        else:
            yield node

    arguments = None
    coefficients = {}
    for term in addends(expression.tree):
        if isinstance(term, ast.BinOp) and isinstance(term.op, ast.Mult):
            coefficient = signed_literal(term.left)
            names = []
            powers = set()
            for member in addends(term.right):
                if isinstance(member, ast.Name):
                    names.append(member.id)
                    powers.add(1)
                elif (isinstance(member, ast.BinOp) and isinstance(member.op, ast.Pow)
                      and isinstance(member.left, ast.Name) and signed_literal(member.right) in (2, 3)):
                    names.append(member.left.id)
                    powers.add(int(signed_literal(member.right)))
                else:
                    return None
            if len(powers) != 1 or len(names) != len(required) or set(names) != required:
                return None
            power = powers.pop()
            if arguments is None:
                arguments = names
        else:
            coefficient = signed_literal(term)
            power = 0
        if coefficient is None or power in coefficients:
            return None
        coefficients[power] = coefficient
    if arguments is None:
        return None
    return {'arguments': arguments, 'coefficients': [coefficients.get(power, 0.) for power in (3, 2, 1, 0)]}


def additive_cubic_coefficients(expression, arguments):
    """Read a sum of independent monomials without evaluating or fitting the function."""
    indices = {name: i for i, name in enumerate(arguments)}
    count = len(arguments)
    if not expression.dependencies or set(expression.dependencies) != indices.keys():
        return None

    def terms(node, sign=1):
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            yield from terms(node.left, sign)
            yield from terms(node.right, -sign if isinstance(node.op, ast.Sub) else sign)
        elif isinstance(node, ast.UnaryOp):
            yield from terms(node.operand, -sign if isinstance(node.op, ast.USub) else sign)
        else:
            yield node, sign

    coefficients = {}
    for node, sign in terms(expression.tree):
        value = signed_literal(node)
        slot = 3 * count
        if value is None:
            value = 1.
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
                value, node = signed_literal(node.left), node.right
                if value is None:
                    return None
            power = 1
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
                exponent = signed_literal(node.right)
                if exponent not in (1, 2, 3):
                    return None
                power, node = int(exponent), node.left
            if not isinstance(node, ast.Name) or node.id not in indices:
                return None
            slot = (3-power) * count + indices[node.id]
        if slot in coefficients:
            return None
        coefficients[slot] = sign * value
    return [coefficients.get(i, 0.) for i in range(3 * count + 1)]


def equation_fields(expression, values=None, additive_arguments=None):
    if additive_arguments:
        return {'source': expression.source, 'tex': expression_tex(expression),
                'argument': additive_arguments[0], 'additive_arguments': additive_arguments,
                'coefficients': additive_cubic_coefficients(expression, additive_arguments),
                'projection': None, 'multiplier': None, 'editable': None}
    powers = power_sum_polynomial(expression)
    factor = polynomial_factor(expression) if not powers else None
    projection = polynomial_projection(expression, values) if not (powers or factor) else None
    arguments = powers['arguments'] if powers else expression.dependencies
    argument = 'x' if projection else factor['argument'] if factor else next(iter(arguments), '')
    template = powers or projection or factor
    coefficients = template['coefficients'] if template else polynomial_coefficients(expression, argument)
    return {'source': expression.source, 'tex': expression_tex(expression),
            'argument': argument, 'coefficients': coefficients,
            **({'power_sum_arguments': powers['arguments']} if powers else {}),
            'projection': projection,
            'multiplier': {'source': factor['source'], 'tex': factor['tex']} if factor else None,
            'editable': editable_tree(expression) if coefficients is None else None}
