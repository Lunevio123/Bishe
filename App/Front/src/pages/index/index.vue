<template>
  <view class="page">
    <view class="hero">
      <view>
        <view class="app-badge">指</view>
        <text class="title">团队态势指挥平台</text>
        <text class="subtitle">实时定位 / 指挥调度 / 应急响应</text>
      </view>
      <view class="clock">{{ nowTime }}</view>
    </view>

    <scroll-view class="content" scroll-y>
      <!-- 嵌入式实时态势地图 -->
      <MapMini />

      <view class="summary">
        <view v-for="item in summary" :key="item.label" class="summary-item">
          <text class="summary-value">{{ item.value }}</text>
          <text class="summary-label">{{ item.label }}</text>
        </view>
      </view>

      <view class="section">
        <view class="section-head">
          <view>
            <text class="section-title">队员状态</text>
            <text class="section-desc">点击队员可快速聚焦</text>
          </view>
          <text class="pill">{{ onlineCount }} 在线</text>
        </view>

        <scroll-view class="member-row" scroll-x>
          <view
            v-for="member in members"
            :key="member.id"
            class="member-card"
            :class="{ active: member.id === selectedMemberId, danger: member.status === 'sos' }"
            @tap="selectedMemberId = member.id"
          >
            <view class="member-head">
              <view class="avatar" :class="member.status">队</view>
              <view>
                <text class="member-name">{{ member.name }}</text>
                <text class="member-role">{{ member.id }} · {{ member.role }}</text>
              </view>
              <text class="state" :class="member.status">{{ statusText(member.status) }}</text>
            </view>
            <view class="vitals">
              <view><text>心率</text><strong>{{ member.heartRate || '--' }}</strong></view>
              <view><text>血氧</text><strong>{{ member.oxygen || '--' }}%</strong></view>
              <view><text>体温</text><strong>{{ member.temperature || '--' }}°C</strong></view>
              <view><text>疲劳</text><strong>{{ member.fatigue }}</strong></view>
            </view>
            <view class="member-footer">
              <button class="track-btn" @tap.stop="showMemberTrack(member)">
                <text>查看轨迹</text>
                <text class="track-arrow">›</text>
              </button>
              <text v-if="member.status === 'sos'" class="distress-hint">⚠ 体征异常，请立即关注</text>
            </view>
          </view>
        </scroll-view>
      </view>

      <!-- Track history panel -->
      <view v-if="showTrackPanel" class="section track-section">
        <view class="track-head">
          <view>
            <text class="section-title">{{ selectedMember.name }} · 近{{ trackMinutes }}分钟轨迹</text>
            <text class="section-desc">{{ trackSummary.pointCount }}个点 · {{ (trackSummary.distanceM / 1000).toFixed(2) }}km</text>
          </view>
          <text class="track-close" @tap="showTrackPanel = false">×</text>
        </view>
        <view class="track-filter">
          <text class="track-filter-label">时间范围</text>
          <picker :range="trackTimeLabels" :value="trackTimeIndex" @change="onTrackTimeChange">
            <view class="track-filter-picker">{{ trackTimeLabels[trackTimeIndex] }}</view>
          </picker>
        </view>
        <view class="track-header">
          <text class="track-h-time">时间</text>
          <text class="track-h-coord">坐标</text>
          <text class="track-h-vitals">心率 / 血氧 / 体温</text>
        </view>
        <scroll-view class="track-list" scroll-y>
          <view v-for="(p, idx) in trackHistory" :key="idx" class="track-item">
            <text class="track-time">{{ p.createdAt?.slice(11, 19) }}</text>
            <text class="track-coord">{{ p.wgs84[1].toFixed(4) }}, {{ p.wgs84[0].toFixed(4) }}</text>
            <text class="track-vitals">{{ p.heartRate || '--' }}bpm / {{ p.bloodOxygen || '--' }}% / {{ p.temperature || '--' }}°C</text>
          </view>
        </scroll-view>
      </view>

      <view class="tabs">
        <button v-for="tab in tabs" :key="tab" :class="{ active: currentTab === tab }" @tap="currentTab = tab">{{ tab }}</button>
      </view>

      <view v-if="currentTab === '告警'" class="section">
        <view class="section-head">
          <view>
            <text class="section-title">实时告警</text>
            <text class="section-desc">求救、脱队、体征与环境风险</text>
          </view>
          <text class="pill warn">{{ unhandledAlerts }} 未处置</text>
        </view>
        <view v-for="alert in alertList" :key="alert.id" class="list-item" :class="{ muted: alert.handled }">
          <view>
            <text class="list-title">{{ alert.title }} · {{ alert.level }}</text>
            <text class="list-desc">{{ alert.message }}</text>
            <text class="list-time">{{ alert.time }}</text>
          </view>
          <button class="small-btn" @tap="handleAlert(alert.id)">{{ alert.handled ? '已处置' : '处置' }}</button>
        </view>
      </view>

      <view v-if="currentTab === '任务'" class="section">
        <view class="section-head">
          <view>
            <text class="section-title">任务下发</text>
            <text class="section-desc">前端本地新增调度记录</text>
          </view>
        </view>
        <view class="form">
          <picker :range="targetOptions" @change="onTargetChange">
            <view class="field">{{ taskForm.target }}</view>
          </picker>
          <picker :range="commandOptions" @change="onCommandChange">
            <view class="field">{{ taskForm.command }}</view>
          </picker>
          <textarea v-model="taskForm.content" class="textarea" maxlength="80" placeholder="输入任务指令" />
          <button class="primary-btn" @tap="createTask">发送指令</button>
        </view>
        <view v-for="task in taskList" :key="task.id" class="list-item">
          <view>
            <text class="list-title">{{ task.command }} · {{ task.target }}</text>
            <text class="list-desc">{{ task.content }}</text>
            <text class="list-time">{{ task.time }} · {{ task.status }}</text>
          </view>
        </view>
      </view>

      <view v-if="currentTab === '围栏'" class="section">
        <view class="section-head">
          <view>
            <text class="section-title">电子围栏</text>
            <text class="section-desc">本地创建、启用与删除</text>
          </view>
          <button class="small-btn solid" @tap="createFence">新建</button>
        </view>
        <view v-for="fence in fenceList" :key="fence.id" class="list-item">
          <view>
            <text class="list-title">{{ fence.name }}</text>
            <text class="list-desc">{{ fence.shape }} · 半径 {{ fence.radius }}m · 覆盖 {{ fence.members }} 人</text>
            <text class="list-time">{{ fence.status }}</text>
          </view>
          <button class="small-btn danger-btn" @tap="deleteFence(fence.id)">删除</button>
        </view>
      </view>

      <view v-if="currentTab === '知识'" class="section">
        <view class="section-head">
          <view>
            <text class="section-title">专业知识问答</text>
            <text class="section-desc">急救、地质、动植物与环境知识库</text>
          </view>
        </view>
        <view v-for="item in knowledgeBase" :key="item.title" class="knowledge">
          <text class="tag">{{ item.tag }}</text>
          <view>
            <text class="list-title">{{ item.title }}</text>
            <text class="list-desc">{{ item.body }}</text>
          </view>
        </view>
      </view>
    </scroll-view>
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import MapMini from '@/components/MapMini.vue'
import {
  alerts,
  environment,
  fences,
  knowledgeBase,
  tasks,
  teamMembers,
  type FenceItem,
  type MemberStatus,
  type TeamMember,
} from '@/data/command-data'
import { API_BASE_URL } from '@/config'
import { mqttService, type MemberMqttPayload } from '@/services/mqtt-client'

const MEMBER_CACHE_KEY = 'rescue_members_cache'

function loadCachedMembers(): TeamMember[] {
  try {
    const raw = uni.getStorageSync(MEMBER_CACHE_KEY)
    if (raw) return JSON.parse(raw) as TeamMember[]
  } catch { /* ignore */ }
  return teamMembers.map((item) => ({ ...item }))
}

function saveMembersCache(data: TeamMember[]) {
  try {
    uni.setStorageSync(MEMBER_CACHE_KEY, JSON.stringify(data))
  } catch { /* ignore */ }
}

const members = ref<TeamMember[]>(loadCachedMembers())
const alertList = ref(alerts.map((item) => ({ ...item })))
const taskList = ref(tasks.map((item) => ({ ...item })))
const fenceList = ref<FenceItem[]>(fences.map((item) => ({ ...item })))
const selectedMemberId = ref('E04')
const currentTab = ref('告警')
const showTrackPanel = ref(false)
const trackHistory = ref<any[]>([])
const trackSummary = ref({ distanceM: 0, pointCount: 0 })
const trackMinutes = ref(30)
const trackTimeOptions = [
  { label: '15分钟', value: 15 },
  { label: '30分钟', value: 30 },
  { label: '60分钟', value: 60 },
  { label: '120分钟', value: 120 },
]
const trackTimeLabels = trackTimeOptions.map((item) => item.label)
const trackTimeIndex = computed(() => trackTimeOptions.findIndex((item) => item.value === trackMinutes.value))
const mqttConnected = ref(false)
const tabs = ['告警', '任务', '围栏', '知识']
const targetOptions = computed(() => ['全队', ...members.value.map((item) => item.name)])
const commandOptions = ['任务指令', '集结呼叫', '位置共享', '救援调度']
const taskForm = reactive({
  target: '全队',
  command: '任务指令',
  content: '按当前编组继续推进，每 3 分钟回传一次定位。',
})
const sceneEnv = reactive({ ...environment })
const nowTime = ref(sceneEnv.network)

const selectedMember = computed(() => members.value.find((item) => item.id === selectedMemberId.value) || members.value[0])
const activeFence = computed(() => fenceList.value.find((item) => item.status === '启用') || fenceList.value[0])
const onlineCount = computed(() => members.value.filter((item) => item.status !== 'offline').length)
const unhandledAlerts = computed(() => alertList.value.filter((item) => !item.handled).length)

const summary = computed(() => [
  { label: '在线', value: onlineCount.value },
  { label: '预警', value: members.value.filter((item) => item.status === 'warning').length },
  { label: '危险', value: members.value.filter((item) => item.status === 'sos').length },
])

function markerPosition(member: TeamMember) {
  const x = 12 + ((member.lng - 112.88) / 0.07) * 76
  const y = 12 + ((27.72 - member.lat) / 0.06) * 76
  return {
    left: `${Math.max(8, Math.min(88, x))}%`,
    top: `${Math.max(8, Math.min(86, y))}%`,
  }
}

function statusText(status: MemberStatus) {
  const map = {
    online: '在线',
    warning: '预警',
    sos: '危险',
    offline: '离线',
  }
  return map[status]
}

function mqttPayloadToTeamMember(p: MemberMqttPayload): TeamMember {
  const danger = p.danger === 1
  const hr = p.heart_rate
  const spo2 = p.blood_oxygen
  const temp = p.temperature
  let status: MemberStatus = 'online'
  if (danger || hr > 130 || spo2 < 90 || temp <= 35.0 || temp >= 38.5) {
    status = 'sos'
  } else if (hr > 115 || spo2 < 93 || temp >= 37.5) {
    status = 'warning'
  }
  return {
    id: p.worker_id,
    name: p.name || p.worker_id,
    role: p.worker_id === 'E01' ? '队长' : '队员',
    group: 'A组',
    status,
    lat: p.latitude,
    lng: p.longitude,
    heartRate: hr,
    oxygen: spo2,
    temperature: temp,
    fatigue: Math.max(0, Math.min(100, Math.round((hr - 60) * 0.8))),
    altitude: 0,
    device: `帽盔-${p.worker_id}`,
    updatedAt: new Date().toTimeString().slice(0, 8),
    shareLocation: true,
  }
}

function showMemberTrack(member: TeamMember) {
  selectedMemberId.value = member.id
  fetchTrackHistory()
}

function selectNearestSos() {
  const sos = members.value.find((item) => item.status === 'sos')
  if (sos) selectedMemberId.value = sos.id
}

function handleAlert(id: string) {
  const alert = alertList.value.find((item) => item.id === id)
  if (alert) alert.handled = true
}

function onTargetChange(event: { detail: { value: number } }) {
  taskForm.target = targetOptions.value[event.detail.value]
}

function onCommandChange(event: { detail: { value: number } }) {
  taskForm.command = commandOptions[event.detail.value]
}

function createTask() {
  const content = taskForm.content.trim()
  if (!content) return

  // Resolve targetId for backend
  let targetId = 'ALL'
  if (taskForm.target !== '全队') {
    const member = members.value.find((m) => m.name === taskForm.target || m.id === taskForm.target)
    if (member) targetId = member.id
  }

  // Submit to backend
  const xhr = new XMLHttpRequest()
  xhr.open('POST', `${API_BASE_URL}/api/commands`, true)
  xhr.setRequestHeader('Content-Type', 'application/json')
  xhr.send(
    JSON.stringify({
      targetId,
      type: taskForm.command,
      message: content,
    })
  )

  // Local optimistic update
  taskList.value.unshift({
    id: `T${Date.now()}`,
    target: taskForm.target,
    command: taskForm.command,
    content,
    status: '已下发',
    time: new Date().toTimeString().slice(0, 8),
  })
}

function createFence() {
  fenceList.value.unshift({
    id: `F${Date.now()}`,
    name: `临时作业区 ${fenceList.value.length + 1}`,
    shape: fenceList.value.length % 2 ? '多边形' : '圆形',
    radius: 500 + fenceList.value.length * 80,
    members: onlineCount.value,
    status: '草稿',
  })
}

function deleteFence(id: string) {
  fenceList.value = fenceList.value.filter((item) => item.id !== id)
}

function goToMap() {
  uni.navigateTo({ url: '/pages/map/map' })
}

function fetchTrackHistory() {
  const memberId = selectedMember.value.id
  if (!memberId) return
  const xhr = new XMLHttpRequest()
  xhr.open('GET', `${API_BASE_URL}/api/tracks/history?memberId=${memberId}&minutes=${trackMinutes.value}`, true)
  xhr.onreadystatechange = function () {
    if (xhr.readyState === 4 && xhr.status === 200) {
      try {
        const data = JSON.parse(xhr.responseText)
        if (data.success && data.points) {
          trackHistory.value = data.points
          trackSummary.value = {
            distanceM: data.distanceM || 0,
            pointCount: data.pointCount || data.points.length,
          }
          showTrackPanel.value = true
        }
      } catch (e) {
        console.log('[Track] Parse error:', e)
      }
    }
  }
  xhr.send()
}

function onTrackTimeChange(event: { detail: { value: number } }) {
  const option = trackTimeOptions[event.detail.value]
  if (option) {
    trackMinutes.value = option.value
    fetchTrackHistory()
  }
}

/* ---------- HTTP polling from Web backend ---------- */

interface DashboardMember {
  id: string
  name: string
  role: string
  group: string
  status: string
  lat: number
  lng: number
  heartRate: number
  bloodOxygen: number
  temperature: number
  fatigueScore: number
  altitude: number
  device: string
  updatedAt: string
  shareLocation: boolean
  riskLevel?: string
  distress?: boolean
}

function dashboardToTeamMember(dm: DashboardMember): TeamMember {
  let status: MemberStatus = 'online'
  if (dm.distress || dm.riskLevel === 'critical' || dm.status === 'sos') {
    status = 'sos'
  } else if (dm.riskLevel === 'high' || dm.status === 'warning') {
    status = 'warning'
  }
  return {
    id: dm.id,
    name: dm.name || dm.id,
    role: dm.role || '队员',
    group: dm.group || 'A组',
    status,
    lat: dm.lat ?? 27.7,
    lng: dm.lng ?? 112.9,
    heartRate: Math.round(dm.heartRate || 0),
    oxygen: Math.round((dm.bloodOxygen || 0) * 10) / 10,
    temperature: Math.round((dm.temperature || 0) * 10) / 10,
    fatigue: Math.round(dm.fatigueScore || 0),
    altitude: Math.round(dm.altitude || 0),
    device: dm.device || `帽盔-${dm.id}`,
    updatedAt: dm.updatedAt || new Date().toTimeString().slice(0, 8),
    shareLocation: dm.shareLocation !== false,
  }
}

let pollTimer: ReturnType<typeof setInterval> | null = null
let lastPollOk = false
let firstPoll = true

function fetchDashboard() {
  const url = `${API_BASE_URL}/api/dashboard`
  const xhr = new XMLHttpRequest()
  xhr.open('GET', url, true)
  xhr.onreadystatechange = function () {
    if (xhr.readyState !== 4) return
    if (xhr.status === 200) {
      try {
        const data = JSON.parse(xhr.responseText)
        if (!data || !data.members) return

        // Members: only update via HTTP when MQTT is not connected
        if (!mqttConnected.value) {
          const updated = data.members.map((m: any) => dashboardToTeamMember(m))
          members.value = updated
          saveMembersCache(updated)
        }

        // Alerts — merge with existing handled state
        if (data.alerts && Array.isArray(data.alerts)) {
          const existingHandled = new Map(alertList.value.map((a) => [a.message, a.handled]))
          alertList.value = data.alerts.map((a: any, idx: number) => ({
            id: `alert-${idx}-${Date.now()}`,
            title: a.type || '告警',
            memberId: a.memberName || '',
            level: a.level === '危急' ? '高' : a.level === '高' ? '高' : '中',
            message: a.message || '',
            time: new Date().toLocaleTimeString(),
            type: a.type?.includes('围栏') ? 'fence' : a.type?.includes('体征') ? 'health' : 'weather',
            handled: existingHandled.get(a.message) || false,
          }))
        }

        // Tasks (commands from backend)
        if (data.commands && Array.isArray(data.commands)) {
          taskList.value = data.commands.map((c: any) => ({
            id: c.id || `T${Date.now()}`,
            target: c.targetName || c.targetId || '全队',
            command: c.type || '任务指令',
            content: c.message || '',
            status: '已下发' as const,
            time: (c.createdAt || '').slice(11, 19) || new Date().toTimeString().slice(0, 8),
          }))
        }

        // Scene info → sceneEnv + nowTime
        if (data.scene) {
          const s = data.scene
          if (s.location) {
            if (typeof s.location === 'object') {
              sceneEnv.location = s.location.name ? (s.location.region ? `${s.location.region}·${s.location.name}` : s.location.name) : '未知位置'
            } else {
              sceneEnv.location = String(s.location)
            }
          }
          if (s.center) {
            const lat = s.center.lat ?? s.center[1]
            const lng = s.center.lng ?? s.center[0]
            if (lat != null && lng != null) sceneEnv.coordinate = `${lat.toFixed(4)}N ${lng.toFixed(4)}E`
          }
          if (s.weather) {
            if (s.weather.condition) sceneEnv.weather = s.weather.condition
            if (s.weather.temperatureC != null) sceneEnv.temperature = `${s.weather.temperatureC}°C`
            if (s.weather.windSpeedKmh != null) sceneEnv.mesh = `${s.weather.windSpeedKmh} km/h · ${s.weather.windDirectionDeg || 0}°`
          }
          const parts: string[] = []
          if (s.location) {
            if (typeof s.location === 'object') {
              if (s.location.name) parts.push(s.location.name)
            } else {
              parts.push(String(s.location))
            }
          }
          if (s.weather?.condition) parts.push(s.weather.condition)
          if (s.weather?.temperatureC != null) parts.push(`${s.weather.temperatureC}°C`)
          if (parts.length) nowTime.value = parts.join(' · ')
        }

        // Fence: merge backend data with local entries, don't overwrite
        if (data.fence) {
          const f = data.fence
          const backendFence = {
            id: 'fence-backend',
            name: '后端围栏',
            shape: f.shape === 'polygon' ? '多边形' : '圆形',
            radius: f.radius || 0,
            members: onlineCount.value,
            status: f.enabled ? '启用' : '草稿',
          }
          // Only add backend fence if not already present
          const exists = fenceList.value.some((item) => item.id === backendFence.id)
          if (!exists) {
            fenceList.value.push(backendFence)
          } else {
            // Update existing backend fence
            const idx = fenceList.value.findIndex((item) => item.id === backendFence.id)
            if (idx >= 0) fenceList.value[idx] = backendFence
          }
        }

        if (!lastPollOk || firstPoll) {
          console.log('[Poll] Synced', data.members.length, 'members,', (data.alerts || []).length, 'alerts,', (data.commands || []).length, 'tasks')
        }
        lastPollOk = true
        firstPoll = false
      } catch (e) {
        if (lastPollOk || firstPoll) console.log('[Poll] Parse error:', e)
        lastPollOk = false
      }
    } else {
      if (lastPollOk || firstPoll) console.log('[Poll] Backend unreachable (status', xhr.status + ')')
      lastPollOk = false
      firstPoll = false
    }
  }
  xhr.onerror = function () {
    if (lastPollOk || firstPoll) console.log('[Poll] Network error, backend may be down')
    lastPollOk = false
    firstPoll = false
  }
  xhr.send()
}

onMounted(() => {
  fetchDashboard()
  pollTimer = setInterval(fetchDashboard, 3000)

  // MQTT: real-time member telemetry (falls back to HTTP polling if disconnected)
  mqttService.onStateChange = (connected, error) => {
    mqttConnected.value = connected
    if (error) console.log('[MQTT] error:', error)
    else console.log('[MQTT] connected:', connected)
  }
  mqttService.onMemberUpdate = (payloads) => {
    payloads.forEach((p) => {
      const idx = members.value.findIndex((m) => m.id === p.worker_id)
      const member = mqttPayloadToTeamMember(p)
      if (idx >= 0) {
        members.value[idx] = member
      } else {
        members.value.push(member)
      }
    })
    saveMembersCache(members.value)
    console.log('[MQTT] updated members:', members.value.map((m) => m.id).join(', '))
  }
  mqttService.connect()
})

onUnmounted(() => {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
  mqttService.disconnect()
})
</script>

<style scoped>
.page {
  min-height: 100vh;
  background: #eaf3f1;
  color: #093c45;
}

.hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 34rpx 28rpx 26rpx;
  background: #f8fbfa;
  border-bottom: 1rpx solid #cfe2df;
  box-shadow: 0 12rpx 28rpx rgba(16, 82, 87, 0.08);
}

.app-badge {
  display: inline-flex;
  width: 56rpx;
  height: 56rpx;
  margin-right: 18rpx;
  align-items: center;
  justify-content: center;
  border-radius: 16rpx;
  background: #147f7b;
  color: #fff;
  font-weight: 700;
}

.title {
  display: inline-block;
  font-size: 36rpx;
  font-weight: 800;
  vertical-align: middle;
}

.subtitle {
  display: block;
  margin-top: 8rpx;
  margin-left: 74rpx;
  color: #6a858a;
  font-size: 22rpx;
}

.clock {
  padding: 12rpx 18rpx;
  border: 1rpx solid #cfe2df;
  border-radius: 999rpx;
  color: #147f7b;
  font-size: 22rpx;
  background: #f1f7f6;
}

.content {
  height: calc(100vh - 118rpx);
  box-sizing: border-box;
  padding: 22rpx;
}

.status-grid,
.summary,
.detail-grid,
.rescue-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16rpx;
}

.chip,
.summary-item,
.section,
.member-card,
.list-item,
.knowledge {
  border: 1rpx solid #cfe2df;
  border-radius: 16rpx;
  background: rgba(248, 251, 250, 0.96);
}

.chip {
  padding: 14rpx 18rpx;
  color: #55757a;
  font-size: 22rpx;
}

.chip-label,
.summary-label,
.section-desc,
.member-role,
.list-desc,
.list-time,
.detail-grid text,
.rescue-grid text {
  display: block;
  color: #6b8588;
  font-size: 22rpx;
  line-height: 1.45;
}

.chip-label {
  color: #0f6267;
  font-weight: 700;
}

.summary {
  margin-top: 18rpx;
}

.summary-item {
  padding: 14rpx 10rpx;
  text-align: center;
}

.summary-value {
  display: block;
  color: #0a6e70;
  font-size: 34rpx;
  font-weight: 800;
}

.section {
  margin-top: 20rpx;
  padding: 22rpx;
}

.section-head,
.member-head,
.list-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18rpx;
}

.section-title {
  display: block;
  font-size: 30rpx;
  font-weight: 800;
}

.small-btn,
.primary-btn,
.tabs button {
  min-width: 0;
  margin: 0;
  border: 1rpx solid #cfe2df;
  border-radius: 14rpx;
  background: #f8fbfa;
  color: #0b5960;
  font-size: 24rpx;
  line-height: 1;
}

.small-btn {
  padding: 16rpx 20rpx;
}

.solid,
.primary-btn {
  border-color: #147f7b;
  background: #147f7b;
  color: #fff;
}

.danger-btn {
  color: #c84939;
}

.pill,
.tag {
  padding: 8rpx 16rpx;
  border-radius: 999rpx;
  background: #dff1ef;
  color: #0f7574;
  font-size: 22rpx;
  font-weight: 700;
}

.warn {
  background: #fff0dc;
  color: #b56b16;
}

.map-card {
  position: relative;
  height: 430rpx;
  margin-top: 20rpx;
  overflow: hidden;
  border-radius: 14rpx;
  background:
    linear-gradient(35deg, rgba(255, 255, 255, 0.18) 25%, transparent 25%) 0 0 / 62rpx 62rpx,
    linear-gradient(130deg, rgba(45, 114, 105, 0.2), rgba(207, 223, 154, 0.74)),
    #b7d1ac;
}

.terrain {
  position: absolute;
  inset: -20rpx;
  opacity: 0.55;
  background:
    radial-gradient(circle at 24% 35%, rgba(88, 126, 82, 0.44), transparent 24%),
    radial-gradient(circle at 70% 42%, rgba(37, 103, 112, 0.26), transparent 27%),
    repeating-linear-gradient(82deg, rgba(152, 107, 54, 0.34) 0 2rpx, transparent 2rpx 44rpx);
}

.fence {
  position: absolute;
  left: 12%;
  top: 16%;
  width: 66%;
  height: 58%;
  border: 4rpx dashed rgba(15, 127, 122, 0.75);
  border-radius: 42% 48% 36% 52%;
  background: rgba(15, 127, 122, 0.1);
}

.route-line {
  position: absolute;
  left: 32%;
  top: 30%;
  width: 42%;
  height: 28%;
  border-left: 6rpx solid #147f7b;
  border-bottom: 6rpx solid #147f7b;
  transform: skew(-18deg);
}

.marker {
  position: absolute;
  display: flex;
  width: 44rpx;
  height: 44rpx;
  align-items: center;
  justify-content: center;
  border: 6rpx solid #263b42;
  border-radius: 50%;
  background: #52d8bd;
  color: #fff;
  font-size: 18rpx;
  font-weight: 800;
  transform: translate(-50%, -50%);
  box-shadow: 0 8rpx 18rpx rgba(0, 0, 0, 0.25);
}

.marker.warning {
  background: #f1a43b;
}

.marker.sos {
  background: #d8493b;
  animation: pulse 1.2s infinite;
}

.marker.offline {
  background: #87979a;
}

.map-note {
  position: absolute;
  right: 18rpx;
  bottom: 18rpx;
  padding: 12rpx 16rpx;
  border-radius: 12rpx;
  background: rgba(255, 255, 255, 0.88);
  color: #0b5960;
  font-size: 22rpx;
}

.map-note text {
  display: block;
}

.member-row {
  margin-top: 18rpx;
  white-space: nowrap;
}

.member-card {
  display: inline-block;
  width: 520rpx;
  margin-right: 18rpx;
  padding: 20rpx;
  vertical-align: top;
  white-space: normal;
}

.member-card.active {
  border-color: #0f7f7a;
  box-shadow: 0 10rpx 24rpx rgba(15, 127, 122, 0.14);
}

.member-card.danger {
  background: #fff0ec;
  border-color: #f0b7ae;
}

.avatar {
  display: flex;
  width: 54rpx;
  height: 54rpx;
  flex: 0 0 54rpx;
  align-items: center;
  justify-content: center;
  border-radius: 16rpx;
  background: #147f7b;
  color: #fff;
  font-size: 22rpx;
  font-weight: 800;
}

.avatar.warning {
  background: #df8b20;
}

.avatar.sos {
  background: #d8493b;
}

.avatar.offline {
  background: #87979a;
}

.member-name,
.list-title,
.rescue-title {
  display: block;
  color: #083c45;
  font-size: 28rpx;
  font-weight: 800;
  line-height: 1.4;
}

.state {
  margin-left: auto;
  color: #0f7574;
  font-size: 22rpx;
  font-weight: 700;
}

.state.sos {
  color: #c64f3d;
}

.state.warning {
  color: #dc8b2b;
}

.state.offline {
  color: #87979a;
}

.vitals {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10rpx;
  margin-top: 18rpx;
}

.vitals view,
.detail-grid view,
.rescue-grid view {
  padding: 14rpx;
  border: 1rpx solid #d8e7e4;
  border-radius: 12rpx;
  background: #fff;
}

.vitals text {
  display: block;
  color: #6b8588;
  font-size: 20rpx;
}

strong {
  display: block;
  color: #003b4a;
  font-size: 25rpx;
  line-height: 1.4;
}

.member-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 14rpx;
}

.track-btn {
  display: inline-flex;
  align-items: center;
  gap: 6rpx;
  padding: 10rpx 16rpx;
  border: 0;
  border-radius: 10rpx;
  background: #147f7b;
  color: #fff;
  font-size: 22rpx;
  font-weight: 700;
  line-height: 1;
}

.track-arrow {
  font-size: 26rpx;
  font-weight: 400;
  opacity: 0.85;
}

.distress-hint {
  color: #c64f3d;
  font-size: 22rpx;
  font-weight: 700;
}

.track-section {
  background: #f5fbfa;
}

.track-section .track-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 14rpx;
}

.track-filter {
  display: flex;
  align-items: center;
  gap: 12rpx;
  margin-bottom: 14rpx;
  padding-bottom: 14rpx;
  border-bottom: 1rpx solid #e6eeec;
}

.track-filter-label {
  color: #6b8588;
  font-size: 22rpx;
}

.track-filter-picker {
  display: inline-block;
  padding: 8rpx 18rpx;
  border: 1rpx solid #cfe2df;
  border-radius: 10rpx;
  background: #fff;
  color: #093c45;
  font-size: 22rpx;
  font-weight: 700;
}

.track-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8rpx 0;
  border-bottom: 2rpx solid #dce8e5;
  margin-bottom: 6rpx;
}

.track-h-time {
  color: #6f858d;
  font-size: 20rpx;
  width: 100rpx;
  flex-shrink: 0;
}

.track-h-coord {
  color: #6f858d;
  font-size: 20rpx;
  flex: 1;
  text-align: center;
}

.track-h-vitals {
  color: #6f858d;
  font-size: 20rpx;
  width: 300rpx;
  text-align: right;
  flex-shrink: 0;
}

.tabs {
  display: flex;
  gap: 12rpx;
  margin-top: 20rpx;
  padding: 8rpx;
  border: 1rpx solid #cfe2df;
  border-radius: 16rpx;
  background: #f8fbfa;
}

.tabs button {
  flex: 1;
  padding: 18rpx 0;
}

.tabs button.active {
  background: #147f7b;
  color: #fff;
}

.list-item {
  margin-top: 16rpx;
  padding: 18rpx;
}

.list-item.muted {
  opacity: 0.58;
}

.list-time {
  margin-top: 8rpx;
}

.form {
  display: grid;
  gap: 14rpx;
  margin-top: 18rpx;
}

.field,
.textarea {
  box-sizing: border-box;
  width: 100%;
  border: 1rpx solid #cfe2df;
  border-radius: 14rpx;
  background: #fff;
  color: #093c45;
  font-size: 26rpx;
}

.field {
  padding: 22rpx;
}

.textarea {
  height: 156rpx;
  padding: 20rpx;
}

.primary-btn {
  padding: 24rpx 0;
}

.rescue-box {
  margin-top: 18rpx;
  padding: 20rpx;
  border-radius: 16rpx;
  background: #fff7ea;
  border: 1rpx solid #efd8b8;
}

.rescue-grid {
  margin: 16rpx 0;
}

.knowledge {
  display: flex;
  gap: 16rpx;
  margin-top: 16rpx;
  padding: 18rpx;
}

.tag {
  height: 34rpx;
  flex: 0 0 auto;
}

@keyframes pulse {
  0% {
    box-shadow: 0 0 0 0 rgba(216, 73, 59, 0.6);
  }
  100% {
    box-shadow: 0 0 0 18rpx rgba(216, 73, 59, 0);
  }
}



.track-close {
  font-size: 32rpx;
  color: #6f858d;
  padding: 0 8rpx;
}

.track-list {
  max-height: 340rpx;
}

.track-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12rpx 0;
  border-bottom: 1rpx solid #e6eeec;
  font-size: 20rpx;
}

.track-time {
  color: #6f858d;
  font-size: 20rpx;
  width: 100rpx;
  flex-shrink: 0;
}

.track-coord {
  color: #2c3e50;
  flex: 1;
  text-align: center;
  font-size: 20rpx;
}

.track-vitals {
  color: #1c6d6a;
  width: 300rpx;
  text-align: right;
  flex-shrink: 0;
  font-size: 20rpx;
  white-space: nowrap;
}
</style>
