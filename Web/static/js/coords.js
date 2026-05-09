/**
 * Coordinate conversions shared across map views.
 */

function lngLatToTile(lng, lat, zoom) {
  const latRad = lat * Math.PI / 180;
  const n = 2 ** zoom;
  return [
    (lng + 180) / 360 * n,
    (1 - Math.asinh(Math.tan(latRad)) / Math.PI) / 2 * n
  ];
}

function tileToLngLat(x, y, zoom) {
  const n = 2 ** zoom;
  const lng = x / n * 360 - 180;
  const lat = Math.atan(Math.sinh(Math.PI * (1 - 2 * y / n))) * 180 / Math.PI;
  return [lng, lat];
}

function normalizedToLngLat(point, boundsWGS84) {
  const [minLng, minLat, maxLng, maxLat] = boundsWGS84;
  return [
    minLng + point[0] * (maxLng - minLng),
    maxLat - point[1] * (maxLat - minLat)
  ];
}

function lngLatToNormalized(lng, lat, boundsWGS84) {
  const [minLng, minLat, maxLng, maxLat] = boundsWGS84;
  return [
    (lng - minLng) / Math.max(maxLng - minLng, 1e-9),
    (maxLat - lat) / Math.max(maxLat - minLat, 1e-9)
  ];
}

function metersToScreenPixels(meters, imageWidth, imageHeight, scale, boundsWGS84) {
  if (!boundsWGS84) return meters / 2;
  const centerLat = (boundsWGS84[1] + boundsWGS84[3]) / 2;
  const widthMeters = Math.max((boundsWGS84[2] - boundsWGS84[0]) * 111320 * Math.cos(centerLat * Math.PI / 180), 1);
  const heightMeters = Math.max((boundsWGS84[3] - boundsWGS84[1]) * 111320, 1);
  const pxPerMeter = ((imageWidth * scale / widthMeters) + (imageHeight * scale / heightMeters)) / 2;
  return meters * pxPerMeter;
}
