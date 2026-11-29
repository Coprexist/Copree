/**
 * 浏览器端 zip 只读解析（deflate 解码交给 fflate）
 *
 * 为什么不整包解压：DeepSeek 官方导出包有 322MB，常见的 JS 解压库要么先把整个包
 * 读进内存（浏览器直接 OOM），要么按顺序解全部条目。这里自己解析中央目录，
 * 只切出「索引 + 用户真正选中的那一篇」的数据区：322MB 的包只碰几十 KB 索引 +
 * 最多 10MB 的正文。
 *
 * deflate 解码交给 fflate（纯 JS，8KB）：浏览器原生的 DecompressionStream 在 Safari 上
 * 长期不支持 'deflate-raw'，iPad 上实测直接不可用。把「能不能解包」押在设备能力上，
 * 等于让一部分用户根本用不了这个功能；纯 JS 实现在任何环境行为一致。
 *
 * 只覆盖官方导出包会遇到的最朴素子集：单卷、非 zip64、非加密、stored / deflate。
 * 超出这个子集一律明确报错（见 ZipError.code），不猜、不静默错——静默错的表现
 * 是「解出来一片乱码」，用户最后只会以为导入功能坏了。
 */

import { inflateSync } from 'fflate'

const EOCD_SIGNATURE = 0x06054b50
const CENTRAL_SIGNATURE = 0x02014b50
const LOCAL_SIGNATURE = 0x04034b50
const ZIP64_LOCATOR_SIGNATURE = 0x07064b50

const EOCD_MIN_BYTES = 22
/** EOCD 落在「22 字节固定头 + 最多 65535 字节注释」内，末尾 66KB 足够覆盖 */
const EOCD_SEARCH_BYTES = 66 * 1024
/** 单条目解压后的上限：导出包最大一篇正文约 10MB，128MB 是防御 zip 炸弹的宽裕上限 */
const MAX_ENTRY_BYTES = 128 * 1024 * 1024
/** 读中央目录的块大小：索引通常只有几百 KB，分块只是为了保证「不整包读」这条底线 */
const READ_CHUNK_BYTES = 64 * 1024

export type ZipErrorCode =
  | 'not_zip'      // 尾部找不到 EOCD：根本不是 zip
  | 'unsupported'  // zip64 / 分卷：明确不支持，不去猜
  | 'encrypted'    // 加密条目：需要密码，导出包不该有
  | 'corrupt'      // 结构对不上（签名、偏移越界、deflate 数据坏）
  | 'too_large'    // 解压结果超过防线
  | 'not_found'    // 找不到要读的条目

export class ZipError extends Error {
  readonly code: ZipErrorCode

  constructor(code: ZipErrorCode, message: string) {
    super(message)
    this.name = 'ZipError'
    this.code = code
  }
}

export interface ZipEntry {
  name: string
  /** 0 = 原样存储，8 = deflate；其余都算不支持 */
  method: number
  /** 通用标志位：bit0 = 加密，bit3 = data descriptor，bit11 = 文件名为 UTF-8 */
  flags: number
  /** 解压后大小 */
  size: number
  /** 压缩后大小 */
  compressedSize: number
  /** 本地文件头在 zip 中的绝对偏移 */
  localHeaderOffset: number
}

export interface ZipArchive {
  entries: ZipEntry[]
  findEntry(name: string): ZipEntry | undefined
  readBytes(entry: ZipEntry): Promise<Uint8Array>
  readText(entry: ZipEntry): Promise<string>
}

interface EndOfCentralDirectory {
  entryCount: number
  centralDirectoryOffset: number
  centralDirectorySize: number
}

/** 只切一段，绝不把整个 Blob 读进 ArrayBuffer */
async function readRange(blob: Blob, start: number, length: number): Promise<Uint8Array> {
  if (length <= 0) return new Uint8Array(0)
  const end = Math.min(blob.size, start + length)
  if (start >= end) return new Uint8Array(0)
  return new Uint8Array(await blob.slice(start, end).arrayBuffer())
}

/**
 * 顺序读一段连续区间，内部按 READ_CHUNK_BYTES 追加。
 * 中央目录里的记录长度不一（名字/extra/注释），必须允许「跨块」读一条记录，
 * 所以先攒够需要的字节交给调用方，而不是按记录边界对齐切块。
 */
class RangeReader {
  private pending = new Uint8Array(0)
  private loaded = 0

  constructor(
    private readonly blob: Blob,
    private readonly start: number,
    private readonly length: number,
  ) {}

  get remaining(): number {
    return this.pending.length + (this.length - this.loaded)
  }

  async read(size: number): Promise<Uint8Array> {
    const want = Math.min(size, this.remaining)
    while (this.pending.length < want) {
      const next = await readRange(this.blob, this.start + this.loaded, Math.min(READ_CHUNK_BYTES, this.length - this.loaded))
      // 读不到东西说明文件被截断了；交给调用方按「字节数不足」报 corrupt
      if (next.length === 0) break
      const merged = new Uint8Array(this.pending.length + next.length)
      merged.set(this.pending)
      merged.set(next, this.pending.length)
      this.pending = merged
      this.loaded += next.length
    }
    const take = Math.min(want, this.pending.length)
    const out = this.pending.slice(0, take)
    this.pending = this.pending.slice(take)
    return out
  }
}

function uint16(bytes: Uint8Array, offset: number): number {
  return bytes[offset] | (bytes[offset + 1] << 8)
}

function uint32(bytes: Uint8Array, offset: number): number {
  return (bytes[offset] | (bytes[offset + 1] << 8) | (bytes[offset + 2] << 16) | (bytes[offset + 3] << 24)) >>> 0
}

function decodeUtf8(bytes: Uint8Array): string {
  // 导出包的文件名全是 ASCII，正文是 UTF-8 JSON；BOM 去掉，免得 JSON.parse 先炸
  const text = new TextDecoder('utf-8').decode(bytes)
  return text.charCodeAt(0) === 0xfeff ? text.slice(1) : text
}

/** zip64 的扩展字段（id 0x0001）：只要出现就说明条目用了 64 位大小/偏移，明确拒绝 */
function hasZip64Extra(extra: Uint8Array): boolean {
  let pos = 0
  while (pos + 4 <= extra.length) {
    const id = uint16(extra, pos)
    const size = uint16(extra, pos + 2)
    if (id === 0x0001) return true
    pos += 4 + size
  }
  return false
}

/** 在文件末尾找 EOCD；zip 注释本身可能包含假签名，所以还要校验注释长度与剩余字节一致 */
async function readEndOfCentralDirectory(blob: Blob): Promise<EndOfCentralDirectory> {
  if (blob.size < EOCD_MIN_BYTES) throw new ZipError('not_zip', '文件太小，不是压缩包')
  const tailSize = Math.min(blob.size, EOCD_SEARCH_BYTES)
  const tail = await readRange(blob, blob.size - tailSize, tailSize)
  let found = -1
  // 兜底：从后往前第一个签名。若注释长度对不上（尾部被追加过数据），仍然尝试解析，
  // 后面 cdOffset/cdSize 的越界校验会挡住假 EOCD——比直接报「不是 zip」更不冤。
  let fallback = -1
  for (let i = tail.length - EOCD_MIN_BYTES; i >= 0; i--) {
    if (uint32(tail, i) !== EOCD_SIGNATURE) continue
    if (fallback < 0) fallback = i
    const commentLength = uint16(tail, i + 20)
    if (i + EOCD_MIN_BYTES + commentLength === tail.length) {
      found = i
      break
    }
  }
  if (found < 0) found = fallback
  if (found < 0) throw new ZipError('not_zip', '文件末尾没有 zip 目录（EOCD）')

  const diskNumber = uint16(tail, found + 4)
  const centralDirectoryDisk = uint16(tail, found + 6)
  const entriesOnDisk = uint16(tail, found + 8)
  const entryCount = uint16(tail, found + 10)
  const centralDirectorySize = uint32(tail, found + 12)
  const centralDirectoryOffset = uint32(tail, found + 16)

  // 分卷压缩：条目会散落在别的磁盘上，浏览器里没有第二块磁盘可读
  if (diskNumber !== 0 || centralDirectoryDisk !== 0 || entriesOnDisk !== entryCount) {
    throw new ZipError('unsupported', '不支持分卷压缩包')
  }
  // EOCD 的 32 位字段溢出 = 用了 zip64；还有种情况是字段没溢出但 EOCD 前有 zip64 locator
  if (
    entryCount === 0xffff || entriesOnDisk === 0xffff ||
    centralDirectorySize === 0xffffffff || centralDirectoryOffset === 0xffffffff
  ) {
    throw new ZipError('unsupported', '不支持 zip64 压缩包')
  }
  const eocdAbsolute = blob.size - tailSize + found
  if (eocdAbsolute >= 20) {
    const locator = await readRange(blob, eocdAbsolute - 20, 4)
    if (locator.length === 4 && uint32(locator, 0) === ZIP64_LOCATOR_SIGNATURE) {
      throw new ZipError('unsupported', '不支持 zip64 压缩包')
    }
  }
  if (centralDirectoryOffset + centralDirectorySize > blob.size) {
    throw new ZipError('corrupt', '中央目录越出文件范围')
  }
  return {
    entryCount,
    centralDirectoryOffset,
    centralDirectorySize,
  }
}

async function readCentralDirectory(blob: Blob, eocd: EndOfCentralDirectory): Promise<ZipEntry[]> {
  const reader = new RangeReader(blob, eocd.centralDirectoryOffset, eocd.centralDirectorySize)
  const entries: ZipEntry[] = []
  for (let i = 0; i < eocd.entryCount; i++) {
    const head = await reader.read(46)
    if (head.length < 46) throw new ZipError('corrupt', '中央目录被截断')
    if (uint32(head, 0) !== CENTRAL_SIGNATURE) throw new ZipError('corrupt', '中央目录记录签名不对')

    const flags = uint16(head, 8)
    const method = uint16(head, 10)
    const compressedSize = uint32(head, 20)
    const size = uint32(head, 24)
    const nameLength = uint16(head, 28)
    const extraLength = uint16(head, 30)
    const commentLength = uint16(head, 32)
    const localHeaderOffset = uint32(head, 42)

    // 加密条目要密码才能解，导出包不该出现；明确报「不支持」而不是解出乱码
    if (flags & 0x1) throw new ZipError('encrypted', '不支持加密的压缩包')

    const nameBytes = await reader.read(nameLength)
    const extra = await reader.read(extraLength)
    await reader.read(commentLength)

    if (
      size === 0xffffffff || compressedSize === 0xffffffff ||
      localHeaderOffset === 0xffffffff || hasZip64Extra(extra)
    ) {
      throw new ZipError('unsupported', '不支持 zip64 压缩包')
    }
    entries.push({
      name: decodeUtf8(nameBytes),
      method,
      flags,
      size,
      compressedSize,
      localHeaderOffset,
    })
  }
  return entries
}

/** 解压单个条目。只切这一条的数据区，322MB 的包其余部分一概不碰 */
async function readEntryBytes(blob: Blob, entry: ZipEntry): Promise<Uint8Array> {
  if (entry.flags & 0x1) throw new ZipError('encrypted', '不支持加密的压缩包')
  if (entry.size > MAX_ENTRY_BYTES) throw new ZipError('too_large', '条目解压后过大')

  const header = await readRange(blob, entry.localHeaderOffset, 30)
  if (header.length < 30) throw new ZipError('corrupt', '本地文件头被截断')
  if (uint32(header, 0) !== LOCAL_SIGNATURE) throw new ZipError('corrupt', '本地文件头签名不对')
  // 数据偏移必须以本地头的 name/extra 长度为准：中央目录和本地头的 extra 长度可能不同
  const nameLength = uint16(header, 26)
  const extraLength = uint16(header, 28)
  // Python 的 force_zip64 只在本地头写 zip64 扩展字段（中央目录还是 32 位值），
  // 只查中央目录会漏掉这类包——这里补一刀，命中就明确报不支持
  if (extraLength > 0) {
    const localExtra = await readRange(blob, entry.localHeaderOffset + 30 + nameLength, extraLength)
    if (hasZip64Extra(localExtra)) throw new ZipError('unsupported', '不支持 zip64 压缩包')
  }
  const dataStart = entry.localHeaderOffset + 30 + nameLength + extraLength

  if (entry.method === 0) {
    const stored = await readRange(blob, dataStart, entry.compressedSize)
    // 长度对不上说明数据区被截断，交给上层报 corrupt，而不是把半截 JSON 当正文
    if (stored.length !== entry.compressedSize) throw new ZipError('corrupt', '条目数据被截断')
    return stored
  }
  if (entry.method !== 8) {
    throw new ZipError('unsupported', `不支持的压缩方式 ${entry.method}`)
  }
  // deflate 解压走 fflate，不用 DecompressionStream（原因见文件头）
  const compressed = await readRange(blob, dataStart, entry.compressedSize)
  if (compressed.length !== entry.compressedSize) throw new ZipError('corrupt', '条目数据被截断')
  let out: Uint8Array
  try {
    out = inflateSync(compressed)
  } catch (error) {
    // 坏数据在 fflate 里抛各种 Error：统一折成 ZipError，
    // 否则调用方只能看到一句「上传失败」——其实正文还没开始上传
    throw new ZipError('corrupt', `解压失败：${(error as Error)?.message || String(error)}`)
  }
  // 解压后再验一次大小：中央目录里的声明值可以造假，zip 炸弹要的正是这一步缺失
  if (out.length > MAX_ENTRY_BYTES) throw new ZipError('too_large', '条目解压后过大')
  return out
}

/**
 * 打开 zip，只解析中央目录（条目名 / 大小 / 偏移），不读任何条目内容。
 * 调用方之后用 findEntry + readText 按需解压。
 */
export async function openZip(file: Blob): Promise<ZipArchive> {
  const eocd = await readEndOfCentralDirectory(file)
  const entries = await readCentralDirectory(file, eocd)
  const byName = new Map(entries.map((entry) => [entry.name, entry]))
  return {
    entries,
    findEntry: (name) => byName.get(name),
    readBytes: (entry) => readEntryBytes(file, entry),
    readText: async (entry) => decodeUtf8(await readEntryBytes(file, entry)),
  }
}
