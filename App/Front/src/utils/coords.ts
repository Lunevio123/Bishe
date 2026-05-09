/**
 * Coordinate conversions shared across map views.
 * Ported from Web/static/js/coords.js
 */

export function lngLatToTile(lng: number, lat: number, zoom: number): [number, number] {
  const latRad = (lat * Math.PI) / 180
  const n = 2 ** zoom
  return [(lng + 180) / 360 * n, (1 - Math.asinh(Math.tan(latRad)) / Math.PI) / 2 * n]
}

export function tileToLngLat(x: number, y: number, zoom: number): [number, number] {
  const n = 2 ** zoom
  const lng = x / n * 360 - 180
  const lat = Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / n))) * (180 / Math.PI)
  return [lng, lat]
}

export function normalizedToLngLat(
  point: [number, number],
  boundsWGS84: [number, number, number, number]
): [number, number] {
  const [minLng, minLat, maxLng, maxLat] = boundsWGS84
  return [minLng + point[0] * (maxLng - minLng), maxLat - point[1] * (maxLat - minLat)]
}

export function lngLatToNormalized(
  lng: number,
  lat: number,
  boundsWGS84: [number, number, number, number]
): [number, number] {
  const [minLng, minLat, maxLng, maxLat] = boundsWGS84
  return [
    (lng - minLng) / Math.max(maxLng - minLng, 1e-9),
    (maxLat - lat) / Math.max(maxLat - minLat, 1e-9),
  ]
}

export function metersToScreenPixels(
  meters: number,
  imageWidth: number,
  imageHeight: number,
  scale: number,
  boundsWGS84: [number, number, number, number] | null
): number {
  if (!boundsWGS84) return meters / 2
  const centerLat = (boundsWGS84[1] + boundsWGS84[3]) / 2
  const widthMeters = Math.max(
    (boundsWGS84[2] - boundsWGS84[0]) * 111320 * Math.cos((centerLat * Math.PI) / 180),
    1
  )
  const heightMeters = Math.max((boundsWGS84[3] - boundsWGS84[1]) * 111320, 1)
  const pxPerMeter =
    (imageWidth * scale) / widthMeters + (imageHeight * scale) / heightMeters / 2
  return meters * pxPerMeter
}
