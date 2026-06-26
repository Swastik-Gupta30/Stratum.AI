import { useEffect } from 'react'
import { API } from '../constants'

export function useWebSocket(eventId, onMessage) {
  useEffect(() => {
    if (!eventId) return
    let ws = null
    let reconnectTimer = null

    function connect() {
      ws = new WebSocket(API.ws(eventId))
      
      ws.onopen = () => {
        console.log('WS connected for', eventId)
      }
      
      ws.onmessage = (event) => {
        try {
          onMessage(JSON.parse(event.data))
        } catch (e) {
          console.error('WS parse error', e)
        }
      }
      
      ws.onerror = () => {
        console.warn('WS error, will reconnect')
      }
      
      ws.onclose = () => {
        // Reconnect after 3 seconds
        reconnectTimer = setTimeout(connect, 3000)
      }
    }

    connect()
    
    return () => {
      if (reconnectTimer) clearTimeout(reconnectTimer)
      if (ws) ws.close()
    }
  }, [eventId, onMessage])
}
