import { useEffect, useRef, useState } from 'react'

export function useLivePairs() {
  const latest = useRef(null)
  const freeze = useRef(false)
  const [pair, setPair] = useState(null)
  const [frozen, setFrozen] = useState(false)
  const [connection, setConnection] = useState('connecting')
  const [fresh, setFresh] = useState(false)

  useEffect(() => {
    let socket
    let reconnectTimer
    let idleTimer
    let disposed = false
    const url = new URL('/ws/live', window.location.href)
    url.protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'

    function connect() {
      socket = new WebSocket(url)
      socket.onopen = () => setConnection('connected')
      socket.onmessage = (event) => {
        const incoming = JSON.parse(event.data)
        if (latest.current && incoming.slot_start_ms <= latest.current.slot_start_ms) return
        setFresh(latest.current !== null)
        latest.current = incoming
        if (!freeze.current) setPair(incoming)
        clearTimeout(idleTimer)
        idleTimer = setTimeout(() => setFresh(false), 2500)
      }
      socket.onclose = () => {
        if (disposed) return
        setConnection('reconnecting')
        setFresh(false)
        reconnectTimer = setTimeout(connect, 1500)
      }
    }

    connect()
    return () => {
      disposed = true
      clearTimeout(reconnectTimer)
      clearTimeout(idleTimer)
      socket.onopen = socket.onmessage = socket.onclose = null
      socket.close()
    }
  }, [])

  function toggleFreeze() {
    freeze.current = !freeze.current
    setFrozen(freeze.current)
    if (!freeze.current) setPair(latest.current)
  }

  return { pair, frozen, toggleFreeze, fresh, connection }
}
