import { API_BASE_URL } from '@/config'

export interface DemInfo {
  success: boolean
  message?: string
  name: string
  path: string
  crs: string
  boundsWGS84: [number, number, number, number]
  size: { width: number; height: number }
  preview: { width: number; height: number }
  pixelSizeMeters: number
  defaultAlgorithm: string
  taskModes: Record<string, string>
  defaultTaskMode: string
  algorithmNotes: AlgorithmNotes
  roadsLoaded: boolean
  surfaceLayersLoaded: boolean
  labels: MapLabel[]
  hazards: HazardZone[]
  zones: any[]
  tiles: TileInfo | null
}

export interface AlgorithmNotes {
  default: {
    name: string
    why: string
    costs: string[]
    limits: string
  }
  alternatives: Array<{
    name: string
    fit: string
    source: string
  }>
}

export interface MapLabel {
  text: string
  kind: string
  point: [number, number]
}

export interface HazardZone {
  label: string
  kind: string
  severity: number
  anchor: [number, number]
  path: [number, number][]
}

export interface TileInfo {
  available: boolean
  zooms: number[]
  minZoom: number | null
  maxZoom: number | null
  urlTemplate: string
}

export interface PathResult {
  success: boolean
  path: [number, number][]
  pathWgs84: [number, number][]
  pathGcj02: [number, number][]
  routes: Route[]
  summary: PathSummary
  costLayers: any
  runtimeMs: number
  planner: PlannerMeta
  message?: string
}

export interface Route {
  kind: 'primary' | 'alternate_1' | 'alternate_2'
  path: [number, number][]
  segments?: RouteSegment[]
}

export interface RouteSegment {
  from: [number, number]
  to: [number, number]
  difficulty: string
}

export interface PathSummary {
  algorithm_label: string
  distance_km: number
  elevation_gain_m: number
  max_slope_deg: number
  avg_passability: number
  road_support: number
  worst_point?: {
    reason: string
    maxSlope: number
    avgCost: number
  }
}

export interface SharedRouteEntry {
  routeId: string
  createdAt: number
  createdBy: string
  routes: Route[]
  members: any[]
  planner: any
  screenshotUrl?: string | null
}

export interface ActiveRoute {
  success: boolean
  route?: SharedRouteEntry | null
  message?: string
}

export interface ZoneLayer {
  id: number
  kind: 'danger' | 'closure'
  label: string
  severity: number
  path: [number, number][]
  anchor: [number, number]
  createdAt: string
  updatedAt: string
}

export interface PlannerMeta {
  algorithm: string
  taskMode: string
  taskModeLabel: string
  demName: string
  inputCoordSys: string
}

function request<T>(options: UniApp.RequestOptions): Promise<T> {
  return new Promise((resolve, reject) => {
    uni.request({
      ...options,
      success: (res) => {
        if (res.statusCode && res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data as T)
        } else {
          reject(new Error(`HTTP ${res.statusCode}`))
        }
      },
      fail: (err) => reject(new Error(err.errMsg || 'Request failed')),
    })
  })
}

export function getDemInfo(): Promise<DemInfo> {
  return request<DemInfo>({
    url: `${API_BASE_URL}/api/dem-info`,
    method: 'GET',
  })
}

export function getDemPreviewUrl(): string {
  return `${API_BASE_URL}/api/dem-preview?t=${Date.now()}`
}

export function getRoadsPreviewUrl(): string {
  return `${API_BASE_URL}/api/roads-preview?t=${Date.now()}`
}

export function planPath(
  start: [number, number],
  end: [number, number],
  options?: { algorithm?: string; taskMode?: string; coordSys?: string }
): Promise<PathResult> {
  return request<PathResult>({
    url: `${API_BASE_URL}/api/path`,
    method: 'POST',
    header: { 'Content-Type': 'application/json' },
    data: {
      start,
      end,
      coordSys: options?.coordSys ?? 'preview',
      algorithm: options?.algorithm ?? 'rescue_theta',
      taskMode: options?.taskMode ?? 'hiking',
    },
  })
}

export function getTileUrl(z: number, x: number, y: number): string {
  return `${API_BASE_URL}/tiles/${z}/${x}/${y}.png`
}

export function getActiveRoute(): Promise<ActiveRoute> {
  return request<ActiveRoute>({
    url: `${API_BASE_URL}/api/routes/active`,
    method: 'GET',
  })
}

export function getZones(): Promise<{ success: boolean; zones: ZoneLayer[] }> {
  return request<{ success: boolean; zones: ZoneLayer[] }>({
    url: `${API_BASE_URL}/api/zones`,
    method: 'GET',
  })
}
