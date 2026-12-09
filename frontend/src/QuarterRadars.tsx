import type { CustomSeriesOption } from 'echarts/charts';
import { Chart, chartSymbol, fmt } from './Charts';
import type { Result } from './types';

const resultColor = '#245e55';
const limitColor = '#b6373b';
const radiusPercent = 64;
const splitCount = 5;
const minimumScale = 1.5;

type Point = { symbol: string; name: string; value: number; limit: number };

function radarLabel(value: number, digits = 4) {
  const label = fmt(value, digits);
  const [mantissa, exponent] = label.split('e');
  return exponent === undefined ? label : fmt(Number(mantissa), 2) + 'e' + Number(exponent);
}

function scaleMaximum(required: number) {
  const magnitude = 10 ** Math.floor(Math.log10(required));
  const step = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find(candidate => candidate * magnitude >= required) ?? 10;
  return step * magnitude;
}

function pointTooltip(point: Point) {
  const box = document.createElement('div');
  box.className = 'radar-point-tooltip';
  const title = document.createElement('strong');
  title.textContent = point.symbol + ' · ' + point.name;
  box.append(title);
  const percent = point.value / point.limit * 100;
  const lines = ['Расчётное значение ' + fmt(point.value, 6), 'Предел ' + fmt(point.limit, 6)];
  if (Number.isFinite(percent)) lines.push(fmt(percent, 2) + '% от предела');
  for (const text of lines) {
    const row = document.createElement('div');
    row.textContent = text;
    box.append(row);
  }
  return box;
}

function radarAnnotations(points: Point[], maximum: number): CustomSeriesOption {
  // Radar tooltips in ECharts address a whole polygon. Give each vertex an item
  // on the same geometry, and draw the shared tick labels along just one spoke.
  const vertices = points.map(({ value, limit }, axis) => {
    const angle = Math.PI / 2 + 2 * Math.PI * axis / points.length;
    return [value, limit].map(number => ({
      x: Math.cos(angle) * (number / maximum),
      y: -Math.sin(angle) * (number / maximum),
    }));
  });
  return {
    id: 'radar-annotations', type: 'custom', coordinateSystem: 'none', z: 4, animation: false,
    data: points.map(point => [point.value, point.limit]),
    renderItem({ dataIndex }, api) {
      const cx = api.getWidth() / 2;
      const cy = api.getHeight() / 2;
      const radius = Math.min(cx, cy) * radiusPercent / 100;
      const otherVertices = vertices.filter((_, axis) => axis !== dataIndex).flat();
      return {
        type: 'group',
        emphasisDisabled: true,
        children: [
          ...vertices[dataIndex].map(({ x, y }) => {
            const nearest = Math.min(...otherVertices.map(point => Math.hypot(x - point.x, y - point.y)));
            return {
              type: 'circle' as const,
              shape: { cx: cx + radius * x, cy: cy + radius * y, r: Math.max(1, Math.min(7, nearest * radius / 2)) },
              style: { fill: 'transparent' },
            };
          }),
          ...(dataIndex === 0 ? Array.from({ length: splitCount + 1 }, (_, tick) => ({
            type: 'text' as const, silent: true,
            style: { text: radarLabel(maximum * tick / splitCount), x: cx + 7, y: cy - radius * tick / splitCount,
              verticalAlign: 'middle' as const, font: '11px Consolas, monospace', fill: '#414c4a',
              stroke: '#fff', lineWidth: 2.5 },
          })) : []),
        ],
      };
    },
  };
}

export function QuarterRadars({ r, limits }: { r: Result; limits: number[] }) {
  const indices = r.profile_indices;
  const quarters = r.quarters ?? [];
  const values = quarters.map(q => indices.map(index => q.values?.[index]));
  const limitsForAxes = indices.map(index => limits[index]);
  if (values.some(row => row.some(value => value < 0))) {
    return <p className="warning" role="status">Лепестковые диаграммы не строятся для отрицательных характеристик. Исходные значения доступны в таблице и временных графиках.</p>;
  }
  if (quarters.length !== 4 || !indices.length || quarters.some(q => !Number.isFinite(q.t)) ||
    values.some(row => row.some(value => !Number.isFinite(value))) ||
    limitsForAxes.some(limit => !Number.isFinite(limit) || limit <= 0)) {
    return <p className="warning" role="status">Не удалось построить лепестковые диаграммы. Для каждого показателя нужны числовое значение среза и положительный предел.</p>;
  }
  const maximum = scaleMaximum(Math.max(minimumScale, ...limitsForAxes, ...values.flat()));
  const indicators = indices.map((index, i) => ({
    name: '{variable|' + chartSymbol('X', index) + '}\n{limit|' + radarLabel(limitsForAxes[i], 5) + '}',
    min: 0, max: maximum,
  }));

  return <>
    <div className="radar-key">
      <div className="radar-legend" role="group" aria-label="Обозначения лепестковых диаграмм">
        <span>Расчётные значения</span><span>Предельные значения</span>
      </div>
      <span className="radar-scale">Общая шкала 0–{radarLabel(maximum)} отн. ед.</span>
    </div>
    <div className="radar-grid">{quarters.map((q, i) => {
      const moment = (r.source_equations ? 't' : 'τ') + ' = ' + fmt(q.t, 3);
      const points = indices.map((index, j) => ({
        symbol: chartSymbol('X', index), name: r.state_names[index], value: values[i][j], limit: limitsForAxes[j],
      }));
      const outside = points.filter(point => point.value > point.limit);
      return <div className="radar-cell" key={q.t}>
        <h3>Четверть {i + 1} <span>{moment}</span></h3>
        <Chart animate={false} label={'Лепестковая диаграмма четверти ' + (i + 1)} option={{
          tooltip: { trigger: 'item', confine: true, transitionDuration: 0, borderColor: '#9baaa7',
            textStyle: { color: '#1f2927' },
            formatter: ({ dataIndex }: { dataIndex: number }) => points[dataIndex] ? pointTooltip(points[dataIndex]) : '' },
          radar: {
            radius: radiusPercent + '%', center: ['50%', '50%'], startAngle: 90, clockwise: false, splitNumber: splitCount,
            indicator: indicators, axisNameGap: 8,
            axisName: { rich: { variable: { color: '#252b2a', fontSize: 12, lineHeight: 17, fontWeight: 600 },
              limit: { color: limitColor, fontSize: 11, lineHeight: 15 } } },
            splitArea: { show: false }, splitLine: { lineStyle: { color: '#d9dfde' } },
            axisLine: { lineStyle: { color: '#e0e5e4' } },
          },
          series: [
            { id: 'values', type: 'radar', z: 2, silent: true, symbol: 'circle', symbolSize: 4.5,
              itemStyle: { color: resultColor }, lineStyle: { color: resultColor, width: 2.2 },
              areaStyle: { color: resultColor, opacity: .08 },
              data: [{ name: 'Расчётные значения', value: values[i] }] },
            { id: 'limits', type: 'radar', z: 3, silent: true, symbol: 'emptyCircle', symbolSize: 4.5,
              itemStyle: { color: limitColor }, lineStyle: { color: limitColor, width: 1.6 },
              data: [{ name: 'Предельные значения', value: limitsForAxes }] },
            radarAnnotations(points, maximum),
          ],
        }} />
        {!!outside.length && <p className="radar-overflow">Выше заданного предела · {outside.map(point => point.symbol).join(', ')}</p>}
      </div>;
    })}</div>
  </>;
}
