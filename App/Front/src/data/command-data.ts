export type MemberStatus = 'online' | 'warning' | 'sos' | 'offline'

export interface TeamMember {
  id: string
  name: string
  role: string
  group: string
  status: MemberStatus
  lat: number
  lng: number
  heartRate: number
  oxygen: number
  temperature: number
  fatigue: number
  altitude: number
  device: string
  updatedAt: string
  shareLocation: boolean
}

export interface AlertItem {
  id: string
  title: string
  memberId: string
  level: '高' | '中' | '低'
  message: string
  time: string
  type: 'sos' | 'fence' | 'health' | 'weather' | 'wildlife'
  handled: boolean
}

export interface TaskItem {
  id: string
  target: string
  command: string
  content: string
  status: '已下发' | '执行中' | '已完成'
  time: string
}

export interface FenceItem {
  id: string
  name: string
  shape: '圆形' | '多边形'
  radius: number
  members: number
  status: '启用' | '草稿'
}

export const teamMembers: TeamMember[] = [
  { id: 'E01', name: '队员01', role: '队长', group: 'A组', status: 'online', lat: 27.7, lng: 112.9, heartRate: 100, oxygen: 96.5, temperature: 36.3, fatigue: 9, altitude: 642, device: '帽盔-A001', updatedAt: '16:40:01', shareLocation: true },
  { id: 'E02', name: '队员02', role: '副队长', group: 'A组', status: 'online', lat: 27.695, lng: 112.906, heartRate: 93, oxygen: 95.5, temperature: 36.4, fatigue: 13, altitude: 651, device: '帽盔-A002', updatedAt: '16:39:58', shareLocation: true },
  { id: 'E03', name: '队员03', role: '测绘员', group: 'A组', status: 'online', lat: 27.688, lng: 112.916, heartRate: 96, oxygen: 94.5, temperature: 36.6, fatigue: 21, altitude: 667, device: '帽盔-A003', updatedAt: '16:39:55', shareLocation: true },
  { id: 'E04', name: '队员04', role: '医疗员', group: 'B组', status: 'sos', lat: 27.713, lng: 112.928, heartRate: 141, oxygen: 88.3, temperature: 37.6, fatigue: 74, altitude: 706, device: '帽盔-B004', updatedAt: '16:40:00', shareLocation: true },
  { id: 'E05', name: '队员05', role: '采样员', group: 'B组', status: 'warning', lat: 27.681, lng: 112.935, heartRate: 118, oxygen: 91.2, temperature: 37.1, fatigue: 66, altitude: 714, device: '帽盔-B005', updatedAt: '16:39:48', shareLocation: true },
  { id: 'E06', name: '队员06', role: '通信员', group: 'B组', status: 'online', lat: 27.719, lng: 112.946, heartRate: 89, oxygen: 97.1, temperature: 36.2, fatigue: 18, altitude: 638, device: '帽盔-B006', updatedAt: '16:39:54', shareLocation: true },
  { id: 'E07', name: '队员07', role: '安全员', group: 'C组', status: 'offline', lat: 27.671, lng: 112.91, heartRate: 0, oxygen: 0, temperature: 0, fatigue: 0, altitude: 689, device: '帽盔-C007', updatedAt: '16:21:09', shareLocation: false },
  { id: 'E08', name: '队员08', role: '勘探员', group: 'C组', status: 'warning', lat: 27.691, lng: 112.883, heartRate: 112, oxygen: 92.8, temperature: 35.7, fatigue: 58, altitude: 731, device: '帽盔-C008', updatedAt: '16:39:39', shareLocation: true },
]

export const alerts: AlertItem[] = [
  { id: 'A001', title: '一键求救', memberId: 'E04', level: '高', message: '队员04触发北斗短报文求救，血氧低于阈值。', time: '16:40:00', type: 'sos', handled: false },
  { id: 'A002', title: '疲劳预警', memberId: 'E05', level: '高', message: '疲劳度 66，建议降低负荷并安排补给轮换。', time: '16:36:42', type: 'health', handled: false },
  { id: 'A003', title: '脱队预警', memberId: 'E08', level: '中', message: '距离主队 820m，已接近电子围栏边界。', time: '16:31:18', type: 'fence', handled: false },
  { id: 'A004', title: '环境音预警', memberId: 'E03', level: '中', message: 'AI 声纹识别疑似大型野生动物叫声。', time: '16:28:06', type: 'wildlife', handled: true },
]

export const tasks: TaskItem[] = [
  { id: 'T001', target: '全队', command: '任务指令', content: '按当前编组继续推进，每 3 分钟回传一次定位。', status: '已下发', time: '16:32:06' },
  { id: 'T002', target: '队员04', command: '位置共享', content: '重点回传前方坡面情况，标记可通行带。', status: '执行中', time: '16:36:06' },
  { id: 'T003', target: 'B组', command: '集结呼叫', content: '向 2 号集结点靠拢，保持 Mesh 中继在线。', status: '已下发', time: '16:38:22' },
]

export const fences: FenceItem[] = [
  { id: 'F001', name: '湘源科考主作业区', shape: '多边形', radius: 1200, members: 7, status: '启用' },
  { id: 'F002', name: '峡谷样线缓冲区', shape: '圆形', radius: 650, members: 3, status: '草稿' },
]

export const knowledgeBase = [
  { title: '高原反应处置', tag: '急救', body: '停止上升、保暖、补氧，持续监测血氧和心率，严重时立即撤离。' },
  { title: '失温初期判断', tag: '健康', body: '体温下降、寒战、动作迟缓时，优先更换干燥衣物并补充热量。' },
  { title: '岩层滑坡征兆', tag: '地质', body: '坡体裂缝扩大、碎石滚落、地下水突然浑浊时，禁止靠近坡脚。' },
  { title: '野生动物声纹', tag: '环境', body: '连续低频吼声与近距离枝叶扰动同时出现时，队伍保持队形缓慢撤离。' },
]

export const environment = {
  location: '湖南省·湘源市',
  coordinate: '27.7000N 112.9000E',
  weather: '小毛雨',
  temperature: '24°C',
  wind: '9.1 km/h · 248°',
  rain: '0.1 mm',
  pressure: '912 hPa',
  uv: '弱',
  network: 'HTTP 轮询',
  mesh: 'Mesh 12/14',
  beidou: '北斗短报文待命',
}
