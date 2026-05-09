<template>
  <view class="map-mini">
    <view class="map-mini-header">
      <text class="map-mini-title">📍 实时态势地图</text>
      <view class="map-mini-actions">
        <text class="map-mini-btn" @tap="fetchActiveRoute">⟲ 刷新</text>
      </view>
    </view>
    <view class="map-mini-body" :style="{ width: viewW + 'px', height: viewH + 'px' }">
      <image
        v-if="screenshotUrl"
        :src="fullScreenshotUrl"
        mode="aspectFill"
        class="map-screenshot"
        @load="onImageLoad"
        @error="onImageError"
      />
      <!-- Default member distribution image when no route screenshot -->
      <image
        v-else
        src="/static/map-default.png"
        mode="aspectFill"
        class="map-screenshot"
        @error="onDefaultImageError"
      />
    </view>
    <view class="map-mini-footer">
      <text class="map-mini-status">{{ statusText }}</text>
      <view class="map-mini-legend" v-if="screenshotUrl">
        <text class="legend-item"><text class="l-dot" style="background:#00e676" />主路</text>
        <text class="legend-item"><text class="l-dot" style="background:#ffd54f" />备1</text>
        <text class="legend-item"><text class="l-dot" style="background:#f5a623" />共享</text>
        <text class="legend-item"><text class="l-dot" style="background:#ff6b6b" />危险</text>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { getActiveRoute } from '@/api/rescue'
import { API_BASE_URL } from '@/config'

let _viewW = 350
let _viewH = 280
try {
  const sys = uni.getSystemInfoSync()
  const pxPerRpx = sys.windowWidth / 750
  _viewW = Math.max(320, Math.floor(sys.windowWidth - 44 * pxPerRpx))
  _viewH = Math.max(280, Math.floor(500 * pxPerRpx))
} catch (e) {
  console.log('[MapMini] getSystemInfoSync failed', e)
}

const statusText = ref('正在加载地图...')
const viewW = ref(_viewW)
const viewH = ref(_viewH)
const screenshotUrl = ref<string | null>(null)

// Default member positions for empty-state placeholder


const fullScreenshotUrl = computed(() => {
  if (!screenshotUrl.value) return ''
  if (screenshotUrl.value.startsWith('http')) return screenshotUrl.value
  return `${API_BASE_URL}${screenshotUrl.value}`
})

let pollTimer: ReturnType<typeof setInterval> | null = null

function onImageLoad() {
  statusText.value = '已加载共享路径截图'
}

function onImageError() {
  statusText.value = '截图加载失败'
}

function onDefaultImageError() {
  statusText.value = '默认地图加载失败'
}

function fetchActiveRoute() {
  statusText.value = '正在获取共享路径...'
  getActiveRoute()
    .then((res) => {
      console.log('[MapMini] activeRoute res', JSON.stringify(res))
      const routeEntry = res.route
      if (routeEntry?.screenshotUrl) {
        screenshotUrl.value = routeEntry.screenshotUrl
        statusText.value = '已加载共享路径截图'
      } else {
        screenshotUrl.value = null
        statusText.value = routeEntry ? '共享路径暂无截图' : '暂无共享路径'
      }
    })
    .catch((err) => {
      screenshotUrl.value = null
      statusText.value = '获取共享路径失败'
      console.log('[MapMini] activeRoute error', err)
    })
}

onMounted(() => {
  fetchActiveRoute()
  pollTimer = setInterval(() => {
    fetchActiveRoute()
  }, 15000)
})

onUnmounted(() => {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
})
</script>

<style scoped>
.map-mini {
  margin-top: 20rpx;
  border-radius: 16rpx;
  background: #f0f7f4;
  overflow: hidden;
  border: 1rpx solid #cfe2df;
}

.map-mini-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14rpx 18rpx;
  background: rgba(248, 251, 250, 0.96);
  border-bottom: 1rpx solid #cfe2df;
}

.map-mini-title {
  font-size: 26rpx;
  font-weight: 800;
  color: #083c45;
}

.map-mini-actions {
  display: flex;
  align-items: center;
  gap: 10rpx;
}

.map-mini-btn {
  padding: 8rpx 14rpx;
  border-radius: 10rpx;
  background: rgba(15, 127, 122, 0.1);
  color: #0f7574;
  font-size: 20rpx;
  font-weight: 700;
}

.map-mini-body {
  position: relative;
  background: #f5fbfa;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}

.map-screenshot {
  width: 100%;
  height: 100%;
}

.map-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
}

.map-empty-text {
  font-size: 24rpx;
  color: rgba(8, 60, 69, 0.4);
}

.map-mini-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10rpx 18rpx;
  background: rgba(248, 251, 250, 0.96);
  border-top: 1rpx solid #cfe2df;
}

.map-mini-status {
  font-size: 20rpx;
  color: #6b8588;
}

.map-mini-legend {
  display: flex;
  align-items: center;
  gap: 12rpx;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 4rpx;
  font-size: 18rpx;
  color: #6b8588;
}

.l-dot {
  width: 16rpx;
  height: 16rpx;
  border-radius: 50%;
  display: inline-block;
}
</style>
