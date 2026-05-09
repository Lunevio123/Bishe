/**
 * Canvas map rendering engine.
 * Ported and adapted from Web/index.html inline map renderer.
 */

import type { DemInfo, HazardZone, MapLabel, Route, TileInfo, ZoneLayer } from '@/api/rescue'
import {
  lngLatToNormalized,
  lngLatToTile,
  normalizedToLngLat as coordsNormalizedToLngLat,
  tileToLngLat,
} from './coords'

export interface MapState {
  demInfo: DemInfo | null
  imageLoaded: boolean
  imageWidth: number
  imageHeight: number
  scale: number
  minScale: number
  maxScale: number
  offsetX: number
  offsetY: number
  dragStartX: number
  dragStartY: number
  dragMoved: boolean
  dragging: boolean
  startPoint: [number, number] | null
  endPoint: [number, number] | null
  path: [number, number][]
  routes: Route[]
  labels: MapLabel[]
  hazards: HazardZone[]
  zones: ZoneLayer[]
  activeRoute: [number, number][]
  baseLayer: 'dem' | 'osm' | 'hybrid'
  tileInfo: TileInfo | null
  loading: boolean
}

export function createInitialState(): MapState {
  return {
    demInfo: null,
    imageLoaded: false,
    imageWidth: 0,
    imageHeight: 0,
    scale: 1,
    minScale: 0.2,
    maxScale: 32,
    offsetX: 0,
    offsetY: 0,
    dragStartX: 0,
    dragStartY: 0,
    dragMoved: false,
    dragging: false,
    startPoint: null,
    endPoint: null,
    path: [],
    routes: [],
    labels: [],
    hazards: [],
    zones: [],
    activeRoute: [],
    baseLayer: 'hybrid',
    tileInfo: null,
    loading: false,
  }
}

/* ---------- coordinate transforms ---------- */

export function normalizedToPixel(
  point: [number, number],
  state: MapState
): [number, number] {
  return [
    point[0] * state.imageWidth * state.scale + state.offsetX,
    point[1] * state.imageHeight * state.scale + state.offsetY,
  ]
}

export function screenToNormalized(
  screenX: number,
  screenY: number,
  state: MapState
): [number, number] {
  const localX = (screenX - state.offsetX) / state.scale
  const localY = (screenY - state.offsetY) / state.scale
  return [
    Math.max(0, Math.min(1, localX / state.imageWidth)),
    Math.max(0, Math.min(1, localY / state.imageHeight)),
  ]
}

export function normalizedToLngLat(
  point: [number, number],
  state: MapState
): [number, number] {
  if (!state.demInfo) return [0, 0]
  return coordsNormalizedToLngLat(point, state.demInfo.boundsWGS84)
}

/* ---------- viewport / zoom ---------- */

export function fitImageToViewport(state: MapState, viewW: number, viewH: number): void {
  const scaleX = viewW / state.imageWidth
  const scaleY = viewH / state.imageHeight
  state.scale = Math.min(scaleX, scaleY) * 0.96
  state.minScale = state.scale * 0.7
  state.maxScale = state.scale * 32
  state.offsetX = (viewW - state.imageWidth * state.scale) / 2
  state.offsetY = (viewH - state.imageHeight * state.scale) / 2
}

export function zoomAt(
  px: number,
  py: number,
  factor: number,
  state: MapState
): void {
  const imageX = (px - state.offsetX) / state.scale
  const imageY = (py - state.offsetY) / state.scale
  const nextScale = Math.max(state.minScale, Math.min(state.maxScale, state.scale * factor))
  state.offsetX = px - imageX * nextScale
  state.offsetY = py - imageY * nextScale
  state.scale = nextScale
}

/* ---------- tiles ---------- */

export function chooseTileZoom(state: MapState): number | null {
  const info = state.tileInfo
  if (!info || !info.available) return null
  const ratio = state.scale / Math.max(state.minScale, 1e-9)
  let desired = info.minZoom ?? 12
  if (desired === null) return null
  if (ratio > 1.25) desired += 1
  if (ratio > 2.4) desired += 2
  if (ratio > 4.2) desired += 3
  return Math.max(info.minZoom ?? 12, Math.min(info.maxZoom ?? 16, desired))
}

/* ---------- drawing helpers ---------- */

function roundRectPath(
  ctx: UniApp.CanvasContext,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number
): void {
  const radius = Math.min(r, w / 2, h / 2)
  ctx.beginPath()
  ctx.moveTo(x + radius, y)
  ctx.lineTo(x + w - radius, y)
  ctx.arcTo(x + w, y, x + w, y + radius, radius)
  ctx.lineTo(x + w, y + h - radius)
  ctx.arcTo(x + w, y + h, x + w - radius, y + h, radius)
  ctx.lineTo(x + radius, y + h)
  ctx.arcTo(x, y + h, x, y + h - radius, radius)
  ctx.lineTo(x, y + radius)
  ctx.arcTo(x, y, x + radius, y, radius)
  ctx.closePath()
}

/* ---------- main overlay drawing ---------- */

export function drawOverlay(
  ctx: UniApp.CanvasContext,
  state: MapState,
  time: number,
  viewW: number,
  viewH: number
): void {
  ctx.clearRect(0, 0, viewW, viewH)
  drawTiles(ctx, state, viewW, viewH)
  drawHazards(ctx, state, time)
  drawRoutes(ctx, state, time)
  drawLabels(ctx, state)
  const pulse = (Math.sin(time / 420) + 1) / 2
  if (state.startPoint) drawMarker(ctx, state.startPoint, '#28956f', '起', pulse, state)
  if (state.endPoint) drawMarker(ctx, state.endPoint, '#d65243', '终', pulse, state)
}

/* ---------- tiles drawing ---------- */

const tileCache = new Map<string, boolean>()
const pendingTiles = new Set<string>()

export function drawTiles(
  ctx: UniApp.CanvasContext,
  state: MapState,
  viewW: number,
  viewH: number
): void {
  if (!state.imageLoaded || !state.tileInfo || state.baseLayer === 'dem') {
    return
  }
  const zoom = chooseTileZoom(state)
  if (zoom === null) return

  const left = Math.max(0, -state.offsetX / state.scale)
  const top = Math.max(0, -state.offsetY / state.scale)
  const right = Math.min(state.imageWidth, (viewW - state.offsetX) / state.scale)
  const bottom = Math.min(state.imageHeight, (viewH - state.offsetY) / state.scale)

  if (!state.demInfo) return
  const bounds = state.demInfo.boundsWGS84

  const nw = coordsNormalizedToLngLat([left / state.imageWidth, top / state.imageHeight], bounds)
  const se = coordsNormalizedToLngLat([right / state.imageWidth, bottom / state.imageHeight], bounds)
  const [x0, y0] = lngLatToTile(nw[0], nw[1], zoom)
  const [x1, y1] = lngLatToTile(se[0], se[1], zoom)
  const minX = Math.floor(Math.min(x0, x1)) - 1
  const maxX = Math.ceil(Math.max(x0, x1)) + 1
  const minY = Math.floor(Math.min(y0, y1)) - 1
  const maxY = Math.ceil(Math.max(y0, y1)) + 1

  for (let x = minX; x <= maxX; x++) {
    for (let y = minY; y <= maxY; y++) {
      const [lngA, latA] = tileToLngLat(x, y, zoom)
      const [lngB, latB] = tileToLngLat(x + 1, y + 1, zoom)
      const n0 = lngLatToNormalized(lngA, latA, bounds)
      const n1 = lngLatToNormalized(lngB, latB, bounds)

      const tileLeft = n0[0] * state.imageWidth
      const tileTop = n0[1] * state.imageHeight
      const tileWidth = (n1[0] - n0[0]) * state.imageWidth
      const tileHeight = (n1[1] - n0[1]) * state.imageHeight

      if (
        tileLeft > state.imageWidth ||
        tileTop > state.imageHeight ||
        tileLeft + tileWidth < 0 ||
        tileTop + tileHeight < 0
      )
        continue

      const [sx1, sy1] = normalizedToPixel([n0[0], n0[1]], state)
      const [sx2, sy2] = normalizedToPixel([n1[0], n1[1]], state)
      const sw = sx2 - sx1
      const sh = sy2 - sy1

      const url = state.tileInfo!.urlTemplate
        .replace('{z}', String(zoom))
        .replace('{x}', String(x))
        .replace('{y}', String(y))

      try {
        ctx.drawImage(url, sx1, sy1, sw, sh)
      } catch {
        /* tile not loaded yet */
      }

      if (!tileCache.has(url) && !pendingTiles.has(url)) {
        pendingTiles.add(url)
        uni.getImageInfo({
          src: url,
          success: () => tileCache.set(url, true),
          fail: () => {
            /* tile not available */
          },
          complete: () => pendingTiles.delete(url),
        })
      }
    }
  }
}

/* ---------- hazards ---------- */

export function drawHazards(
  ctx: UniApp.CanvasContext,
  state: MapState,
  time: number
): void {
  const pulse = (Math.sin(time / 480) + 1) / 2
  state.hazards.forEach((zone) => {
    const alpha = 0.12 + zone.severity * 0.18 + pulse * 0.05
    const borderAlpha = 0.35 + zone.severity * 0.35

    ctx.beginPath()
    zone.path.forEach((point, index) => {
      const [x, y] = normalizedToPixel(point as [number, number], state)
      if (index === 0) ctx.moveTo(x, y)
      else ctx.lineTo(x, y)
    })
    ctx.closePath()
    ctx.fillStyle = `rgba(255, 94, 94, ${alpha.toFixed(3)})`
    ctx.strokeStyle = `rgba(255, 181, 181, ${borderAlpha.toFixed(3)})`
    ctx.lineWidth = 1.5
    ctx.fill()
    ctx.stroke()

    if (state.scale / state.minScale > 1.15) {
      const [lx, ly] = normalizedToPixel(zone.anchor as [number, number], state)
      ctx.save && ctx.save()
      ctx.font = '11px sans-serif'
      ctx.setTextAlign('left')
      ctx.setTextBaseline('middle')
      ctx.strokeStyle = 'rgba(30,16,16,0.86)'
      ctx.lineWidth = 3
      ctx.strokeText(zone.label, lx + 5, ly)
      ctx.fillStyle = 'rgba(255, 226, 226, 0.96)'
      ctx.fillText(zone.label, lx + 5, ly)
      ctx.restore && ctx.restore()
    }
  })

  // Draw zone layers (closures + custom danger zones)
  state.zones.forEach((zone) => {
    const isClosure = zone.kind === 'closure'
    const alpha = 0.1 + zone.severity * 0.16 + pulse * 0.04
    const borderAlpha = 0.4 + zone.severity * 0.35

    ctx.beginPath()
    zone.path.forEach((point, index) => {
      const [x, y] = normalizedToPixel(point as [number, number], state)
      if (index === 0) ctx.moveTo(x, y)
      else ctx.lineTo(x, y)
    })
    ctx.closePath()
    if (isClosure) {
      ctx.fillStyle = `rgba(66, 133, 244, ${alpha.toFixed(3)})`
      ctx.strokeStyle = `rgba(150, 200, 255, ${borderAlpha.toFixed(3)})`
    } else {
      ctx.fillStyle = `rgba(255, 94, 94, ${alpha.toFixed(3)})`
      ctx.strokeStyle = `rgba(255, 181, 181, ${borderAlpha.toFixed(3)})`
    }
    ctx.lineWidth = 1.8
    ctx.setLineDash && ctx.setLineDash(isClosure ? [6, 4] : [], 0)
    ctx.fill()
    ctx.stroke()
    ctx.setLineDash && ctx.setLineDash([], 0)

    if (state.scale / state.minScale > 1.1) {
      const [lx, ly] = normalizedToPixel(zone.anchor as [number, number], state)
      ctx.save && ctx.save()
      ctx.font = '11px sans-serif'
      ctx.setTextAlign('left')
      ctx.setTextBaseline('middle')
      ctx.strokeStyle = isClosure ? 'rgba(16,24,36,0.86)' : 'rgba(30,16,16,0.86)'
      ctx.lineWidth = 3
      ctx.strokeText(zone.label, lx + 5, ly)
      ctx.fillStyle = isClosure ? 'rgba(200, 230, 255, 0.96)' : 'rgba(255, 226, 226, 0.96)'
      ctx.fillText(zone.label, lx + 5, ly)
      ctx.restore && ctx.restore()
    }
  })
}

/* ---------- routes ---------- */

export function drawRoutes(
  ctx: UniApp.CanvasContext,
  state: MapState,
  _time: number
): void {
  const zoomRatio = state.scale / Math.max(state.minScale, 1e-9)
  const overview = zoomRatio < 1.9

  const routeBaseStyles: Record<
    string,
    { width: number; dash: number[]; color: string; alpha: number; label: string }
  > = {
    primary: {
      width: overview ? 2.6 : 4.4,
      dash: [],
      color: '#00e676',
      alpha: 0.98,
      label: '主路',
    },
    alternate_1: {
      width: overview ? 1.8 : 2.8,
      dash: overview ? [7, 6] : [10, 7],
      color: '#ffd54f',
      alpha: 0.9,
      label: '备1',
    },
    alternate_2: {
      width: overview ? 1.8 : 2.8,
      dash: overview ? [2, 7] : [3, 8],
      color: '#40c4ff',
      alpha: 0.88,
      label: '备2',
    },
  }

  const routesToDraw = state.routes.length
    ? state.routes
    : state.path.length
      ? [{ kind: 'primary' as const, path: state.path }]
      : []

  routesToDraw.forEach((route) => {
    const style = routeBaseStyles[route.kind] || routeBaseStyles.primary
    const segments = overview
      ? simplifySegmentsForOverview(route)
      : route.segments && route.segments.length
        ? route.segments
        : null
    const fallbackSegments =
      !segments && route.path
        ? route.path.slice(0, -1).map((point, index) => ({
            from: point as [number, number],
            to: route.path[index + 1] as [number, number],
            difficulty: route.kind === 'primary' ? 'hard' : 'medium',
          }))
        : []

    ;(segments || fallbackSegments).forEach((segment) => {
      drawRouteSegment(
        ctx,
        segment.from,
        segment.to,
        style.color,
        style.width,
        style.alpha,
        style.dash,
        state
      )
    })

    const labelPath = route.path && route.path.length ? route.path : null
    if (
      labelPath &&
      (!overview || route.kind === 'primary' || state.scale / state.minScale > 1.2)
    ) {
      const labelIndex =
        route.kind === 'primary'
          ? Math.floor(labelPath.length * 0.45)
          : Math.floor(labelPath.length * (route.kind === 'alternate_1' ? 0.55 : 0.35))
      drawRouteLabel(
        ctx,
        labelPath[Math.max(0, Math.min(labelPath.length - 1, labelIndex))] as [number, number],
        style.label,
        style.color,
        state
      )
    }
  })

  ctx.setLineDash && ctx.setLineDash([], 0)
}

function simplifySegmentsForOverview(
  route: Route
): Array<{ from: [number, number]; to: [number, number]; difficulty: string }> {
  if (!route.path || route.path.length < 2) return []
  const step = Math.max(1, Math.ceil(route.path.length / 42))
  const points: [number, number][] = []
  for (let i = 0; i < route.path.length; i += step) {
    points.push(route.path[i] as [number, number])
  }
  if (points[points.length - 1] !== route.path[route.path.length - 1]) {
    points.push(route.path[route.path.length - 1] as [number, number])
  }
  return points.slice(0, -1).map((point, index) => ({
    from: point,
    to: points[index + 1],
    difficulty: 'overview',
  }))
}

export function drawRouteSegment(
  ctx: UniApp.CanvasContext,
  from: [number, number],
  to: [number, number],
  color: string,
  width: number,
  alpha: number,
  dash: number[] = [],
  state: MapState
): void {
  const [x1, y1] = normalizedToPixel(from, state)
  const [x2, y2] = normalizedToPixel(to, state)

  ctx.save && ctx.save()
  ctx.globalAlpha = alpha
  ctx.lineJoin = 'round'
  ctx.lineCap = 'round'

  ctx.beginPath()
  ctx.moveTo(x1, y1)
  ctx.lineTo(x2, y2)
  ctx.setLineDash && ctx.setLineDash([], 0)
  ctx.strokeStyle = 'rgba(7, 12, 14, 0.56)'
  ctx.lineWidth = width + 3.2
  ctx.stroke()

  ctx.beginPath()
  ctx.moveTo(x1, y1)
  ctx.lineTo(x2, y2)
  ctx.setLineDash && ctx.setLineDash(dash, 0)
  ctx.strokeStyle = color
  ctx.lineWidth = width
  ctx.stroke()
  ctx.restore && ctx.restore()
}

export function drawRouteLabel(
  ctx: UniApp.CanvasContext,
  point: [number, number],
  text: string,
  color: string,
  state: MapState
): void {
  const [x, y] = normalizedToPixel(point, state)

  ctx.save && ctx.save()
  ctx.font = 'bold 12px sans-serif'
  ctx.setTextAlign('center')
  ctx.setTextBaseline('middle')
  const paddingX = 7
  const width = text.length * 12 + paddingX * 2
  const height = 22
  const bx = x - width / 2
  const by = y - height / 2

  ctx.fillStyle = 'rgba(10, 16, 18, 0.78)'
  ctx.strokeStyle = color
  ctx.lineWidth = 1.5
  roundRectPath(ctx, bx, by, width, height, 8)
  ctx.fill()
  ctx.stroke()

  ctx.fillStyle = '#fff'
  ctx.fillText(text, x, y + 0.5)
  ctx.restore && ctx.restore()
}

/* ---------- active route (shared) ---------- */

export function drawActiveRoute(
  ctx: UniApp.CanvasContext,
  state: MapState,
  _time: number
): void {
  const path = state.activeRoute
  if (!path || path.length < 2) return

  const zoomRatio = state.scale / Math.max(state.minScale, 1e-9)
  const width = zoomRatio < 1.9 ? 2.8 : 4.2

  ctx.save && ctx.save()
  ctx.lineJoin = 'round'
  ctx.lineCap = 'round'

  // Glow / shadow
  ctx.beginPath()
  path.forEach((p, i) => {
    const [x, y] = normalizedToPixel(p as [number, number], state)
    if (i === 0) ctx.moveTo(x, y)
    else ctx.lineTo(x, y)
  })
  ctx.strokeStyle = 'rgba(245, 166, 35, 0.35)'
  ctx.lineWidth = width + 5
  ctx.stroke()

  // Main line
  ctx.beginPath()
  path.forEach((p, i) => {
    const [x, y] = normalizedToPixel(p as [number, number], state)
    if (i === 0) ctx.moveTo(x, y)
    else ctx.lineTo(x, y)
  })
  ctx.setLineDash && ctx.setLineDash([8, 5], 0)
  ctx.strokeStyle = '#f5a623'
  ctx.lineWidth = width
  ctx.stroke()

  // Label
  if (zoomRatio > 1.1) {
    const idx = Math.floor(path.length * 0.5)
    const lp = path[Math.max(0, Math.min(path.length - 1, idx))]
    drawRouteLabel(ctx, lp as [number, number], '共享路径', '#f5a623', state)
  }

  ctx.setLineDash && ctx.setLineDash([], 0)
  ctx.restore && ctx.restore()
}

/* ---------- labels ---------- */

export function currentLabelBudget(state: MapState): number {
  const ratio = state.scale / state.minScale
  if (ratio < 1.1) return 14
  if (ratio < 1.6) return 28
  if (ratio < 2.2) return 52
  return 120
}

export function drawLabels(ctx: UniApp.CanvasContext, state: MapState): void {
  const colors: Record<string, string> = {
    place: 'rgba(255,255,255,0.92)',
    road: 'rgba(255,232,178,0.9)',
    water: 'rgba(168,230,255,0.95)',
    hospital: 'rgba(255,186,186,0.95)',
    police: 'rgba(170,206,255,0.95)',
    clinic: 'rgba(255,205,205,0.92)',
  }

  const labelBudget = currentLabelBudget(state)
  const visible = state.labels.slice(0, labelBudget)
  visible.forEach((label) => {
    const [x, y] = normalizedToPixel(label.point as [number, number], state)
    ctx.save && ctx.save()
    const isPlace = label.kind === 'place'
    ctx.font = `${isPlace ? 12 : 10}px sans-serif`
    ctx.setTextAlign('left')
    ctx.setTextBaseline('middle')
    ctx.strokeStyle = 'rgba(14,20,22,0.78)'
    ctx.lineWidth = 3
    ctx.strokeText(label.text, x + 5, y)
    ctx.fillStyle = colors[label.kind] || 'rgba(232,238,244,0.82)'
    ctx.fillText(label.text, x + 5, y)
    ctx.restore && ctx.restore()
  })
}

/* ---------- markers ---------- */

export function drawMarker(
  ctx: UniApp.CanvasContext,
  point: [number, number],
  color: string,
  label: string,
  pulse: number,
  state: MapState
): void {
  const [x, y] = normalizedToPixel(point, state)
  const r = 7.5 + pulse * 1.2

  ctx.beginPath()
  ctx.fillStyle = color
  ctx.strokeStyle = 'rgba(255,255,255,0.92)'
  ctx.lineWidth = 1.8
  ctx.arc(x, y, r, 0, Math.PI * 2)
  ctx.fill()
  ctx.stroke()

  ctx.fillStyle = '#fff'
  ctx.font = 'bold 12px sans-serif'
  ctx.setTextAlign('center')
  ctx.setTextBaseline('middle')
  ctx.fillText(label, x, y)
}
