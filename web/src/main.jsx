import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ArrowUpRight, Camera, Maximize, Pause, Play, Video } from 'lucide-react'
import '@fontsource-variable/public-sans'
import { GroundMap, SOURCES } from './GroundMap'
import { useLivePairs } from './use-live-pairs'
import './styles.css'

const flinkUrl = import.meta.env.VITE_FLINK_URL || 'http://localhost:8081'
const timeFormat = new Intl.DateTimeFormat(undefined, {
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
})

function CameraView({ camera, name, pair }) {
  const tile = useRef(null)
  const [fullscreenError, setFullscreenError] = useState(false)
  const field = camera.toLowerCase()
  const image = pair?.[`${field}_jpeg`]
  const capture = pair?.[`${field}_capture_ms`]
  const frame = pair?.[`${field}_frame_id`]
  const count = pair?.[`${field}_person_count`]
  const inference = pair?.[`${field}_inference_ms`]

  async function fullscreen() {
    setFullscreenError(false)
    try {
      await tile.current.requestFullscreen()
    } catch {
      setFullscreenError(true)
    }
  }

  return (
    <article className="camera-panel" ref={tile} aria-label={`${camera} feed`}>
      <header className="camera-heading">
        <h2><span className={`marker ${name}`} />{camera}</h2>
        <div className="camera-actions">
          <span className="frame-id">{frame == null ? '—' : `Frame ${frame.toLocaleString()}`}</span>
          {document.fullscreenEnabled && (
            <button type="button" className="icon-button" aria-label={`Fullscreen ${camera}`} title={`Fullscreen ${camera}`} disabled={!image} onClick={fullscreen}>
              <Maximize size={16} aria-hidden="true" />
            </button>
          )}
        </div>
      </header>
      <div className="camera-picture">
        {image ? <img src={`data:image/jpeg;base64,${image}`} alt={`${camera} camera frame with person detections`} draggable="false" /> : (
          <div className="camera-empty">
            <Video size={24} strokeWidth={1.5} aria-hidden="true" />
            <span>{pair ? 'No frame in this time window' : 'Waiting for camera frames'}</span>
          </div>
        )}
      </div>
      <footer className="camera-footer">
        <span>{count == null ? '—' : `${count} ${count === 1 ? 'detection' : 'detections'}`}</span>
        <span>{inference == null ? '—' : `YOLO ${inference.toFixed(1)} ms`}</span>
        <time>{capture == null ? '—' : timeFormat.format(capture)}</time>
      </footer>
      {fullscreenError && <p className="fullscreen-error" role="status">Fullscreen is unavailable in this browser window.</p>}
    </article>
  )
}

function App() {
  const { pair, frozen, toggleFreeze, fresh, connection } = useLivePairs()
  const [bounds, setBounds] = useState(null)
  useEffect(() => {
    if (bounds || connection !== 'connected') return
    const controller = new AbortController()
    fetch('/api/ground', { signal: controller.signal })
      .then((response) => response.ok ? response.json() : null)
      .then((value) => { if (value) setBounds(value) })
      .catch(() => {})
    return () => controller.abort()
  }, [bounds, connection])

  const status = frozen ? 'View frozen' : connection === 'connecting' ? 'Connecting' :
    connection === 'reconnecting' ? 'Reconnecting' : fresh ? 'Live replay' :
    pair ? 'Replay idle' : 'Waiting for frames'
  const statusTone = fresh && !frozen ? 'live' : frozen || connection === 'reconnecting' ? 'paused' : 'idle'
  const source = pair?.source_type === 'synthetic' ? 'Synthetic replay' : 'Recorded replay'

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="wordmark"><span className="brand-icon"><Camera size={18} strokeWidth={1.8} aria-hidden="true" /></span>Plaza monitor</div>
          <div className="topbar-right">
            <span className={`live-status ${statusTone}`} role="status"><i />{status}</span>
            <a className="flink-link" href={flinkUrl} target="_blank" rel="noreferrer">Flink <ArrowUpRight size={15} aria-hidden="true" /></a>
          </div>
        </div>
      </header>
      <main>
        <section aria-labelledby="feeds-title">
          <header className="feed-title">
            <div>
              <h1 id="feeds-title">Camera feeds</h1>
              {pair && <p>{pair.site_id} <span>·</span> {source}</p>}
            </div>
            <div className="feed-controls">
              {pair && <div className="skew"><span>Capture skew</span><strong>{pair.skew_ms == null ? '—' : `${pair.skew_ms} ms`}</strong></div>}
              <button type="button" className="freeze" disabled={!pair} onClick={toggleFreeze}>
                {frozen ? <Play size={16} aria-hidden="true" /> : <Pause size={16} aria-hidden="true" />}
                {frozen ? 'Resume view' : 'Freeze view'}
              </button>
            </div>
          </header>
          <div className="feed-grid">
            {SOURCES.slice(0, 2).map(({ label, name }) => <CameraView key={name} camera={label} name={name} pair={pair} />)}
          </div>
        </section>
        <GroundMap bounds={bounds} pair={pair} />
      </main>
    </>
  )
}

createRoot(document.getElementById('root')).render(<App />)
