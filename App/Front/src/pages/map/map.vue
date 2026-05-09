<template>
  <view class="map-page">
    <canvas
      canvas-id="mapCanvas"
      id="mapCanvas"
      class="map-canvas"
      @touchstart="onTouchStart"
      @touchmove="onTouchMove"
      @touchend="onTouchEnd"
    />

    <!-- 顶部控制面板 -->
    <view class="map-panel">
      <text class="map-title">DEM 野外路径规划</text>
      <text class="map-status">{{ statusText }}</text>
      <view class="map-actions">
        <button class="btn-primary" @tap="resetSelection">清空选点</button>
        <button class="btn-ghost" @tap="resetView">重置视图</button>
        <button class="btn-ghost" @tap="cycleBaseLayer">底图：{{ baseLayerLabel }}</button>
      </view>
      <view class="map-legend">
        <text class="chip"><text class="dot" style="background:#00e676" />主路线：亮绿实线</text>
        <text class="chip"><text class="dot" style="background:#ffd54f" />备用1：黄虚线</text>
        <text class="chip"><text class="dot" style="background:#40c4ff" />备用2：蓝点线</text>
        <text class="chip"><text class="dot" style="background:#ff6b6b" />危险区</text>
        <text class="chip" v-if="showSharedRoute"><text class="dot" style="background:#f5a623" />共享路径</text>
        <text class="chip" v-if="zonesList.length"><text class="dot" style="background:#4285f4" />封控区</text>
      </view>
    </view>

    <!-- 右侧摘要面板 -->
    <scroll-view class="map-summary" scroll-y v-if="showSummary">
      <view class="summary-section">
        <text class="summary-title">算法说明</text>
        <view class="summary-html" v-html="algorithmHtml" />
      </view>

      <view class="summary-section" v-if="planResult">
        <text class="summary-title">本次规划结果</text>
        <view class="metric" v-for="item in summaryMetrics" :key="item.label">
          <text class="metric-label">{{ item.label }}</text>
          <text class="metric-value">{{ item.value }}</text>
        </view>
      </view>

      <view class="summary-section" v-if="state.demInfo">
        <text class="summary-title">替代路线</text>
        <view class="alt-list">
          <view class="alt-item" v-for="(item, idx) in altRoutes" :key="idx">
            <text class="alt-name">{{ item.name }}</text>
            <text class="alt-fit">{{ item.fit }}</text>
          </view>
        </view>
      </view>
    </scroll-view>

    <!-- 底部提示 -->
    <view class="map-hint">
      <text>点击设置起点和终点，拖拽平移，双指缩放</text>
    </view>

    <!-- 返回按钮 -->
    <view class="map-back" @tap="goBack">
      <text class="back-arrow">←</text>
      <text>返回</text>
    </view>
  </view>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref, computed, shallowRef } from 'vue'
import {
  createInitialState,
  drawTiles,
  drawHazards,
  drawRoutes,
  drawLabels,
  drawMarker,
  drawActiveRoute,
  fitImageToViewport,
  zoomAt,
  screenToNormalized,
  type MapState,
} from '@/utils/map-render'
import { getDemInfo, getDemPreviewUrl, getRoadsPreviewUrl, planPath, getActiveRoute, getZones } from '@/api/rescue'
import type { PathResult, ZoneLayer } from '@/api/rescue'
import { API_BASE_URL } from '@/config'
import { mqttService, type MemberMqttPayload } from '@/services/mqtt-client'

interface MapMember {
  id: string
  name: string
  lat: number
  lng: number
  status: string
}

const state = shallowRef<MapState>(createInitialState())
const statusText = ref('正在加载 DEM...')
const showSummary = ref(true)
const planResult = ref<PathResult | null>(null)
const algorithmHtml = ref('')
const viewW = ref(300)
const viewH = ref(600)

const demPreviewUrl = ref('')
const roadsPreviewUrl = ref('')

let ctx: UniApp.CanvasContext | null = null
let animFrameId = 0
let memberPollTimer: ReturnType<typeof setInterval> | null = null
const teamMembers = ref<MapMember[]>([])
const mqttConnected = ref(false)
const zonesList = ref<ZoneLayer[]>([])
const showSharedRoute = ref(false)

// pinch gesture state
const pinchStartDistance = ref(0)
const pinchStartScale = ref(1)
const pinchCenterX = ref(0)
const pinchCenterY = ref(0)

/* ---------- computed ---------- */

const baseLayerLabel = computed(() => {
  const map: Record<string, string> = { dem: 'DEM', osm: 'OSM', hybrid: '混合' }
  return map[state.value.baseLayer] || '混合'
})

const summaryMetrics = computed(() => {
  if (!planResult.value) return []
  const s = planResult.value.summary
  return [
    { label: '算法', value: s.algorithm_label },
    { label: '路线长度', value: `${s.distance_km} km` },
    { label: '累计爬升', value: `${s.elevation_gain_m} m` },
    { label: '最大坡度', value: `${s.max_slope_deg}°` },
    { label: '平均可通行性', value: `${Math.round(s.avg_passability * 100)}%` },
    { label: '道路支撑度', value: `${Math.round(s.road_support * 100)}%` },
    { label: '规划耗时', value: `${planResult.value.runtimeMs} ms` },
    {
      label: '备选路线',
      value: `${Math.max((planResult.value.routes || []).length - 1, 0)} 条`,
    },
  ]
})

const altRoutes = computed(() => {
  if (!state.value.demInfo) return []
  return state.value.demInfo.algorithmNotes.alternatives.map((item) => ({
    name: item.name,
    fit: item.fit,
  }))
})

/* ---------- lifecycle ---------- */

function mqttPayloadToMapMember(p: MemberMqttPayload): MapMember {
  return {
    id: p.worker_id,
    name: p.name || p.worker_id,
    lat: p.latitude,
    lng: p.longitude,
    status: p.danger > 0.7 ? 'sos' : p.danger > 0.4 ? 'warning' : 'online',
  }
}

function fetchMembersForMap() {
  if (mqttConnected.value) return
  const xhr = new XMLHttpRequest()
  xhr.open('GET', `${API_BASE_URL}/api/dashboard`, true)
  xhr.onreadystatechange = function () {
    if (xhr.readyState === 4 && xhr.status === 200) {
      try {
        const data = JSON.parse(xhr.responseText)
        if (data.members) {
          teamMembers.value = data.members.map((m: any) => ({
            id: m.id,
            name: m.name || m.id,
            lat: m.lat,
            lng: m.lng,
            status: m.distress || m.riskLevel === 'critical' ? 'sos' : m.riskLevel === 'high' ? 'warning' : 'online',
          }))
        }
      } catch {}
    }
  }
  xhr.send()
}

function fetchActiveRoute() {
  getActiveRoute().then((res) => {
    const routeEntry = res.route
    const routes = routeEntry?.routes || []
    const primary = routes.find((r: any) => r.kind === 'primary') || routes[0]
    if (primary && primary.path && primary.path.length >= 2) {
      state.value.activeRoute = primary.path as [number, number][]
      showSharedRoute.value = true
      statusText.value = '已加载共享路径，可点击查看详情。'
    } else {
      state.value.activeRoute = []
      showSharedRoute.value = false
    }
  }).catch(() => {
    state.value.activeRoute = []
    showSharedRoute.value = false
  })
}

function fetchZones() {
  getZones().then((res) => {
    if (res.success && res.zones) {
      zonesList.value = res.zones
      state.value.zones = res.zones
    }
  }).catch(() => {
    zonesList.value = []
    state.value.zones = []
  })
}

onMounted(() => {
  uni.getSystemInfo({
    success: (info) => {
      viewW.value = info.windowWidth || 375
      viewH.value = info.windowHeight || 667
      // Delay slightly to ensure canvas DOM is ready (especially in H5)
      setTimeout(() => {
        initCanvas()
        loadDem()
        fetchMembersForMap()
        fetchActiveRoute()
        fetchZones()
        memberPollTimer = setInterval(() => {
          fetchMembersForMap()
          fetchActiveRoute()
          fetchZones()
        }, 8000)

        mqttService.onStateChange = (connected) => {
          mqttConnected.value = connected
        }
        mqttService.onMemberUpdate = (payloads) => {
          payloads.forEach((p) => {
            const idx = teamMembers.value.findIndex((m) => m.id === p.worker_id)
            const member = mqttPayloadToMapMember(p)
            if (idx >= 0) {
              teamMembers.value[idx] = member
            } else {
              teamMembers.value.push(member)
            }
          })
        }
        mqttService.connect()
      }, 50)
    },
    fail: () => {
      statusText.value = '获取屏幕信息失败'
    },
  })
})

onUnmounted(() => {
  if (animFrameId) {
    cancelAnimationFrame(animFrameId)
  }
  if (memberPollTimer) {
    clearInterval(memberPollTimer)
    memberPollTimer = null
  }
  mqttService.disconnect()
})

/* ---------- canvas init ---------- */

function initCanvas() {
  ctx = uni.createCanvasContext('mapCanvas')
  // H5 fallback: if uni.createCanvasContext returns null, try standard Canvas 2D
  if (!ctx && typeof document !== 'undefined') {
    const canvas = document.getElementById('mapCanvas') as HTMLCanvasElement | null
    if (canvas) {
      const c2d = canvas.getContext('2d')
      if (c2d) {
        // Wrap standard 2d context to match uni-app CanvasContext API
        const wrapped = c2d as any
        if (!wrapped.draw) {
          wrapped.draw = () => {} // no-op for H5 since 2d context draws immediately
        }
        if (!wrapped.setLineDash) {
          wrapped.setLineDash = (dash: number[]) => { c2d.setLineDash(dash) }
        }
        if (!wrapped.setTextAlign) {
          wrapped.setTextAlign = (align: string) => { c2d.textAlign = align as CanvasTextAlign }
        }
        if (!wrapped.setTextBaseline) {
          wrapped.setTextBaseline = (baseline: string) => { c2d.textBaseline = baseline as CanvasTextBaseline }
        }
        ctx = wrapped
      }
    }
  }
  console.log('[Map] initCanvas ctx=', ctx)
}

/* ---------- DEM loading ---------- */

async function loadDem() {
  try {
    console.log('[Map] loadDem start')
    const info = await getDemInfo()
    console.log('[Map] getDemInfo result', info.success)
    if (!info.success) {
      throw new Error(info.message || 'DEM 信息读取失败')
    }

    const s = state.value
    s.demInfo = info
    s.labels = info.labels || []
    s.hazards = info.hazards || []
    s.tileInfo = info.tiles || null
    renderAlgorithmHtml()

    demPreviewUrl.value = getDemPreviewUrl()
    roadsPreviewUrl.value = getRoadsPreviewUrl()
    console.log('[Map] demPreviewUrl', demPreviewUrl.value)

    // Preload DEM preview image to get dimensions
    uni.getImageInfo({
      src: demPreviewUrl.value,
      success: (res) => {
        console.log('[Map] getImageInfo success', res.width, res.height)
        s.imageLoaded = true
        s.imageWidth = res.width
        s.imageHeight = res.height
        fitImageToViewport(s, viewW.value, viewH.value)
        statusText.value = `当前使用 ${info.name}，底图来自 DEM，本地已叠加 OSM 路网与风险区。`
        startAnimation()
      },
      fail: (err: any) => {
        console.error('[Map] getImageInfo fail', err)
        statusText.value = 'DEM 预览图加载失败，尝试启动动画...'
        startAnimation()
      },
    })
  } catch (err: any) {
    console.error('[Map] loadDem catch', err)
    statusText.value = `初始化失败：${err.message || String(err)}`
    startAnimation()
  }
}

/* ---------- animation loop ---------- */

function startAnimation() {
  if (animFrameId) cancelAnimationFrame(animFrameId)
  animFrameId = requestAnimationFrame(animate)
}

function animate(time: number) {
  if (!ctx) {
    console.warn('[Map] animate: ctx is null')
    animFrameId = requestAnimationFrame(animate)
    return
  }

  const s = state.value
  if (!s.imageLoaded) {
    console.log('[Map] animate: image not loaded yet')
  }

  // 1. DEM preview
  if (s.imageLoaded && demPreviewUrl.value && s.baseLayer !== 'osm') {
    const alpha = s.baseLayer === 'dem' ? 1 : 0.62
    drawImageNormalized(ctx, demPreviewUrl.value, alpha)
  }

  // 2. Tiles
  if (s.baseLayer !== 'dem') {
    drawTiles(ctx, s, viewW.value, viewH.value)
  }

  // 3. Roads overlay
  if (s.imageLoaded && roadsPreviewUrl.value && s.demInfo?.roadsLoaded) {
    const opacity = Math.max(
      0.52,
      Math.min(0.92, 0.58 + Math.log2(s.scale / s.minScale + 1) * 0.12)
    )
    drawImageNormalized(ctx, roadsPreviewUrl.value, opacity)
  }

  // 4. Overlay: hazards, routes, labels, markers
  drawHazards(ctx, s, time)
  drawRoutes(ctx, s, time)
  drawActiveRoute(ctx, s, time)
  drawLabels(ctx, s)
  const pulse = (Math.sin(time / 420) + 1) / 2
  if (s.startPoint) drawMarker(ctx, s.startPoint, '#28956f', '起', pulse, s)
  if (s.endPoint) drawMarker(ctx, s.endPoint, '#d65243', '终', pulse, s)

  // 5. Team members
  if (teamMembers.value.length && s.demInfo?.boundsWGS84) {
    const bounds = s.demInfo.boundsWGS84 as [number, number, number, number]
    const [minLng, minLat, maxLng, maxLat] = bounds
    for (const m of teamMembers.value) {
      if (m.lng == null || m.lat == null) continue
      const nx = (m.lng - minLng) / (maxLng - minLng)
      const ny = (maxLat - m.lat) / (maxLat - minLat)
      if (nx < -0.05 || nx > 1.05 || ny < -0.05 || ny > 1.05) continue
      const color = m.status === 'sos' ? '#ff1744' : m.status === 'warning' ? '#ffab00' : '#00c853'
      const label = m.name.length > 2 ? m.name.slice(-2) : m.name
      drawMarker(ctx, [nx, ny], color, label, pulse * 0.5, s)
    }
  }

  ctx.draw()
  animFrameId = requestAnimationFrame(animate)
}

function drawImageNormalized(
  canvasCtx: UniApp.CanvasContext,
  url: string,
  alpha: number
) {
  const s = state.value
  const x1 = s.offsetX
  const y1 = s.offsetY
  const w = s.imageWidth * s.scale
  const h = s.imageHeight * s.scale
  canvasCtx.save && canvasCtx.save()
  canvasCtx.globalAlpha = alpha
  canvasCtx.drawImage(url, x1, y1, w, h)
  canvasCtx.restore && canvasCtx.restore()
}

/* ---------- touch interactions ---------- */

function onTouchStart(e: any) {
  const touches = e.touches
  const s = state.value
  if (touches.length === 1) {
    s.dragging = true
    s.dragMoved = false
    s.dragStartX = touches[0].clientX - s.offsetX
    s.dragStartY = touches[0].clientY - s.offsetY
  } else if (touches.length === 2) {
    s.dragging = true
    s.dragMoved = false
    const dx = touches[0].clientX - touches[1].clientX
    const dy = touches[0].clientY - touches[1].clientY
    pinchStartDistance.value = Math.sqrt(dx * dx + dy * dy)
    pinchStartScale.value = s.scale
    pinchCenterX.value = (touches[0].clientX + touches[1].clientX) / 2
    pinchCenterY.value = (touches[0].clientY + touches[1].clientY) / 2
  }
}

function onTouchMove(e: any) {
  const touches = e.touches
  const s = state.value
  if (!s.dragging) return

  if (touches.length === 1) {
    s.dragMoved = true
    s.offsetX = touches[0].clientX - s.dragStartX
    s.offsetY = touches[0].clientY - s.dragStartY
  } else if (touches.length === 2) {
    s.dragMoved = true
    const dx = touches[0].clientX - touches[1].clientX
    const dy = touches[0].clientY - touches[1].clientY
    const distance = Math.sqrt(dx * dx + dy * dy)
    if (pinchStartDistance.value > 0) {
      const factor = distance / pinchStartDistance.value
      const nextScale = Math.max(
        s.minScale,
        Math.min(s.maxScale, pinchStartScale.value * factor)
      )
      const imageX = (pinchCenterX.value - s.offsetX) / s.scale
      const imageY = (pinchCenterY.value - s.offsetY) / s.scale
      s.scale = nextScale
      s.offsetX = pinchCenterX.value - imageX * nextScale
      s.offsetY = pinchCenterY.value - imageY * nextScale
    }
  }
}

function onTouchEnd(e: any) {
  const s = state.value
  const moved = s.dragMoved
  s.dragging = false
  s.dragMoved = false

  if (!moved && e.changedTouches.length === 1) {
    const touch = e.changedTouches[0]
    handleCanvasClick(touch.clientX, touch.clientY)
  }
}

function handleCanvasClick(clientX: number, clientY: number) {
  const s = state.value
  if (s.loading) return

  const point = screenToNormalized(clientX, clientY, s)

  if (!s.startPoint || (s.startPoint && s.endPoint)) {
    s.startPoint = point
    s.endPoint = null
    s.path = []
    s.routes = []
    planResult.value = null
    statusText.value = '起点已设置，请点击终点。'
  } else {
    s.endPoint = point
    statusText.value = '终点已设置，开始规划...'
    computePath()
  }
}

/* ---------- path planning ---------- */

async function computePath() {
  const s = state.value
  if (!s.startPoint || !s.endPoint || s.loading) return
  s.loading = true
  statusText.value = '正在基于 DEM、路网与风险区进行 Rescue Theta* 规划...'

  try {
    const result = await planPath(s.startPoint, s.endPoint, {
      coordSys: 'preview',
      algorithm: s.demInfo?.defaultAlgorithm || 'rescue_theta',
      taskMode: 'hiking',
    })

    if (!result.success) {
      throw new Error(result.message || '规划失败')
    }

    s.path = result.path || []
    s.routes = result.routes || []
    planResult.value = result
    statusText.value = `规划完成：${result.summary.algorithm_label}，已生成 ${(result.routes || []).length} 条路线。`
  } catch (err: any) {
    statusText.value = `规划失败：${err.message || String(err)}`
  } finally {
    s.loading = false
  }
}

/* ---------- UI actions ---------- */

function resetSelection() {
  const s = state.value
  s.startPoint = null
  s.endPoint = null
  s.path = []
  s.routes = []
  planResult.value = null
  statusText.value = '已清空选点，请重新选择起点和终点。'
}

function resetView() {
  const s = state.value
  if (s.imageLoaded) {
    fitImageToViewport(s, viewW.value, viewH.value)
  }
}

function cycleBaseLayer() {
  const s = state.value
  const order: Array<'dem' | 'osm' | 'hybrid'> = ['dem', 'osm', 'hybrid']
  s.baseLayer = order[(order.indexOf(s.baseLayer) + 1) % order.length]
}

function renderAlgorithmHtml() {
  if (!state.value.demInfo) {
    algorithmHtml.value = ''
    return
  }
  const notes = state.value.demInfo.algorithmNotes
  algorithmHtml.value = `
    <div style="line-height:1.6;font-size:11px;color:rgba(238,243,241,0.82);">
      <div style="margin-bottom:6px;"><strong style="color:#fff;">${notes.default.name}</strong>：${notes.default.why}</div>
      <div style="margin-bottom:6px;">当前代价因子：${notes.default.costs.join('、')}</div>
      <div>${notes.default.limits}</div>
    </div>
  `
}

function goBack() {
  uni.navigateBack()
}
</script>

<style scoped>
.map-page {
  position: relative;
  width: 100vw;
  height: 100vh;
  overflow: hidden;
  background: #0d1214;
}

.map-canvas {
  position: absolute;
  left: 0;
  top: 0;
  width: 100vw;
  height: 100vh;
  z-index: 1;
}

.map-panel {
  position: absolute;
  top: 14rpx;
  left: 14rpx;
  right: 14rpx;
  z-index: 20;
  background: rgba(12, 18, 20, 0.88);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 16rpx;
  padding: 14rpx 16rpx;
  box-shadow: 0 18rpx 34rpx rgba(0, 0, 0, 0.24);
}

.map-title {
  display: block;
  font-size: 20rpx;
  font-weight: 700;
  color: #eef3f1;
  margin-bottom: 6rpx;
}

.map-status {
  display: block;
  font-size: 13rpx;
  line-height: 1.6;
  color: rgba(238, 243, 241, 0.78);
}

.map-actions {
  display: flex;
  gap: 8rpx;
  margin-top: 12rpx;
  flex-wrap: wrap;
}

.map-actions button {
  border: none;
  border-radius: 12rpx;
  padding: 10rpx 14rpx;
  font-size: 13rpx;
  font-weight: 700;
  line-height: 1;
}

.btn-primary {
  background: #f39a59;
  color: #19120d;
}

.btn-ghost {
  background: rgba(255, 255, 255, 0.08);
  color: #eef3f1;
}

.map-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 8rpx;
  margin-top: 10rpx;
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 6rpx;
  padding: 5rpx 8rpx;
  border-radius: 999rpx;
  background: rgba(255, 255, 255, 0.06);
  font-size: 12rpx;
  color: rgba(238, 243, 241, 0.8);
}

.dot {
  width: 10rpx;
  height: 10rpx;
  border-radius: 50%;
}

.map-summary {
  position: absolute;
  right: 14rpx;
  top: 200rpx;
  width: 300rpx;
  max-height: 400rpx;
  z-index: 20;
  background: rgba(12, 18, 20, 0.88);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 16rpx;
  padding: 14rpx 16rpx;
  box-shadow: 0 18rpx 34rpx rgba(0, 0, 0, 0.24);
}

.summary-section {
  margin-bottom: 12rpx;
}

.summary-title {
  display: block;
  font-size: 14rpx;
  font-weight: 700;
  color: #eef3f1;
  margin-bottom: 6rpx;
}

.summary-html {
  font-size: 11rpx;
  line-height: 1.6;
  color: rgba(238, 243, 241, 0.82);
}

.metric {
  display: flex;
  justify-content: space-between;
  gap: 12rpx;
  margin-top: 6rpx;
  font-size: 13rpx;
  color: rgba(238, 243, 241, 0.78);
}

.metric-value {
  color: #fff;
  font-weight: 700;
}

.alt-list {
  display: grid;
  gap: 6rpx;
}

.alt-item {
  font-size: 11rpx;
  line-height: 1.5;
  color: rgba(238, 243, 241, 0.82);
}

.alt-name {
  color: #fff;
  font-weight: 700;
}

.alt-fit {
  display: block;
  color: rgba(238, 243, 241, 0.7);
}

.map-hint {
  position: absolute;
  left: 14rpx;
  bottom: 14rpx;
  z-index: 20;
  padding: 10rpx 12rpx;
  border-radius: 14rpx;
  background: rgba(12, 18, 20, 0.8);
  font-size: 12rpx;
  color: rgba(238, 243, 241, 0.76);
}

.map-back {
  position: absolute;
  left: 14rpx;
  bottom: 60rpx;
  z-index: 25;
  padding: 10rpx 16rpx;
  border-radius: 14rpx;
  background: rgba(12, 18, 20, 0.8);
  font-size: 13rpx;
  color: #9ed4ff;
  display: flex;
  align-items: center;
  gap: 6rpx;
}

.back-arrow {
  font-size: 16rpx;
}

@media (max-width: 900rpx) {
  .map-summary {
    top: auto;
    bottom: 14rpx;
    right: 14rpx;
    left: 14rpx;
    width: auto;
    max-height: 30vh;
  }
}
</style>
