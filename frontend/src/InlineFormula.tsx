import { useState, type CSSProperties, type ReactNode } from 'react';
import { chartSymbol } from './Charts';
import { MathFormula } from './Math';
import { coefficientText, roundCoefficient } from './polynomial';

export type FormulaNode = { kind: 'number'; index: number } | { kind: 'name'; name: string } |
  { kind: 'unary'; op: string; child: FormulaNode } |
  { kind: 'binary'; op: string; left: FormulaNode; right: FormulaNode } |
  { kind: 'call'; name: string; args: FormulaNode[] };
export type Editable = { tree: FormulaNode; literals: { start: number; end: number; text: string }[] };
export const numeric = (text: string) => /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(text.trim().replace(',', '.')) ? Number(text.trim().replace(',', '.')) : NaN;
export const validNumber = (text: string) => Number.isFinite(numeric(text)) && Math.abs(numeric(text)) <= 1e12;
export const variableTex = (name: string, stateTime = false) => name === 't' ? '\\tau' : /^[XF]\d+$/.test(name)
  ? name[0] + '_{' + name.slice(1) + '}' + (stateTime && name[0] === 'X' ? '(t)' : '') : name === 'pi' ? '\\pi' : name;

export const argumentListTex = (args: string[]) => '(' + args.map(name => variableTex(name, true)).join(',\\allowbreak ') + ')';

const letters = ['a', 'b', 'c', 'd'];

export function coefficientName(index: number, args?: string[]) {
  const size = args?.length ?? 1;
  const letter = letters[Math.floor(index / size)];
  return args && size > 1 && index < 3 * size
    ? chartSymbol(letter, index % size) + ' при ' + args[index % size] : letter;
}

function NumberSlot({ label, hint, value, onChange, onFocus, onBlur, round = false }: {
  label: string; hint: string; value: string; onChange: (text: string) => void; onFocus?: () => void; onBlur?: () => void; round?: boolean;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const text = draft ?? value;
  const width = 'calc(' + Math.max(1, text.length) + 'ch + 14px)';

  function edit(next: string) {
    if (round) setDraft(next);
    onChange(round && validNumber(next) ? coefficientText(roundCoefficient(numeric(next)), true) : next);
  }

  return <span className="number-slot" data-invalid={!validNumber(text)} data-hint={hint} data-wide={text.length > 6} data-long={text.length > 17}>
    <input aria-label={label} aria-invalid={!validNumber(text)} inputMode="decimal" autoComplete="off" spellCheck={false}
      value={text} onChange={e => edit(e.target.value)} onFocus={onFocus}
      onKeyDown={e => { if (round && e.key === 'Enter') e.currentTarget.blur(); }}
      onBlur={() => { setDraft(null); onBlur?.(); }} style={{ width }} />
  </span>;
}

export function PolynomialFields({ values, argument, degree, prefix, onChange, onFocus, onBlur, round, stateTime, additiveArguments }: {
  values: string[]; argument: string; degree: number; prefix?: string;
  onChange: (index: number, text: string) => void; onFocus?: (index: number) => void;
  onBlur?: (index: number) => void; round?: boolean; stateTime?: boolean; additiveArguments?: string[];
}) {
  const size = additiveArguments?.length ?? 1;
  const slot = (index: number) => {
    const name = coefficientName(index, additiveArguments);
    return <NumberSlot round={round} label={'Коэффициент ' + name} hint={name}
      value={values[index]} onChange={text => onChange(index, text)}
      onFocus={() => onFocus?.(index)} onBlur={() => onBlur?.(index)} />;
  };
  const term = (name: string, power: number) =>
    '{' + (name === 't' ? 't' : variableTex(name, stateTime)) + '}' + (power > 1 ? '^{' + power + '}' : '');

  if (additiveArguments && size > 1) return <span className="additive-polynomial" style={{ '--arguments': size } as CSSProperties}>
    {prefix && <span className="polynomial-signature"><MathFormula linkVariables source={prefix} /></span>}
    {[3, 2, 1].map((power, row) => <span key={power} className="polynomial-degree" data-degree={power}>
      {additiveArguments.map((name, j) => <span className="polynomial-term" key={name}>
        <span className="math-operator polynomial-sign" aria-hidden={row === 0 && j === 0}>+</span>
        {slot(row * size + j)}
        <MathFormula linkVariables source={term(name, power)} />
      </span>)}
      {power === 1 && <span className="polynomial-term"><span className="math-operator">+</span>{slot(3 * size)}</span>}
    </span>)}
  </span>;

  return <>{values.slice(3 - degree).map((_, offset) => {
    const index = 3 - degree + offset;
    const power = 3 - index;
    return <span className="polynomial-term" key={index}>
      {offset === 0 && prefix && <MathFormula linkVariables source={prefix} />}
      {offset > 0 && <span className="math-operator">+</span>}
      {slot(index)}
      {power > 0 && <MathFormula linkVariables source={term(argument, power)} />}
    </span>;
  })}</>;
}

export function InlineExpression({ node, values, onChange, stateTime }: { node: FormulaNode; values: string[]; onChange: (index: number, text: string) => void; stateTime?: boolean }) {
  function render(n: FormulaNode, parent = 0): ReactNode {
    if (n.kind === 'number') return <NumberSlot label={'Число ' + (n.index+1) + ' в формуле'} hint={'Число ' + (n.index+1)}
      value={values[n.index]} onChange={text => onChange(n.index, text)} />;
    if (n.kind === 'name') return <MathFormula linkVariables source={variableTex(n.name, stateTime)} />;
    if (n.kind === 'unary') return <span className="math-piece">{parent > 3 && '('}{n.op === '-' ? '−' : '+'}{render(n.child, 3)}{parent > 3 && ')'}</span>;
    if (n.kind === 'call') return <span className="math-piece">{n.name === 'sqrt' ? <span className="root-sign">√</span> : <span className="math-function">{n.name}</span>}<span className={n.name === 'sqrt' ? 'root-body' : 'math-piece'}>{n.name !== 'sqrt' && '('}{n.args.map((arg, i) => <span className="math-piece" key={i}>{i > 0 && ', '}{render(arg)}</span>)}{n.name !== 'sqrt' && ')'}</span></span>;
    if (n.op === '/') return <span className="math-fraction"><span>{render(n.left)}</span><span>{render(n.right)}</span></span>;
    if (n.op === '**') return <span className="math-power">{n.left.kind === 'binary' && n.left.op === '**' ? <span className="math-piece">({render(n.left)})</span> : render(n.left, 4)}<sup>{render(n.right)}</sup></span>;
    if (n.op === '*') {
      const rest: FormulaNode[] = [];
      let first: FormulaNode = n;
      while (first.kind === 'binary' && first.op === '*') {
        rest.unshift(first.right);
        first = first.left;
      }
      const factor = (node: FormulaNode, index: number) => <span className="math-piece" key={index}>
        <span className="math-operator">·</span>{render(node, 2)}
      </span>;
      const product = <><span className="math-product">{render(first, 2)}{factor(rest[0], 0)}</span>
        {rest.slice(1).map(factor)}</>;
      return parent > 2 ? <span className="math-piece">({product})</span> : <span className="math-product">{product}</span>;
    }
    const group = parent > 1;
    return <span className="math-piece">{group && '('}{render(n.left, 1)}<span className="math-operator">{n.op === '-' ? '−' : '+'}</span>{render(n.right, n.op === '-' ? 2 : 1)}{group && ')'}</span>;
  }
  return <>{render(node)}</>;
}

export function replaceLiterals(source: string, template: Editable, values: string[]) {
  let next = source;
  for (let i = template.literals.length - 1; i >= 0; i--) {
    const { start, end } = template.literals[i];
    next = next.slice(0, start) + '(' + numeric(values[i]) + ')' + next.slice(end);
  }
  return next;
}
