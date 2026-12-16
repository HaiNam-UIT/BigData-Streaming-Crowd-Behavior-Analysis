import { useLayoutEffect, useRef, useState } from 'react'

export const SOURCES = [
  { label: 'CAM01', name: 'cam01' },
  { label: 'CAM03', name: 'cam03' },
  { label: 'Both cameras', name: 'both' },
]

function ticks(min, max, step) {
  const marks = []
  for (let value = Math.ceil(min / step) * step; value <= max; value += step) marks.push(value)
  return marks
}

function GroundPlot({ bounds, people }) {
  const container = useRef(null)
  const [width, setWidth] = useState(720)
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)))
    observer.observe(container.current)
    return () => observer.disconnect()
  }, [])

  const [xMin, xMax] = bounds.x_m
  const [yMin, yMax] = bounds.y_m
  const left = 39
  const top = 10
  const plotWidth = Math.max(100, width - left - 18)
  const scale = plotWidth / (yMax - yMin)
  const plotHeight = (xMax - xMin) * scale
  const horizontal = (y) => left + (y - yMin) * scale
  const vertical = (x) => top + (xMax - x) * scale

  return (
    <div className="plot" ref={container}>
      <svg
        viewBox={`0 0 ${width} ${plotHeight + 54}`}
        role="img" aria-label={`Meter grid with ${people.length} estimated people`}
      >
        <rect x={left} y={top} width={plotWidth} height={plotHeight} className="plot-field" />
        {ticks(yMin, yMax, width < 470 ? 6 : 3).map((y) => (
          <g key={y}>
            <line x1={horizontal(y)} x2={horizontal(y)} y1={top} y2={vertical(xMin)} className="gridline" />
            <text x={horizontal(y)} y={vertical(xMin) + 17} textAnchor="middle">{y}</text>
          </g>
        ))}
        {ticks(xMin, xMax, 3).map((x) => (
          <g key={x}>
            <line x1={left} x2={horizontal(yMax)} y1={vertical(x)} y2={vertical(x)} className="gridline" />
            <text x={left - 10} y={vertical(x) + 4} textAnchor="end">{x}</text>
          </g>
        ))}
        <text x={left + plotWidth / 2} y={vertical(xMin) + 35} textAnchor="middle" className="axis-label">Y (m)</text>
        <text
          x="10" y={top + plotHeight / 2} textAnchor="middle" className="axis-label"
          transform={`rotate(-90 10 ${top + plotHeight / 2})`}
        >X (m)</text>
        {people.map((person) => {
          const source = SOURCES.find((item) => item.label === person.source)
          const x = horizontal(person.y_m)
          const y = vertical(person.x_m)
          if (!source) return null
          return (
            <g key={person.track_id} className={`map-point ${source.name}`}>
              <title>
                {`Map ID ${person.track_id} · ${person.source} · X ${person.x_m.toFixed(2)} m · Y ${person.y_m.toFixed(2)} m`}
              </title>
              {source.name === 'cam01' && <circle cx={x} cy={y} r="4.5" />}
              {source.name === 'cam03' && <path d={`M${x} ${y - 5}l5 5-5 5-5-5z`} />}
              {source.name === 'both' && <rect x={x - 4.5} y={y - 4.5} width="9" height="9" rx="1" />}
            </g>
          )
        })}
      </svg>
    </div>
  )
}

export function GroundMap({ bounds, pair }) {
  const people = pair?.ground_people
  const matches = people?.filter((person) => person.source === 'Both cameras').length
  return (
    <section className="ground" aria-labelledby="ground-title">
      <header className="ground-heading">
        <h2 id="ground-title">Unified ground plane</h2>
        <ul className="legend" aria-label="Map sources">
          {SOURCES.map(({ label, name }) => (
            <li key={name}><span className={`marker ${name}`} />{label}</li>
          ))}
        </ul>
      </header>
      <div className="ground-layout">
        <div className="ground-plot">
          {bounds ? <GroundPlot bounds={bounds} people={people ?? []} /> : <div className="plot-placeholder" />}
          {people == null && (
            <p className="map-note">{pair ? 'Ground positions are unavailable for this replay.' : 'Waiting for projected detections.'}</p>
          )}
        </div>
        <dl className="readings">
          <div><dt>Estimated people</dt><dd>{people?.length ?? '—'}</dd></div>
          <div><dt>Matched across cameras</dt><dd className="match-reading">{matches ?? '—'}</dd></div>
          <div><dt>Single-view detections</dt><dd>{people == null ? '—' : people.length - matches}</dd></div>
        </dl>
      </div>
    </section>
  )
}
