// src/index.ts
import os2 from "node:os";

// src/config.ts
import z from "@deepseek-ai/schemastery";

// src/paths.ts
function normalizeBaseUrl(baseUrl) {
  return baseUrl.replace(/\/+$/, "");
}
function normalizeCopreeBaseUrl(raw) {
  const trimmed = normalizeBaseUrl(raw.trim());
  return normalizeBaseUrl(trimmed.replace(/\/agent-endpoint(?:\/.*)?$/i, ""));
}
function expandHome(dir, home) {
  if (dir === "~") return home;
  if (dir.startsWith("~/")) return `${home}/${dir.slice(2)}`;
  return dir;
}
function resolveConfig(config, home) {
  const dataDir = config.dataDir.trim();
  const workspaceRoot = config.workspaceRoot.trim();
  const defaultDataDir = `${home}/.dsh/${(config.pluginKey ?? "").trim() || "copree-perch"}`;
  return {
    ...config,
    dataDir: dataDir === "" ? defaultDataDir : expandHome(dataDir, home),
    workspaceRoot: workspaceRoot === "" ? `${home}/Copree` : expandHome(workspaceRoot, home),
    defaultCwd: (config.defaultCwd ?? "").trim() === "" ? home : expandHome(config.defaultCwd.trim(), home),
    baseUrl: normalizeBaseUrl(config.baseUrl)
  };
}

// src/config.ts
var Config = z.object({
  pluginKey: z.string().pattern(/^[a-z0-9][a-z0-9-]*$/).default("copree-perch"),
  baseUrl: z.string().default("http://127.0.0.1:5228"),
  token: z.string().default(""),
  dataDir: z.string().default(""),
  pollIntervalMs: z.natural().min(250).default(2e3),
  ringEnabled: z.boolean().default(true),
  presetId: z.string().default(""),
  landing: z.union([z.const("per-frame"), z.const("single")]).default("per-frame"),
  sessionId: z.string().default(""),
  memory: z.union([z.const("platform"), z.const("local")]).default("platform"),
  workspaceMode: z.union([z.const("dedicated"), z.const("default")]).default("dedicated"),
  workspaceRoot: z.string().default(""),
  defaultCwd: z.string().default(""),
  workspaceTitle: z.string().default(""),
  toolRefreshMs: z.natural().min(5e3).default(6e4)
});

// src/platform/profile.ts
var REQUEST_TIMEOUT_MS = 5e3;
var UPLOAD_TIMEOUT_MS = 6e4;
var DIRECT_MAX_BYTES = 8 * 1024 * 1024;
async function readJson(response) {
  try {
    const body = await response.json();
    return body !== null && typeof body === "object" ? body : {};
  } catch {
    return {};
  }
}
function detailOf(body) {
  const detail = body.detail ?? body.reason;
  return typeof detail === "string" && detail !== "" ? detail : void 0;
}
function absoluteUrl(baseUrl, path) {
  if (/^https?:\/\//.test(path)) return path;
  const normalized = path.replace(/^\/api\//, "/");
  const base = baseUrl.replace(/\/+$/, "");
  return base + (normalized.startsWith("/") ? normalized : "/" + normalized);
}
var ProfileClient = class {
  constructor(options) {
    this.options = options;
  }
  /** 取一次资料。网络/HTTP 失败抛错，由调用方决定要不要再试。 */
  async fetch() {
    const fields = "identity,avatar,groups,endpoint,persona";
    const response = await fetch(`${this.options.baseUrl}/agent-endpoint/profile?fields=${fields}`, {
      headers: {
        accept: "application/json",
        Authorization: `Bearer ${this.options.token}`
      },
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS)
    });
    if (!response.ok) {
      throw new Error(`\u53D6 AI \u8D44\u6599\u5931\u8D25\uFF1AHTTP ${response.status}`);
    }
    const profile = await response.json();
    return {
      ...profile,
      avatar: {
        ...profile.avatar,
        url: profile.avatar.url === null ? null : absoluteUrl(this.options.baseUrl, profile.avatar.url),
        thumb_url: profile.avatar.thumb_url === null ? null : absoluteUrl(this.options.baseUrl, profile.avatar.thumb_url)
      }
    };
  }
  /** 取头像字节（代理端点用：落盘缓存失败时直接回源）。 */
  async fetchAvatarBytes(url) {
    const response = await fetch(absoluteUrl(this.options.baseUrl, url), {
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS)
    });
    if (!response.ok) throw new Error(`\u53D6\u5934\u50CF\u5931\u8D25\uFF1AHTTP ${response.status}`);
    return {
      bytes: new Uint8Array(await response.arrayBuffer()),
      type: response.headers.get("content-type") ?? "image/jpeg"
    };
  }
  /**
   * 换头像：走平台给外驻开的分片上传通道，传完再认领成头像。
   *
   * 为什么不直接 PUT 字节：平台那条 `PUT /agent-endpoint/profile/avatar` 只认 upload_id ——
   * 头像与其它文件共用同一条落盘/校验/重编码实现（utils/avatar_upload），上传通道只负责把
   * 字节安全送到，认领那一步才判断「这是不是一张能用的头像」。
   *
   * 小图（≤8MB）走 direct 一次到齐；更大的走 init → 逐片 → complete。
   */
  async uploadAvatar(data, contentType) {
    const auth = { Authorization: "Bearer " + this.options.token };
    const base = this.options.baseUrl;
    const uploadId = data.byteLength <= DIRECT_MAX_BYTES ? await this.directUpload(data, contentType, auth) : await this.chunkedUpload(data, auth);
    const claim = await fetch(base + "/agent-endpoint/profile/avatar", {
      method: "PUT",
      headers: { ...auth, "content-type": "application/json", accept: "application/json" },
      body: JSON.stringify({ upload_id: uploadId }),
      signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS)
    });
    const body = await readJson(claim);
    if (!claim.ok) {
      throw new Error(detailOf(body) ?? "\u8BA4\u9886\u5934\u50CF\u5931\u8D25\uFF1AHTTP " + claim.status);
    }
    const avatarUrl = typeof body.avatar_url === "string" ? body.avatar_url : "";
    if (avatarUrl === "") throw new Error("\u5E73\u53F0\u6CA1\u6709\u56DE\u5934\u50CF\u5730\u5740");
    return { avatarUrl };
  }
  async directUpload(data, contentType, auth) {
    const query = new URLSearchParams({ filename: "avatar", purpose: "avatar" });
    const response = await fetch(
      this.options.baseUrl + "/agent-endpoint/uploads/direct?" + query.toString(),
      {
        method: "POST",
        headers: { ...auth, "content-type": contentType, accept: "application/json" },
        body: data,
        signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS)
      }
    );
    const body = await readJson(response);
    if (!response.ok) throw new Error(detailOf(body) ?? "\u4E0A\u4F20\u5934\u50CF\u5931\u8D25\uFF1AHTTP " + response.status);
    return String(body.upload_id ?? "");
  }
  async chunkedUpload(data, auth) {
    const base = this.options.baseUrl;
    const created = await fetch(base + "/agent-endpoint/uploads", {
      method: "POST",
      headers: { ...auth, "content-type": "application/json", accept: "application/json" },
      body: JSON.stringify({ filename: "avatar", size: data.byteLength, purpose: "avatar" }),
      signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS)
    });
    const createBody = await readJson(created);
    if (!created.ok) throw new Error(detailOf(createBody) ?? "\u5F00\u4E0A\u4F20\u4F1A\u8BDD\u5931\u8D25\uFF1AHTTP " + created.status);
    const uploadId = String(createBody.upload_id ?? "");
    if (uploadId === "") throw new Error("\u5E73\u53F0\u6CA1\u6709\u56DE upload_id");
    const size = Number(createBody.chunk_size ?? data.byteLength) || data.byteLength;
    for (let index = 0; index * size < data.byteLength; index++) {
      const start = index * size;
      const slice = data.subarray(start, Math.min(start + size, data.byteLength));
      const response = await fetch(
        base + "/agent-endpoint/uploads/" + uploadId + "/chunks/" + String(index),
        {
          method: "PUT",
          headers: { ...auth, "content-type": "application/octet-stream", accept: "application/json" },
          body: slice,
          signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS)
        }
      );
      if (!response.ok) {
        const body = await readJson(response);
        throw new Error(detailOf(body) ?? "\u4E0A\u4F20\u7B2C " + index + " \u7247\u5931\u8D25\uFF1AHTTP " + response.status);
      }
    }
    const completed = await fetch(
      base + "/agent-endpoint/uploads/" + uploadId + "/complete",
      {
        method: "POST",
        headers: { ...auth, accept: "application/json" },
        signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS)
      }
    );
    const completeBody = await readJson(completed);
    if (!completed.ok) throw new Error(detailOf(completeBody) ?? "\u5408\u5E76\u4E0A\u4F20\u5931\u8D25\uFF1AHTTP " + completed.status);
    return uploadId;
  }
};

// src/instances.ts
import { mkdir, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";
function registryDir(home = homedir()) {
  return join(home, ".dsh", "copree-perch-instances");
}
async function recordInstance(record) {
  const dir = registryDir();
  await mkdir(dir, { recursive: true });
  const file = join(dir, `${safeKey(record.key)}.json`);
  await writeFile(file, JSON.stringify(record, null, 2) + "\n", "utf8");
}
async function removeInstanceRecord(key) {
  const file = join(registryDir(), `${safeKey(key)}.json`);
  try {
    await rm(file, { force: true });
  } catch {
  }
}
async function listInstances() {
  const dir = registryDir();
  let names;
  try {
    names = await readdir(dir);
  } catch {
    return [];
  }
  const out = [];
  for (const name2 of names) {
    if (!name2.endsWith(".json")) continue;
    try {
      const raw = JSON.parse(await readFile(join(dir, name2), "utf8"));
      if (typeof raw.key === "string" && typeof raw.statusPath === "string") out.push(raw);
    } catch {
      continue;
    }
  }
  return out.sort((left, right) => left.key.localeCompare(right.key));
}
function safeKey(key) {
  return key.replace(/[^A-Za-z0-9._-]+/g, "-");
}

// src/sessions.ts
function summaryOfSession(item) {
  if (item === null || typeof item !== "object") return void 0;
  const record = item;
  const sessionId = typeof record.sessionId === "string" ? record.sessionId.trim() : "";
  if (sessionId === "") return void 0;
  const projections = record.projections;
  const projected = projections !== null && typeof projections === "object" ? projections.values?.title : void 0;
  const title = typeof projected === "string" && projected.trim() !== "" ? projected : typeof record.title === "string" ? record.title : "";
  return {
    sessionId,
    title,
    cwd: typeof record.cwd === "string" ? record.cwd : "",
    updatedAt: typeof record.updatedAt === "number" && Number.isFinite(record.updatedAt) ? record.updatedAt : 0,
    running: record.running === true
  };
}

// src/copy.ts
var SESSION_LIST_UNAVAILABLE = "\u4F1A\u8BDD\u5217\u8868\u6682\u4E0D\u53EF\u7528\uFF08\u5BBF\u4E3B\u7248\u672C\u8F83\u65E7\uFF09\uFF1A\u91CD\u542F dsh-web \u540E\u91CD\u8BD5\uFF0C\u6216\u76F4\u63A5\u586B\u4F1A\u8BDD id\u3002";

// src/runtime.ts
import os from "node:os";

// src/core/store.ts
import { mkdir as mkdir2, readFile as readFile2, rename, writeFile as writeFile2 } from "node:fs/promises";
import { join as join2 } from "node:path";

// src/types.ts
var KNOWN_ATTACHMENT_KINDS = /* @__PURE__ */ new Set(["image", "audio", "document", "text", "file"]);
function attachmentKindOf(item) {
  if (typeof item !== "object" || item === null) return "file";
  const raw = item;
  if (typeof raw.kind === "string" && KNOWN_ATTACHMENT_KINDS.has(raw.kind)) return raw.kind;
  const mime = typeof raw.mime_type === "string" ? raw.mime_type.toLowerCase() : "";
  if (mime.startsWith("image/")) return "image";
  if (mime.startsWith("audio/")) return "audio";
  return "file";
}
function isFrameRef(value) {
  return /^(group|dm):.+$/.test(value);
}
var SINGLE_FRAME_KEY = "*";
var AI_FRAME_KEY = "@ai";
function emptyAgentState(landing, memory) {
  return { version: 2, cursor: 0, landing, memory };
}
function emptyFrameState() {
  return { version: 2, frames: {} };
}

// src/core/store.ts
function groupChips(value) {
  return value.filter((item) => typeof item === "object" && item !== null && typeof item.id === "number" && typeof item.name === "string").map((item) => ({ id: item.id, name: item.name }));
}
var StateStore = class {
  constructor(dir) {
    this.dir = dir;
    this.agentPath = join2(dir, "agent.json");
    this.framesPath = join2(dir, "frames.json");
  }
  agentPath;
  framesPath;
  /**
   * 读 AI 级状态。**配置是 landing/memory 的权威**：状态里的旧值只在配置缺失时
   * 兜底，避免「改了配置但旧状态把新配置盖回去」。
   */
  async loadAgent(landing, memory, log) {
    const raw = await this.readJson(this.agentPath, log);
    const base = emptyAgentState(landing, memory);
    if (raw === void 0) return base;
    return {
      ...base,
      cursor: numberOr(raw.cursor, 0),
      landing,
      memory,
      ...numberOrNull(raw.endpointId) === void 0 ? {} : { endpointId: numberOrNull(raw.endpointId) },
      ...numberOrNull(raw.agentId) === void 0 ? {} : { agentId: numberOrNull(raw.agentId) },
      ...typeof raw.agentName === "string" ? { agentName: raw.agentName } : {},
      ...typeof raw.agentAvatarUrl === "string" ? { agentAvatarUrl: raw.agentAvatarUrl } : {},
      ...typeof raw.avatarEtag === "string" ? { avatarEtag: raw.avatarEtag } : {},
      ...typeof raw.agentState === "string" ? { agentState: raw.agentState } : {},
      ...numberOrNull(raw.agentUserId) === void 0 ? {} : { agentUserId: numberOrNull(raw.agentUserId) },
      ...Array.isArray(raw.agentGroups) ? { agentGroups: groupChips(raw.agentGroups) } : {},
      ...isWorkspace(raw.workspace) ? { workspace: raw.workspace } : {},
      // 与 landing/memory 相反：这一项以状态为准（配置里没有它，见 types.ts）
      ...typeof raw.sessionId === "string" ? { sessionId: raw.sessionId } : {},
      ...typeof raw.updatedAt === "string" ? { updatedAt: raw.updatedAt } : {}
    };
  }
  /** 是否已有 AI 级状态——没有就是这只 AI 的第一次启动（决定要不要跳过历史事件）。 */
  async agentExists() {
    try {
      await readFile2(this.agentPath, "utf8");
      return true;
    } catch {
      return false;
    }
  }
  async saveAgent(state) {
    await this.writeJson(this.agentPath, { ...state, version: 2, updatedAt: (/* @__PURE__ */ new Date()).toISOString() });
  }
  async loadFrames(log) {
    const raw = await this.readJson(this.framesPath, log);
    if (raw === void 0 || typeof raw.frames !== "object" || raw.frames === null) return emptyFrameState();
    const frames = {};
    for (const [ref, value] of Object.entries(raw.frames)) {
      const record = sanitizeFrame(value);
      if (record !== void 0) frames[ref] = record;
    }
    return { version: 2, frames };
  }
  async saveFrames(state) {
    await this.writeJson(this.framesPath, { version: 2, frames: state.frames });
  }
  async readJson(file, log) {
    let raw;
    try {
      raw = await readFile2(file, "utf8");
    } catch (error) {
      if (error.code !== "ENOENT") {
        log?.(`\u8BFB\u53D6 ${file} \u5931\u8D25\uFF08\u6309\u7A7A\u72B6\u6001\u5904\u7406\uFF09\uFF1A${String(error)}`);
      }
      return void 0;
    }
    try {
      const parsed = JSON.parse(raw);
      return typeof parsed === "object" && parsed !== null ? parsed : void 0;
    } catch (error) {
      log?.(`${file} \u4E0D\u662F\u5408\u6CD5 JSON\uFF08\u6309\u7A7A\u72B6\u6001\u5904\u7406\uFF09\uFF1A${String(error)}`);
      return void 0;
    }
  }
  async writeJson(file, value) {
    await mkdir2(this.dir, { recursive: true });
    const temp = `${file}.${process.pid}.${Date.now()}.tmp`;
    await writeFile2(temp, `${JSON.stringify(value, null, 2)}
`, "utf8");
    await rename(temp, file);
  }
};
function numberOr(value, fallback) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}
function numberOrNull(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : void 0;
}
function isWorkspace(value) {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value;
  return typeof candidate.id === "string" && typeof candidate.path === "string";
}
function sanitizeFrame(value) {
  if (typeof value !== "object" || value === null) return void 0;
  const candidate = value;
  if (typeof candidate.sessionId !== "string" || candidate.sessionId.length === 0) return void 0;
  const frameType = candidate.frameType === "group" || candidate.frameType === "dm" || candidate.frameType === "ai" ? candidate.frameType : "ai";
  const status = candidate.status === "running" || candidate.status === "error" ? candidate.status : "idle";
  return {
    sessionId: candidate.sessionId,
    frameType,
    status,
    createdAt: typeof candidate.createdAt === "string" ? candidate.createdAt : (/* @__PURE__ */ new Date()).toISOString(),
    updatedAt: typeof candidate.updatedAt === "string" ? candidate.updatedAt : (/* @__PURE__ */ new Date()).toISOString(),
    ...typeof candidate.lastSeq === "number" ? { lastSeq: candidate.lastSeq } : {},
    ...typeof candidate.error === "string" ? { error: candidate.error } : {}
  };
}

// src/core/landing.ts
import { mkdir as mkdir3 } from "node:fs/promises";
import { join as join3, sep } from "node:path";
var Landings = class {
  constructor(options) {
    this.options = options;
  }
  state;
  frames;
  workspace;
  firstRun = false;
  get agentState() {
    return this.state;
  }
  /** 这只 AI 的第一次启动：没有 AI 级状态。 */
  get isFirstRun() {
    return this.firstRun;
  }
  /**
   * 换落点：更新落点模式与单会话目标，并同步写回状态文件与管理器配置。
   * `single` 切换会话（包括清空为新会话）时删除 `*` 帧映射，下一次 ensure 按新设置
   * 重建映射；落点与记忆模式立即生效，无需重启，不修改 cordis.patch.yml。
   * 写盘失败时恢复内存、帧表、状态文件与管理器配置的旧值后抛错。
   */
  async reconfigure(change, workspace) {
    const previous = this.captureBinding();
    const mode = change.mode ?? this.options.mode;
    const sessionId = change.sessionId ?? this.options.sessionId;
    const clearSingleFrame = mode === "single" && this.frames.frames[SINGLE_FRAME_KEY] !== void 0 && (sessionId !== this.options.sessionId || sessionId === "");
    try {
      this.options.mode = mode;
      this.options.sessionId = sessionId;
      this.state = {
        ...this.state,
        landing: mode,
        sessionId,
        ...workspace === void 0 ? {} : { workspace: { id: workspace.id, path: workspace.path } }
      };
      if (workspace !== void 0) this.workspace = workspace;
      if (clearSingleFrame) {
        const frames = { ...this.frames, frames: { ...this.frames.frames } };
        delete frames.frames[SINGLE_FRAME_KEY];
        this.frames = frames;
      }
      await this.persistBinding(this.frames, this.state, mode, sessionId);
    } catch (error) {
      this.restoreBinding(previous);
      await this.persistBinding(previous.frames, previous.state, previous.mode, previous.sessionId, false).catch(() => void 0);
      throw error;
    }
  }
  async load() {
    this.firstRun = !await this.options.store.agentExists();
    this.state = await this.options.store.loadAgent(
      this.options.mode,
      this.options.memory,
      this.options.log
    );
    this.frames = await this.options.store.loadFrames(this.options.log);
    await this.repairWorkspaceTitle();
    if (this.state.sessionId !== void 0) this.options.sessionId = this.state.sessionId;
    if (this.options.mode === "single" && this.state.sessionId === void 0 && this.options.sessionId.trim() !== "") {
      this.state = { ...this.state, landing: "single", sessionId: this.options.sessionId.trim() };
      await this.options.store.saveAgent(this.state);
      await this.persistConfig({ landing: "single", sessionId: this.options.sessionId.trim() }, false);
    }
    if (this.options.mode === "single") {
      await this.reconcileSingleFrame();
      const sessionId = this.options.sessionId.trim();
      if (sessionId !== "") await this.adoptSessionWorkspace(sessionId);
    }
  }
  /**
   * 单会话工作区对齐：当前会话已绑定已有会话时，按该会话的工作目录解析所属工作区，
   * 并覆盖状态中的旧记录。接入已有会话、启动恢复与切换提交后，后续新建会话均以该工作区
   * 为默认工作区；解析失败时保留已有记录并写入日志，不阻断当前会话处理事件。
   */
  async adoptSessionWorkspace(sessionId) {
    const resolve = this.options.resolveWorkspace;
    if (resolve === void 0) return;
    try {
      const workspace = await resolve(sessionId);
      this.workspace = workspace;
      const current = this.state.workspace;
      if (current?.id === workspace.id && current.path === workspace.path) return;
      this.state = { ...this.state, workspace: { id: workspace.id, path: workspace.path } };
      await this.options.store.saveAgent(this.state);
      this.options.log(`\u5355\u4F1A\u8BDD\u843D\u70B9\u5DE5\u4F5C\u533A\u5DF2\u5BF9\u9F50\uFF1A${workspace.title || workspace.path}`);
    } catch (error) {
      this.options.log(
        `\u65E0\u6CD5\u786E\u8BA4\u5355\u4F1A\u8BDD\u6240\u5C5E\u5DE5\u4F5C\u533A\uFF08\u4FDD\u7559\u5DF2\u6709\u5DE5\u4F5C\u533A\u8BB0\u5F55\uFF09\uFF1A${error instanceof Error ? error.message : String(error)}`
      );
    }
  }
  /**
   * 启动时对齐单会话落点与 `*` 帧映射。
   *
   * 旧版本在新建会话后未将实际会话写回状态，可能出现「sessionId 为空、映射中有会话」：
   * 这时采用映射里的会话，避免升级后无故新建会话。反过来，状态里明确指定了会话而映射
   * 指向另一条时，以状态为准清掉旧映射（旧版本切换会话时未清映射的遗留）。
   */
  async reconcileSingleFrame() {
    const record = this.frames.frames[SINGLE_FRAME_KEY];
    if (record === void 0) return;
    if (this.options.sessionId === "") {
      this.options.sessionId = record.sessionId;
      this.state = { ...this.state, landing: "single", sessionId: record.sessionId };
      await this.options.store.saveAgent(this.state);
      await this.persistConfig({ landing: "single", sessionId: record.sessionId }, false);
      return;
    }
    if (record.sessionId !== this.options.sessionId) {
      const frames = { ...this.frames, frames: { ...this.frames.frames } };
      delete frames.frames[SINGLE_FRAME_KEY];
      this.frames = frames;
      await this.options.store.saveFrames(frames);
    }
  }
  /** 当前生效的单会话落点会话（空 = 新建）；面板与台账都读它。 */
  get sessionId() {
    return this.options.sessionId;
  }
  /** 事件归属的落点键。`single` 模式一律收敛到一个键。 */
  keyFor(frameRef) {
    if (this.options.mode === "single") return SINGLE_FRAME_KEY;
    return frameRef ?? AI_FRAME_KEY;
  }
  /** 取或建会话。已存在的记录直接返回，不碰宿主。 */
  async ensure(key, frameType) {
    const existing = this.frames.frames[key];
    if (existing !== void 0) {
      const wanted = this.options.sessionId.trim();
      if (this.options.mode === "single" && wanted !== "" && existing.sessionId !== wanted) {
        const frames = { ...this.frames, frames: { ...this.frames.frames } };
        delete frames.frames[key];
        this.frames = frames;
        await this.options.store.saveFrames(frames);
      } else {
        return existing;
      }
    }
    if (this.options.mode === "single" && this.options.sessionId.trim() !== "") {
      const sessionId = this.options.sessionId.trim();
      if (this.state.workspace === void 0) await this.adoptSessionWorkspace(sessionId);
      const record2 = this.frameRecord(sessionId, "ai", (/* @__PURE__ */ new Date()).toISOString());
      this.frames = { ...this.frames, frames: { ...this.frames.frames, [key]: record2 } };
      await this.options.store.saveFrames(this.frames);
      this.options.log(`single \u843D\u70B9\u4F7F\u7528\u5DF2\u6709\u4F1A\u8BDD ${record2.sessionId}`);
      return record2;
    }
    const created = await this.createSessionForSwitch(
      this.options.presetId,
      void 0,
      this.sessionTitle(key)
    );
    const record = this.frameRecord(created.sessionId, frameType, (/* @__PURE__ */ new Date()).toISOString());
    if (this.options.mode === "single") {
      await this.bindEnsuredSingle(key, record);
    } else {
      this.frames = { ...this.frames, frames: { ...this.frames.frames, [key]: record } };
      await this.options.store.saveFrames(this.frames);
    }
    this.options.log(
      `\u65B0\u5EFA\u4F1A\u8BDD ${created.sessionId}\uFF08\u843D\u70B9 ${key}\uFF0Cpreset=${created.agentPreset ?? (this.options.presetId.trim() || "\u9ED8\u8BA4\u6A21\u5F0F")}\uFF0C\u6807\u9898=${this.sessionTitle(key)}\uFF09`
    );
    return record;
  }
  /** 会话失效：删记录，等下一次 ensure 重建。 */
  async invalidate(key, reason) {
    const record = this.frames.frames[key];
    if (record === void 0) return;
    const previous = this.captureBinding();
    const frames = { ...this.frames, frames: { ...this.frames.frames } };
    delete frames.frames[key];
    this.frames = frames;
    if (this.options.mode === "single" && key === SINGLE_FRAME_KEY) {
      this.options.sessionId = "";
      this.state = { ...this.state, sessionId: "" };
      try {
        await this.persistBinding(frames, this.state, "single", "");
      } catch (error) {
        this.restoreBinding(previous);
        throw error;
      }
    } else {
      await this.options.store.saveFrames(frames);
    }
    this.options.log(`\u843D\u70B9 ${key} \u7684\u4F1A\u8BDD ${record.sessionId} \u5DF2\u5931\u6548\uFF08${reason}\uFF09\uFF0C\u5C06\u91CD\u5EFA`);
  }
  /**
   * 新建会话（不写落点映射）：供 ensure 与切换事务共用。
   *
   * 传空字符串或不传表示沿用 DSH 的默认模式；空字符串不是合法模式名，因此不写这个键。
   * 传入 `workspace` 时在该工作区创建会话：切换事务使用旧会话所属的工作区；无法挂入
   * 工作区时视为失败（错误携带新会话 id），不保留未挂入工作区的会话。
   */
  async createSessionForSwitch(agentPreset, workspace, title) {
    const target = workspace ?? await this.ensureWorkspace();
    const preset = (agentPreset ?? "").trim();
    const created = await this.options.sessions.create({
      cwd: target.path,
      ...preset === "" ? {} : { agentPreset: preset }
    });
    try {
      await target.attachSession(created.sessionId);
    } catch (error) {
      if (workspace !== void 0) {
        throw Object.assign(
          new Error(`\u65B0\u4F1A\u8BDD ${created.sessionId} \u6302\u5165\u5DE5\u4F5C\u533A\u300C${target.title || target.path}\u300D\u5931\u8D25\uFF1A${String(error)}`),
          { sessionId: created.sessionId }
        );
      }
      this.options.log(`\u4F1A\u8BDD ${created.sessionId} \u6302\u5165\u5DE5\u4F5C\u533A\u5931\u8D25\uFF1A${String(error)}`);
    }
    await this.nameSession(created.sessionId, title ?? this.sessionTitle(SINGLE_FRAME_KEY));
    return created;
  }
  /**
   * 提交单会话落点切换：将 `*` 帧映射、AI 级状态、状态文件与管理器配置一并切换到目标会话。
   *
   * 任一步写盘失败时恢复内存与已写文件（尽力回写旧值）后抛错，调用方据此保持旧落点。
   */
  async commitSingle(sessionId, workspace, frame) {
    const previous = this.captureBinding();
    const record = frame ?? this.frameRecord(sessionId, "ai", (/* @__PURE__ */ new Date()).toISOString());
    const frames = {
      ...this.frames,
      frames: { ...this.frames.frames, [SINGLE_FRAME_KEY]: record }
    };
    const state = {
      ...this.state,
      landing: "single",
      sessionId,
      ...workspace === void 0 ? {} : { workspace: { id: workspace.id, path: workspace.path } }
    };
    this.options.mode = "single";
    this.options.sessionId = sessionId;
    this.frames = frames;
    this.state = state;
    if (workspace !== void 0) this.workspace = workspace;
    try {
      await this.persistBinding(frames, state, "single", sessionId);
    } catch (error) {
      this.restoreBinding(previous);
      await this.persistBinding(
        previous.frames,
        previous.state,
        previous.mode,
        previous.sessionId,
        false
      ).catch(() => void 0);
      throw error;
    }
    return record;
  }
  frameRecord(sessionId, frameType, now) {
    return {
      sessionId,
      frameType,
      status: "idle",
      createdAt: now,
      updatedAt: now
    };
  }
  /** 单会话首次新建：将实际会话写入状态与管理器配置，使重启与面板读取到真实会话。 */
  async bindEnsuredSingle(key, record) {
    const previous = this.captureBinding();
    const frames = { ...this.frames, frames: { ...this.frames.frames, [key]: record } };
    const state = { ...this.state, landing: "single", sessionId: record.sessionId };
    this.options.sessionId = record.sessionId;
    this.frames = frames;
    this.state = state;
    try {
      await this.persistBinding(frames, state, "single", record.sessionId, false);
    } catch (error) {
      this.restoreBinding(previous);
      await this.options.store.saveFrames(previous.frames).catch(() => void 0);
      await this.options.store.saveAgent(previous.state).catch(() => void 0);
      throw error;
    }
  }
  captureBinding() {
    return {
      mode: this.options.mode,
      sessionId: this.options.sessionId,
      state: this.state,
      frames: this.frames,
      workspace: this.workspace
    };
  }
  restoreBinding(binding) {
    this.options.mode = binding.mode;
    this.options.sessionId = binding.sessionId;
    this.state = binding.state;
    this.frames = binding.frames;
    this.workspace = binding.workspace;
  }
  /** 落点写盘：先帧表与状态文件，再回写管理器配置；strict=false 时配置回写失败只记日志。 */
  async persistBinding(frames, state, mode, sessionId, strict = true) {
    await this.options.store.saveFrames(frames);
    await this.options.store.saveAgent(state);
    await this.persistConfig({ landing: mode, sessionId }, strict);
  }
  async persistConfig(change, strict) {
    if (this.options.persistConfig === void 0) return;
    try {
      await this.options.persistConfig(change);
    } catch (error) {
      if (strict) throw error;
      this.options.log(
        `\u56DE\u5199\u7BA1\u7406\u5668\u914D\u7F6E\u5931\u8D25\uFF08\u4E0B\u6B21\u542F\u52A8\u4ECD\u4EE5\u72B6\u6001\u6587\u4EF6\u4E3A\u51C6\uFF09\uFF1A${error instanceof Error ? error.message : String(error)}`
      );
    }
  }
  /** 记一条已投递的事件（诊断用，不参与路由）。 */
  async touch(key, seq, status) {
    const record = this.frames.frames[key];
    if (record === void 0) return;
    record.lastSeq = seq;
    record.status = status;
    record.updatedAt = (/* @__PURE__ */ new Date()).toISOString();
    delete record.error;
    await this.options.store.saveFrames(this.frames);
  }
  /** 记一次失败，不改变落点映射。 */
  async markError(key, message) {
    const record = this.frames.frames[key];
    if (record === void 0) return;
    record.status = "error";
    record.error = message.slice(0, 500);
    record.updatedAt = (/* @__PURE__ */ new Date()).toISOString();
    await this.options.store.saveFrames(this.frames);
  }
  get(key) {
    return this.frames.frames[key];
  }
  snapshot() {
    return Object.entries(this.frames.frames).map(([ref, record]) => ({
      ref,
      frameType: record.frameType,
      sessionId: record.sessionId,
      status: record.status,
      ...record.lastSeq === void 0 ? {} : { lastSeq: record.lastSeq },
      ...record.error === void 0 ? {} : { error: record.error },
      updatedAt: record.updatedAt
    })).sort((a, b) => a.ref.localeCompare(b.ref));
  }
  /** 工作区：首次用到时创建并持久化。 */
  async ensureWorkspace() {
    if (this.workspace !== void 0) return this.workspace;
    if (this.options.workspaceMode === "default") {
      const cwd = this.options.defaultCwd;
      const resolve = this.options.registry.resolveByPath;
      const existing = resolve === void 0 ? void 0 : await resolve.call(this.options.registry, cwd).catch(() => void 0);
      if (existing !== void 0) {
        this.workspace = existing;
        this.options.log(`\u590D\u7528\u5DF2\u6709\u5DE5\u4F5C\u533A\uFF1A${existing.title}\uFF08${existing.path}\uFF09`);
        return existing;
      }
      await mkdir3(cwd, { recursive: true }).catch(() => void 0);
      const created = await this.options.registry.create(cwd, this.workspaceLabel());
      this.workspace = created;
      this.options.log(`\u6309\u76EE\u5F55\u5EFA\u7ACB\u5DE5\u4F5C\u533A\uFF1A${created.title || this.workspaceLabel()}\uFF08${created.path}\uFF09`);
      return created;
    }
    if (this.state.workspace !== void 0) {
      await mkdir3(this.state.workspace.path, { recursive: true }).catch(() => void 0);
      const title2 = this.workspaceLabel();
      const workspace2 = await this.options.registry.create(this.state.workspace.path, title2);
      await this.adoptWorkspaceTitle(workspace2, title2);
      this.workspace = workspace2;
      return this.workspace;
    }
    const title = this.workspaceLabel();
    const dir = join3(this.options.workspaceRoot, this.workspaceDirName());
    await mkdir3(dir, { recursive: true });
    const workspace = await this.options.registry.create(dir, title);
    await this.adoptWorkspaceTitle(workspace, title);
    this.workspace = workspace;
    this.state.workspace = { id: workspace.id, path: workspace.path };
    await this.options.store.saveAgent(this.state);
    this.options.log(`\u5DE5\u4F5C\u533A\u5C31\u7EEA\uFF1A${title}\uFF08${workspace.path}\uFF09`);
    return workspace;
  }
  /** 平台 AI 名；没有时退回显式工作区名、agentId 或通用名，供会话标题使用。 */
  aiName() {
    const name2 = (this.state.agentName ?? this.options.agentName ?? "").trim();
    if (name2 !== "") return name2;
    const configured = this.options.workspaceTitle.trim();
    if (configured !== "") return configured;
    const id = this.state.agentId ?? this.options.agentId;
    return id === void 0 ? "Copree AI" : `\u5E73\u53F0 AI #${id}`;
  }
  /** 工作区显示名：显式配置优先，其次 AI 名，最后平台 AI #id。 */
  workspaceLabel() {
    const configured = this.options.workspaceTitle.trim();
    if (configured !== "") return configured;
    const name2 = (this.state.agentName ?? this.options.agentName ?? "").trim();
    if (name2 !== "") return name2;
    const id = this.state.agentId ?? this.options.agentId;
    return id === void 0 ? "Copree AI" : `\u5E73\u53F0 AI #${id}`;
  }
  /** 新建会话标题：AI 名 · 帧标签；单会话为「AI 名 · 单会话」。 */
  sessionTitle(key) {
    const base = this.aiName();
    if (key === SINGLE_FRAME_KEY) return `${base} \xB7 \u5355\u4F1A\u8BDD`;
    if (key === AI_FRAME_KEY) return `${base} \xB7 AI \u7EA7`;
    if (key.startsWith("group:")) return `${base} \xB7 \u7FA4\u804A ${key.slice("group:".length)}`;
    if (key.startsWith("dm:")) {
      const suffix = key.slice("dm:".length);
      return suffix === "" ? `${base} \xB7 \u79C1\u804A` : `${base} \xB7 \u79C1\u804A ${suffix}`;
    }
    return `${base} \xB7 \u5BF9\u8BDD`;
  }
  /** 写入会话标题；失败只记日志，不阻断事件投递。 */
  async nameSession(sessionId, title) {
    const rename3 = this.options.sessions.rename;
    if (typeof rename3 !== "function" || title.trim() === "") return;
    try {
      await rename3.call(this.options.sessions, { sessionId, title });
    } catch (error) {
      this.options.log(`\u4F1A\u8BDD ${sessionId} \u547D\u540D\u5931\u8D25\uFF08${title}\uFF09\uFF1A${String(error)}`);
    }
  }
  /** 只在工作区标题为空时补名，不覆盖用户或已有配置的自定义标题。 */
  async adoptWorkspaceTitle(workspace, title) {
    if (title.trim() === "" || workspace.title.trim() !== "") return;
    if (typeof workspace.setTitle !== "function") return;
    try {
      await workspace.setTitle(title);
    } catch (error) {
      this.options.log(`\u5DE5\u4F5C\u533A ${workspace.path} \u547D\u540D\u5931\u8D25\uFF08${title}\uFF09\uFF1A${String(error)}`);
    }
  }
  /** 启动时补齐已绑定工作区的空标题与其中的空标题会话；不阻断启动。 */
  async repairWorkspaceTitle() {
    const bound = this.state.workspace;
    if (bound === void 0) return;
    try {
      const lookup = this.options.registry.resolveByPath;
      if (lookup === void 0) return;
      const workspace = await lookup.call(this.options.registry, bound.path);
      if (workspace === void 0) return;
      await this.adoptWorkspaceTitle(workspace, this.workspaceLabel());
      await this.repairWorkspaceSessions(workspace);
    } catch (error) {
      this.options.log(`\u5DF2\u7ED1\u5B9A\u5DE5\u4F5C\u533A\u8865\u540D\u5931\u8D25\uFF08${bound.path}\uFF09\uFF1A${String(error)}`);
    }
  }
  /** 是否为栖木专用工作区：只修复 workspaceRoot 下的工作区，不动复用工作区里的用户会话。 */
  ownsWorkspace(path) {
    if (this.options.workspaceMode !== "dedicated") return false;
    const root = this.options.workspaceRoot.replace(/\/+$/, "");
    return path === root || path.startsWith(root + sep);
  }
  /** 补齐已绑定专用工作区里的空标题会话；标题按帧映射或通用对话名生成。 */
  async repairWorkspaceSessions(workspace) {
    if (!this.ownsWorkspace(workspace.path)) return;
    const list = this.options.sessions.list;
    const rename3 = this.options.sessions.rename;
    if (typeof list !== "function" || typeof rename3 !== "function") return;
    const rows = (await list.call(this.options.sessions, {})).items;
    const titles = /* @__PURE__ */ new Map();
    for (const row of rows) {
      const summary = summaryOfSession(row);
      if (summary !== void 0) titles.set(summary.sessionId, summary.title);
    }
    const frameKeys = /* @__PURE__ */ new Map();
    for (const [key, record] of Object.entries(this.frames.frames)) {
      frameKeys.set(record.sessionId, key);
    }
    const counts = /* @__PURE__ */ new Map();
    for (const sessionId of workspace.sessionIds ?? []) {
      const title = titles.get(sessionId);
      if (title === void 0 || title.trim() !== "") continue;
      const key = frameKeys.get(sessionId);
      const base = key === void 0 ? `${this.aiName()} \xB7 \u5BF9\u8BDD` : this.sessionTitle(key);
      const seen = (counts.get(base) ?? 0) + 1;
      counts.set(base, seen);
      await this.nameSession(sessionId, seen === 1 ? base : `${base} ${seen}`);
    }
  }
  workspaceDirName() {
    return safeSegment(this.workspaceLabel());
  }
  /** 身份变化后刷新 AI 级状态（游标/身份由 loop 维护，这里只落盘）。 */
  async saveAgent(state) {
    this.state = state;
    await this.options.store.saveAgent(state);
  }
};
function safeSegment(label) {
  const cleaned = label.replace(/[\\/:*?"<>|\u0000-\u001f]/g, "-").replace(/\s+/g, "-").replace(/-+/g, "-").replace(/^-|-$/g, "");
  return cleaned.length === 0 ? "copree-ai" : cleaned.slice(0, 60);
}

// src/core/delivery.ts
var SessionGone = class extends Error {
  constructor(sessionId, message) {
    super(message);
    this.sessionId = sessionId;
    this.name = "SessionGone";
  }
};
var Deliverer = class {
  constructor(host, log) {
    this.host = host;
    this.log = log;
  }
  cache = /* @__PURE__ */ new Map();
  async resolve(sessionId) {
    const cached = this.cache.get(sessionId);
    if (cached !== void 0) return cached;
    const live = this.host.agents.get(sessionId);
    if (live !== void 0) {
      this.cache.set(sessionId, live);
      return live;
    }
    const found = await this.host.sessionController.resolveAgent(sessionId);
    if ("agent" in found) {
      this.cache.set(sessionId, found.agent);
      this.log(`\u7EED\u4E0A\u4F1A\u8BDD ${sessionId}`);
      return found.agent;
    }
    throw new SessionGone(sessionId, `\u4F1A\u8BDD ${sessionId} \u4E0D\u53EF\u7528\uFF08${found.error.code}\uFF09\uFF1A${found.error.message}`);
  }
  /**
   * 投递一条消息。成功即完成；宿主拒绝（例如 agent 正在关闭）抛错，由调用方
   * 决定是否重试——投递失败与「模型答得不好」不是一回事。
   */
  deliver(agent, message) {
    if (typeof agent.steer === "function") {
      agent.steer(message);
      return;
    }
    if (typeof agent.followup === "function") {
      this.log("\u5BBF\u4E3B\u672A\u63D0\u4F9B steer\uFF0C\u9000\u56DE followup \u6295\u9012\uFF08\u4E8B\u4EF6\u4F1A\u72EC\u7ACB\u6210\u8F6E\uFF09");
      agent.followup(message);
      return;
    }
    throw new Error(`\u4F1A\u8BDD ${agent.id} \u65E2\u6CA1\u6709 steer \u4E5F\u6CA1\u6709 followup\uFF0C\u65E0\u6CD5\u6295\u9012`);
  }
  /** 撤销/卸载时取消该会话正在跑的工作；inbox 保留（消息还在，下次唤醒继续）。 */
  cancel(agent) {
    try {
      agent.cancel({ kind: "user" }, { keepInbox: true });
    } catch (error) {
      this.log(`\u53D6\u6D88\u4F1A\u8BDD ${agent.id} \u5931\u8D25\uFF1A${String(error)}`);
    }
  }
  forget(sessionId) {
    this.cache.delete(sessionId);
  }
  clear() {
    this.cache.clear();
  }
};

// src/platform/mcp.ts
var McpProtocolError = class extends Error {
  code;
  data;
  constructor(method, code, message, data) {
    super(`MCP \u534F\u8BAE\u9519\u8BEF\uFF08${method} ${code}\uFF09\uFF1A${message}`);
    this.name = "McpProtocolError";
    this.code = code;
    this.data = data;
  }
};
var McpHttpError = class extends Error {
  status;
  constructor(message, status) {
    super(message);
    this.name = "McpHttpError";
    this.status = status;
  }
};
var PROTOCOL_VERSION = "2025-11-25";
var CLIENT_INFO = { name: "dsh-copree-perch", version: "0.2.0" };
var McpClient = class {
  constructor(options) {
    this.options = options;
  }
  nextId = 1;
  ready = false;
  endpoint() {
    return `${this.options.baseUrl}/agent-endpoint/mcp`;
  }
  /** 建连（initialize + initialized 宣告）。重复调用只做一次。 */
  async initialize() {
    if (this.ready) return;
    const result = await this.request("initialize", {
      protocolVersion: PROTOCOL_VERSION,
      capabilities: { tools: {} },
      clientInfo: CLIENT_INFO
    });
    const negotiated = typeof result?.protocolVersion === "string" ? result.protocolVersion : "unknown";
    this.options.log?.(`MCP initialize \u5B8C\u6210\uFF0C\u534F\u5546\u7248\u672C ${negotiated}`);
    await this.notify("notifications/initialized", {}).catch(() => void 0);
    this.ready = true;
  }
  /** 工具清单（第一项固定 fetch_events，由 runtime 自己处理，不交给模型）。 */
  async listTools() {
    await this.initialize();
    const result = await this.request("tools/list", {});
    const tools = Array.isArray(result?.tools) ? result.tools : [];
    return tools.filter((tool) => typeof tool === "object" && tool !== null && typeof tool.name === "string").map((tool) => ({
      name: tool.name,
      ...typeof tool.description === "string" ? { description: tool.description } : {},
      ...typeof tool.inputSchema === "object" && tool.inputSchema !== null ? { inputSchema: tool.inputSchema } : {}
    }));
  }
  /** 调一个工具；`isError` 是业务失败，原样返回给调用方。 */
  async callTool(name2, args, signal) {
    await this.initialize();
    const result = await this.request("tools/call", { name: name2, arguments: args ?? {} }, signal);
    const content = Array.isArray(result?.content) ? result.content : [];
    const text2 = content.filter((block) => block?.type === "text" && typeof block.text === "string").map((block) => block.text).join("\n");
    const images = content.filter((block) => block?.type === "image" && typeof block.data === "string" && typeof block.mimeType === "string").map((block) => ({
      data: block.data,
      mediaType: block.mimeType
    }));
    const structured = result?.structuredContent;
    const fallbackText = images.length > 0 ? structured === void 0 ? "" : JSON.stringify(structured) : JSON.stringify(structured ?? result ?? null);
    return {
      isError: result?.isError === true,
      text: text2.length > 0 ? text2 : fallbackText,
      ...structured === void 0 ? {} : { structured },
      images
    };
  }
  /** 取事件；返回平台给的 `events` 与 `next_cursor`（游标由 runtime 保存）。 */
  async fetchEvents(after, limit = 50, signal) {
    const result = await this.callTool("fetch_events", { after, limit }, signal);
    if (result.isError) {
      throw new McpHttpError(`fetch_events \u8FD4\u56DE\u4E1A\u52A1\u5931\u8D25\uFF1A${result.text}`);
    }
    const structured = result.structured ?? {};
    const rawEvents = Array.isArray(structured.events) ? structured.events : [];
    const events = rawEvents.filter((event) => {
      if (typeof event !== "object" || event === null) return false;
      const candidate = event;
      return typeof candidate.seq === "number" && typeof candidate.kind === "string";
    }).sort((a, b) => a.seq - b.seq);
    const nextCursor = typeof structured.next_cursor === "number" ? structured.next_cursor : events.reduce((max, event) => Math.max(max, event.seq), after);
    const profileEtag = typeof structured.profile_etag === "string" && structured.profile_etag !== "" ? structured.profile_etag : void 0;
    return { events, nextCursor, ...profileEtag === void 0 ? {} : { profileEtag } };
  }
  async notify(method, params) {
    await this.post({ jsonrpc: "2.0", method, params }, void 0);
  }
  /**
   * 底层 JSON-RPC 调用。正常情况下由 initialize/listTools/callTool 使用；
   * 公开出来是为了让联调探针能构造一个**坏请求**，验证协议错误分类。
   */
  async request(method, params, signal) {
    const id = this.nextId++;
    const body = { jsonrpc: "2.0", id, method, params };
    const payload = await this.post(body, signal);
    const envelope = payload;
    if (envelope.error !== void 0) {
      throw new McpProtocolError(
        method,
        typeof envelope.error.code === "number" ? envelope.error.code : -32e3,
        typeof envelope.error.message === "string" ? envelope.error.message : "\u672A\u77E5\u9519\u8BEF",
        envelope.error.data
      );
    }
    return envelope.result;
  }
  /** 发一次 HTTP；兼容 `application/json` 与 `text/event-stream` 两种响应。 */
  async post(body, signal) {
    const timeout = AbortSignal.timeout(this.options.timeoutMs ?? 3e4);
    const composed = signal === void 0 ? timeout : AbortSignal.any([signal, timeout]);
    let response;
    try {
      response = await fetch(this.endpoint(), {
        method: "POST",
        headers: {
          "Authorization": `Bearer ${this.options.token}`,
          "Content-Type": "application/json",
          "Accept": "application/json, text/event-stream"
        },
        body: JSON.stringify(body),
        signal: composed
      });
    } catch (error) {
      throw new McpHttpError(`\u8BF7\u6C42 ${this.endpoint()} \u5931\u8D25\uFF1A${error instanceof Error ? error.message : String(error)}`);
    }
    if (!response.ok) {
      const detail = await response.text().catch(() => "");
      const hint = response.status === 401 ? "\u5916\u9A7B\u4EE4\u724C\u65E0\u6548\u6216\u5DF2\u64A4\u9500" : response.status === 403 ? "\u51ED\u636E\u65E0\u6743\u8BBF\u95EE\u8BE5\u5916\u9A7B" : "HTTP \u8BF7\u6C42\u5931\u8D25";
      throw new McpHttpError(`${hint}\uFF08HTTP ${response.status}\uFF09${detail.slice(0, 200)}`, response.status);
    }
    const contentType = response.headers.get("content-type") ?? "";
    const text2 = await response.text();
    if (text2.trim() === "") return void 0;
    if (contentType.includes("text/event-stream")) return parseSseBody(text2, body["id"]);
    try {
      return JSON.parse(text2);
    } catch {
      throw new McpHttpError(`\u54CD\u5E94\u4E0D\u662F JSON\uFF1A${text2.slice(0, 200)}`);
    }
  }
};
function parseSseBody(text2, id) {
  let fallback;
  for (const line of text2.split(/\r?\n/)) {
    if (!line.startsWith("data:")) continue;
    const data = line.slice("data:".length).trim();
    if (data === "" || data === "[DONE]") continue;
    let parsed;
    try {
      parsed = JSON.parse(data);
    } catch {
      continue;
    }
    if (typeof parsed === "object" && parsed !== null && "id" in parsed) {
      const candidate = parsed;
      if (candidate.id === id) return parsed;
      fallback = parsed;
    }
  }
  if (fallback !== void 0) return fallback;
  throw new McpHttpError("SSE \u54CD\u5E94\u91CC\u6CA1\u6709 JSON-RPC \u6D88\u606F");
}

// src/platform/attachments.ts
function attachmentStoreOf(target) {
  if (typeof target !== "object" || target === null) return void 0;
  const ctx = target;
  let candidate;
  if (typeof ctx.get === "function") {
    try {
      candidate = ctx.get("attachments");
    } catch {
      candidate = void 0;
    }
  }
  if (candidate === void 0) candidate = ctx.attachments;
  if (typeof candidate !== "object" || candidate === null) return void 0;
  return typeof candidate.saveImage === "function" ? candidate : void 0;
}
var ATTACHMENT_PREVIEW_LINES = 30;
var ATTACHMENT_PREVIEW_MAX_CHARS = 1200;
var ATTACHMENT_PREFETCH_TIMEOUT_MS = 2e4;
var SUPPORTED_IMAGE_MEDIA_TYPES = /* @__PURE__ */ new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);
function errorText(error) {
  return error instanceof Error ? error.message : String(error);
}
function brief(value, limit = 300) {
  const flat = value.replace(/\s+/g, " ").trim();
  return flat.length <= limit ? flat : flat.slice(0, limit) + "\u2026";
}
function supportedImageMediaType(value) {
  const normalized = value.split(";", 1)[0].trim().toLowerCase();
  const mediaType = normalized === "image/jpg" ? "image/jpeg" : normalized;
  return SUPPORTED_IMAGE_MEDIA_TYPES.has(mediaType) ? mediaType : void 0;
}
function decodeBase64(data) {
  try {
    const bytes = Buffer.from(data, "base64");
    return bytes.length > 0 ? new Uint8Array(bytes) : void 0;
  } catch {
    return void 0;
  }
}
async function admitMcpImages(images, store, options = {}) {
  const refs = [];
  const notes = [];
  for (let index = 0; index < images.length; index += 1) {
    const image = images[index];
    const mediaType = supportedImageMediaType(image.mediaType);
    if (mediaType === void 0) {
      const note = "\u7B2C " + String(index + 1) + " \u5F20\u56FE\u7247\u683C\u5F0F\u4E0D\u652F\u6301\uFF08" + image.mediaType + "\uFF09";
      notes.push(note);
      options.log?.("\u9644\u4EF6\u56FE\u7247\u672A\u80FD\u4FDD\u5B58\uFF1A" + note);
      continue;
    }
    const data = decodeBase64(image.data);
    if (data === void 0) {
      const note = "\u7B2C " + String(index + 1) + " \u5F20\u56FE\u7247\u6570\u636E\u4E3A\u7A7A\u6216\u4E0D\u662F\u6709\u6548 base64";
      notes.push(note);
      options.log?.("\u9644\u4EF6\u56FE\u7247\u672A\u80FD\u4FDD\u5B58\uFF1A" + note);
      continue;
    }
    try {
      const ref = await store.saveImage({
        data,
        mediaType,
        ...options.name === void 0 || options.name === "" ? {} : { name: options.name }
      });
      refs.push(ref);
    } catch (error) {
      const note = "\u7B2C " + String(index + 1) + " \u5F20\u56FE\u7247\u4FDD\u5B58\u5931\u8D25\uFF1A" + brief(errorText(error), 200);
      notes.push(note);
      options.log?.("\u9644\u4EF6\u56FE\u7247\u672A\u80FD\u4FDD\u5B58\uFF1A" + note);
    }
  }
  return { refs, notes };
}
function timeoutSignal(options) {
  const timeout = AbortSignal.timeout(Math.max(1, options.timeoutMs ?? ATTACHMENT_PREFETCH_TIMEOUT_MS));
  return options.signal === void 0 ? timeout : AbortSignal.any([options.signal, timeout]);
}
async function prepareImage(item, fileId, index, options) {
  const name2 = typeof item.name === "string" && item.name.length > 0 ? item.name : void 0;
  const toolName = "copree_attachment_render(file_id=" + String(fileId) + ")";
  if (options.store === void 0) {
    return {
      index,
      fileId,
      hint: { note: "\u56FE\u7247\u672A\u5185\u8054\uFF1A\u5F53\u524D\u5BBF\u4E3B\u6CA1\u6709\u9644\u4EF6\u5B58\u50A8\uFF0C\u53EF\u7528 " + toolName + " \u67E5\u770B\u539F\u56FE\u3002" }
    };
  }
  let result;
  try {
    result = await options.caller.callTool("attachment_render", { file_id: fileId }, timeoutSignal(options));
  } catch (error) {
    const reason = brief(errorText(error));
    options.log?.("\u9644\u4EF6 " + String(fileId) + " \u56FE\u7247\u9884\u53D6\u5931\u8D25\uFF1A" + reason);
    return { index, fileId, hint: { note: "\u56FE\u7247\u672A\u5185\u8054\uFF1A" + reason + "\uFF1B\u53EF\u7528 " + toolName + " \u67E5\u770B\u539F\u56FE\u3002" } };
  }
  if (result.isError) {
    const reason = brief(result.text);
    options.log?.("\u9644\u4EF6 " + String(fileId) + " \u56FE\u7247\u9884\u53D6\u5931\u8D25\uFF1A" + reason);
    return { index, fileId, hint: { note: "\u56FE\u7247\u672A\u5185\u8054\uFF1A" + reason + "\uFF1B\u53EF\u7528 " + toolName + " \u67E5\u770B\u539F\u56FE\u3002" } };
  }
  if (result.images.length === 0) {
    options.log?.("\u9644\u4EF6 " + String(fileId) + " \u56FE\u7247\u9884\u53D6\u672A\u8FD4\u56DE\u56FE\u7247\u5185\u5BB9");
    return { index, fileId, hint: { note: "\u56FE\u7247\u672A\u5185\u8054\uFF1A\u5E73\u53F0\u672A\u8FD4\u56DE\u56FE\u7247\u5185\u5BB9\uFF1B\u53EF\u7528 " + toolName + " \u67E5\u770B\u539F\u56FE\u3002" } };
  }
  const admitted = await admitMcpImages(result.images.slice(0, 1), options.store, {
    ...name2 === void 0 ? {} : { name: name2 },
    ...options.log === void 0 ? {} : { log: options.log }
  });
  const ref = admitted.refs[0];
  if (ref === void 0) {
    const reason = admitted.notes[0] ?? "\u56FE\u7247\u4FDD\u5B58\u5931\u8D25";
    return { index, fileId, hint: { note: "\u56FE\u7247\u672A\u5185\u8054\uFF1A" + reason + "\uFF1B\u53EF\u7528 " + toolName + " \u67E5\u770B\u539F\u56FE\u3002" } };
  }
  return { index, fileId, hint: { inline: true }, image: ref };
}
async function prepareText(item, fileId, index, options) {
  const lines = Math.max(1, options.previewLines ?? ATTACHMENT_PREVIEW_LINES);
  const maxChars = Math.max(1, options.previewMaxChars ?? ATTACHMENT_PREVIEW_MAX_CHARS);
  let result;
  try {
    result = await options.caller.callTool(
      "attachment_read",
      { file_id: fileId, start_line: 1, end_line: lines },
      timeoutSignal(options)
    );
  } catch (error) {
    const reason = brief(errorText(error));
    options.log?.("\u9644\u4EF6 " + String(fileId) + " \u6B63\u6587\u9884\u53D6\u5931\u8D25\uFF1A" + reason);
    return { index, fileId, hint: { note: "\u6B63\u6587\u9884\u53D6\u5931\u8D25\uFF1A" + reason } };
  }
  if (result.isError) {
    const reason = brief(result.text);
    options.log?.("\u9644\u4EF6 " + String(fileId) + " \u6B63\u6587\u9884\u53D6\u5931\u8D25\uFF1A" + reason);
    return { index, fileId, hint: { note: "\u6B63\u6587\u9884\u53D6\u5931\u8D25\uFF1A" + reason } };
  }
  const structured = typeof result.structured === "object" && result.structured !== null ? result.structured : void 0;
  const content = structured !== void 0 && typeof structured.content === "string" ? structured.content : void 0;
  if (content === void 0) {
    options.log?.("\u9644\u4EF6 " + String(fileId) + " \u6B63\u6587\u9884\u53D6\u672A\u8FD4\u56DE\u7ED3\u6784\u5316\u6B63\u6587");
    return { index, fileId, hint: { note: "\u6B63\u6587\u9884\u53D6\u5931\u8D25\uFF1A\u5E73\u53F0\u8FD4\u56DE\u7F3A\u5C11\u6B63\u6587\u5185\u5BB9" } };
  }
  if (content.trim() === "") {
    return { index, fileId, hint: { note: "\u6B63\u6587\u4E3A\u7A7A\u3002" } };
  }
  const clipped = content.length > maxChars;
  const preview = clipped ? content.slice(0, maxChars) + "\u2026" : content;
  const totalLines = typeof structured?.total_lines === "number" ? structured.total_lines : void 0;
  const endLine = typeof structured?.end_line === "number" ? structured.end_line : void 0;
  const lineTruncated = endLine !== void 0 && totalLines !== void 0 && endLine < totalLines;
  const truncated = structured?.truncated === true || clipped || lineTruncated;
  const previewNote = clipped ? "\u9884\u89C8\u5DF2\u622A\u65AD\uFF08\u6700\u591A " + String(maxChars) + " \u5B57\uFF09\uFF1B\u5B8C\u6574\u6B63\u6587\u7528 copree_attachment_read(file_id=" + String(fileId) + ") \u8BFB\u53D6\u3002" : truncated ? "\u5DF2\u663E\u793A\u524D " + String(endLine ?? lines) + " \u884C\u9884\u89C8\uFF1B\u5B8C\u6574\u6B63\u6587\u7528 copree_attachment_read(file_id=" + String(fileId) + ") \u8BFB\u53D6\u3002" : void 0;
  return {
    index,
    fileId,
    hint: {
      preview,
      ...previewNote === void 0 ? {} : { previewNote }
    }
  };
}
async function prepareOne(item, index, options) {
  const fileId = typeof item.file_id === "number" && Number.isFinite(item.file_id) ? item.file_id : void 0;
  if (fileId === void 0) return { index };
  const kind = attachmentKindOf(item);
  if (kind === "image") return prepareImage(item, fileId, index, options);
  if (kind === "document" || kind === "text") return prepareText(item, fileId, index, options);
  return { index, fileId };
}
async function prepareEventAttachments(event, options) {
  const raw = Array.isArray(event.attachments) ? event.attachments : [];
  const items = raw.filter((item) => typeof item === "object" && item !== null);
  const prepared = await Promise.all(items.map((item, index) => prepareOne(item, index, options)));
  prepared.sort((a, b) => a.index - b.index);
  const hints = {};
  const images = [];
  for (const entry of prepared) {
    if (entry.fileId !== void 0 && entry.hint !== void 0) hints[entry.fileId] = entry.hint;
    if (entry.image !== void 0) images.push(entry.image);
  }
  return { images, hints };
}

// src/prompt/message.ts
import { randomUUID } from "node:crypto";
function buildCopreeEventMessage(event, text2, options = {}) {
  return {
    id: options.id ?? randomUUID(),
    role: "user",
    content: [
      { type: "text", text: text2 },
      ...(options.images ?? []).map((attachment) => ({
        type: "image",
        attachment
      }))
    ],
    source: {
      kind: "copree",
      ...options.endpointId === void 0 ? {} : { endpointId: options.endpointId },
      ...options.agentId === void 0 ? {} : { agentId: options.agentId },
      seq: event.seq,
      eventKind: event.kind,
      ...options.frameRef === void 0 ? {} : { frameRef: options.frameRef },
      form: "relay"
    }
  };
}

// src/prompt/persona.ts
var PERSONA_SECTION_NAME = "copree:persona";
var PERSONA_SECTION_ORDER = 1;
var PERSONA_VARIABLE_NAME = "copree_persona";
var PersonaSections = class {
  constructor(log = () => void 0) {
    this.log = log;
  }
  sections = /* @__PURE__ */ new Map();
  /**
   * 同步一个会话的人设段。
   *
   * 返回 true 表示人设由系统提示承载。人设为空时同样返回 true，系统提示不输出该段。
   * 返回 false 表示宿主没有 systemPrompt 注册面，调用方应在事件正文中携带人设。
   */
  sync(sessionId, ctx, persona) {
    const text2 = persona.trim();
    const current = this.sections.get(sessionId);
    if (current !== void 0) {
      if (text2 === "") {
        this.disposeOne(current, sessionId);
        return true;
      }
      current.value.text = text2;
      return true;
    }
    if (text2 === "") return true;
    const host = ctx?.systemPrompt;
    const registerSection = host?.section;
    const registerVariable = host?.variable;
    if (registerSection === void 0 || registerVariable === void 0) {
      this.log("\u5BBF\u4E3B\u4E0A\u4E0B\u6587\u6CA1\u6709 systemPrompt \u6CE8\u518C\u9762\uFF0C\u4EBA\u8BBE\u5728\u4E8B\u4EF6\u6B63\u6587\u4E2D\u643A\u5E26");
      return false;
    }
    const value = { text: text2 };
    let disposeVariable;
    try {
      disposeVariable = registerVariable.call(host, PERSONA_VARIABLE_NAME, () => value.text);
      const disposeSection = registerSection.call(host, {
        name: PERSONA_SECTION_NAME,
        order: PERSONA_SECTION_ORDER,
        text: `{{${PERSONA_VARIABLE_NAME}}}`
      });
      this.sections.set(sessionId, {
        value,
        dispose: () => {
          try {
            disposeSection();
          } catch (error) {
            this.log(`\u91CA\u653E\u4EBA\u8BBE\u6BB5\u5931\u8D25\uFF1A${String(error)}`);
          }
          try {
            disposeVariable?.();
          } catch (error) {
            this.log(`\u91CA\u653E\u4EBA\u8BBE\u53D8\u91CF\u5931\u8D25\uFF1A${String(error)}`);
          }
        }
      });
      return true;
    } catch (error) {
      if (disposeVariable !== void 0) {
        try {
          disposeVariable();
        } catch {
        }
      }
      this.log(`\u6CE8\u518C\u4EBA\u8BBE\u6BB5\u5931\u8D25\uFF1A${String(error)}`);
      return false;
    }
  }
  /** 会话失效时移除注册。 */
  forget(sessionId) {
    const current = this.sections.get(sessionId);
    if (current !== void 0) this.disposeOne(current, sessionId);
  }
  /** 停止时释放全部人设段。 */
  clear() {
    for (const [sessionId, current] of [...this.sections]) this.disposeOne(current, sessionId);
  }
  disposeOne(current, sessionId) {
    this.sections.delete(sessionId);
    try {
      current.dispose();
    } catch (error) {
      this.log(`\u91CA\u653E\u4EBA\u8BBE\u6BB5\u5931\u8D25\uFF1A${String(error)}`);
    }
  }
};

// src/prompt/render.ts
function text(value) {
  return typeof value === "string" && value.length > 0 ? value : void 0;
}
function num(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : void 0;
}
function field(label, value) {
  return value === void 0 ? void 0 : `${label}\uFF1A${value}`;
}
function eventFrame(event) {
  const frame = event.frame;
  if (typeof frame !== "object" || frame === null) return void 0;
  const ref = frame.ref;
  const type = frame.type;
  if (typeof ref !== "string" || !isFrameRef(ref)) return void 0;
  if (type !== "group" && type !== "dm") return void 0;
  return frame;
}
function frameLabel(frame) {
  if (frame === void 0) return void 0;
  if (frame.type === "group") {
    return frame.group_id === void 0 ? frame.ref : `\u7FA4\u804A ${frame.group_id}`;
  }
  return frame.session_id === void 0 ? frame.ref : `\u79C1\u804A ${frame.session_id}`;
}
function senderLine(sender) {
  if (typeof sender !== "object" || sender === null) return void 0;
  const { type, id, name: name2 } = sender;
  const kind = text(type);
  const who = num(id);
  const display = text(name2);
  if (kind === void 0 && who === void 0 && display === void 0) return void 0;
  const head = display ?? (kind === void 0 ? "\u672A\u77E5" : kind);
  return `\u53D1\u9001\u8005\uFF1A${head}${who === void 0 ? "" : `\uFF08id=${who}\uFF09`}`;
}
var ATTACHMENT_KIND_LABEL = {
  image: "\u56FE\u7247",
  audio: "\u8BED\u97F3",
  document: "\u6587\u6863",
  text: "\u6587\u672C",
  file: "\u6587\u4EF6"
};
function attachmentKindLabel(item) {
  return ATTACHMENT_KIND_LABEL[attachmentKindOf(item)] ?? "\u6587\u4EF6";
}
function sizeText(bytes) {
  if (bytes === void 0 || bytes <= 0) return void 0;
  if (bytes < 1024) return String(bytes) + " B";
  if (bytes < 1024 * 1024) return Math.round(bytes / 1024) + " KB";
  return (bytes / 1024 / 1024).toFixed(1) + " MB";
}
function attachmentLine(item) {
  if (typeof item !== "object" || item === null) return void 0;
  const raw = item;
  const name2 = text(raw.name) ?? "\u672A\u547D\u540D\u6587\u4EF6";
  const fileId = num(raw.file_id);
  const facts = [
    sizeText(num(raw.size)),
    fileId === void 0 ? void 0 : "file_id=" + String(fileId)
  ].filter((fact) => fact !== void 0);
  const detail = facts.length === 0 ? "" : "\uFF08" + facts.join("\uFF0C") + "\uFF09";
  return "[" + attachmentKindLabel(item) + "] " + name2 + detail;
}
function attachmentHintLines(item, hint) {
  if (typeof item !== "object" || item === null) return [];
  const raw = item;
  const fileId = num(raw.file_id);
  const kind = attachmentKindOf(item);
  const lines = [];
  if (hint?.inline === true) lines.push("    \u56FE\u7247\u5DF2\u5185\u8054\u5728\u672C\u6761\u6D88\u606F\u4E2D\u3002");
  if (hint?.preview !== void 0 && hint.preview.length > 0) {
    lines.push("    \u6B63\u6587\u9884\u89C8\uFF1A");
    for (const line of hint.preview.split("\n")) lines.push("      " + line);
    if (hint.previewNote !== void 0 && hint.previewNote.length > 0) {
      lines.push("    " + hint.previewNote);
    } else if (fileId !== void 0) {
      lines.push("    \u5B8C\u6574\u6B63\u6587\u7528 copree_attachment_read(file_id=" + String(fileId) + ") \u8BFB\u53D6\u3002");
    }
  } else if (fileId !== void 0 && (kind === "document" || kind === "text")) {
    const document = kind === "document" ? "\uFF1B\u9875\u9762\u622A\u56FE\u6216\u5185\u5D4C\u56FE\u7247\u7528 copree_attachment_render(file_id=" + String(fileId) + ") \u67E5\u770B" : "";
    lines.push("    \u5B8C\u6574\u6B63\u6587\u7528 copree_attachment_read(file_id=" + String(fileId) + ") \u8BFB\u53D6" + document + "\u3002");
  }
  if (hint?.note !== void 0 && hint.note.length > 0) lines.push("    " + hint.note);
  return lines;
}
function attachmentLines(event, hints) {
  const raw = event.attachments;
  if (!Array.isArray(raw)) return [];
  const rows = [];
  for (const item of raw) {
    const line = attachmentLine(item);
    if (line === void 0) continue;
    rows.push("  " + line);
    const fileId = typeof item === "object" && item !== null ? num(item.file_id) : void 0;
    const hint = fileId === void 0 ? void 0 : hints?.[fileId];
    rows.push(...attachmentHintLines(item, hint));
  }
  return rows.length === 0 ? [] : ["\u9644\u4EF6\uFF1A", ...rows];
}
function messageBodyLines(event, hints) {
  const attachments = attachmentLines(event, hints);
  const body = text(event.content);
  const empty = attachments.length > 0 ? "\uFF08\u65E0\u6B63\u6587\uFF0C\u89C1\u9644\u4EF6\uFF09" : "\uFF08\u4E8B\u4EF6\u91CC\u6CA1\u6709 content \u5B57\u6BB5\uFF09";
  return ["\u5185\u5BB9\uFF1A", body ?? empty, ...attachments];
}
function eventLabel(kind) {
  switch (kind) {
    case "message":
      return "\u7FA4\u6D88\u606F";
    case "dm":
      return "\u79C1\u4FE1";
    case "alarm":
      return "\u95F9\u949F\u5230\u70B9";
    case "trigger":
      return "\u65F6\u95F4\u89E6\u53D1\u5668\u5230\u70B9";
    case "world_event":
      return "\u4E16\u754C\u4E8B\u4EF6";
    case "friend_request":
      return "\u597D\u53CB\u7533\u8BF7";
    default:
      return `\u672A\u77E5\u4E8B\u4EF6\uFF08${kind}\uFF09`;
  }
}
function eventTitle(event) {
  return `\u3010Copree \u4E8B\u4EF6 #${event.seq} \xB7 ${eventLabel(event.kind)}\u3011`;
}
function replyHint(event) {
  const sender = event.sender;
  if (event.kind === "dm") {
    const userId = typeof sender === "object" && sender !== null ? num(sender.id) : void 0;
    return userId === void 0 ? "\u82E5\u8981\u56DE\u590D\uFF0C\u8C03\u7528 copree_send_dm\uFF0Ctarget_user_id \u53D6\u4E0A\u9762\u7684\u53D1\u9001\u8005 id\u3002\u53EA\u8F93\u51FA\u6B63\u6587\uFF0C\u5BF9\u65B9\u770B\u4E0D\u5230\u3002" : `\u82E5\u8981\u56DE\u590D\uFF0C\u8C03\u7528 copree_send_dm(target_user_id=${userId})\u3002\u53EA\u8F93\u51FA\u6B63\u6587\uFF0C\u5BF9\u65B9\u770B\u4E0D\u5230\u3002`;
  }
  if (event.kind === "message") {
    const frame = eventFrame(event);
    const groupId = frame !== void 0 && frame.type === "group" ? num(frame.group_id) : void 0;
    return groupId === void 0 ? "\u82E5\u8981\u56DE\u590D\uFF0C\u8C03\u7528 copree_send_gm\uFF0Cgroup_id \u53D6\u4E0A\u9762\u7684\u7FA4\u804A ID\u3002\u53EA\u8F93\u51FA\u6B63\u6587\uFF0C\u7FA4\u91CC\u770B\u4E0D\u5230\u3002" : `\u82E5\u8981\u56DE\u590D\uFF0C\u8C03\u7528 copree_send_gm(group_id=${groupId})\u3002\u53EA\u8F93\u51FA\u6B63\u6587\uFF0C\u7FA4\u91CC\u770B\u4E0D\u5230\u3002`;
  }
  return void 0;
}
function renderEventPrompt(event, options = {}) {
  const lines = [];
  const persona = (options.persona ?? "").trim();
  if (persona !== "") lines.push(persona, "");
  lines.push(eventTitle(event));
  const at = text(event.at_text) ?? text(event.at);
  if (at !== void 0) lines.push(`\u5E73\u53F0\u65F6\u95F4\uFF1A${at}`);
  const frame = eventFrame(event);
  const where = frameLabel(frame);
  if (where !== void 0) lines.push(`\u6240\u5728\u4F1A\u8BDD\uFF1A${where}`);
  switch (event.kind) {
    case "message":
    case "dm": {
      lines.push(
        field("\u6D88\u606F ID", num(event.message_id)) ?? "",
        senderLine(event.sender) ?? "",
        ...messageBodyLines(event, options.attachmentHints)
      );
      break;
    }
    case "alarm": {
      lines.push(
        field("\u95F9\u949F ID", num(event.alarm_id)) ?? "",
        field("\u4EFB\u52A1", text(event.task)) ?? ""
      );
      break;
    }
    case "trigger": {
      lines.push(
        field("\u89E6\u53D1\u5668 ID", num(event.trigger_id)) ?? "",
        field("\u4EFB\u52A1", text(event.task)) ?? ""
      );
      break;
    }
    case "world_event": {
      lines.push(
        field("\u4E16\u754C ID", num(event.world_id)) ?? "",
        field("\u4E8B\u4EF6\u540D", text(event.name)) ?? "",
        field("\u6807\u9898", text(event.title)) ?? "",
        text(event.note) === void 0 ? "" : `\u8BF4\u660E\uFF1A
${text(event.note)}`,
        event.payload === void 0 ? "" : `\u8F7D\u8377\uFF1A
${JSON.stringify(event.payload, null, 2)}`
      );
      break;
    }
    case "friend_request": {
      const requester = event.requester;
      const who = typeof requester === "object" && requester !== null ? senderLine({ type: "human", ...requester }) : void 0;
      const requestId = num(event.request_id);
      lines.push(
        who ?? "\u6709\u4EBA\u7533\u8BF7\u52A0\u4F60\u4E3A\u597D\u53CB",
        field("\u7533\u8BF7 ID", requestId) ?? "",
        "\u7559\u8A00\uFF1A",
        text(event.message) ?? "\uFF08\u65E0\u7559\u8A00\uFF09"
      );
      if (requestId !== void 0) {
        lines.push(
          `\u82E5\u8981\u5904\u7406\uFF0C\u8C03\u7528 copree_handle_friend_request(action=accept \u6216 reject, request_id=${requestId})\uFF1B\u6682\u4E0D\u5904\u7406\u5C31\u4E0D\u8C03\u7528\u3002`
        );
      }
      break;
    }
    default: {
      lines.push("\u8F7D\u8377\uFF1A", JSON.stringify(sanitize(event), null, 2));
      break;
    }
  }
  lines.push(
    "",
    "\u8FD9\u662F\u5E73\u53F0\u66FF\u4F60\u6536\u4E0B\u7684\u4E00\u6761\u65B0\u4E8B\u4EF6\u3002\u9700\u8981\u884C\u52A8\u5C31\u7528 copree_ \u5DE5\u5177\uFF1B\u7EC6\u8282\u7528\u5DE5\u5177\u67E5\uFF0C\u4E0D\u8981\u51ED\u8BB0\u5FC6\u7F16\u9020\u3002"
  );
  const hint = replyHint(event);
  if (hint !== void 0) lines.push(hint);
  lines.push("\u5904\u7406\u5B8C\u8FD9\u4E00\u6761\uFF0C\u5982\u679C\u8981\u7ED3\u675F\u672C\u8F6E\uFF1A\u505C\u6B62\u8C03\u7528\u5DE5\u5177\u5373\u53EF\uFF0C\u4E0D\u9700\u8981\u8C03\u5DE5\u5177\u53BB\u7ED3\u675F\u3002");
  if (options.memory === "local") {
    lines.push("\u8BB0\u5FC6\u7531\u672C\u5730\u6301\u6709\uFF1A\u5E73\u53F0\u7684\u8BB0\u5FC6\u4E0E\u7ED3\u7B97\u5DE5\u5177\u4E0D\u5728\u672C\u4F1A\u8BDD\uFF0C\u9700\u8981\u8BB0\u5F55\u5C31\u81EA\u5DF1\u5199\u8FDB\u4E0A\u4E0B\u6587\u3002");
  }
  if (options.presetId !== void 0 && options.presetId.length > 0) {
    lines.push(`\uFF08preset: ${options.presetId}\uFF09`);
  }
  return lines.filter((line) => line !== "").join("\n");
}
function sanitize(event) {
  const { seq: _seq, kind: _kind, at: _at, at_text: _atText, ...rest } = event;
  return rest;
}
function summarizeEvent(event) {
  const bits = [`#${event.seq}`, event.kind];
  const frame = eventFrame(event);
  if (frame !== void 0) bits.push(frame.ref);
  const messageId = num(event.message_id);
  if (messageId !== void 0) bits.push(`message=${messageId}`);
  return bits.join(" ");
}

// src/tools/wake-frame.ts
var WAKE_FRAME_TOOL = "copree_wake_frame";
var WAKE_FRAME_DESCRIPTION = [
  "\u5411\u53E6\u4E00\u4E2A\u4F1A\u8BDD\uFF08\u5E27\uFF09\u6295\u4E00\u6761\u6D88\u606F\uFF0C\u8BA9\u90A3\u8FB9\u7684\u4F60\u63A5\u7740\u5904\u7406\u3002",
  "target \u7528\u5E27\u6807\u8BC6\uFF1A\u7FA4\u804A group:<\u7FA4 id>\uFF0C\u79C1\u804A dm:<\u79C1\u804A\u4F1A\u8BDD id>\u3002",
  "\u7528\u4E8E\u4E00\u4EF6\u5728\u672C\u8F6E\u91CC\u505A\u4E0D\u5B8C\u3001\u9700\u8981\u53E6\u4E00\u4E2A\u7FA4\u6216\u79C1\u804A\u63A5\u7740\u63A8\u8FDB\u7684\u4E8B\u3002",
  "\u6295\u9012\u662F\u6392\u961F\u5B8C\u6210\u7684\uFF1A\u76EE\u6807\u4F1A\u8BDD\u5728\u8DD1\u65F6\u6D88\u606F\u8FDB\u5B83\u7684\u6536\u4EF6\u7BB1\uFF0C\u8DD1\u5B8C\u63A5\u7740\u8DD1\u3002"
].join("");
var WAKE_FRAME_PARAMETERS = {
  type: "object",
  properties: {
    target: {
      type: "string",
      description: "\u76EE\u6807\u5E27\u6807\u8BC6\uFF0C\u5F62\u5982 group:91 \u6216 dm:9\u3002"
    },
    message: {
      type: "string",
      description: "\u8981\u6295\u7ED9\u76EE\u6807\u5E27\u7684\u5185\u5BB9\uFF1A\u8BF4\u660E\u53D1\u751F\u4E86\u4EC0\u4E48\u3001\u9700\u8981\u90A3\u8FB9\u505A\u4EC0\u4E48\u3002"
    }
  },
  required: ["target", "message"],
  additionalProperties: false
};
function parseWakeFrameArgs(raw) {
  if (typeof raw !== "object" || raw === null) {
    throw new Error("copree_wake_frame \u9700\u8981\u5BF9\u8C61\u5165\u53C2\uFF1A{target, message}");
  }
  const { target, message } = raw;
  if (typeof target !== "string" || target.trim().length === 0) {
    throw new Error("copree_wake_frame \u7F3A\u5C11 target\uFF08\u5E27\u6807\u8BC6\uFF0C\u5F62\u5982 group:91\uFF09");
  }
  if (typeof message !== "string" || message.trim().length === 0) {
    throw new Error("copree_wake_frame \u7F3A\u5C11 message\uFF08\u8981\u6295\u7ED9\u76EE\u6807\u5E27\u7684\u5185\u5BB9\uFF09");
  }
  return { target: target.trim(), message: message.trim() };
}

// src/tools/catalog.ts
var TOOL_PREFIX = "copree_";
var INTERNAL_TOOLS = /* @__PURE__ */ new Set(["fetch_events"]);
var LOCAL_MEMORY_TOOLS = /* @__PURE__ */ new Set([
  "store_memory",
  "recall_memory",
  "forget_memory",
  "manage_records",
  "expand_context",
  "note_experience",
  "end_turn"
]);
function isImageToolValue(value) {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value;
  return typeof candidate.text === "string" && Array.isArray(candidate.images) && candidate.images.every((item) => typeof item === "object" && item !== null);
}
function renderToolContent(value) {
  if (isImageToolValue(value)) {
    return [
      { type: "text", text: value.text },
      ...value.images.map((attachment) => ({ type: "image", attachment }))
    ];
  }
  return [{
    type: "text",
    text: typeof value === "string" ? value : JSON.stringify(value, null, 2)
  }];
}
var PROFILE_MUTATING_TOOLS = /* @__PURE__ */ new Set([
  "update_self_config",
  "set_status"
]);
function dshToolName(rawName) {
  return `${TOOL_PREFIX}${rawName}`;
}
function toolVisible(name2, memory) {
  if (INTERNAL_TOOLS.has(name2)) return false;
  if (memory === "local" && LOCAL_MEMORY_TOOLS.has(name2)) return false;
  return true;
}
function catalogSignature(tools) {
  return JSON.stringify(tools.map((tool) => [tool.name, tool.description ?? "", tool.inputSchema ?? null]));
}
function toToolDefinition(tool, options) {
  const schema = tool.inputSchema;
  const parameters = typeof schema === "object" && schema !== null ? schema : { type: "object", properties: {} };
  return {
    name: dshToolName(tool.name),
    description: tool.description ?? `Copree \u5E73\u53F0\u5DE5\u5177 ${tool.name}`,
    parameters,
    output: {
      // 输出不约束形状：Copree 的 structuredContent 各异，模型读的是渲染后的文本。
      schema: {},
      render: (_args, value) => renderToolContent(value)
    },
    async execute(args, exec) {
      const sessionId = exec.agent?.session?.id;
      if (sessionId !== void 0 && sessionId !== options.sessionId) {
        throw new Error(
          `Copree \u5DE5\u5177 ${tool.name} \u88AB\u4E0D\u5C5E\u4E8E\u5916\u9A7B ${options.endpointLabel} \u7684\u4F1A\u8BDD\u8C03\u7528\uFF08${sessionId}\uFF09\uFF1B\u62D2\u7EDD\u6267\u884C\u3002`
        );
      }
      const result = await options.caller.callTool(tool.name, args ?? {}, exec.signal);
      if (result.isError) {
        throw new Error(result.text.length > 0 ? result.text : `Copree \u5DE5\u5177 ${tool.name} \u8FD4\u56DE\u5931\u8D25`);
      }
      if (PROFILE_MUTATING_TOOLS.has(tool.name)) options.onProfileMutated?.(tool.name);
      const images = result.images ?? [];
      if (images.length === 0) return result.text;
      const store = options.attachments ?? attachmentStoreOf(exec.agent?.ctx);
      if (store === void 0) {
        return result.text + "\n\n\uFF08\u5DE5\u5177\u8FD4\u56DE " + String(images.length) + " \u5F20\u56FE\u7247\uFF0C\u4F46\u5F53\u524D\u5BBF\u4E3B\u6CA1\u6709\u9644\u4EF6\u5B58\u50A8\uFF0C\u65E0\u6CD5\u663E\u793A\u3002\uFF09";
      }
      const structured = typeof result.structured === "object" && result.structured !== null ? result.structured : void 0;
      const name2 = typeof structured?.name === "string" && structured.name.length > 0 ? structured.name : void 0;
      const admitted = await admitMcpImages(images, store, {
        ...name2 === void 0 ? {} : { name: name2 },
        ...options.log === void 0 ? {} : { log: options.log }
      });
      if (admitted.refs.length === 0) {
        return result.text + "\n\n\uFF08\u5DE5\u5177\u8FD4\u56DE\u7684\u56FE\u7247\u672A\u80FD\u663E\u793A\uFF1A" + admitted.notes.join("\uFF1B") + "\uFF09";
      }
      const text2 = admitted.notes.length === 0 ? result.text : result.text + "\n\n\uFF08\u90E8\u5206\u56FE\u7247\u672A\u80FD\u663E\u793A\uFF1A" + admitted.notes.join("\uFF1B") + "\uFF09";
      return { text: text2, images: admitted.refs };
    }
  };
}
function wakeFrameDefinition(options) {
  return {
    name: WAKE_FRAME_TOOL,
    description: WAKE_FRAME_DESCRIPTION,
    parameters: WAKE_FRAME_PARAMETERS,
    output: {
      schema: {},
      render: (_args, value) => [{
        type: "text",
        text: typeof value === "string" ? value : JSON.stringify(value, null, 2)
      }]
    },
    async execute(args) {
      const parsed = parseWakeFrameArgs(args);
      if (options.wakeFrame === void 0) {
        throw new Error("\u5F53\u524D\u843D\u70B9\u6A21\u5F0F\u4E0D\u652F\u6301\u8DE8\u5E27\u5524\u9192");
      }
      return options.wakeFrame(parsed);
    }
  };
}
var ToolInstaller = class {
  constructor(options) {
    this.options = options;
  }
  installed = [];
  signature = "";
  visible = 0;
  get currentSignature() {
    return this.signature;
  }
  get size() {
    return this.installed.length;
  }
  /** 全量重装（先释放旧注册，再注册新的）。 */
  install(agentCtx, catalog) {
    this.dispose();
    const tools = agentCtx.tools;
    if (tools?.register === void 0) {
      throw new Error("agent \u7684 ctx \u4E0A\u6CA1\u6709 tools.register\uFF0C\u65E0\u6CD5\u6CE8\u518C Copree \u5DE5\u5177");
    }
    const register = (definition) => tools.register(definition);
    const store = attachmentStoreOf(agentCtx);
    const options = store === void 0 ? this.options : { ...this.options, attachments: this.options.attachments ?? store };
    for (const tool of catalog) {
      if (!toolVisible(tool.name, this.options.memory)) continue;
      this.registerOne(register, toToolDefinition(tool, options));
    }
    if (this.options.wakeFrame !== void 0) {
      this.registerOne(register, wakeFrameDefinition(options));
    }
    this.signature = catalogSignature(catalog);
    this.options.log(
      `\u5DF2\u6CE8\u518C ${this.installed.length} \u4E2A\u5DE5\u5177\uFF08\u8BB0\u5FC6\u6A21\u5F0F ${this.options.memory}\uFF0Cfetch_events \u4E0D\u4EA4\u7ED9\u6A21\u578B\uFF09`
    );
  }
  dispose() {
    for (const entry of this.installed) {
      try {
        entry.dispose();
      } catch (error) {
        this.options.log(`\u91CA\u653E\u5DE5\u5177 ${entry.name} \u5931\u8D25\uFF1A${String(error)}`);
      }
    }
    this.installed = [];
    this.signature = "";
    this.visible = 0;
  }
  names() {
    return this.installed.map((entry) => entry.name);
  }
  registerOne(register, definition) {
    try {
      const dispose = register(definition);
      this.installed.push({ name: String(definition.name), dispose });
      this.visible += 1;
    } catch (error) {
      this.options.log(`\u6CE8\u518C\u5DE5\u5177 ${String(definition.name)} \u5931\u8D25\uFF0C\u8DF3\u8FC7\uFF1A${String(error)}`);
    }
  }
};

// src/core/loop.ts
var RECENT_EVENTS_LIMIT = 5;
var RING_SAFE_POLL_MS = 3e4;
var START_RETRY_INITIAL_MS = 1e3;
var START_RETRY_MAX_MS = 6e4;
function formatRetryDelay(ms) {
  return ms >= 1e3 ? `${Math.round(ms / 1e3)} \u79D2` : `${Math.round(ms)} \u6BEB\u79D2`;
}
var PROFILE_REFRESH_MS = 5 * 6e4;
var EventLoop = class {
  constructor(options) {
    this.options = options;
    this.personas = new PersonaSections((message) => this.options.log.warn(message));
  }
  running = false;
  busy = false;
  /** 暂停取数：切换会话期间不再取新批次，已取批次在边界停下，恢复后从游标重取。 */
  paused = false;
  currentDrain;
  starting = true;
  startError;
  abort = new AbortController();
  loopPromise;
  wakeDeferred;
  nextAllowedAt = 0;
  catalog = [];
  catalogAt = 0;
  catalogDirty = true;
  installers = /* @__PURE__ */ new Map();
  personas;
  sessionKeys = /* @__PURE__ */ new Map();
  /**
   * 会话 → 这一轮碰过的帧。轮结束要按会话收状态，而 single 落点下一轮可能处理好几帧
   * （不同群的事件落进同一个会话），所以收的是集合而不是单值。
   */
  sessionRefs = /* @__PURE__ */ new Map();
  profileAt = 0;
  lastFetchAt;
  lastEvent;
  lastError;
  eventsProcessed = 0;
  recent = [];
  // ── 生命周期 ──
  /**
   * 启动：初始化 MCP、落点、工具清单与资料，成功后进入轮询。
   *
   * 启动失败必须重试。2026-12-14 的实例就是 DSH 比 aischat 先起，initialize 一次 fetch failed
   * 之后循环再没起来，两个栖木实例停摆一天。失败按退避重试直到成功或被 stop：首次间隔
   * startRetryInitialMs（1 秒），逐次翻倍，封顶 startRetryMaxMs（60 秒）。
   *
   * 返回 true 表示已进入轮询；false 表示等待重试时被 stop 取消，调用方不应再启动响铃、
   * 写入实例台账。
   */
  async start() {
    this.running = true;
    this.starting = true;
    this.startError = void 0;
    const initial = Math.max(1, this.options.startRetryInitialMs ?? START_RETRY_INITIAL_MS);
    const cap = Math.max(initial, this.options.startRetryMaxMs ?? START_RETRY_MAX_MS);
    let delay = initial;
    while (this.running) {
      this.abort = new AbortController();
      try {
        await this.options.mcp.initialize();
        await this.options.landings.load();
        if (!this.running) break;
        const state = this.options.landings.agentState;
        this.options.log.info(
          `\u6816\u6728\u542F\u52A8\uFF1Alanding=${state.landing} memory=${state.memory} cursor=${state.cursor} ring=${this.options.ring?.status ?? "off"}`
        );
        if (state.endpointId !== void 0) {
          this.options.log.info(`\u5916\u9A7B\u8EAB\u4EFD\uFF08\u6765\u81EA\u4E0A\u6B21\uFF09\uFF1Aendpoint_id=${state.endpointId} agent_id=${state.agentId}`);
        }
        await this.skipHistoryOnFirstRun();
        await this.refreshCatalog().catch((error) => {
          this.options.log.warn(`\u9996\u6B21\u53D6\u5DE5\u5177\u6E05\u5355\u5931\u8D25\uFF08\u7A0D\u540E\u91CD\u8BD5\uFF09\uFF1A${String(error)}`);
        });
        await this.refreshProfile().catch((error) => {
          this.options.log.warn(`\u53D6 AI \u8D44\u6599\u5931\u8D25\uFF08\u9762\u677F\u4F1A\u663E\u793A\u914D\u7F6E\u7684\u952E\u540D\uFF09\uFF1A${String(error)}`);
        });
        if (!this.running) break;
        this.registerTurnListener();
        this.loopPromise = this.loop();
        this.starting = false;
        this.startError = void 0;
        return true;
      } catch (error) {
        this.startError = error instanceof Error ? error.message : String(error);
        if (!this.running) break;
        this.options.log.error(
          `\u6816\u6728\u542F\u52A8\u5931\u8D25\uFF08${formatRetryDelay(delay)}\u540E\u91CD\u8BD5\uFF09\uFF1A${this.startError}`
        );
        await this.waitForWake(delay);
        delay = Math.min(delay * 2, cap);
      }
    }
    this.starting = false;
    return false;
  }
  /** 暂停取数并等待当前事件投递完成；返回的 Promise 供切换事务在开始前等待。 */
  async pause() {
    this.paused = true;
    this.wake();
    if (this.busy) await this.currentDrain?.catch(() => void 0);
  }
  /** 恢复取数并立即唤醒一次；无论切换成功或失败，事务的 finally 都会调用。 */
  resume() {
    if (!this.paused) return;
    this.paused = false;
    this.wake();
  }
  get isPaused() {
    return this.paused;
  }
  /** 已处理事件的最近几条摘要；进程重启后为空，交接说明改用状态中的 lastEvent。 */
  recentEvents() {
    return [...this.recent];
  }
  /**
   * 从栖木运行态摘除旧会话：卸载其 Copree 工具并清除会话映射。
   * 旧会话及其历史保留；用户继续在旧会话聊天时不再携带栖木工具。
   */
  detachSession(sessionId) {
    const installer = this.installers.get(sessionId);
    if (installer !== void 0) {
      installer.dispose();
      this.installers.delete(sessionId);
    }
    this.endRefs(sessionId);
    this.personas.forget(sessionId);
    this.sessionKeys.delete(sessionId);
    this.sessionRefs.delete(sessionId);
    this.options.deliverer.forget(sessionId);
    this.options.log.info(`\u65E7\u4F1A\u8BDD ${sessionId} \u5DF2\u4ECE\u6816\u6728\u843D\u70B9\u6458\u9664\uFF08\u5386\u53F2\u4E0E\u6587\u4EF6\u4FDD\u7559\uFF09`);
  }
  recordRecent(event) {
    const summary = summarizeEvent(event);
    this.recent.push({ seq: event.seq, summary });
    while (this.recent.length > RECENT_EVENTS_LIMIT) this.recent.shift();
  }
  async stop() {
    this.running = false;
    this.abort.abort();
    this.wake();
    this.options.ring?.stop();
    this.options.presence.stop();
    for (const installer of this.installers.values()) installer.dispose();
    this.installers.clear();
    this.personas.clear();
    this.options.deliverer.clear();
    await this.loopPromise?.catch(() => void 0);
    this.options.log.info(
      `\u6816\u6728\u505C\u6B62\uFF08\u5DF2\u5904\u7406 ${this.eventsProcessed} \u6761\u4E8B\u4EF6\uFF0Ccursor=${this.options.landings.agentState.cursor}\uFF09`
    );
  }
  /** 轮次结束把落点状态改回 idle：面板据此显示「在跑/空闲」。 */
  registerTurnListener() {
    this.options.ctx.on("session/event", (session, event) => {
      if (event.type !== "turn/end") return;
      const sessionId = session.id;
      if (sessionId === void 0) return;
      const key = this.sessionKeys.get(sessionId);
      if (key === void 0) return;
      this.endRefs(sessionId);
      const record = this.options.landings.get(key);
      if (record === void 0) return;
      const kind = event.data?.reason?.kind;
      const status = kind === "completed" || kind === "max-tokens" || kind === "aborted" ? "idle" : "error";
      void this.options.landings.touch(key, record.lastSeq ?? 0, status).catch(() => void 0);
    });
  }
  /**
   * 首次启动跳过历史事件。
   *
   * 事件表是这只 AI 的历史账本：装栖木之前产生的事件属于上一轮外驻（或别的实现），
   * 重放它们只会让模型把旧消息再答一遍。首次启动（没有 AI 级状态）时把游标推到
   * 「现在」——从这一刻起的新事件才处理。
   *
   * 代价写在这里：首次启动前刚刚发生、还没被处理的事件也会被跳过。装之前先确认
   * 没有待处理事件，或者接受这一条。
   */
  async skipHistoryOnFirstRun() {
    if (!this.options.landings.isFirstRun) return;
    const state = this.options.landings.agentState;
    if (state.cursor > 0) return;
    let cursor = 0;
    let skipped = 0;
    for (; ; ) {
      const batch = await this.options.mcp.fetchEvents(cursor, this.options.maxEventsPerFetch);
      if (batch.events.length === 0) break;
      skipped += batch.events.length;
      if (batch.nextCursor <= cursor) break;
      cursor = batch.nextCursor;
      if (batch.events.length < this.options.maxEventsPerFetch) break;
    }
    if (cursor > 0) {
      await this.options.landings.saveAgent({ ...state, cursor });
      this.options.log.info(`\u9996\u6B21\u542F\u52A8\uFF1A\u8DF3\u8FC7 ${skipped} \u6761\u5386\u53F2\u4E8B\u4EF6\uFF0C\u6E38\u6807\u4ECE ${cursor} \u8D77`);
    } else {
      this.options.log.info("\u9996\u6B21\u542F\u52A8\uFF1A\u4E8B\u4EF6\u8868\u662F\u7A7A\u7684\uFF0C\u4ECE 0 \u5F00\u59CB");
    }
  }
  // ── 取数与唤醒 ──
  /** 响铃帧只做三件事：记身份、记指针、触发一次取数；内容一律去 MCP 取。 */
  handleRing(frame) {
    const state = this.options.landings.agentState;
    const learned = state.endpointId !== frame.endpoint_id || state.agentId !== frame.agent_id;
    if (learned) {
      const next = {
        ...state,
        endpointId: frame.endpoint_id,
        agentId: frame.agent_id
      };
      this.options.log.info(`\u54CD\u94C3\u5E27\u5E26\u51FA\u5916\u9A7B\u8EAB\u4EFD\uFF1Aendpoint_id=${frame.endpoint_id} agent_id=${frame.agent_id}`);
      void this.options.landings.saveAgent(next).catch((error) => {
        this.options.log.warn(`\u4FDD\u5B58\u5916\u9A7B\u8EAB\u4EFD\u5931\u8D25\uFF1A${String(error)}`);
      });
    }
    this.options.log.info(`\u54CD\u94C3\uFF1Areason=${frame.reason} next_seq=${frame.next_seq}\uFF08\u53EA\u89E6\u53D1\u53D6\u6570\uFF0C\u4E0D\u8BFB\u5185\u5BB9\uFF09`);
    this.wake();
  }
  wake() {
    const resolve = this.wakeDeferred;
    this.wakeDeferred = void 0;
    resolve?.();
  }
  waitForWake(ms) {
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        this.wakeDeferred = void 0;
        resolve();
      }, Math.max(10, ms));
      this.wakeDeferred = () => {
        clearTimeout(timer);
        resolve();
      };
    });
  }
  /** 响铃连着时把轮询放大成安全网；否则按配置轮询。 */
  pollDelay() {
    const configured = this.options.pollIntervalMs;
    if (this.options.ring !== void 0 && this.options.ring.status === "open") {
      return Math.max(configured, RING_SAFE_POLL_MS);
    }
    return configured;
  }
  async loop() {
    while (this.running) {
      if (this.paused) {
        await this.waitForWake(1e3);
        continue;
      }
      const untilBackoff = Math.max(0, this.nextAllowedAt - Date.now());
      await this.waitForWake(Math.max(this.pollDelay(), untilBackoff));
      if (!this.running) return;
      if (this.paused) continue;
      if (Date.now() < this.nextAllowedAt) continue;
      const drain = this.drain();
      this.currentDrain = drain;
      try {
        await drain;
      } finally {
        if (this.currentDrain === drain) this.currentDrain = void 0;
      }
    }
  }
  /** 一次取数 + 逐条处理。同一时刻只有一个 drain（事件串行）。 */
  async drain() {
    if (this.busy || !this.running || this.paused) return;
    this.busy = true;
    try {
      await this.ensureCatalog();
      void this.ensureProfile();
      const cursor = this.options.landings.agentState.cursor;
      const batch = await this.options.mcp.fetchEvents(cursor, this.options.maxEventsPerFetch);
      this.lastFetchAt = (/* @__PURE__ */ new Date()).toISOString();
      this.lastError = void 0;
      if (batch.events.length === 0) {
        if (batch.nextCursor > cursor) await this.advance(batch.nextCursor);
        return;
      }
      this.options.log.info(`\u53D6\u5230 ${batch.events.length} \u6761\u4E8B\u4EF6\uFF08after=${cursor}, next_cursor=${batch.nextCursor}\uFF09`);
      if (this.profileIsStale(batch.profileEtag)) {
        await this.refreshProfile().catch((error) => {
          this.options.log.warn(`\u8D44\u6599\u7248\u672C\u8FC7\u671F\uFF0C\u5237\u65B0\u5931\u8D25\uFF0C\u6CBF\u7528\u672C\u5730\u65E7\u7248\uFF1A${String(error)}`);
        });
      }
      for (const raw of batch.events) {
        if (!this.running || this.paused) return;
        await this.processEvent(raw);
      }
      const latest = this.options.landings.agentState.cursor;
      if (batch.nextCursor > latest) await this.advance(batch.nextCursor);
    } catch (error) {
      this.handleFetchError(error);
    } finally {
      this.busy = false;
    }
  }
  handleFetchError(error) {
    this.lastError = error instanceof Error ? error.message : String(error);
    const cursor = this.options.landings.agentState.cursor;
    if (error instanceof McpProtocolError) {
      this.nextAllowedAt = Date.now() + 6e4;
      this.options.log.error(`\u534F\u8BAE\u9519\u8BEF\uFF08\u4E0D\u91CD\u8BD5\u3001\u6E38\u6807\u505C\u5728 ${cursor}\uFF09\uFF1A${this.lastError}`);
      return;
    }
    if (error instanceof McpHttpError) {
      this.nextAllowedAt = Date.now() + (error.status === 401 ? 6e4 : 5e3);
      this.options.log.error(`\u53D6\u4E8B\u4EF6\u5931\u8D25\uFF08\u6E38\u6807\u505C\u5728 ${cursor}\uFF09\uFF1A${this.lastError}`);
      return;
    }
    this.nextAllowedAt = Date.now() + 5e3;
    this.options.log.error(`\u53D6\u4E8B\u4EF6\u5931\u8D25\uFF08\u6E38\u6807\u505C\u5728 ${cursor}\uFF09\uFF1A${this.lastError}`);
  }
  // ── 单条事件 ──
  async processEvent(event) {
    this.lastEvent = summarizeEvent(event);
    const frame = eventFrame(event);
    const key = this.options.landings.keyFor(frame?.ref);
    const frameType = frame === void 0 ? "ai" : frame.type;
    const attempts = this.options.maxRetries + 1;
    let logged = false;
    for (let attempt = 1; attempt <= attempts; attempt += 1) {
      if (!this.running) return;
      try {
        const agent = await this.agentFor(key, frameType);
        this.lastError = void 0;
        await this.syncTools(agent);
        const persona = (this.options.landings.agentState.personaSystemPrompt ?? "").trim();
        const personaInSystem = this.personas.sync(agent.id, agent.ctx, persona);
        const attachmentStore = attachmentStoreOf(agent.ctx) ?? attachmentStoreOf(this.options.ctx);
        const prepared = await prepareEventAttachments(event, {
          caller: this.options.mcp,
          ...attachmentStore === void 0 ? {} : { store: attachmentStore },
          log: (message2) => this.options.log.warn(message2)
        });
        const text2 = renderEventPrompt(event, {
          presetId: this.options.presetId,
          memory: this.options.memory,
          attachmentHints: prepared.hints,
          ...persona !== "" && !personaInSystem ? { persona } : {}
        });
        if (!logged) {
          this.options.log.info(
            `\u4E8B\u4EF6 ${summarizeEvent(event)} \u2192 \u843D\u70B9 ${key}\uFF1A${text2.split("\n")[0]}`
          );
          logged = true;
        }
        const message = buildCopreeEventMessage(event, text2, {
          ...this.options.landings.agentState.endpointId === void 0 ? {} : { endpointId: this.options.landings.agentState.endpointId },
          ...this.options.landings.agentState.agentId === void 0 ? {} : { agentId: this.options.landings.agentState.agentId },
          presetId: this.options.presetId,
          ...frame === void 0 ? {} : { frameRef: frame.ref },
          ...prepared.images.length === 0 ? {} : { images: prepared.images }
        });
        if (frame !== void 0) this.beginRef(agent.id, frame.ref);
        this.options.deliverer.deliver(agent, message);
        await this.options.landings.touch(key, event.seq, "running");
        this.eventsProcessed += 1;
        await this.advance(event.seq);
        this.recordRecent(event);
        return;
      } catch (error) {
        if (error instanceof SessionGone) {
          await this.options.landings.invalidate(key, error.message);
          this.personas.forget(error.sessionId);
          this.options.deliverer.forget(error.sessionId);
          continue;
        }
        this.lastError = error instanceof Error ? error.message : String(error);
        this.options.log.warn(`\u4E8B\u4EF6 #${event.seq} \u7B2C ${attempt}/${attempts} \u6B21\u6295\u9012\u5931\u8D25\uFF08\u843D\u70B9 ${key}\uFF09\uFF1A${this.lastError}`);
        if (attempt >= attempts) {
          await this.options.landings.markError(key, this.lastError).catch(() => void 0);
        }
      }
    }
    this.options.log.error(`\u4E8B\u4EF6 #${event.seq} \u91CD\u8BD5 ${this.options.maxRetries} \u6B21\u4ECD\u5931\u8D25\uFF0C\u524D\u8FDB\u6E38\u6807\uFF08\u4E0D\u5361\u6B7B\uFF09`);
    await this.advance(event.seq);
    this.recordRecent(event);
  }
  /** 取会话引用并保证工具面就绪。会话失效时重建落点。 */
  async agentFor(key, frameType) {
    const record = await this.options.landings.ensure(key, frameType);
    this.sessionKeys.set(record.sessionId, key);
    return this.options.deliverer.resolve(record.sessionId);
  }
  /** 记下「这个会话正在处理这一帧」，并让平台开始显示思考中。 */
  beginRef(sessionId, frameRef) {
    const refs = this.sessionRefs.get(sessionId);
    if (refs === void 0) {
      this.sessionRefs.set(sessionId, /* @__PURE__ */ new Set([frameRef]));
    } else {
      refs.add(frameRef);
    }
    this.options.presence.begin(frameRef);
  }
  /** 这一轮结束：按会话把碰过的帧一起收掉。 */
  endRefs(sessionId) {
    const refs = this.sessionRefs.get(sessionId);
    if (refs === void 0) return;
    for (const ref of refs) this.options.presence.end(ref);
    this.sessionRefs.delete(sessionId);
  }
  async advance(seq) {
    const state = this.options.landings.agentState;
    if (seq <= state.cursor) return;
    await this.options.landings.saveAgent({ ...state, cursor: seq });
  }
  // ── 工具面 ──
  /** 清单为空时先取一次；之后按 `toolRefreshMs` 定期刷新（平台准入会变）。 */
  async ensureCatalog() {
    if (this.catalog.length === 0) {
      await this.refreshCatalog();
      return;
    }
    if (!this.catalogDirty && Date.now() - this.catalogAt > this.options.toolRefreshMs) {
      await this.refreshCatalog();
    }
  }
  async refreshCatalog() {
    const catalog = await this.options.mcp.listTools();
    const next = catalogSignature(catalog);
    const previous = catalogSignature(this.catalog);
    this.catalog = catalog;
    this.catalogAt = Date.now();
    if (next !== previous) {
      this.catalogDirty = true;
      this.options.log.info(`\u5DE5\u5177\u6E05\u5355\u66F4\u65B0\uFF1A${catalog.length} \u9879`);
    }
  }
  /** 资料过期才拉，且失败不影响主循环。 */
  async ensureProfile() {
    if (this.profileAt !== 0 && Date.now() - this.profileAt < PROFILE_REFRESH_MS) return;
    await this.refreshProfile().catch((error) => {
      this.options.log.warn(`\u5237\u65B0 AI \u8D44\u6599\u5931\u8D25\uFF1A${String(error)}`);
    });
  }
  /**
   * 拉一次「我在跑谁」，写进 AI 级状态。
   *
   * 只覆盖展示字段：名字、头像、状态、所在群。外驻身份（endpoint/agent）在状态里
   * 还没有时才用资料补——响了半天的运行时可能已经知道得比它准。
   */
  /** 远端给出的资料版本与本地不一致 → 该重拉。远端没给版本时按「不知道」处理，不刷新。 */
  profileIsStale(remoteEtag) {
    if (remoteEtag === void 0 || remoteEtag === "") return false;
    return remoteEtag !== this.options.landings.agentState.profileEtag;
  }
  /** 立即拉一次资料。调用点：面板换头像、资料版本过期、AI 改了自身资料。 */
  async refreshProfile() {
    const profile = await this.options.profile.fetch();
    const state = this.options.landings.agentState;
    const next = {
      ...state,
      agentName: profile.identity.name,
      agentState: profile.identity.state,
      agentGroups: profile.groups,
      ...profile.identity.user_id === void 0 || profile.identity.user_id === null ? {} : { agentUserId: profile.identity.user_id },
      ...profile.avatar.url ? { agentAvatarUrl: profile.avatar.url } : {},
      // etag 是「换头像」的唯一判据：既决定代理要不要重新取字节，也拼进前端 URL 做缓存失效
      ...profile.avatar.url ? { avatarEtag: profile.avatar.etag } : {},
      ...state.endpointId === void 0 ? { endpointId: profile.endpoint.id } : {},
      ...state.agentId === void 0 ? { agentId: profile.identity.id } : {},
      // 人设只在换版时替换：同一份人设每轮重写一次上下文，只会白占 token
      ...profile.profile_etag === void 0 ? {} : { profileEtag: profile.profile_etag },
      ...profile.persona === void 0 || profile.persona.etag === state.personaEtag ? {} : {
        personaSystemPrompt: profile.persona.system_prompt,
        personaEtag: profile.persona.etag
      }
    };
    this.profileAt = Date.now();
    await this.options.landings.saveAgent(next);
  }
  /** 清单变化或会话新建时重装；签名一致就复用已有注册。 */
  async syncTools(agent) {
    if (this.catalog.length === 0) return;
    const signature = catalogSignature(this.catalog);
    const existing = this.installers.get(agent.id);
    if (existing !== void 0 && existing.currentSignature === signature) return;
    const options = {
      sessionId: agent.id,
      endpointLabel: this.endpointLabel(),
      caller: this.options.mcp,
      memory: this.options.memory,
      log: (message) => this.options.log.info(message),
      ...this.options.allowWakeFrame ? { wakeFrame: (args) => this.wakeFrame(args) } : {},
      // 改了人设/名字/状态：立刻刷新，别让事件前缀停在旧版等人等到下次轮询
      onProfileMutated: (toolName) => {
        this.refreshProfile().then(() => this.options.log.info(`${toolName} \u6539\u4E86\u8D44\u6599\uFF0C\u5DF2\u5237\u65B0\u4EBA\u8BBE\u4E0E\u5C55\u793A\u5B57\u6BB5`)).catch((error) => {
          this.options.log.warn(`${toolName} \u4E4B\u540E\u5237\u65B0\u8D44\u6599\u5931\u8D25\uFF1A${String(error)}`);
        });
      }
    };
    existing?.dispose();
    const installer = new ToolInstaller(options);
    const ctx = agent.ctx;
    installer.install(ctx ?? {}, this.catalog);
    this.installers.set(agent.id, installer);
    this.catalogDirty = false;
  }
  endpointLabel() {
    const state = this.options.landings.agentState;
    if (state.endpointId === void 0) return "\uFF08\u8EAB\u4EFD\u672A\u77E5\uFF09";
    return `endpoint_id=${state.endpointId} agent_id=${state.agentId}`;
  }
  // ── 跨帧唤醒（copree_wake_frame 的执行体） ──
  async wakeFrame(args) {
    if (!isFrameRef(args.target)) {
      throw new Error(`target \u4E0D\u662F\u5E27\u6807\u8BC6\uFF1A${args.target}\uFF08\u5E94\u4E3A group:<id> \u6216 dm:<session id>\uFF09`);
    }
    const key = this.options.landings.keyFor(args.target);
    if (key === AI_FRAME_KEY || key === SINGLE_FRAME_KEY) {
      throw new Error("\u5F53\u524D\u843D\u70B9\u6A21\u5F0F\u4E0D\u652F\u6301\u8DE8\u5E27\u5524\u9192");
    }
    const type = args.target.startsWith("group:") ? "group" : "dm";
    const agent = await this.agentFor(key, type);
    await this.syncTools(agent);
    const persona = (this.options.landings.agentState.personaSystemPrompt ?? "").trim();
    const personaInSystem = this.personas.sync(agent.id, agent.ctx, persona);
    const text2 = [
      ...persona !== "" && !personaInSystem ? [persona, ""] : [],
      `\u3010\u8DE8\u5E27\u5524\u9192 \xB7 \u6765\u81EA ${this.endpointLabel()}\u3011`,
      args.message,
      "",
      "\u8FD9\u662F\u540C\u4E00\u53EA AI \u5728\u53E6\u4E00\u4E2A\u4F1A\u8BDD\u91CC\u53D1\u6765\u7684\u6D88\u606F\u3002\u6309\u5F53\u524D\u4E8B\u4EF6\u5904\u7406\uFF0C\u9700\u8981\u884C\u52A8\u5C31\u7528 copree_ \u5DE5\u5177\u3002"
    ].join("\n");
    this.beginRef(agent.id, args.target);
    this.options.deliverer.deliver(agent, buildCopreeEventMessage(
      { seq: 0, kind: "frame_wake", frame: { ref: args.target, type } },
      text2,
      {
        ...this.options.landings.agentState.endpointId === void 0 ? {} : { endpointId: this.options.landings.agentState.endpointId },
        ...this.options.landings.agentState.agentId === void 0 ? {} : { agentId: this.options.landings.agentState.agentId },
        presetId: this.options.presetId,
        frameRef: args.target
      }
    ));
    this.options.log.info(`\u8DE8\u5E27\u5524\u9192\uFF1A${args.target} \u5DF2\u6295\u9012`);
    return `\u5DF2\u6295\u9012\u5230 ${args.target}\uFF1A\u76EE\u6807\u4F1A\u8BDD\u5728\u8DD1\u65F6\u6D88\u606F\u6392\u961F\uFF0C\u8DD1\u5B8C\u63A5\u7740\u5904\u7406\u3002`;
  }
  // ── 快照 ──
  snapshot() {
    const state = this.options.landings.agentState;
    return {
      starting: this.starting,
      landing: state.landing,
      memory: state.memory,
      sessionId: this.options.landings.sessionId,
      cursor: state.cursor,
      ...state.endpointId === void 0 ? {} : { endpointId: state.endpointId },
      ...state.agentId === void 0 ? {} : { agentId: state.agentId },
      ...state.agentName === void 0 ? {} : { agentName: state.agentName },
      ...state.agentAvatarUrl === void 0 ? {} : { agentAvatarUrl: state.agentAvatarUrl },
      ...state.avatarEtag === void 0 ? {} : { agentAvatarVersion: state.avatarEtag },
      ...state.agentState === void 0 ? {} : { agentState: state.agentState },
      ...state.agentUserId === void 0 ? {} : { agentUserId: state.agentUserId },
      ...state.agentGroups === void 0 ? {} : { agentGroups: state.agentGroups },
      ...state.workspace === void 0 ? {} : { workspacePath: state.workspace.path },
      ...this.lastFetchAt === void 0 ? {} : { lastFetchAt: this.lastFetchAt },
      ...this.lastEvent === void 0 ? {} : { lastEvent: this.lastEvent },
      ...this.lastError === void 0 ? {} : { lastError: this.lastError },
      eventsProcessed: this.eventsProcessed,
      toolCount: [...this.installers.values()].reduce((sum, installer) => sum + installer.size, 0),
      frames: this.options.landings.snapshot(),
      ...this.startError === void 0 ? {} : { startError: this.startError }
    };
  }
};

// src/core/presence.ts
var HEARTBEAT_MS = 1e4;
var REQUEST_TIMEOUT_MS2 = 5e3;
var Presence = class {
  constructor(options) {
    this.options = options;
  }
  /** 正在处理的帧（值就是 frame.ref，平台按它决定状态画在哪个会话）。 */
  active = /* @__PURE__ */ new Set();
  timer;
  stopped = false;
  /** 开始处理这一帧。重复调用幂等（多帧落同一会话、连续多条事件都会撞到这里）。 */
  begin(frameRef) {
    if (this.stopped) return;
    if (this.active.has(frameRef)) return;
    this.active.add(frameRef);
    void this.report(frameRef, "thinking");
    this.ensureHeartbeat();
  }
  /** 这一帧处理完了。没 begin 过就不发，避免无中生有一条结束。 */
  end(frameRef) {
    if (!this.active.delete(frameRef)) return;
    void this.report(frameRef, "idle");
    if (this.active.size === 0) this.stopHeartbeat();
  }
  /** 正在处理的帧（诊断用）。 */
  get pending() {
    return [...this.active];
  }
  /** 卸载/停止：停心跳并清空。不再发请求——进程都要停了，状态自然会过期。 */
  stop() {
    this.stopped = true;
    this.stopHeartbeat();
    this.active.clear();
  }
  ensureHeartbeat() {
    if (this.timer !== void 0) return;
    this.timer = setInterval(() => {
      for (const ref of this.active) void this.report(ref, "thinking");
    }, HEARTBEAT_MS);
    this.timer.unref?.();
  }
  stopHeartbeat() {
    if (this.timer === void 0) return;
    clearInterval(this.timer);
    this.timer = void 0;
  }
  async report(frameRef, state) {
    const url = `${this.options.baseUrl}/agent-endpoint/activity`;
    try {
      const response = await fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${this.options.token}`
        },
        body: JSON.stringify({ frame_ref: frameRef, state }),
        signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS2)
      });
      if (!response.ok) {
        this.options.log.warn(`\u72B6\u6001\u56DE\u4F20\u672A\u6210\u529F\uFF08${state} ${frameRef}\uFF09\uFF1AHTTP ${response.status}`);
      }
    } catch (error) {
      this.options.log.warn(`\u72B6\u6001\u56DE\u4F20\u5931\u8D25\uFF08${state} ${frameRef}\uFF09\uFF1A${String(error)}`);
    }
  }
};

// src/platform/ring.ts
var INITIAL_BACKOFF_MS = 1e3;
var MAX_BACKOFF_MS = 3e4;
var INVALID_TOKEN_BACKOFF_MS = 6e4;
var RingClient = class {
  constructor(options) {
    this.options = options;
  }
  socket;
  stopped = true;
  backoffMs = INITIAL_BACKOFF_MS;
  reconnectTimer;
  state = "off";
  lastFrameAt;
  lastError;
  get status() {
    return this.state;
  }
  get lastFrameAtIso() {
    return this.lastFrameAt;
  }
  get lastErrorText() {
    return this.lastError;
  }
  start() {
    if (!this.stopped) return;
    this.stopped = false;
    void this.connect();
  }
  stop() {
    this.stopped = true;
    this.state = "off";
    if (this.reconnectTimer !== void 0) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = void 0;
    }
    this.closeSocket();
  }
  closeSocket() {
    const socket = this.socket;
    this.socket = void 0;
    if (socket === void 0) return;
    try {
      socket.close();
    } catch {
    }
  }
  scheduleReconnect(delayMs) {
    if (this.stopped) return;
    this.state = "reconnecting";
    if (this.reconnectTimer !== void 0) clearTimeout(this.reconnectTimer);
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = void 0;
      void this.connect();
    }, delayMs);
  }
  async connect() {
    if (this.stopped) return;
    this.state = this.state === "open" ? "reconnecting" : this.state === "off" ? "connecting" : this.state;
    this.state = this.socket === void 0 && this.state !== "invalid-token" ? "connecting" : this.state;
    let url;
    try {
      url = await this.mintTicket();
    } catch (error) {
      this.lastError = error instanceof Error ? error.message : String(error);
      const invalid = error instanceof RingTicketError && error.status === 403;
      this.state = invalid ? "invalid-token" : "reconnecting";
      this.options.log(`\u54CD\u94C3\u6362\u7968\u5931\u8D25\uFF1A${this.lastError}`);
      this.scheduleReconnect(invalid ? INVALID_TOKEN_BACKOFF_MS : this.backoffMs);
      this.backoffMs = Math.min(this.backoffMs * 2, MAX_BACKOFF_MS);
      return;
    }
    const factory = this.options.webSocketFactory ?? ((target) => new WebSocket(target));
    let socket;
    try {
      socket = factory(url);
    } catch (error) {
      this.lastError = error instanceof Error ? error.message : String(error);
      this.scheduleReconnect(this.backoffMs);
      this.backoffMs = Math.min(this.backoffMs * 2, MAX_BACKOFF_MS);
      return;
    }
    this.socket = socket;
    this.state = "connecting";
    socket.addEventListener("open", () => {
      if (this.socket !== socket) return;
      this.state = "open";
      this.backoffMs = INITIAL_BACKOFF_MS;
      this.lastError = void 0;
      this.options.log("\u54CD\u94C3\u5DF2\u8FDE\u4E0A\uFF08\u6536\u5230\u5E27\u53EA\u89E6\u53D1\u53D6\u6570\uFF0C\u4E0D\u8BFB\u5185\u5BB9\uFF09");
    });
    socket.addEventListener("message", (event) => {
      if (this.socket !== socket) return;
      this.handleMessage(event.data);
    });
    socket.addEventListener("close", (event) => {
      if (this.socket !== socket) return;
      this.socket = void 0;
      const invalid = event.code === 4401;
      this.state = invalid ? "invalid-token" : "reconnecting";
      this.lastError = `WebSocket \u5173\u95ED code=${event.code}${invalid ? "\uFF08\u7968\u636E\u65E0\u6548/\u8FC7\u671F/\u5DF2\u7528\uFF1B\u5148\u67E5\u4EE4\u724C\uFF09" : ""}`;
      this.options.log(this.lastError);
      this.scheduleReconnect(invalid ? INVALID_TOKEN_BACKOFF_MS : this.backoffMs);
      this.backoffMs = Math.min(this.backoffMs * 2, MAX_BACKOFF_MS);
    });
    socket.addEventListener("error", () => {
      this.lastError = "WebSocket \u9519\u8BEF\uFF08\u7B49\u5F85 close \u4E8B\u4EF6\uFF09";
    });
  }
  handleMessage(data) {
    const frame = parseRingFrame(data);
    if (frame === void 0) {
      this.options.log("\u6536\u5230\u65E0\u6CD5\u8BC6\u522B\u7684\u54CD\u94C3\u6D88\u606F\uFF08\u4E0D\u662F ring \u5E27\u6216\u7F3A\u5C11\u6307\u9488\u5B57\u6BB5\uFF09\uFF0C\u5FFD\u7565");
      return;
    }
    this.lastFrameAt = (/* @__PURE__ */ new Date()).toISOString();
    this.options.onRing(frame);
  }
  async mintTicket() {
    let response;
    try {
      response = await fetch(`${this.options.baseUrl}/agent-endpoint/connect-token`, {
        method: "POST",
        headers: {
          "Authorization": `Bearer ${this.options.token}`,
          "Content-Type": "application/json"
        },
        body: "{}",
        signal: AbortSignal.timeout(15e3)
      });
    } catch (error) {
      throw new RingTicketError(`\u6362\u7968\u8BF7\u6C42\u5931\u8D25\uFF1A${error instanceof Error ? error.message : String(error)}`);
    }
    if (!response.ok) {
      const detail = await response.text().catch(() => "");
      throw new RingTicketError(
        `\u6362\u7968\u88AB\u62D2\uFF08HTTP ${response.status}\uFF09${detail.slice(0, 200)}`,
        response.status
      );
    }
    const body = await response.json();
    if (typeof body.url !== "string" || body.url.length === 0) {
      throw new RingTicketError("\u6362\u7968\u54CD\u5E94\u91CC\u6CA1\u6709 url");
    }
    return body.url;
  }
};
function parseRingFrame(data) {
  if (typeof data !== "string") return void 0;
  let parsed;
  try {
    parsed = JSON.parse(data);
  } catch {
    return void 0;
  }
  if (typeof parsed !== "object" || parsed === null) return void 0;
  const frame = parsed;
  if (frame.kind !== "ring") return void 0;
  if (typeof frame.endpoint_id !== "number" || typeof frame.agent_id !== "number") return void 0;
  return {
    kind: "ring",
    endpoint_id: frame.endpoint_id,
    agent_id: frame.agent_id,
    reason: typeof frame.reason === "string" ? frame.reason : "unknown",
    next_seq: typeof frame.next_seq === "number" ? frame.next_seq : 0
  };
}
var RingTicketError = class extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
    this.name = "RingTicketError";
  }
};

// src/panel.ts
function statusPayload(plugin, snapshot, extras, warnings = []) {
  return {
    plugin,
    tokenConfigured: extras.tokenConfigured,
    presetId: extras.presetId,
    landing: snapshot.landing,
    memory: snapshot.memory,
    snapshot,
    ...warnings.length === 0 ? {} : { warnings: [...warnings] }
  };
}
function escapeHtml(value) {
  return value.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
function escapeOrDash(value) {
  return value === void 0 ? "\u2014" : escapeHtml(value);
}
function renderPanelHtml(snapshot) {
  const rows = snapshot.frames.map((frame) => [
    "      <tr>",
    "        <td><code>" + escapeHtml(frame.ref) + "</code></td>",
    "        <td>" + escapeHtml(frame.frameType) + "</td>",
    "        <td>" + escapeHtml(frame.status) + "</td>",
    "        <td>" + (frame.lastSeq ?? "\u2014") + "</td>",
    "        <td>" + escapeOrDash(frame.error) + "</td>",
    "      </tr>"
  ].join("\n")).join("\n");
  const frameRows = rows.length === 0 ? '      <tr><td colspan="5">\u8FD8\u6CA1\u6709\u5E27\uFF08\u7B49\u7B2C\u4E00\u6761\u4E8B\u4EF6\uFF09</td></tr>' : rows;
  const identity = snapshot.endpointId === void 0 ? "\u672A\u77E5\uFF08\u7B49\u9996\u6761\u4E8B\u4EF6\uFF09" : "endpoint_id=" + snapshot.endpointId + " \xB7 agent_id=" + (snapshot.agentId ?? "?");
  const status = snapshot.starting ? "\u542F\u52A8\u4E2D" : "\u8FD0\u884C\u4E2D";
  const error = snapshot.lastError ?? snapshot.startError;
  return [
    "<!doctype html>",
    '<html lang="zh-CN">',
    "<head>",
    '<meta charset="utf-8">',
    "<title>\u6816\u6728 \xB7 Copree \u9A7B\u5916</title>",
    "<style>",
    "  body { font: 14px/1.6 system-ui, sans-serif; margin: 2rem auto; max-width: 960px; padding: 0 1rem; color: #222; }",
    "  h1 { font-size: 1.3rem; margin-bottom: .25rem; }",
    "  h2 { font-size: 1.05rem; margin-top: 2rem; }",
    "  .muted { color: #666; }",
    "  table { border-collapse: collapse; width: 100%; margin: 1rem 0; }",
    "  th, td { text-align: left; padding: .4rem .6rem; border-bottom: 1px solid #e5e5e5; vertical-align: top; }",
    "  th { font-weight: 600; color: #444; }",
    "  .error { color: #b00020; }",
    "  code { background: #f5f5f5; padding: .1rem .3rem; border-radius: 3px; }",
    "</style>",
    "</head>",
    "<body>",
    "<h1>\u6816\u6728 \xB7 Copree \u9A7B\u5916</h1>",
    '<p class="muted">' + escapeHtml(identity) + "</p>",
    "<table>",
    "  <tbody>",
    "    <tr><th>\u72B6\u6001</th><td>" + status + "</td></tr>",
    "    <tr><th>\u843D\u70B9</th><td>" + escapeHtml(snapshot.landing) + "</td></tr>",
    "    <tr><th>\u8BB0\u5FC6</th><td>" + escapeHtml(snapshot.memory) + "</td></tr>",
    "    <tr><th>\u6E38\u6807</th><td>" + snapshot.cursor + "</td></tr>",
    "    <tr><th>\u5DE5\u4F5C\u533A</th><td><code>" + escapeOrDash(snapshot.workspacePath) + "</code></td></tr>",
    "    <tr><th>\u54CD\u94C3</th><td>" + escapeHtml(snapshot.ring) + "</td></tr>",
    "    <tr><th>\u5DF2\u5904\u7406</th><td>" + snapshot.eventsProcessed + "</td></tr>",
    "    <tr><th>\u6700\u8FD1\u4E8B\u4EF6</th><td>" + escapeOrDash(snapshot.lastEvent) + "</td></tr>",
    '    <tr><th>\u9519\u8BEF</th><td class="error">' + escapeOrDash(error) + "</td></tr>",
    "  </tbody>",
    "</table>",
    "<h2>\u5E27</h2>",
    "<table>",
    "  <thead><tr><th>\u5E27</th><th>\u7C7B\u578B</th><th>\u72B6\u6001</th><th>\u6700\u8FD1\u4E8B\u4EF6</th><th>\u9519\u8BEF</th></tr></thead>",
    "  <tbody>",
    frameRows,
    "  </tbody>",
    "</table>",
    "</body>",
    "</html>"
  ].join("\n");
}

// src/panel-config.ts
var MODES = ["per-frame", "single"];
function parseLandingPatch(body) {
  if (typeof body !== "object" || body === null || Array.isArray(body)) {
    return { ok: false, reason: "\u8BF7\u6C42\u4F53\u5FC5\u987B\u662F\u4E00\u4E2A\u5BF9\u8C61" };
  }
  const raw = body;
  if (raw.landing === void 0) return { ok: false, reason: "\u7F3A\u5C11 landing" };
  if (typeof raw.landing !== "string" || !MODES.includes(raw.landing)) {
    return { ok: false, reason: "landing \u53EA\u80FD\u662F per-frame \u6216 single" };
  }
  const mode = raw.landing;
  if (raw.sessionId !== void 0 && typeof raw.sessionId !== "string") {
    return { ok: false, reason: "sessionId \u5FC5\u987B\u662F\u5B57\u7B26\u4E32" };
  }
  const sessionId = typeof raw.sessionId === "string" ? raw.sessionId.trim() : "";
  if (mode === "per-frame" && sessionId !== "") {
    return { ok: true, patch: { mode, sessionId: "" } };
  }
  return { ok: true, patch: { mode, sessionId } };
}

// src/http.ts
function writeJson(res, status, body) {
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store"
  });
  res.end(JSON.stringify(body, null, 2));
}
async function readJsonBody(req) {
  const request = req;
  if (typeof request.on !== "function") return void 0;
  const chunks = [];
  return await new Promise((resolve, reject) => {
    request.on?.("data", (chunk) => {
      chunks.push(Buffer.from(chunk));
    });
    request.on?.("error", (error) => {
      reject(error instanceof Error ? error : new Error(String(error)));
    });
    request.on?.("end", () => {
      const text2 = Buffer.concat(chunks).toString("utf8");
      if (text2.trim() === "") {
        resolve(void 0);
        return;
      }
      try {
        resolve(JSON.parse(text2));
      } catch (error) {
        reject(error instanceof Error ? error : new Error(String(error)));
      }
    });
  });
}
async function readRawBody(req, limit) {
  const request = req;
  if (typeof request.on !== "function") throw new Error("\u8BF7\u6C42\u4F53\u4E0D\u53EF\u8BFB");
  const chunks = [];
  let size = 0;
  await new Promise((resolve, reject) => {
    request.on?.("data", (chunk) => {
      const buffer = Buffer.from(chunk);
      size += buffer.byteLength;
      if (size > limit) {
        request.destroy?.();
        reject(new Error("\u6587\u4EF6\u8D85\u8FC7\u5927\u5C0F\u4E0A\u9650"));
        return;
      }
      chunks.push(buffer);
    });
    request.on?.("error", (error) => {
      reject(error instanceof Error ? error : new Error(String(error)));
    });
    request.on?.("end", () => {
      resolve();
    });
  });
  return Buffer.concat(chunks);
}

// src/avatar.ts
import { mkdir as mkdir4, readFile as readFile3, writeFile as writeFile3 } from "node:fs/promises";
import { join as join4 } from "node:path";
var AVATAR_MAX_BYTES = 10 * 1024 * 1024;
function typeOfFilename(filename) {
  const ext = filename.slice(filename.lastIndexOf(".") + 1).toLowerCase();
  if (ext === "png") return "image/png";
  if (ext === "webp") return "image/webp";
  if (ext === "gif") return "image/gif";
  return "image/jpeg";
}
var AvatarProxy = class {
  client;
  cacheDir;
  log;
  constructor(options) {
    this.client = new ProfileClient({ baseUrl: options.baseUrl, token: options.token });
    this.cacheDir = join4(options.dataDir, "avatars");
    this.log = options.log;
  }
  /** 同一个端点同时处理 GET（代理取图）与 POST（上传头像并认领）。 */
  async handle(req, res, refreshProfile) {
    const request = req;
    if (request.method === "GET") {
      await this.handleGet(request, res);
      return;
    }
    await this.handlePost(request, res, refreshProfile);
  }
  async handleGet(request, res) {
    let filename = "";
    try {
      filename = new URL(request.url ?? "", "http://localhost").searchParams.get("file") ?? "";
    } catch {
      filename = "";
    }
    if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(filename)) {
      writeJson(res, 400, { ok: false, reason: "\u6587\u4EF6\u540D\u4E0D\u5408\u6CD5" });
      return;
    }
    const cachePath = join4(this.cacheDir, filename);
    try {
      const cached = await readFile3(cachePath);
      res.writeHead(200, {
        "content-type": typeOfFilename(filename),
        "cache-control": "public, max-age=604800, immutable"
      });
      res.end(cached);
      return;
    } catch {
    }
    try {
      const fetched = await this.client.fetchAvatarBytes(`/api/fs/download-avatar/${filename}`);
      const bytes = Buffer.from(fetched.bytes);
      await mkdir4(this.cacheDir, { recursive: true });
      await writeFile3(cachePath, bytes);
      res.writeHead(200, {
        "content-type": fetched.type,
        "cache-control": "public, max-age=604800, immutable"
      });
      res.end(bytes);
    } catch (error) {
      writeJson(res, 502, {
        ok: false,
        reason: error instanceof Error ? error.message : String(error)
      });
    }
  }
  async handlePost(request, res, refreshProfile) {
    const rawType = request.headers?.["content-type"];
    const contentType = String(rawType ?? "").split(";")[0]?.trim() ?? "";
    if (!contentType.startsWith("image/")) {
      writeJson(res, 415, { ok: false, reason: "\u53EA\u63A5\u53D7\u56FE\u7247\uFF08PNG / JPEG / WebP / GIF\uFF09" });
      return;
    }
    let bytes;
    try {
      bytes = await readRawBody(request, AVATAR_MAX_BYTES);
    } catch {
      writeJson(res, 413, { ok: false, reason: "\u56FE\u7247\u592A\u5927\uFF08\u4E0A\u9650 10MB\uFF09" });
      return;
    }
    if (bytes.byteLength === 0) {
      writeJson(res, 400, { ok: false, reason: "\u7A7A\u6587\u4EF6" });
      return;
    }
    try {
      await this.client.uploadAvatar(bytes, contentType);
      await refreshProfile().catch((error) => {
        this.log.warn("\u6362\u5934\u50CF\u540E\u5237\u65B0\u8D44\u6599\u5931\u8D25\uFF1A" + String(error));
      });
      writeJson(res, 200, { ok: true });
    } catch (error) {
      writeJson(res, 400, {
        ok: false,
        reason: error instanceof Error ? error.message : String(error)
      });
    }
  }
};

// src/core/switch.ts
var SessionSwitchError = class extends Error {
  status;
  createdSessionId;
  constructor(status, message, createdSessionId) {
    super(message);
    this.name = "SessionSwitchError";
    this.status = status;
    this.createdSessionId = createdSessionId;
  }
};
var DEFAULT_IDLE_TIMEOUT_MS = 6e4;
function reasonOf(error) {
  return error instanceof Error ? error.message : String(error);
}
function modelText(selection) {
  if (selection === void 0) return "\u9ED8\u8BA4\u6A21\u578B";
  const effort = selection.reasoningEffort === void 0 ? "" : `\uFF08\u63A8\u7406\u5F3A\u5EA6\uFF1A${selection.reasoningEffort}\uFF09`;
  return `${selection.provider}/${selection.model}${effort}`;
}
function presetText(preset) {
  return preset === void 0 || preset === "" ? "\u9ED8\u8BA4\u6A21\u5F0F" : preset;
}
function permissionText(permission) {
  return permission === void 0 || permission === "" ? "\u672A\u77E5" : permission;
}
function sameModelSelection(left, right) {
  if (left === void 0 || right === void 0) return left === right;
  return left.provider === right.provider && left.model === right.model && left.reasoningEffort === right.reasoningEffort;
}
function diffSessionSettings(current, target) {
  const diffs = [];
  if ((current.agentPreset ?? "") !== (target.agentPreset ?? "")) {
    diffs.push(`\u6A21\u5F0F\u4E0D\u4E00\u81F4\uFF08\u5F53\u524D ${presetText(current.agentPreset)}\uFF0C\u76EE\u6807 ${presetText(target.agentPreset)}\uFF09`);
  }
  if (current.permission !== target.permission) {
    diffs.push(`\u6743\u9650\u4E0D\u4E00\u81F4\uFF08\u5F53\u524D ${permissionText(current.permission)}\uFF0C\u76EE\u6807 ${permissionText(target.permission)}\uFF09`);
  }
  if (!sameModelSelection(current.model, target.model)) {
    diffs.push(`\u6A21\u578B\u4E0D\u4E00\u81F4\uFF08\u5F53\u524D ${modelText(current.model)}\uFF0C\u76EE\u6807 ${modelText(target.model)}\uFF09`);
  }
  return diffs;
}
function buildHandoffText(input) {
  const identity = input.agentId === void 0 ? "" : `\u5E73\u53F0 AI #${input.agentId}${input.agentName === void 0 || input.agentName === "" ? "" : `\uFF08${input.agentName}\uFF09`}` + (input.endpointId === void 0 ? "" : `\uFF0C\u5916\u9A7B #${input.endpointId}`);
  const workspace = input.workspace === void 0 ? "" : `\uFF0C\u6CBF\u7528\u539F\u4F1A\u8BDD\u6240\u5C5E\u5DE5\u4F5C\u533A\u300C${input.workspace.title || input.workspace.path}\u300D\uFF08${input.workspace.path}\uFF09`;
  const lines = [
    "\u3010\u6816\u6728\u4F1A\u8BDD\u4EA4\u63A5\u3011",
    `\u672C\u4F1A\u8BDD\u63A5\u66FF\u539F DSH \u4F1A\u8BDD ${input.fromSessionId}${workspace}\uFF0C\u7EE7\u7EED\u5904\u7406 Copree \u5916\u9A7B\u4E8B\u4EF6\u3002\u8FD9\u662F\u4E00\u6761\u4EA4\u63A5\u8BF4\u660E\uFF0C\u4EC5\u4F5C\u4E3A\u540E\u7EED\u4E8B\u4EF6\u7684\u80CC\u666F\uFF0C\u4E0D\u9700\u8981\u5355\u72EC\u56DE\u5E94\u3002`,
    `\u5207\u6362\u65F6\u5E73\u53F0\u4E8B\u4EF6\u6E38\u6807\uFF1A${input.cursor}${identity === "" ? "" : `\uFF1B\u8EAB\u4EFD\uFF1A${identity}`}`,
    "\u6700\u8FD1\u5904\u7406\u7684\u4E8B\u4EF6\uFF1A"
  ];
  const recent = input.recentEvents.slice(-5);
  if (recent.length > 0) {
    for (const item of recent) lines.push(`- #${item.seq} ${item.summary}`);
  } else if (input.lastEvent !== void 0 && input.lastEvent !== "") {
    lines.push(`- ${input.lastEvent}`);
  } else {
    lines.push("- \u6682\u65E0\u5DF2\u5904\u7406\u4E8B\u4EF6\u8BB0\u5F55\u3002");
  }
  lines.push(
    "\u672C\u4F1A\u8BDD\u7684\u6A21\u5F0F\u3001\u6743\u9650\u4E0E\u6A21\u578B\u5DF2\u6309\u539F\u4F1A\u8BDD\u8BBE\u7F6E\u590D\u5236\uFF1B\u540E\u7EED\u4E8B\u4EF6\u4F1A\u7EE7\u7EED\u6295\u9012\u5230\u672C\u4F1A\u8BDD\u3002",
    "\u5355\u4F1A\u8BDD\u8BB0\u5FC6\u63D2\u4EF6\u6309\u4F1A\u8BDD\u4FDD\u5B58\u72B6\u6001\uFF0C\u4E0D\u968F\u672C\u6B21\u4EA4\u63A5\u8FC1\u79FB\uFF1B\u5982\u9700\u4FDD\u7559\u8FD9\u4E9B\u72B6\u6001\uFF0C\u5728\u539F\u4F1A\u8BDD\u4E2D\u5355\u72EC\u5904\u7406\uFF0C\u6216\u5728\u672C\u4F1A\u8BDD\u91CD\u65B0\u914D\u7F6E\u3002"
  );
  return lines.join("\n");
}
function resolveResult(result) {
  if (result === null || typeof result !== "object") return void 0;
  const record = result;
  if (record.agent !== void 0 && record.agent !== null) {
    return { agent: record.agent };
  }
  const error = record.error;
  if (error !== null && typeof error === "object") {
    const detail = error;
    return {
      error: {
        ...typeof detail.code === "string" ? { code: detail.code } : {},
        ...typeof detail.message === "string" ? { message: detail.message } : {}
      }
    };
  }
  return void 0;
}
async function resolveAgentOrThrow(services, sessionId, label) {
  let result;
  try {
    result = await services.resolveAgent(sessionId);
  } catch (error) {
    throw new SessionSwitchError(409, `\u65E0\u6CD5\u8BFB\u53D6${label} ${sessionId}\uFF1A${reasonOf(error)}`);
  }
  const resolved = resolveResult(result);
  if (resolved !== void 0 && resolved.agent !== void 0) return resolved.agent;
  const detail = resolved?.error;
  const code = detail?.code === void 0 ? "" : `${detail.code}\uFF1A`;
  const message = detail?.message ?? "\u5BBF\u4E3B\u8FD4\u56DE\u7684\u6570\u636E\u7F3A\u5C11\u4F1A\u8BDD\u5BF9\u8C61";
  throw new SessionSwitchError(409, `${label} ${sessionId} \u4E0D\u53EF\u7528\uFF08${code}${message}\uFF09`);
}
function sessionHeaderPreset(agent) {
  const session = agent.session;
  const preset = session?.header?.agentPreset;
  return typeof preset === "string" && preset !== "" ? preset : void 0;
}
function sessionCwd(agent) {
  const session = agent.session;
  const cwd = session?.header?.cwd;
  return typeof cwd === "string" && cwd.trim() !== "" ? cwd : void 0;
}
function workspaceTitle(workspace) {
  return workspace.title === "" ? workspace.path : workspace.title;
}
function workspaceHas(workspace, sessionId) {
  return Array.isArray(workspace.sessionIds) && workspace.sessionIds.includes(sessionId);
}
async function lookupSessionCwd(services, sessionId) {
  if (typeof services.listSessions !== "function") return void 0;
  const items = await services.listSessions();
  const cwd = items.find((item) => item.sessionId === sessionId)?.cwd?.trim();
  return cwd === void 0 || cwd === "" ? void 0 : cwd;
}
async function resolveWorkspaceFromCwd(workspaces, cwd, sessionId, action) {
  if (typeof workspaces?.resolveByPath !== "function") {
    throw new SessionSwitchError(500, "\u5BBF\u4E3B\u672A\u63D0\u4F9B\u6309\u8DEF\u5F84\u67E5\u8BE2\u5DE5\u4F5C\u533A\u7684\u63A5\u53E3\uFF0C\u65E0\u6CD5\u786E\u8BA4\u4F1A\u8BDD\u6240\u5C5E\u5DE5\u4F5C\u533A");
  }
  let workspace;
  try {
    workspace = await workspaces.resolveByPath(cwd);
  } catch (error) {
    throw new SessionSwitchError(500, `\u67E5\u8BE2\u4F1A\u8BDD\u6240\u5C5E\u5DE5\u4F5C\u533A\u5931\u8D25\uFF1A${reasonOf(error)}`);
  }
  if (workspace === void 0) {
    throw new SessionSwitchError(
      409,
      `\u4F1A\u8BDD ${sessionId} \u7684\u5DE5\u4F5C\u76EE\u5F55\uFF08${cwd}\uFF09\u4E0D\u5728\u4EFB\u4F55\u5DF2\u6CE8\u518C\u5DE5\u4F5C\u533A\u4E2D\u3002\u9700\u5148\u5C06\u8BE5\u4F1A\u8BDD\u6302\u5165\u5DE5\u4F5C\u533A\uFF0C\u518D\u6267\u884C${action}\u3002`
    );
  }
  if (!workspaceHas(workspace, sessionId)) {
    throw new SessionSwitchError(
      409,
      `\u4F1A\u8BDD ${sessionId} \u4E0D\u5C5E\u4E8E\u5DE5\u4F5C\u533A\u300C${workspaceTitle(workspace)}\u300D\u3002\u65B0\u4F1A\u8BDD\u5FC5\u987B\u4E0E\u8BE5\u4F1A\u8BDD\u5C5E\u4E8E\u540C\u4E00\u5DE5\u4F5C\u533A\uFF0C\u5BBF\u4E3B\u5DF2\u62D2\u7EDD${action}\u3002`
    );
  }
  return workspace;
}
async function resolveOldWorkspace(deps, oldAgent, fromSessionId) {
  let cwd = sessionCwd(oldAgent);
  if (cwd === void 0) {
    try {
      cwd = await lookupSessionCwd(deps.services, fromSessionId);
    } catch (error) {
      throw new SessionSwitchError(500, `\u8BFB\u53D6\u4F1A\u8BDD\u5217\u8868\u5931\u8D25\uFF1A${reasonOf(error)}`);
    }
  }
  if (cwd === void 0) {
    throw new SessionSwitchError(
      409,
      `\u4F1A\u8BDD ${fromSessionId} \u6CA1\u6709\u8BB0\u5F55\u5DE5\u4F5C\u76EE\u5F55\uFF0C\u65E0\u6CD5\u786E\u8BA4\u6240\u5C5E\u5DE5\u4F5C\u533A\u3002\u9700\u5148\u5C06\u8BE5\u4F1A\u8BDD\u6302\u5165\u5DE5\u4F5C\u533A\uFF0C\u518D\u5207\u6362\u4F1A\u8BDD\u3002`
    );
  }
  return resolveWorkspaceFromCwd(deps.workspaces, cwd, fromSessionId, "\u5207\u6362\u4F1A\u8BDD");
}
async function resolveExistingSessionWorkspace(deps, sessionId) {
  if (typeof deps.services.listSessions !== "function") {
    throw new SessionSwitchError(500, "\u5BBF\u4E3B\u672A\u63D0\u4F9B\u4F1A\u8BDD\u5217\u8868\u63A5\u53E3\uFF0C\u65E0\u6CD5\u786E\u8BA4\u5DF2\u6709\u4F1A\u8BDD\u6240\u5C5E\u7684\u5DE5\u4F5C\u533A");
  }
  let cwd;
  try {
    cwd = await lookupSessionCwd(deps.services, sessionId);
  } catch (error) {
    throw new SessionSwitchError(500, `\u8BFB\u53D6\u4F1A\u8BDD\u5217\u8868\u5931\u8D25\uFF1A${reasonOf(error)}`);
  }
  if (cwd === void 0) {
    throw new SessionSwitchError(
      409,
      `\u4F1A\u8BDD ${sessionId} \u6CA1\u6709\u8BB0\u5F55\u5DE5\u4F5C\u76EE\u5F55\uFF0C\u6216\u4E0D\u5728\u4F1A\u8BDD\u5217\u8868\u4E2D\uFF0C\u65E0\u6CD5\u786E\u8BA4\u6240\u5C5E\u5DE5\u4F5C\u533A\uFF1B\u5BBF\u4E3B\u5DF2\u62D2\u7EDD\u63A5\u5165\u3002`
    );
  }
  return resolveWorkspaceFromCwd(deps.workspaces, cwd, sessionId, "\u63A5\u5165\u5355\u4F1A\u8BDD\u843D\u70B9");
}
function readSessionSettings(agent, services) {
  const servicePreset = services.agentPresets?.presetForSession(agent.session);
  const agentPreset = typeof servicePreset === "string" && servicePreset !== "" ? servicePreset : sessionHeaderPreset(agent);
  if (services.permissionPresets === void 0) {
    throw new SessionSwitchError(500, "\u5BBF\u4E3B\u672A\u63D0\u4F9B\u6743\u9650\u9884\u8BBE\u670D\u52A1\uFF0C\u65E0\u6CD5\u8BFB\u53D6\u4E0E\u590D\u5236\u4F1A\u8BDD\u6743\u9650");
  }
  const permission = services.permissionPresets.current(agent.session);
  const current = agent.model?.current?.();
  const model = current === void 0 ? void 0 : {
    provider: current.provider,
    model: current.model,
    ...current.reasoningEffort === void 0 ? {} : { reasoningEffort: current.reasoningEffort }
  };
  return {
    ...agentPreset === void 0 ? {} : { agentPreset },
    permission,
    ...model === void 0 ? {} : { model }
  };
}
async function waitIdle(agent, timeoutMs, label) {
  if (typeof agent.whenIdle !== "function") return;
  let timer;
  const timeout = new Promise((_resolve, reject) => {
    timer = setTimeout(() => {
      reject(new SessionSwitchError(
        409,
        `${label}\u4ECD\u5728\u8FD0\u884C\uFF0C\u672A\u80FD\u5728 ${Math.round(timeoutMs / 1e3)} \u79D2\u5185\u7A7A\u95F2\uFF1B\u9700\u7B49\u5F85\u5F53\u524D\u56DE\u5408\u7ED3\u675F\u540E\u518D\u5207\u6362\u3002`
      ));
    }, timeoutMs);
  });
  try {
    await Promise.race([agent.whenIdle(), timeout]);
  } finally {
    if (timer !== void 0) clearTimeout(timer);
  }
}
async function copyPermission(deps, targetAgent, fromPermission) {
  const service = deps.services.permissionPresets;
  if (service === void 0) {
    throw new SessionSwitchError(500, "\u5BBF\u4E3B\u672A\u63D0\u4F9B\u6743\u9650\u9884\u8BBE\u670D\u52A1\uFF0C\u65E0\u6CD5\u590D\u5236\u4F1A\u8BDD\u6743\u9650");
  }
  if (fromPermission === "custom") {
    throw new SessionSwitchError(
      409,
      "\u5F53\u524D\u4F1A\u8BDD\u7684\u6743\u9650\u4E3A\u81EA\u5B9A\u4E49\u7EC4\u5408\uFF0C\u5BBF\u4E3B\u4E0D\u63D0\u4F9B\u81EA\u5B9A\u4E49\u6743\u9650\u7EC4\u5408\u7684\u590D\u5236\u63A5\u53E3\u3002\u9700\u5148\u5728\u539F\u4F1A\u8BDD\u9009\u62E9\u5177\u540D\u6743\u9650\u9884\u8BBE\uFF0C\u518D\u6267\u884C\u5207\u6362\u3002"
    );
  }
  if (fromPermission === "" || fromPermission === void 0) {
    throw new SessionSwitchError(409, "\u5F53\u524D\u4F1A\u8BDD\u6CA1\u6709\u53EF\u8BFB\u53D6\u7684\u6743\u9650\u9884\u8BBE\uFF0C\u65E0\u6CD5\u590D\u5236\u6743\u9650");
  }
  try {
    service.set(targetAgent.session, fromPermission);
  } catch (error) {
    throw new SessionSwitchError(500, `\u590D\u5236\u6743\u9650\u9884\u8BBE\u300C${fromPermission}\u300D\u5931\u8D25\uFF1A${reasonOf(error)}`);
  }
  const applied = service.current(targetAgent.session);
  if (applied !== fromPermission) {
    throw new SessionSwitchError(
      500,
      `\u590D\u5236\u6743\u9650\u9884\u8BBE\u5931\u8D25\uFF1A\u539F\u4F1A\u8BDD\u4E3A\u300C${fromPermission}\u300D\uFF0C\u65B0\u4F1A\u8BDD\u5B9E\u9645\u4E3A\u300C${applied}\u300D`
    );
  }
}
async function copyModel(deps, sessionId, fromModel, warnings) {
  if (fromModel === void 0) {
    warnings.push("\u539F\u4F1A\u8BDD\u6CA1\u6709\u6A21\u578B\u8BB0\u5F55\uFF0C\u65B0\u4F1A\u8BDD\u6CBF\u7528 DSH \u7684\u9ED8\u8BA4\u6A21\u578B\u3002");
    return;
  }
  const selectModel = deps.services.selectModel;
  if (typeof selectModel !== "function") {
    throw new SessionSwitchError(500, "\u5BBF\u4E3B\u672A\u63D0\u4F9B\u6A21\u578B\u9009\u62E9\u63A5\u53E3\uFF0C\u65E0\u6CD5\u590D\u5236\u4F1A\u8BDD\u6A21\u578B");
  }
  try {
    await selectModel({ sessionId, ...fromModel });
  } catch (error) {
    throw new SessionSwitchError(500, `\u590D\u5236\u6A21\u578B ${modelText(fromModel)} \u5931\u8D25\uFF1A${reasonOf(error)}`);
  }
}
function handoffMessage(text2, state) {
  return buildCopreeEventMessage(
    { seq: state.cursor, kind: "session_handoff" },
    text2,
    {
      ...state.endpointId === void 0 ? {} : { endpointId: state.endpointId },
      ...state.agentId === void 0 ? {} : { agentId: state.agentId }
    }
  );
}
async function runSessionSwitch(deps, targetSessionId) {
  const fromSessionId = deps.landings.sessionId.trim();
  if (fromSessionId === "") {
    throw new SessionSwitchError(409, "\u5F53\u524D\u843D\u70B9\u672A\u7ED1\u5B9A\u5DF2\u6709\u5355\u4F1A\u8BDD\uFF1B\u4FDD\u5B58\u843D\u70B9\u540E\u6309\u914D\u7F6E\u65B0\u5EFA\u4F1A\u8BDD\u3002");
  }
  const target = targetSessionId.trim();
  const warnings = [];
  let createdSessionId;
  let committed = false;
  try {
    await deps.loop.pause();
    const oldAgent = await resolveAgentOrThrow(deps.services, fromSessionId, "\u5F53\u524D\u4F1A\u8BDD");
    await waitIdle(oldAgent, deps.idleTimeoutMs ?? DEFAULT_IDLE_TIMEOUT_MS, "\u5F53\u524D\u4F1A\u8BDD");
    const current = readSessionSettings(oldAgent, deps.services);
    const workspace = await resolveOldWorkspace(deps, oldAgent, fromSessionId);
    let nextSessionId;
    let targetAgent;
    if (target === "") {
      let created;
      try {
        created = await deps.landings.createSessionForSwitch(current.agentPreset, workspace);
      } catch (error) {
        const failedId = error.sessionId;
        if (typeof failedId === "string" && failedId !== "") createdSessionId = failedId;
        throw new SessionSwitchError(500, `\u65B0\u5EFA\u4F1A\u8BDD\u5931\u8D25\uFF1A${reasonOf(error)}`);
      }
      createdSessionId = created.sessionId;
      nextSessionId = created.sessionId;
      if (!workspaceHas(workspace, nextSessionId)) {
        throw new SessionSwitchError(
          500,
          `\u65B0\u4F1A\u8BDD ${nextSessionId} \u672A\u6302\u5165\u539F\u4F1A\u8BDD\u6240\u5C5E\u5DE5\u4F5C\u533A\u300C${workspaceTitle(workspace)}\u300D\uFF08${workspace.path}\uFF09`
        );
      }
      targetAgent = await resolveAgentOrThrow(deps.services, nextSessionId, "\u65B0\u4F1A\u8BDD");
      const createdSettings = readSessionSettings(targetAgent, deps.services);
      if ((createdSettings.agentPreset ?? "") !== (current.agentPreset ?? "")) {
        throw new SessionSwitchError(
          500,
          `\u65B0\u4F1A\u8BDD\u7684\u6A21\u5F0F\u4E0E\u5F53\u524D\u4F1A\u8BDD\u4E0D\u4E00\u81F4\uFF1A\u5F53\u524D\u4E3A ${presetText(current.agentPreset)}\uFF0C\u65B0\u4F1A\u8BDD\u4E3A ${presetText(createdSettings.agentPreset)}`
        );
      }
      await copyPermission(deps, targetAgent, current.permission ?? "");
      await copyModel(deps, nextSessionId, current.model, warnings);
      targetAgent = await resolveAgentOrThrow(deps.services, nextSessionId, "\u65B0\u4F1A\u8BDD");
      const finalSettings = readSessionSettings(targetAgent, deps.services);
      const diffs = diffSessionSettings(current, finalSettings);
      if (diffs.length > 0) {
        throw new SessionSwitchError(500, `\u65B0\u4F1A\u8BDD\u8BBE\u7F6E\u6838\u5BF9\u5931\u8D25\uFF1A${diffs.join("\uFF1B")}`);
      }
      if (typeof targetAgent.inject !== "function") {
        throw new SessionSwitchError(500, "\u5BBF\u4E3B\u672A\u63D0\u4F9B\u4E0D\u5524\u9192\u7684\u4F1A\u8BDD\u6CE8\u5165\u63A5\u53E3\uFF0C\u65E0\u6CD5\u5199\u5165\u4EA4\u63A5\u6458\u8981");
      }
      const text2 = buildHandoffText({
        fromSessionId,
        cursor: deps.state.cursor,
        recentEvents: deps.loop.recentEvents(),
        workspace: { title: workspace.title, path: workspace.path },
        ...deps.state.agentId === void 0 ? {} : { agentId: deps.state.agentId },
        ...deps.state.endpointId === void 0 ? {} : { endpointId: deps.state.endpointId },
        ...deps.state.agentName === void 0 ? {} : { agentName: deps.state.agentName }
      });
      try {
        targetAgent.inject(handoffMessage(text2, deps.state));
      } catch (error) {
        throw new SessionSwitchError(500, `\u5199\u5165\u4EA4\u63A5\u6458\u8981\u5931\u8D25\uFF1A${reasonOf(error)}`);
      }
    } else {
      nextSessionId = target;
      if (nextSessionId === fromSessionId) {
        return { sessionId: nextSessionId, created: false, warnings };
      }
      if (!workspaceHas(workspace, nextSessionId)) {
        throw new SessionSwitchError(
          409,
          `\u76EE\u6807\u4F1A\u8BDD\u4E0D\u5C5E\u4E8E\u5F53\u524D\u5DE5\u4F5C\u533A\u300C${workspaceTitle(workspace)}\u300D\uFF08${workspace.path}\uFF09\u3002\u540C\u4E00\u53EA AI \u7684\u4F1A\u8BDD\u5FC5\u987B\u5C5E\u4E8E\u540C\u4E00\u5DE5\u4F5C\u533A\uFF0C\u5BBF\u4E3B\u5DF2\u505C\u6B62\u5207\u6362\u3002`
        );
      }
      targetAgent = await resolveAgentOrThrow(deps.services, nextSessionId, "\u76EE\u6807\u4F1A\u8BDD");
      const targetSettings = readSessionSettings(targetAgent, deps.services);
      const diffs = diffSessionSettings(current, targetSettings);
      if (diffs.length > 0) {
        throw new SessionSwitchError(
          409,
          `\u76EE\u6807\u4F1A\u8BDD\u4E0E\u5F53\u524D\u4F1A\u8BDD\u7684\u8BBE\u7F6E\u4E0D\u4E00\u81F4\uFF1A${diffs.join("\uFF1B")}\u3002\u9700\u5148\u5728\u76EE\u6807\u4F1A\u8BDD\u4E2D\u8C03\u6574\u4E3A\u76F8\u540C\u8BBE\u7F6E\uFF0C\u6216\u9009\u62E9\u65B0\u5EFA\u4F1A\u8BDD\u4EE5\u81EA\u52A8\u7EE7\u627F\u5F53\u524D\u8BBE\u7F6E\u3002`
        );
      }
    }
    try {
      await deps.landings.commitSingle(nextSessionId, workspace);
    } catch (error) {
      throw new SessionSwitchError(500, `\u4FDD\u5B58\u843D\u70B9\u5931\u8D25\uFF1A${reasonOf(error)}`);
    }
    committed = true;
    try {
      deps.loop.detachSession?.(fromSessionId);
    } catch {
    }
    warnings.push("\u5355\u4F1A\u8BDD\u8BB0\u5FC6\u63D2\u4EF6\u6309\u4F1A\u8BDD\u4FDD\u5B58\u72B6\u6001\uFF0C\u4E0D\u968F\u672C\u6B21\u5207\u6362\u8FC1\u79FB\uFF1B\u5728\u65B0\u4F1A\u8BDD\u4E2D\u91CD\u65B0\u914D\u7F6E\uFF0C\u6216\u5728\u539F\u4F1A\u8BDD\u4E2D\u5355\u72EC\u5904\u7406\u3002");
    deps.log(`\u4F1A\u8BDD\u5207\u6362\uFF1A${fromSessionId} \u2192 ${nextSessionId}\uFF08${createdSessionId === void 0 ? "\u5DF2\u6709\u4F1A\u8BDD" : "\u65B0\u5EFA\u4F1A\u8BDD"}\uFF09`);
    return { sessionId: nextSessionId, created: createdSessionId !== void 0, warnings };
  } catch (error) {
    if (error instanceof SessionSwitchError) {
      if (createdSessionId !== void 0 && !committed && error.createdSessionId === void 0) {
        throw new SessionSwitchError(
          error.status,
          `${error.message}\uFF08\u65B0\u4F1A\u8BDD ${createdSessionId} \u5DF2\u521B\u5EFA\u4F46\u672A\u542F\u7528\uFF1B\u843D\u70B9\u4FDD\u6301\u539F\u4F1A\u8BDD\uFF09`,
          createdSessionId
        );
      }
      throw error;
    }
    const message = reasonOf(error);
    if (createdSessionId !== void 0 && !committed) {
      throw new SessionSwitchError(
        500,
        `${message}\uFF08\u65B0\u4F1A\u8BDD ${createdSessionId} \u5DF2\u521B\u5EFA\u4F46\u672A\u542F\u7528\uFF1B\u843D\u70B9\u4FDD\u6301\u539F\u4F1A\u8BDD\uFF09`,
        createdSessionId
      );
    }
    throw new SessionSwitchError(500, message);
  } finally {
    deps.loop.resume();
  }
}

// src/runtime.ts
var PLUGIN_NAME = "dsh-copree-perch";
var MAX_EVENTS_PER_FETCH = 50;
var MAX_RETRIES = 2;
function withProxyAvatar(snapshot, key) {
  const url = snapshot.agentAvatarUrl;
  const marker = "/download-avatar/";
  const at = url === void 0 ? -1 : url.indexOf(marker);
  if (url === void 0 || at < 0) return { ...snapshot, baseUrl: "" };
  const filename = url.slice(at + marker.length);
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(filename)) return { ...snapshot, baseUrl: "" };
  const version = snapshot.agentAvatarVersion ?? "";
  const query = `file=${encodeURIComponent(filename)}${version === "" ? "" : "&v=" + encodeURIComponent(version)}`;
  return {
    ...snapshot,
    baseUrl: "",
    agentAvatarUrl: `/${key}/avatar?${query}`
  };
}
function emptySnapshot(config, statePath) {
  return {
    enabled: config.token.length > 0,
    starting: config.token.length > 0,
    baseUrl: "",
    landing: config.landing,
    memory: config.memory,
    sessionId: config.sessionId,
    cursor: 0,
    presetId: config.presetId,
    ring: config.ringEnabled ? "off" : "disabled",
    eventsProcessed: 0,
    toolCount: 0,
    frames: [],
    statePath
  };
}
var PerchRuntime = class {
  key;
  resolved;
  ctx;
  log;
  meta;
  hooks;
  configTail = Promise.resolve();
  store;
  avatar;
  disposers = [];
  loop;
  ring;
  landings;
  started = false;
  disposed = false;
  constructor(ctx, config, log, meta = {}, hooks = {}) {
    this.ctx = ctx;
    this.log = log;
    this.meta = meta;
    this.hooks = hooks;
    this.key = config.pluginKey;
    this.resolved = resolveConfig(config, os.homedir());
    this.store = new StateStore(this.resolved.dataDir);
    this.avatar = new AvatarProxy({
      baseUrl: this.resolved.baseUrl,
      token: this.resolved.token,
      dataDir: this.resolved.dataDir,
      log: this.log
    });
  }
  /** 启动：先登记台账，再建循环；首次启动的「跳过历史事件」不阻塞端点响应。 */
  async start() {
    if (this.started || this.disposed) return;
    this.started = true;
    this.registerRoutes();
    await recordInstance(this.record());
    if (this.resolved.token.length === 0) {
      this.log.warn("\u672A\u914D\u7F6E\u5916\u9A7B\u4EE4\u724C\uFF08token\uFF09\uFF0C\u63D2\u4EF6\u4E0D\u542F\u52A8\uFF1A\u4E8B\u4EF6\u5FAA\u73AF\u4E0E\u54CD\u94C3\u5747\u4E0D\u542F\u52A8\u3002");
      return;
    }
    const mcp = new McpClient({
      baseUrl: this.resolved.baseUrl,
      token: this.resolved.token,
      log: (message) => this.log.info(message)
    });
    const deliverer = new Deliverer({
      agents: this.ctx.agents,
      sessionController: this.ctx.sessionController
    }, (message) => this.log.info(message));
    const profile = new ProfileClient({ baseUrl: this.resolved.baseUrl, token: this.resolved.token });
    const presence = new Presence({
      baseUrl: this.resolved.baseUrl,
      token: this.resolved.token,
      log: { warn: (message) => this.log.warn(message) }
    });
    const landings = new Landings({
      registry: this.ctx.workspaceRegistry,
      sessions: this.ctx.sessionController,
      store: this.store,
      mode: this.resolved.landing,
      memory: this.resolved.memory,
      presetId: this.resolved.presetId,
      ...this.meta.agentId === void 0 ? {} : { agentId: this.meta.agentId },
      ...this.meta.agentName === void 0 ? {} : { agentName: this.meta.agentName },
      sessionId: this.resolved.sessionId,
      workspaceMode: this.resolved.workspaceMode,
      workspaceRoot: this.resolved.workspaceRoot,
      defaultCwd: this.resolved.defaultCwd,
      workspaceTitle: this.resolved.workspaceTitle,
      log: (message) => this.log.info(message),
      ...this.hooks.persistConfig === void 0 ? {} : { persistConfig: this.hooks.persistConfig },
      // 单会话工作区对齐：按会话列表里的 cwd 解析工作区，不激活会话、不加载事件日志。
      resolveWorkspace: async (sessionId) => {
        const current = this.landings;
        if (current === void 0) throw new Error("\u4E8B\u4EF6\u5FAA\u73AF\u5C1A\u672A\u5C31\u7EEA");
        return await resolveExistingSessionWorkspace(this.switchDeps(current), sessionId);
      }
    });
    this.landings = landings;
    this.ring = this.resolved.ringEnabled ? new RingClient({
      baseUrl: this.resolved.baseUrl,
      token: this.resolved.token,
      log: (message) => this.log.info(message),
      onRing: (frame) => this.loop?.handleRing(frame)
    }) : void 0;
    this.loop = new EventLoop({
      ctx: this.ctx,
      mcp,
      profile,
      ring: this.ring,
      store: this.store,
      landings,
      deliverer,
      presence,
      log: this.log,
      presetId: this.resolved.presetId,
      memory: this.resolved.memory,
      pollIntervalMs: this.resolved.pollIntervalMs,
      toolRefreshMs: this.resolved.toolRefreshMs,
      maxEventsPerFetch: MAX_EVENTS_PER_FETCH,
      maxRetries: MAX_RETRIES,
      allowWakeFrame: this.resolved.landing === "per-frame"
    });
    this.log.info(
      `\u6816\u6728\u5B9E\u4F8B\u52A0\u8F7D\uFF1Akey=${this.key} dataDir=${this.resolved.dataDir} workspaceRoot=${this.resolved.workspaceRoot} landing=${this.resolved.landing} workspace=${this.resolved.workspaceMode} memory=${this.resolved.memory}`
    );
    void this.loop.start().then((started) => {
      if (!started || this.disposed) return;
      this.ring?.start();
      return recordInstance(this.record());
    }).catch((error) => {
      this.log.error(`\u6816\u6728\u542F\u52A8\u5F02\u5E38\uFF1A${error instanceof Error ? error.stack ?? error.message : String(error)}`);
    });
  }
  /** 停止：先摘端点，再停循环，最后移除台账；数据目录保留，重新接入可复用历史。 */
  async stop() {
    this.disposed = true;
    for (const dispose of this.disposers.splice(0)) {
      try {
        dispose();
      } catch {
      }
    }
    const current = this.loop;
    this.loop = void 0;
    this.ring = void 0;
    this.landings = void 0;
    try {
      await current?.stop();
    } catch (error) {
      this.log.warn(`\u505C\u6B62\u5B9E\u4F8B\u5931\u8D25\uFF1A${error instanceof Error ? error.message : String(error)}`);
    }
    await removeInstanceRecord(this.key);
  }
  record() {
    const state = this.landings?.agentState;
    const agentId = state?.agentId ?? this.meta.agentId;
    const endpointId = state?.endpointId ?? this.meta.endpointId;
    const agentName = state?.agentName ?? this.meta.agentName;
    return {
      key: this.key,
      dataDir: this.resolved.dataDir,
      statusPath: `/${this.key}/status`,
      configPath: `/${this.key}/config`,
      landing: state?.landing ?? this.resolved.landing,
      memory: state?.memory ?? this.resolved.memory,
      sessionId: this.landings?.sessionId ?? this.resolved.sessionId,
      ...agentId === void 0 ? {} : { agentId },
      ...endpointId === void 0 ? {} : { endpointId },
      ...agentName === void 0 || agentName === "" ? {} : { agentName },
      updatedAt: (/* @__PURE__ */ new Date()).toISOString()
    };
  }
  snapshot() {
    const fallback = emptySnapshot(this.resolved, this.store.agentPath);
    if (this.loop === void 0) return withProxyAvatar(fallback, this.key);
    return withProxyAvatar({
      enabled: this.resolved.token.length > 0,
      baseUrl: "",
      presetId: this.resolved.presetId,
      ring: this.ring?.status ?? (this.resolved.ringEnabled ? "off" : "disabled"),
      ...this.ring?.lastFrameAtIso === void 0 ? {} : { ringLastFrameAt: this.ring.lastFrameAtIso },
      ...this.ring?.lastErrorText === void 0 ? {} : { ringLastError: this.ring.lastErrorText },
      statePath: this.store.agentPath,
      ...this.loop.snapshot()
    }, this.key);
  }
  statusPayload(warnings = []) {
    return statusPayload(PLUGIN_NAME, this.snapshot(), {
      tokenConfigured: this.resolved.token.length > 0,
      presetId: this.resolved.presetId
    }, warnings);
  }
  registerRoutes() {
    const register = (path, handler, label) => {
      this.disposers.push(this.ctx.webServer.register({ kind: "exact", path, handler }));
      this.log.info(`${label}\uFF1A${path}`);
    };
    register(`/${this.key}/status`, (_req, res) => {
      writeJson(res, 200, this.statusPayload());
    }, "\u72B6\u6001\u7AEF\u70B9");
    register(`/${this.key}/panel`, (_req, res) => {
      res.writeHead(200, {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-store"
      });
      res.end(renderPanelHtml(this.snapshot()));
    }, "\u9762\u677F");
    register(`/${this.key}/config`, (req, res) => {
      void this.handleConfig(req, res);
    }, "\u843D\u70B9\u5199\u5165");
    register(`/${this.key}/avatar`, (req, res) => {
      if (this.loop === void 0) {
        writeJson(res, 503, { ok: false, reason: "\u4E8B\u4EF6\u5FAA\u73AF\u5C1A\u672A\u542F\u52A8" });
        return;
      }
      void this.avatar.handle(req, res, async () => {
        await this.loop?.refreshProfile();
      });
    }, "\u5934\u50CF\u4EE3\u7406");
  }
  /** 写接口串行执行：同一实例上的两次保存与切换不会交错修改落点与会话设置。 */
  handleConfig(req, res) {
    const run = this.configTail.then(
      () => this.applyConfig(req, res),
      () => this.applyConfig(req, res)
    );
    this.configTail = run.then(() => void 0, () => void 0);
    return run.catch((error) => {
      if (!res.headersSent) {
        writeJson(res, 500, { ok: false, reason: error instanceof Error ? error.message : String(error) });
      }
    });
  }
  async applyConfig(req, res) {
    if (this.disposed) {
      writeJson(res, 503, { ok: false, reason: "\u5B9E\u4F8B\u5DF2\u505C\u6B62" });
      return;
    }
    let body;
    try {
      body = await readJsonBody(req);
    } catch {
      writeJson(res, 400, { ok: false, reason: "\u8BF7\u6C42\u4F53\u4E0D\u662F\u5408\u6CD5 JSON" });
      return;
    }
    const parsed = parseLandingPatch(body);
    if (!parsed.ok) {
      writeJson(res, 400, { ok: false, reason: parsed.reason });
      return;
    }
    const landings = this.landings;
    if (landings === void 0) {
      writeJson(res, 503, { ok: false, reason: "\u4E8B\u4EF6\u5FAA\u73AF\u5C1A\u672A\u542F\u52A8" });
      return;
    }
    const patch = parsed.patch;
    const currentMode = landings.agentState.landing;
    const currentSession = landings.sessionId.trim();
    const switchSession = currentMode === "single" && currentSession !== "" && patch.mode === "single" && patch.sessionId.trim() !== currentSession;
    let warnings = [];
    try {
      if (switchSession) {
        const outcome = await runSessionSwitch(this.switchDeps(landings), patch.sessionId);
        warnings = outcome.warnings;
      } else {
        let workspace;
        if (patch.mode === "single" && patch.sessionId.trim() !== "") {
          workspace = await resolveExistingSessionWorkspace(
            this.switchDeps(landings),
            patch.sessionId.trim()
          );
        }
        await landings.reconfigure({ mode: patch.mode, sessionId: patch.sessionId }, workspace);
      }
    } catch (error) {
      if (error instanceof SessionSwitchError) {
        this.log.warn(`\u5207\u6362\u4F1A\u8BDD\u5931\u8D25\uFF1A${error.message}`);
        writeJson(res, error.status, {
          ok: false,
          reason: error.message,
          ...error.createdSessionId === void 0 ? {} : { createdSessionId: error.createdSessionId }
        });
        return;
      }
      this.log.warn(`\u843D\u70B9\u5199\u5165\u5931\u8D25\uFF1A${error instanceof Error ? error.message : String(error)}`);
      writeJson(res, 500, { ok: false, reason: error instanceof Error ? error.message : String(error) });
      return;
    }
    this.resolved.landing = landings.agentState.landing;
    this.resolved.sessionId = landings.sessionId;
    this.log.info(
      "\u843D\u70B9\u5207\u6362\uFF1Alanding=" + landings.agentState.landing + (landings.sessionId === "" ? "" : " sessionId=" + landings.sessionId) + (switchSession ? "\uFF08\u4F1A\u8BDD\u5207\u6362\u4E8B\u52A1\uFF09" : "")
    );
    try {
      await recordInstance(this.record());
    } catch {
    }
    writeJson(res, 200, this.statusPayload(warnings));
  }
  /** 装配切换事务需要的宿主服务；缺失权限预设或模型接口时由事务明确拒绝。 */
  switchDeps(landings) {
    const loop = this.loop;
    if (loop === void 0) throw new SessionSwitchError(503, "\u4E8B\u4EF6\u5FAA\u73AF\u5C1A\u672A\u542F\u52A8");
    const getService = (name2) => {
      const ctx = this.ctx;
      try {
        if (typeof ctx.get === "function") {
          const value = ctx.get(name2);
          if (value !== void 0) return value;
        }
      } catch {
      }
      return ctx[name2];
    };
    const permissionPresets = getService("permissionPresets");
    const agentPresets = getService("agentPresets");
    const controller = this.ctx.sessionController;
    const selectModel = controller.selectModel;
    return {
      landings,
      loop: {
        pause: async () => {
          await loop.pause();
          if (this.disposed) throw new SessionSwitchError(503, "\u5B9E\u4F8B\u5DF2\u505C\u6B62");
        },
        resume: () => loop.resume(),
        recentEvents: () => loop.recentEvents(),
        detachSession: (sessionId) => {
          loop.detachSession(sessionId);
        }
      },
      workspaces: {
        resolveByPath: async (path) => {
          const registry = this.ctx.workspaceRegistry;
          if (typeof registry.resolveByPath !== "function") {
            throw new SessionSwitchError(500, "\u5BBF\u4E3B\u672A\u63D0\u4F9B\u6309\u8DEF\u5F84\u67E5\u8BE2\u5DE5\u4F5C\u533A\u7684\u63A5\u53E3\uFF0C\u65E0\u6CD5\u786E\u8BA4\u65B0\u4F1A\u8BDD\u5C5E\u4E8E\u540C\u4E00\u5DE5\u4F5C\u533A");
          }
          return await registry.resolveByPath(path);
        }
      },
      services: {
        resolveAgent: (sessionId) => controller.resolveAgent(sessionId),
        ...typeof selectModel === "function" ? { selectModel: (request) => selectModel.call(controller, request) } : {},
        ...typeof controller.list === "function" ? {
          listSessions: async () => {
            const result = await controller.list({});
            return result.items.map((item) => {
              const record = item;
              return {
                sessionId: typeof record.sessionId === "string" ? record.sessionId : "",
                ...typeof record.cwd === "string" ? { cwd: record.cwd } : {}
              };
            }).filter((item) => item.sessionId !== "");
          }
        } : {},
        ...permissionPresets === void 0 ? {} : { permissionPresets },
        ...agentPresets === void 0 ? {} : { agentPresets }
      },
      log: (message) => this.log.info(message),
      state: {
        get cursor() {
          return landings.agentState.cursor;
        },
        get agentId() {
          return landings.agentState.agentId;
        },
        get endpointId() {
          return landings.agentState.endpointId;
        },
        get agentName() {
          return landings.agentState.agentName;
        }
      }
    };
  }
};

// src/managed.ts
import { chmod, mkdir as mkdir5, readFile as readFile4, rename as rename2, writeFile as writeFile4 } from "node:fs/promises";
import { homedir as homedir2 } from "node:os";
import { dirname, join as join5 } from "node:path";
var MANAGED_STORE_VERSION = 1;
var KEY_PATTERN = /^[a-z0-9][a-z0-9-]*$/;
function managerStorePath(home = homedir2(), dshHome) {
  const root = (dshHome ?? process.env.DSH_HOME ?? "").trim() || join5(home, ".dsh");
  return join5(root, "copree-perch", "instances.json");
}
function instanceKeyForAgent(agentId) {
  return `copree-perch-${agentId}`;
}
function defaultManagedInstance(key, baseUrl, token) {
  return {
    key,
    baseUrl: normalizeCopreeBaseUrl(baseUrl),
    token: token.trim(),
    landing: "per-frame",
    memory: "platform",
    ringEnabled: true,
    presetId: "",
    sessionId: "",
    workspaceMode: "dedicated",
    workspaceRoot: "",
    defaultCwd: "",
    workspaceTitle: "",
    pollIntervalMs: 2e3,
    toolRefreshMs: 6e4
  };
}
function toRuntimeConfig(instance) {
  return {
    pluginKey: instance.key,
    baseUrl: instance.baseUrl,
    token: instance.token,
    dataDir: instance.dataDir ?? "",
    pollIntervalMs: instance.pollIntervalMs,
    ringEnabled: instance.ringEnabled,
    presetId: instance.presetId,
    landing: instance.landing,
    sessionId: instance.sessionId,
    memory: instance.memory,
    workspaceMode: instance.workspaceMode,
    workspaceRoot: instance.workspaceRoot,
    defaultCwd: instance.defaultCwd,
    workspaceTitle: instance.workspaceTitle,
    toolRefreshMs: instance.toolRefreshMs
  };
}
function instanceFromLegacyConfig(config, home) {
  const key = (config.pluginKey ?? "").trim() || "copree-perch";
  const resolved = resolveConfig({ ...config, pluginKey: key }, home);
  return {
    key,
    baseUrl: resolved.baseUrl,
    token: resolved.token,
    landing: resolved.landing,
    memory: resolved.memory,
    ringEnabled: resolved.ringEnabled,
    presetId: resolved.presetId,
    sessionId: resolved.sessionId,
    workspaceMode: resolved.workspaceMode,
    workspaceRoot: config.workspaceRoot.trim(),
    defaultCwd: config.defaultCwd.trim(),
    workspaceTitle: resolved.workspaceTitle,
    pollIntervalMs: resolved.pollIntervalMs,
    toolRefreshMs: resolved.toolRefreshMs,
    ...config.dataDir.trim() === "" ? {} : { dataDir: resolved.dataDir }
  };
}
function isRecord(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function optionalString(value) {
  if (value === void 0) return void 0;
  if (typeof value !== "string") return null;
  return value;
}
function optionalNumber(value) {
  if (value === void 0) return void 0;
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  return value;
}
function parseManagedInstance(raw) {
  if (!isRecord(raw)) return null;
  if (typeof raw.key !== "string" || !KEY_PATTERN.test(raw.key)) return null;
  if (typeof raw.token !== "string" || raw.token.trim() === "") return null;
  if (typeof raw.baseUrl !== "string" || raw.baseUrl.trim() === "") return null;
  if (raw.landing !== "per-frame" && raw.landing !== "single") return null;
  if (raw.memory !== "platform" && raw.memory !== "local") return null;
  if (raw.workspaceMode !== "dedicated" && raw.workspaceMode !== "default") return null;
  if (typeof raw.ringEnabled !== "boolean") return null;
  const { presetId, sessionId, workspaceRoot, defaultCwd, workspaceTitle: workspaceTitle2 } = raw;
  if (typeof presetId !== "string" || typeof sessionId !== "string" || typeof workspaceRoot !== "string" || typeof defaultCwd !== "string" || typeof workspaceTitle2 !== "string") {
    return null;
  }
  const { pollIntervalMs, toolRefreshMs } = raw;
  if (typeof pollIntervalMs !== "number" || !Number.isFinite(pollIntervalMs) || typeof toolRefreshMs !== "number" || !Number.isFinite(toolRefreshMs)) {
    return null;
  }
  const dataDir = optionalString(raw.dataDir);
  const agentId = optionalNumber(raw.agentId);
  const endpointId = optionalNumber(raw.endpointId);
  const agentName = optionalString(raw.agentName);
  if (dataDir === null || agentId === null || endpointId === null || agentName === null) return null;
  const baseUrl = normalizeCopreeBaseUrl(raw.baseUrl);
  if (baseUrl === "") return null;
  try {
    const parsed = new URL(baseUrl);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (parsed.username !== "" || parsed.password !== "") return null;
  } catch {
    return null;
  }
  return {
    key: raw.key,
    baseUrl,
    token: raw.token.trim(),
    landing: raw.landing,
    memory: raw.memory,
    ringEnabled: raw.ringEnabled,
    presetId,
    sessionId,
    workspaceMode: raw.workspaceMode,
    workspaceRoot,
    defaultCwd,
    workspaceTitle: workspaceTitle2,
    pollIntervalMs,
    toolRefreshMs,
    ...dataDir === void 0 || dataDir === "" ? {} : { dataDir },
    ...agentId === void 0 ? {} : { agentId },
    ...endpointId === void 0 ? {} : { endpointId },
    ...agentName === void 0 || agentName === "" ? {} : { agentName }
  };
}
function parseManagedStore(raw) {
  if (!isRecord(raw) || raw.version !== MANAGED_STORE_VERSION || !Array.isArray(raw.instances)) return null;
  const instances = [];
  const seen = /* @__PURE__ */ new Set();
  for (const item of raw.instances) {
    const parsed = parseManagedInstance(item);
    if (parsed === null || seen.has(parsed.key)) return null;
    seen.add(parsed.key);
    instances.push(parsed);
  }
  return { version: MANAGED_STORE_VERSION, instances };
}
function serializeManagedStore(instances) {
  const store = { version: MANAGED_STORE_VERSION, instances };
  return JSON.stringify(store, null, 2) + "\n";
}
async function readManagedStore(path) {
  let text2;
  try {
    text2 = await readFile4(path, "utf8");
  } catch (error) {
    if (error.code === "ENOENT") return [];
    throw error;
  }
  let raw = null;
  try {
    raw = JSON.parse(text2);
  } catch {
    raw = null;
  }
  const parsed = parseManagedStore(raw);
  if (parsed !== null) return parsed.instances;
  const backup = `${path}.corrupt-${Date.now()}`;
  try {
    await rename2(path, backup);
  } catch {
  }
  return [];
}
async function writeManagedStore(path, instances) {
  await mkdir5(dirname(path), { recursive: true, mode: 448 });
  const temp = `${path}.${process.pid}.tmp`;
  await writeFile4(temp, serializeManagedStore(instances), { encoding: "utf8", mode: 384 });
  await chmod(temp, 384);
  await rename2(temp, path);
}
function validateCopreeBaseUrl(raw) {
  const baseUrl = normalizeCopreeBaseUrl(raw);
  if (baseUrl === "") return { ok: false, reason: "Copree \u5730\u5740\u683C\u5F0F\u4E0D\u6B63\u786E" };
  try {
    const parsed = new URL(baseUrl);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return { ok: false, reason: "Copree \u5730\u5740\u5FC5\u987B\u4F7F\u7528 http \u6216 https" };
    }
    if (parsed.username !== "" || parsed.password !== "") {
      return { ok: false, reason: "Copree \u5730\u5740\u4E0D\u80FD\u5305\u542B\u7528\u6237\u540D\u6216\u5BC6\u7801" };
    }
  } catch {
    return { ok: false, reason: "Copree \u5730\u5740\u683C\u5F0F\u4E0D\u6B63\u786E" };
  }
  return { ok: true, baseUrl };
}
function parseAddInstanceRequest(body, defaultBaseUrl) {
  if (!isRecord(body)) return { ok: false, reason: "\u8BF7\u6C42\u4F53\u5FC5\u987B\u662F\u4E00\u4E2A\u5BF9\u8C61" };
  const token = typeof body.token === "string" ? body.token.trim() : "";
  if (token === "") return { ok: false, reason: "\u7F3A\u5C11\u5916\u9A7B\u4EE4\u724C" };
  if (token.length > 256) return { ok: false, reason: "\u5916\u9A7B\u4EE4\u724C\u8FC7\u957F" };
  if (body.baseUrl !== void 0 && typeof body.baseUrl !== "string") {
    return { ok: false, reason: "Copree \u5730\u5740\u683C\u5F0F\u4E0D\u6B63\u786E" };
  }
  const rawBase = typeof body.baseUrl === "string" ? body.baseUrl.trim() : "";
  const validated = validateCopreeBaseUrl(rawBase === "" ? defaultBaseUrl : rawBase);
  if (!validated.ok) return validated;
  if (body.presetId !== void 0 && typeof body.presetId !== "string") {
    return { ok: false, reason: "\u6A21\u5F0F\u5FC5\u987B\u662F\u5B57\u7B26\u4E32" };
  }
  if (body.workspaceTitle !== void 0 && typeof body.workspaceTitle !== "string") {
    return { ok: false, reason: "\u5DE5\u4F5C\u533A\u540D\u79F0\u5FC5\u987B\u662F\u5B57\u7B26\u4E32" };
  }
  const presetId = typeof body.presetId === "string" ? body.presetId.trim() : "";
  if (presetId.length > 120) return { ok: false, reason: "\u6A21\u5F0F\u6807\u8BC6\u8FC7\u957F" };
  const workspaceTitle2 = typeof body.workspaceTitle === "string" ? body.workspaceTitle.trim() : "";
  if (workspaceTitle2.length > 80) return { ok: false, reason: "\u5DE5\u4F5C\u533A\u540D\u79F0\u8FC7\u957F\uFF08\u6700\u591A 80 \u5B57\uFF09" };
  return { ok: true, baseUrl: validated.baseUrl, token, presetId, workspaceTitle: workspaceTitle2 };
}
function managerSettingsPath(home = homedir2(), dshHome) {
  const root = (dshHome ?? process.env.DSH_HOME ?? "").trim() || join5(home, ".dsh");
  return join5(root, "copree-perch", "settings.json");
}
function parseManagerSettings(raw) {
  if (!isRecord(raw) || typeof raw.baseUrl !== "string") return null;
  const validated = validateCopreeBaseUrl(raw.baseUrl);
  return validated.ok ? { baseUrl: validated.baseUrl } : null;
}
function serializeManagerSettings(settings) {
  return JSON.stringify({ baseUrl: settings.baseUrl }, null, 2) + "\n";
}
async function readManagerSettings(path) {
  let text2;
  try {
    text2 = await readFile4(path, "utf8");
  } catch (error) {
    if (error.code === "ENOENT") return null;
    throw error;
  }
  let raw = null;
  try {
    raw = JSON.parse(text2);
  } catch {
    raw = null;
  }
  return parseManagerSettings(raw);
}
async function writeManagerSettings(path, settings) {
  await mkdir5(dirname(path), { recursive: true, mode: 448 });
  const temp = `${path}.${process.pid}.tmp`;
  await writeFile4(temp, serializeManagerSettings(settings), { encoding: "utf8", mode: 384 });
  await chmod(temp, 384);
  await rename2(temp, path);
}
function findDuplicateInstance(instances, candidate) {
  const token = candidate.token.trim();
  return instances.find((item) => item.token === token || candidate.agentId !== void 0 && item.agentId === candidate.agentId || candidate.endpointId !== void 0 && item.endpointId === candidate.endpointId);
}
function withInstanceLanding(instance, change) {
  return { ...instance, landing: change.landing, sessionId: change.sessionId };
}
async function persistInstanceLanding(path, key, change) {
  const instances = await readManagedStore(path);
  const index = instances.findIndex((item) => item.key === key);
  if (index < 0) throw new Error(`\u5B9E\u4F8B ${key} \u4E0D\u5728\u7BA1\u7406\u5668\u914D\u7F6E\u4E2D`);
  const next = instances.map((item, at) => at === index ? withInstanceLanding(item, change) : item);
  await writeManagedStore(path, next);
}
function parseRemoveInstanceRequest(body) {
  if (!isRecord(body) || typeof body.key !== "string") return null;
  const key = body.key.trim();
  if (!KEY_PATTERN.test(key)) return null;
  return { key };
}

// src/index.ts
var name = "dsh-copree-perch";
var inject = ["sessionController", "agents", "webServer", "workspaceRegistry"];
var DEFAULT_BASE_URL = "http://127.0.0.1:5228";
var SESSION_ROUTE = "/copree-perch/sessions";
var INSTANCES_ROUTE = "/copree-perch/instances";
var SETTINGS_ROUTE = "/copree-perch/settings";
function reasonOf2(error) {
  return error instanceof Error ? error.message : String(error);
}
function isJsonRequest(req) {
  const headers = req.headers;
  const raw = headers?.["content-type"];
  const value = Array.isArray(raw) ? raw[0] : raw;
  return (String(value ?? "").split(";").at(0) ?? "").trim().toLowerCase() === "application/json";
}
function apply(ctx, config) {
  const log = ctx.logger("copree-perch-manager");
  const entry = resolveConfig(config, os2.homedir());
  const entryKey = (config.pluginKey ?? "").trim() || "copree-perch";
  if (entryKey !== "copree-perch") {
    log.info(`\u6761\u76EE ${entryKey} \u7531\u7BA1\u7406\u5668\u63A5\u7BA1\uFF0C\u4E0D\u518D\u5355\u72EC\u542F\u52A8\u3002`);
    return;
  }
  const baseUrl = normalizeCopreeBaseUrl(config.baseUrl.trim() || DEFAULT_BASE_URL);
  const storePath = managerStorePath(os2.homedir());
  const settingsPath = managerSettingsPath(os2.homedir());
  let unifiedBaseUrl = baseUrl;
  const runtimes = /* @__PURE__ */ new Map();
  let disposed = false;
  let mutationTail = Promise.resolve();
  const withMutation = (task) => {
    const run = mutationTail.then(task, task);
    mutationTail = run.then(() => void 0, () => void 0);
    return run;
  };
  ctx.effect(() => ctx.logger.exporter({
    levels: { default: 2 },
    export: (message) => {
      if (!message.name.startsWith("copree-perch")) return;
      const text2 = message.args.map((arg) => typeof arg === "string" ? arg : JSON.stringify(arg)).join(" ");
      process.stdout.write(`[${message.name}] ${text2}
`);
    }
  }), "copree-perch: console log");
  const createRuntime = (instance) => new PerchRuntime(
    ctx,
    toRuntimeConfig(instance),
    ctx.logger(instance.key),
    {
      agentId: instance.agentId,
      endpointId: instance.endpointId,
      agentName: instance.agentName
    },
    {
      // 与增删实例共用一条串行队列：落点回写不会覆盖同时进行的实例增删。
      persistConfig: (change) => withMutation(
        () => persistInstanceLanding(storePath, instance.key, change)
      )
    }
  );
  const startInstance = async (instance) => {
    const runtime = createRuntime(instance);
    runtimes.set(instance.key, runtime);
    try {
      await runtime.start();
    } catch (error) {
      runtimes.delete(instance.key);
      await runtime.stop().catch(() => void 0);
      throw error;
    }
    return runtime;
  };
  const ready = (async () => {
    try {
      const saved = await readManagerSettings(settingsPath);
      if (saved !== null) unifiedBaseUrl = saved.baseUrl;
    } catch (error) {
      log.warn(`\u8BFB\u53D6\u7BA1\u7406\u5668\u8BBE\u7F6E\u5931\u8D25\uFF0C\u4F7F\u7528 Cordis \u914D\u7F6E\u5730\u5740\uFF1A${reasonOf2(error)}`);
    }
    let instances = await readManagedStore(storePath);
    if (instances.length === 0 && entry.token.length > 0) {
      const migrated = instanceFromLegacyConfig(config, os2.homedir());
      const record = (await listInstances()).find((item) => item.key === migrated.key);
      if (record !== void 0) {
        if (record.agentId !== void 0) migrated.agentId = record.agentId;
        if (record.endpointId !== void 0) migrated.endpointId = record.endpointId;
        if (record.agentName !== void 0) migrated.agentName = record.agentName;
      }
      instances = [migrated];
      await writeManagedStore(storePath, instances);
      log.info(`\u65E7\u6761\u76EE\u914D\u7F6E\u5DF2\u8FC1\u5165\u7BA1\u7406\u5668\uFF1A${migrated.key}`);
    } else if (instances.length > 0 && entry.token.length > 0) {
      log.info("\u7BA1\u7406\u5668\u914D\u7F6E\u5DF2\u5B58\u5728\uFF0C\u5FFD\u7565 Cordis \u914D\u7F6E\u4E2D\u7684\u65E7 token \u5B57\u6BB5\u3002");
    }
    for (const instance of instances) {
      if (disposed) return;
      try {
        await startInstance(instance);
      } catch (error) {
        log.error(`\u6062\u590D\u5B9E\u4F8B ${instance.key} \u5931\u8D25\uFF1A${reasonOf2(error)}`);
      }
    }
    const active = new Set(instances.map((item) => item.key));
    const stale = (await listInstances()).filter((item) => !active.has(item.key));
    await Promise.all(stale.map((item) => removeInstanceRecord(item.key)));
  })().catch((error) => {
    log.error(`\u7BA1\u7406\u5668\u521D\u59CB\u5316\u5931\u8D25\uFF1A${reasonOf2(error)}`);
  });
  const handleAdd = (req, res) => withMutation(async () => {
    await ready;
    if (!isJsonRequest(req)) {
      writeJson(res, 415, { ok: false, reason: "\u8BF7\u6C42\u4F53\u5FC5\u987B\u4F7F\u7528 application/json" });
      return;
    }
    let body;
    try {
      body = await readJsonBody(req);
    } catch {
      writeJson(res, 400, { ok: false, reason: "\u8BF7\u6C42\u4F53\u4E0D\u662F\u5408\u6CD5 JSON" });
      return;
    }
    const parsed = parseAddInstanceRequest(body, unifiedBaseUrl);
    if (!parsed.ok) {
      writeJson(res, 400, { ok: false, reason: parsed.reason });
      return;
    }
    if (parsed.presetId !== "") {
      const settings = await readSettings();
      if (settings.presets.length > 0 && !settings.presets.some((preset) => preset.id === parsed.presetId)) {
        writeJson(res, 400, { ok: false, reason: `\u6A21\u5F0F ${parsed.presetId} \u4E0D\u5728\u5BBF\u4E3B\u53EF\u7528\u6A21\u5F0F\u4E2D` });
        return;
      }
    }
    const instances = await readManagedStore(storePath);
    let profile;
    try {
      profile = await new ProfileClient({ baseUrl: parsed.baseUrl, token: parsed.token }).fetch();
    } catch (error) {
      const message = reasonOf2(error);
      const rejected = /HTTP (401|403)\b/.test(message);
      writeJson(res, rejected ? 401 : 502, {
        ok: false,
        reason: rejected ? "\u5916\u9A7B\u4EE4\u724C\u65E0\u6548\u6216\u5DF2\u64A4\u9500" : `\u65E0\u6CD5\u8FDE\u63A5 Copree \u670D\u52A1\uFF1A${message}`
      });
      return;
    }
    const duplicate = findDuplicateInstance(instances, {
      token: parsed.token,
      agentId: profile.identity.id,
      endpointId: profile.endpoint.id
    });
    if (duplicate !== void 0) {
      writeJson(res, 409, {
        ok: false,
        reason: `\u8FD9\u53EA AI \u5DF2\u63A5\u5165\u6816\u6728\uFF08${duplicate.agentName ?? duplicate.key}\uFF09\u3002\u9700\u8981\u66F4\u6362\u4EE4\u724C\u65F6\uFF0C\u5148\u79FB\u9664\u8BE5\u5B9E\u4F8B\u518D\u91CD\u65B0\u6DFB\u52A0\u3002`
      });
      return;
    }
    const key = instanceKeyForAgent(profile.identity.id);
    const instance = {
      ...defaultManagedInstance(key, parsed.baseUrl, parsed.token),
      presetId: parsed.presetId,
      workspaceTitle: parsed.workspaceTitle,
      agentId: profile.identity.id,
      endpointId: profile.endpoint.id,
      agentName: profile.identity.name
    };
    const next = [...instances, instance];
    try {
      await writeManagedStore(storePath, next);
      await startInstance(instance);
    } catch (error) {
      try {
        await writeManagedStore(storePath, instances);
      } catch {
      }
      const failed = runtimes.get(key);
      if (failed !== void 0) {
        runtimes.delete(key);
        await failed.stop().catch(() => void 0);
      }
      writeJson(res, 500, { ok: false, reason: `\u4FDD\u5B58\u5B9E\u4F8B\u5931\u8D25\uFF1A${reasonOf2(error)}` });
      return;
    }
    log.info(`\u5B9E\u4F8B\u5DF2\u6DFB\u52A0\uFF1Akey=${key} agent=${profile.identity.id} endpoint=${profile.endpoint.id}`);
    writeJson(res, 201, { ok: true, key });
  });
  const handleRemove = (req, res) => withMutation(async () => {
    await ready;
    if (!isJsonRequest(req)) {
      writeJson(res, 415, { ok: false, reason: "\u8BF7\u6C42\u4F53\u5FC5\u987B\u4F7F\u7528 application/json" });
      return;
    }
    let body;
    try {
      body = await readJsonBody(req);
    } catch {
      writeJson(res, 400, { ok: false, reason: "\u8BF7\u6C42\u4F53\u4E0D\u662F\u5408\u6CD5 JSON" });
      return;
    }
    const parsed = parseRemoveInstanceRequest(body);
    if (parsed === null) {
      writeJson(res, 400, { ok: false, reason: "\u7F3A\u5C11\u6709\u6548\u7684\u5B9E\u4F8B\u6807\u8BC6" });
      return;
    }
    const instances = await readManagedStore(storePath);
    if (!instances.some((item) => item.key === parsed.key)) {
      writeJson(res, 404, { ok: false, reason: "\u5B9E\u4F8B\u4E0D\u5B58\u5728" });
      return;
    }
    const next = instances.filter((item) => item.key !== parsed.key);
    try {
      await writeManagedStore(storePath, next);
    } catch (error) {
      writeJson(res, 500, { ok: false, reason: `\u4FDD\u5B58\u5B9E\u4F8B\u914D\u7F6E\u5931\u8D25\uFF1A${reasonOf2(error)}` });
      return;
    }
    const runtime = runtimes.get(parsed.key);
    if (runtime !== void 0) {
      runtimes.delete(parsed.key);
      await runtime.stop().catch((error) => {
        log.warn(`\u505C\u6B62\u5B9E\u4F8B ${parsed.key} \u5931\u8D25\uFF1A${reasonOf2(error)}`);
      });
    } else {
      await removeInstanceRecord(parsed.key);
    }
    log.info(`\u5B9E\u4F8B\u5DF2\u79FB\u9664\uFF1Akey=${parsed.key}\uFF08\u6570\u636E\u76EE\u5F55\u4FDD\u7559\uFF09`);
    writeJson(res, 200, { ok: true });
  });
  const readSettings = async () => {
    const service = typeof ctx.get === "function" ? ctx.get("agentPresets") : void 0;
    const presets = [];
    let defaultPresetId = "";
    if (service !== void 0 && typeof service.list === "function") {
      try {
        const rows = await service.list();
        for (const row of Array.isArray(rows) ? rows : []) {
          if (row === null || typeof row !== "object") continue;
          const item = row;
          if (typeof item.id !== "string" || item.id.trim() === "" || item.broken !== void 0) continue;
          presets.push({
            id: item.id,
            name: typeof item.name === "string" && item.name.trim() !== "" ? item.name : item.id,
            ...typeof item.description === "string" && item.description.trim() !== "" ? { description: item.description } : {}
          });
        }
        if (typeof service.defaultId === "string") defaultPresetId = service.defaultId;
      } catch (error) {
        log.warn(`\u8BFB\u53D6\u5BBF\u4E3B\u6A21\u5F0F\u6E05\u5355\u5931\u8D25\uFF1A${reasonOf2(error)}`);
      }
    }
    return { baseUrl: unifiedBaseUrl, presets, defaultPresetId };
  };
  const handleSettings = (req, res) => withMutation(async () => {
    await ready;
    if (!isJsonRequest(req)) {
      writeJson(res, 415, { ok: false, reason: "\u8BF7\u6C42\u4F53\u5FC5\u987B\u4F7F\u7528 application/json" });
      return;
    }
    let body;
    try {
      body = await readJsonBody(req);
    } catch {
      writeJson(res, 400, { ok: false, reason: "\u8BF7\u6C42\u4F53\u4E0D\u662F\u5408\u6CD5 JSON" });
      return;
    }
    if (body === null || typeof body !== "object" || Array.isArray(body) || typeof body.baseUrl !== "string") {
      writeJson(res, 400, { ok: false, reason: "\u7F3A\u5C11 Copree \u5730\u5740" });
      return;
    }
    const validated = validateCopreeBaseUrl(body.baseUrl);
    if (!validated.ok) {
      writeJson(res, 400, { ok: false, reason: validated.reason });
      return;
    }
    const nextBaseUrl = validated.baseUrl;
    const previousBaseUrl = unifiedBaseUrl;
    if (nextBaseUrl === previousBaseUrl) {
      writeJson(res, 200, { ok: true, baseUrl: nextBaseUrl, warnings: [] });
      return;
    }
    const instances = await readManagedStore(storePath);
    const next = instances.map((item) => item.baseUrl === nextBaseUrl ? item : { ...item, baseUrl: nextBaseUrl });
    try {
      await writeManagerSettings(settingsPath, { baseUrl: nextBaseUrl });
      try {
        await writeManagedStore(storePath, next);
      } catch (error) {
        await writeManagerSettings(settingsPath, { baseUrl: previousBaseUrl }).catch(() => void 0);
        throw error;
      }
    } catch (error) {
      writeJson(res, 500, { ok: false, reason: `\u4FDD\u5B58\u7EDF\u4E00\u5730\u5740\u5931\u8D25\uFF1A${reasonOf2(error)}` });
      return;
    }
    unifiedBaseUrl = nextBaseUrl;
    const warnings = [];
    for (const item of next) {
      if (item.baseUrl !== nextBaseUrl) continue;
      const runtime = runtimes.get(item.key);
      if (runtime === void 0) continue;
      runtimes.delete(item.key);
      await runtime.stop().catch((error) => {
        log.warn(`\u505C\u6B62\u5B9E\u4F8B ${item.key} \u5931\u8D25\uFF1A${reasonOf2(error)}`);
      });
    }
    for (const item of next) {
      if (disposed) break;
      if (runtimes.has(item.key)) continue;
      try {
        await startInstance(item);
      } catch (error) {
        warnings.push(`\u5B9E\u4F8B ${item.key} \u91CD\u542F\u5931\u8D25\uFF1A${reasonOf2(error)}`);
        log.error(`\u7EDF\u4E00\u5730\u5740\u751F\u6548\u540E\u91CD\u542F\u5B9E\u4F8B ${item.key} \u5931\u8D25\uFF1A${reasonOf2(error)}`);
      }
    }
    log.info(`\u7EDF\u4E00 Copree \u5730\u5740\u5DF2\u66F4\u65B0\uFF1A${nextBaseUrl}\uFF0C\u5DF2\u540C\u6B65 ${next.length} \u4E2A\u5B9E\u4F8B`);
    writeJson(res, 200, { ok: true, baseUrl: nextBaseUrl, warnings });
  });
  ctx.effect(() => ctx.webServer.register({
    kind: "exact",
    path: SETTINGS_ROUTE,
    handler: (req, res) => {
      const method = req.method ?? "GET";
      if (method === "GET") {
        void (async () => {
          try {
            await ready;
            writeJson(res, 200, { ok: true, ...await readSettings() });
          } catch (error) {
            writeJson(res, 500, { ok: false, reason: reasonOf2(error) });
          }
        })();
        return;
      }
      if (method === "POST" || method === "PUT") {
        void handleSettings(req, res);
        return;
      }
      writeJson(res, 405, { ok: false, reason: "\u53EA\u652F\u6301 GET\u3001POST \u4E0E PUT" });
    }
  }), "copree-perch: settings route");
  ctx.effect(() => ctx.webServer.register({
    kind: "exact",
    path: INSTANCES_ROUTE,
    handler: (req, res) => {
      const method = req.method ?? "GET";
      if (method === "GET") {
        void (async () => {
          await ready;
          writeJson(res, 200, { instances: await listInstances() });
        })();
        return;
      }
      if (method === "POST") {
        void handleAdd(req, res);
        return;
      }
      if (method === "DELETE") {
        void handleRemove(req, res);
        return;
      }
      writeJson(res, 405, { ok: false, reason: "\u53EA\u652F\u6301 GET\u3001POST \u4E0E DELETE" });
    }
  }), "copree-perch: instances route");
  ctx.effect(() => ctx.webServer.register({
    kind: "exact",
    path: SESSION_ROUTE,
    handler: async (_req, res) => {
      const controller = ctx.sessionController;
      if (controller === void 0 || typeof controller.list !== "function") {
        writeJson(res, 501, { ok: false, reason: SESSION_LIST_UNAVAILABLE });
        return;
      }
      try {
        const items = (await controller.list({})).items.map(summaryOfSession).filter((item) => item !== void 0);
        writeJson(res, 200, { sessions: items });
      } catch (error) {
        writeJson(res, 500, { ok: false, reason: reasonOf2(error) });
      }
    }
  }), "copree-perch: sessions route");
  ctx.effect(() => () => {
    disposed = true;
    for (const runtime of runtimes.values()) void runtime.stop();
    runtimes.clear();
  }, "copree-perch: runtimes");
  log.info(`\u7BA1\u7406\u5668\u542F\u52A8\uFF1A\u914D\u7F6E ${storePath}`);
}
export {
  Config,
  apply,
  inject,
  name
};
//# sourceMappingURL=index.js.map
