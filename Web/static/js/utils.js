/**
 * Shared utility functions used by both map pages.
 */

function clamp(value, lower, upper) {
  return Math.max(lower, Math.min(upper, value));
}

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function formatTime(value) {
  if (!value) return '--';
  return new Date(value).toLocaleTimeString('zh-CN', { hour12: false });
}

function formatSceneTime(value) {
  if (!value) return '--';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value).slice(11, 16) || '--';
  return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
}

function fatigueColor(score, alpha = 1) {
  if (score >= 84) return `rgba(125, 45, 255, ${alpha})`;
  if (score >= 70) return `rgba(242, 86, 58, ${alpha})`;
  if (score >= 45) return `rgba(255, 174, 63, ${alpha})`;
  return `rgba(42, 200, 134, ${alpha})`;
}
