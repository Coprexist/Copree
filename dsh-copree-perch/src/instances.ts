// SPDX-License-Identifier: MIT
/**
 * 实例台账：每个实例把「我是谁、我的路由在哪」写成一份文件放在同一个目录里。
 *
 * 为什么需要它：client 面板是**包级**的（一份 bundle 服务所有实例），它不知道
 * 这台机器上装了几只栖木。让宿主先写台账、面板再读，比在浏览器侧猜 key 靠谱。
 *
 * 台账只记「怎么找到这个实例」，状态仍由各自的状态端点现取——台账里的数字可能
 * 落后一个轮次，面板不该拿它当实时值。
 */
import { mkdir, readdir, readFile, rm, writeFile } from 'node:fs/promises'
import { homedir } from 'node:os'
import { join } from 'node:path'

export interface InstanceRecord {
  key: string
  dataDir: string
  statusPath: string
  configPath: string
  landing: string
  memory: string
  sessionId: string
  agentId?: number
  endpointId?: number
  agentName?: string
  updatedAt: string
}

/** 台账目录：`~/.dsh/copree-perch-instances`，按实例 key 一文件。 */
export function registryDir(home: string = homedir()): string {
  return join(home, '.dsh', 'copree-perch-instances')
}

/** 进程启动时登记一次；失败只影响面板发现，不影响事件循环，因此由调用方决定要不要报。 */
export async function recordInstance(record: InstanceRecord): Promise<void> {
  const dir = registryDir()
  await mkdir(dir, { recursive: true })
  const file = join(dir, `${safeKey(record.key)}.json`)
  await writeFile(file, JSON.stringify(record, null, 2) + '\n', 'utf8')
}

/** 移除一条台账记录：实例从管理器里删除后，面板不应再列出它。 */
export async function removeInstanceRecord(key: string): Promise<void> {
  const file = join(registryDir(), `${safeKey(key)}.json`)
  try { await rm(file, { force: true }) } catch { /* 文件不存在或删不掉：面板刷新失败比报错更可接受 */ }
}

/** 读台账；坏文件跳过（半截写入比整个面板不可用更可接受）。 */
export async function listInstances(): Promise<InstanceRecord[]> {
  const dir = registryDir()
  let names: string[]
  try {
    names = await readdir(dir)
  } catch {
    return []
  }
  const out: InstanceRecord[] = []
  for (const name of names) {
    if (!name.endsWith('.json')) continue
    try {
      const raw = JSON.parse(await readFile(join(dir, name), 'utf8')) as InstanceRecord
      if (typeof raw.key === 'string' && typeof raw.statusPath === 'string') out.push(raw)
    } catch {
      continue
    }
  }
  return out.sort((left, right) => left.key.localeCompare(right.key))
}

/** 文件名只用安全字符：key 来自配置，理论上可以带路径分隔符。 */
function safeKey(key: string): string {
  return key.replace(/[^A-Za-z0-9._-]+/g, '-')
}
