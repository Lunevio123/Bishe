/**
 * MQTT client for Aliyun IoT Hub.
 *
 * App device (App_device) receives real member telemetry forwarded
 * by Aliyun cloud rule engine: Member/user/up -> App_device/user/get
 */

import mqtt from 'mqtt'

const BROKER_HOST = 'iot-06z00hej4fdk25g.mqtt.iothub.aliyuncs.com'
const CLIENT_ID = 'k15kzROIjsU.App_device|securemode=2,signmethod=hmacsha256,timestamp=1778050671061|'
const USERNAME = 'App_device&k15kzROIjsU'
const PASSWORD = '2b9697d0ed79cd50bd9c60b4469b38908365b69d6a52cff55f30c1c1933b72d1'
const SUBSCRIBE_TOPIC = '/k15kzROIjsU/App_device/user/get'
const PUBLISH_TOPIC = '/k15kzROIjsU/App_device/user/up'

/** New device JSON format (matches embedded device payload) */
export interface MemberMqttPayload {
  worker_id: string
  name?: string
  longitude: number
  latitude: number
  heart_rate: number
  blood_oxygen: number
  temperature: number
  danger: number
  heading?: number
  speedMps?: number
}

/** Legacy batch format wrapper */
export interface MqttMessage {
  type: string
  timestamp: number
  members: MemberMqttPayload[]
}

class MqttService {
  private client: any = null
  connected = false
  lastError = ''

  /** Callback invoked when member data arrives. */
  onMemberUpdate: ((members: MemberMqttPayload[]) => void) | null = null

  /** Callback invoked on connection state change. */
  onStateChange: ((connected: boolean, error?: string) => void) | null = null

  connect(): void {
    if (this.client) return

    // Browser ESM build only supports WebSocket (wss://443).
    // Native TCP (mqtts://8883) requires Node.js net/tls modules unavailable in uni-app.
    const url = `wss://${BROKER_HOST}:443`

    try {
      this.client = mqtt.connect(url, {
        clientId: CLIENT_ID,
        username: USERNAME,
        password: PASSWORD,
        reconnectPeriod: 8000,
        connectTimeout: 15000,
        rejectUnauthorized: false,
      })

      this.client.on('connect', () => {
        this.connected = true
        this.lastError = ''
        this.onStateChange?.(true)
        this.client.subscribe(SUBSCRIBE_TOPIC, (err: any) => {
          if (err) {
            this.lastError = `Subscribe failed: ${err.message || err}`
            this.onStateChange?.(false, this.lastError)
          }
        })
      })

      this.client.on('message', (_topic: string, message: Uint8Array) => {
        try {
          const text = new TextDecoder().decode(message)
          const payload = JSON.parse(text)
          // Support both new single-member format and legacy batch format
          let members: MemberMqttPayload[] = []
          if (payload && typeof payload === 'object') {
            if (payload.type === 'member_status' && Array.isArray(payload.members)) {
              members = payload.members
            } else if ('worker_id' in payload) {
              members = [payload as MemberMqttPayload]
            }
          }
          if (members.length) this.onMemberUpdate?.(members)
        } catch {
          /* ignore malformed message */
        }
      })

      this.client.on('error', (err: Error) => {
        this.connected = false
        this.lastError = err.message || 'MQTT error'
        this.onStateChange?.(false, this.lastError)
      })

      this.client.on('offline', () => {
        this.connected = false
        this.onStateChange?.(false, 'Offline')
      })
    } catch (err: any) {
      this.lastError = err.message || 'MQTT connect exception'
      this.onStateChange?.(false, this.lastError)
    }
  }

  disconnect(): void {
    if (this.client) {
      this.client.end()
      this.client = null
    }
    this.connected = false
  }
}

export const mqttService = new MqttService()
