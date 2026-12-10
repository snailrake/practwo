import type { CustomSeriesOption } from 'echarts/charts';
import { useLayoutEffect, useRef, useState } from 'react';
import { Chart, chartSymbol, fmt } from './Charts';
import type { Result } from './types';

const resultColor = '#245e55';
const limitColor = '#b6373b';
const fullRadius = 118;
const splitCount = 5;
const minimumScale = 1.5;

type Point = { symbol: string; name: string; value: number; limit: number };
type PlotLayout = { radius: number; centerY: number; sideRuler: boolean; height: number };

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

function radialScale(minimum: number, maximum: number, { radius, centerY, sideRuler, height }: PlotLayout): CustomSeriesOption {
  const stroke = '#81918d';
  return {
    id: 'radial-scale', type: 'custom', coordinateSystem: 'none', z: 1, silent: true, data: [0],
    renderItem(_, api) {
      const width = api.getWidth();
      const centerX = width / 2;
      const span = Math.min(228, width - 48);
      const origin = sideRuler ? Math.min(width - 58, centerX + radius + 56) : (width - span) / 2;
      const baseline = sideRuler ? centerY : height - 20;
      const line = (x1: number, y1: number, x2: number, y2: number) => ({
        type: 'line' as const, style: { stroke }, shape: { x1, y1, x2, y2 },
      });
      const marks = Array.from({ length: splitCount + 1 }, (_, tick) => {
        const fraction = tick / splitCount;
        const ringTop = centerY - radius * fraction;
        const x = sideRuler ? origin : origin + span * fraction;
        const y = sideRuler ? ringTop : baseline;
        return [
          // The tick at the top of each ring corresponds to a tick on the external scale.
          line(centerX - 2.5, ringTop, centerX + 2.5, ringTop),
          line(x, y, sideRuler ? x - 4 : x, sideRuler ? y : y - 4),
          { type: 'text' as const, style: {
            text: radarLabel(minimum + (maximum - minimum) * fraction), x: sideRuler ? x + 7 : x, y: sideRuler ? y : y + 5,
            align: sideRuler ? 'left' as const : 'center' as const,
            verticalAlign: sideRuler ? 'middle' as const : 'top' as const,
            font: '12px Consolas, monospace', fill: '#394845',
          } },
        ];
      }).flat();
      return {
        type: 'group',
        children: [line(origin, baseline, sideRuler ? origin : origin + span, sideRuler ? baseline - radius : baseline), ...marks],
      };
    },
  };
}

function radarAnnotations(points: Point[], minimum: number, maximum: number, { radius, centerY }: PlotLayout): CustomSeriesOption {
  // ECharts addresses a whole polygon. Give each vertex its own tooltip target.
  const vertices = points.map(({ value, limit }, axis) => {
    const angle = Math.PI / 2 + 2 * Math.PI * axis / points.length;
    return [value, limit].map(number => ({
      x: Math.cos(angle) * ((number - minimum) / (maximum - minimum)),
      y: -Math.sin(angle) * ((number - minimum) / (maximum - minimum)),
    }));
  });
  return {
    id: 'radar-annotations', type: 'custom', coordinateSystem: 'none', z: 4, animation: false,
    data: points.map(point => [point.value, point.limit]),
    renderItem({ dataIndex }, api) {
      const cx = api.getWidth() / 2;
      const otherVertices = vertices.filter((_, axis) => axis !== dataIndex).flat();
      return {
        type: 'group',
        emphasisDisabled: true,
        children: vertices[dataIndex].map(({ x, y }) => {
          const nearest = Math.min(...otherVertices.map(point => Math.hypot(x - point.x, y - point.y)));
          return {
            type: 'circle' as const,
            shape: { cx: cx + radius * x, cy: centerY + radius * y, r: Math.max(1, Math.min(7, nearest * radius / 2)) },
            style: { fill: 'transparent' },
          };
        }),
      };
    },
  };
}

export function QuarterRadars({ r, limits }: { r: Result; limits: number[] }) {
  const grid = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(320);
  const indices = r.profile_indices;
  const quarters = r.quarters ?? [];
  const values = quarters.map(q => indices.map(index => q.values?.[index]));
  const limitsForAxes = indices.map(index => limits[index]);
  const negative = values.some(row => row.some(value => value < 0));
  const valid = quarters.length === 4 && !!indices.length && quarters.every(q => Number.isFinite(q.t)) &&
    values.every(row => row.every(Number.isFinite)) && limitsForAxes.every(limit => Number.isFinite(limit) && limit > 0);
  const canDraw = valid && (!negative || Boolean(r.stop_reason));
  useLayoutEffect(() => {
    const cell = grid.current?.firstElementChild;
    if (!cell) return;
    setWidth(cell.getBoundingClientRect().width);
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(cell);
    return () => observer.disconnect();
  }, [canDraw]);

  if (negative && !r.stop_reason) {
    return <p className="warning" role="status">Лепестковые диаграммы не строятся для отрицательных характеристик. Исходные значения доступны в таблице и временных графиках.</p>;
  }
  if (!valid) {
    return <p className="warning" role="status">Не удалось построить лепестковые диаграммы. Для каждого показателя нужны числовое значение среза и положительный предел.</p>;
  }
  const radius = Math.min(fullRadius, Math.max(24, Math.floor((width - 100) / 2)));
  const sideRuler = width >= 450;
  // Leave room for both lines of the top axis label, including in PNG exports.
  const layout = { radius, sideRuler, centerY: radius + 40, height: 2 * radius + (sideRuler ? 64 : 88) };
  const maximum = scaleMaximum(Math.max(minimumScale, ...limitsForAxes, ...values.flat()));
  const minimum = negative ? -scaleMaximum(-Math.min(...values.flat())) : 0;
  const snapshotLabel = r.stop_reason ? 'Срез' : 'Четверть';
  const indicators = indices.map((index, i) => ({
    name: '{variable|' + chartSymbol('X', index) + '}\n{limit|' + radarLabel(limitsForAxes[i], 5) + '}',
    min: minimum, max: maximum,
  }));

  return <>
    <div className="radar-key">
      <div className="radar-legend" role="group" aria-label="Обозначения лепестковых диаграмм">
        <span>Расчётные значения</span><span>Предельные значения</span>
      </div>
      <span className="radar-scale">Общая шкала {minimum ? radarLabel(minimum) + '…' : '0–'}{radarLabel(maximum)} отн. ед.</span>
    </div>
    <div className="radar-grid" ref={grid}>{quarters.map((q, i) => {
      const moment = (r.source_equations ? 't' : 'τ') + ' = ' + fmt(q.t, 3);
      const points = indices.map((index, j) => ({
        symbol: chartSymbol('X', index), name: r.state_names[index], value: values[i][j], limit: limitsForAxes[j],
      }));
      const outside = points.filter(point => point.value > point.limit);
      return <div className="radar-cell" data-plot-radius={radius} data-plot-center-y={layout.centerY} key={q.t}>
        <h3>{snapshotLabel} {i + 1} <span>{moment}</span></h3>
        <Chart animate={false} height={layout.height} label={(r.stop_reason ? 'Лепестковая диаграмма среза ' : 'Лепестковая диаграмма четверти ') + (i + 1)} option={{
          tooltip: { trigger: 'item', confine: true, transitionDuration: 0, borderColor: '#9baaa7',
            textStyle: { color: '#1f2927' },
            formatter: ({ dataIndex }: { dataIndex: number }) => points[dataIndex] ? pointTooltip(points[dataIndex]) : '' },
          radar: {
            radius, center: ['50%', layout.centerY], startAngle: 90, clockwise: false, splitNumber: splitCount,
            indicator: indicators, axisNameGap: 6,
            axisName: { rich: { variable: { color: '#252b2a', fontSize: 13, lineHeight: 16, fontWeight: 600 },
              limit: { color: limitColor, fontSize: 12, lineHeight: 14 } } },
            splitArea: { show: false }, splitLine: { lineStyle: { color: '#d9dfde' } },
            axisLine: { lineStyle: { color: '#e0e5e4' } },
          },
          series: [
            radialScale(minimum, maximum, layout),
            { id: 'values', type: 'radar', z: 2, silent: true, symbol: 'circle', symbolSize: 4.5,
              itemStyle: { color: resultColor }, lineStyle: { color: resultColor, width: 2.2 },
              areaStyle: { color: resultColor, opacity: .08 },
              data: [{ name: 'Расчётные значения', value: values[i] }] },
            { id: 'limits', type: 'radar', z: 3, silent: true, symbol: 'emptyCircle', symbolSize: 4.5,
              itemStyle: { color: limitColor }, lineStyle: { color: limitColor, width: 1.6 },
              data: [{ name: 'Предельные значения', value: limitsForAxes }] },
            radarAnnotations(points, minimum, maximum, layout),
          ],
        }} />
        {!!outside.length && <p className="radar-overflow">Выше заданного предела · {outside.map(point => point.symbol).join(', ')}</p>}
      </div>;
    })}</div>
  </>;
}
