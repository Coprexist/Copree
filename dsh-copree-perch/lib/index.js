// src/index.ts
import os from "node:os";
import { mkdir as mkdir4, readFile as readFile3, writeFile as writeFile3 } from "node:fs/promises";
import { join as join4 } from "node:path";

// src/config.ts
import z from "@deepseek-ai/schemastery";

// src/paths.ts
function normalizeBaseUrl(baseUrl) {
  return baseUrl.replace(/\/+$/, "");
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

// src/core/store.ts
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import { join } from "node:path";

// src/types.ts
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
    this.agentPath = join(dir, "agent.json");
    this.framesPath = join(dir, "frames.json");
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
      await readFile(this.agentPath, "utf8");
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
      raw = await readFile(file, "utf8");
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
    await mkdir(this.dir, { recursive: true });
    const temp = `${file}.${process.pid}.${Date.now()}.tmp`;
    await writeFile(temp, `${JSON.stringify(value, null, 2)}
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
import { mkdir as mkdir2 } from "node:fs/promises";
import { join as join2 } from "node:path";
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
   * 换落点：改「之后怎么分帧」，不动已有帧的会话映射（`single` 指定会话时，
   * 下一次 ensure 会直接用新会话覆盖那一条记录）。
   *
   * 落点是本进程的运行时状态，改完立即生效——不需要重启，也不需要动
   * cordis.patch.yml（那份清单只决定装哪几只 AI）。
   */
  async reconfigure(change) {
    if (change.mode !== void 0) this.options.mode = change.mode;
    if (change.sessionId !== void 0) this.options.sessionId = change.sessionId;
    this.state = {
      ...this.state,
      landing: this.options.mode,
      sessionId: this.options.sessionId
    };
    await this.options.store.saveAgent(this.state);
  }
  async load() {
    this.firstRun = !await this.options.store.agentExists();
    this.state = await this.options.store.loadAgent(
      this.options.mode,
      this.options.memory,
      this.options.log
    );
    this.frames = await this.options.store.loadFrames(this.options.log);
    if (this.state.sessionId !== void 0) this.options.sessionId = this.state.sessionId;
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
    if (existing !== void 0) return existing;
    if (this.options.mode === "single" && this.options.sessionId.trim() !== "") {
      const now2 = (/* @__PURE__ */ new Date()).toISOString();
      const record2 = {
        sessionId: this.options.sessionId.trim(),
        frameType: "ai",
        status: "idle",
        createdAt: now2,
        updatedAt: now2
      };
      this.frames.frames[key] = record2;
      await this.options.store.saveFrames(this.frames);
      this.options.log(`single \u843D\u70B9\u4F7F\u7528\u5DF2\u6709\u4F1A\u8BDD ${record2.sessionId}`);
      return record2;
    }
    const workspace = await this.ensureWorkspace();
    const presetId = this.options.presetId.trim();
    const created = await this.options.sessions.create({
      cwd: workspace.path,
      ...presetId === "" ? {} : { agentPreset: presetId }
    });
    try {
      await workspace.attachSession(created.sessionId);
    } catch (error) {
      this.options.log(`\u4F1A\u8BDD ${created.sessionId} \u672A\u80FD\u6302\u8FDB\u5DE5\u4F5C\u533A\uFF1A${String(error)}`);
    }
    const now = (/* @__PURE__ */ new Date()).toISOString();
    const record = {
      sessionId: created.sessionId,
      frameType,
      status: "idle",
      createdAt: now,
      updatedAt: now
    };
    this.frames.frames[key] = record;
    await this.options.store.saveFrames(this.frames);
    this.options.log(
      `\u65B0\u5EFA\u4F1A\u8BDD ${created.sessionId}\uFF08\u843D\u70B9 ${key}\uFF0Cpreset=${created.agentPreset ?? (this.options.presetId.trim() || "\u9ED8\u8BA4\u6A21\u5F0F")}\uFF09`
    );
    return record;
  }
  /** 会话失效：删记录，等下一次 ensure 重建。 */
  async invalidate(key, reason) {
    const record = this.frames.frames[key];
    if (record === void 0) return;
    delete this.frames.frames[key];
    await this.options.store.saveFrames(this.frames);
    this.options.log(`\u843D\u70B9 ${key} \u7684\u4F1A\u8BDD ${record.sessionId} \u5DF2\u5931\u6548\uFF08${reason}\uFF09\uFF0C\u5C06\u91CD\u5EFA`);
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
      const existing = resolve === void 0 ? void 0 : await resolve(cwd).catch(() => void 0);
      if (existing !== void 0) {
        this.workspace = existing;
        this.options.log(`\u590D\u7528\u5DF2\u6709\u5DE5\u4F5C\u533A\uFF1A${existing.title}\uFF08${existing.path}\uFF09`);
        return existing;
      }
      await mkdir2(cwd, { recursive: true }).catch(() => void 0);
      const created = await this.options.registry.create(
        cwd,
        this.options.workspaceTitle.trim() || void 0
      );
      this.workspace = created;
      this.options.log(`\u6309\u76EE\u5F55\u5EFA\u7ACB\u5DE5\u4F5C\u533A\uFF1A${created.title}\uFF08${created.path}\uFF09`);
      return created;
    }
    if (this.state.workspace !== void 0) {
      await mkdir2(this.state.workspace.path, { recursive: true }).catch(() => void 0);
      this.workspace = await this.options.registry.create(
        this.state.workspace.path,
        this.options.workspaceTitle
      );
      return this.workspace;
    }
    const dir = join2(this.options.workspaceRoot, this.workspaceDirName());
    await mkdir2(dir, { recursive: true });
    const workspace = await this.options.registry.create(dir, this.options.workspaceTitle);
    this.workspace = workspace;
    this.state.workspace = { id: workspace.id, path: workspace.path };
    await this.options.store.saveAgent(this.state);
    this.options.log(`\u5DE5\u4F5C\u533A\u5C31\u7EEA\uFF1A${workspace.title}\uFF08${workspace.path}\uFF09`);
    return workspace;
  }
  workspaceDirName() {
    const label = this.options.workspaceTitle.trim();
    if (label.length > 0) return safeSegment(label);
    const agentId = this.state.agentId;
    return agentId === void 0 ? "copree-ai" : `copree-ai-${agentId}`;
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
    const structured = result?.structuredContent;
    return {
      isError: result?.isError === true,
      text: text2.length > 0 ? text2 : JSON.stringify(structured ?? result ?? null),
      ...structured === void 0 ? {} : { structured }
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

// src/prompt/message.ts
import { randomUUID } from "node:crypto";
function buildCopreeEventMessage(event, text2, options = {}) {
  return {
    id: options.id ?? randomUUID(),
    role: "user",
    content: [{ type: "text", text: text2 }],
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
function attachmentKind(mime) {
  if (mime === void 0) return "\u6587\u4EF6";
  if (mime.startsWith("image/")) return "\u56FE\u7247";
  if (mime.startsWith("audio/")) return "\u8BED\u97F3";
  if (mime.startsWith("video/")) return "\u89C6\u9891";
  return "\u6587\u4EF6";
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
  return "[" + attachmentKind(text(raw.mime_type)) + "] " + name2 + detail;
}
function attachmentLines(event) {
  const raw = event.attachments;
  if (!Array.isArray(raw)) return [];
  const rows = raw.map(attachmentLine).filter((row) => row !== void 0);
  return rows.length === 0 ? [] : ["\u9644\u4EF6\uFF1A", ...rows.map((row) => "  " + row)];
}
function messageBodyLines(event) {
  const attachments = attachmentLines(event);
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
        ...messageBodyLines(event)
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
      const who = typeof requester === "object" && requester !== null ? senderLine({ ...requester, type: "human" }) : void 0;
      lines.push(
        who ?? "\u6709\u4EBA\u7533\u8BF7\u52A0\u4F60\u4E3A\u597D\u53CB",
        "\u7559\u8A00\uFF1A",
        text(event.message) ?? "\uFF08\u65E0\u7559\u8A00\uFF09"
      );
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
      render: (_args, value) => [{
        type: "text",
        text: typeof value === "string" ? value : JSON.stringify(value, null, 2)
      }]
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
      return result.text;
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
    for (const tool of catalog) {
      if (!toolVisible(tool.name, this.options.memory)) continue;
      this.registerOne(register, toToolDefinition(tool, this.options));
    }
    if (this.options.wakeFrame !== void 0) {
      this.registerOne(register, wakeFrameDefinition(this.options));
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
  }
  running = false;
  busy = false;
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
  async stop() {
    this.running = false;
    this.abort.abort();
    this.wake();
    this.options.ring?.stop();
    this.options.presence.stop();
    for (const installer of this.installers.values()) installer.dispose();
    this.installers.clear();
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
      const untilBackoff = Math.max(0, this.nextAllowedAt - Date.now());
      await this.waitForWake(Math.max(this.pollDelay(), untilBackoff));
      if (!this.running) return;
      if (Date.now() < this.nextAllowedAt) continue;
      await this.drain();
    }
  }
  /** 一次取数 + 逐条处理。同一时刻只有一个 drain（事件串行）。 */
  async drain() {
    if (this.busy || !this.running) return;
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
        if (!this.running) return;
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
    const persona = this.options.landings.agentState.personaSystemPrompt;
    const text2 = renderEventPrompt(event, {
      presetId: this.options.presetId,
      memory: this.options.memory,
      ...persona === void 0 || persona.trim() === "" ? {} : { persona }
    });
    this.options.log.info(
      `\u4E8B\u4EF6 ${summarizeEvent(event)} \u2192 \u843D\u70B9 ${key}\uFF1A${text2.split("\n")[0]}`
    );
    const attempts = this.options.maxRetries + 1;
    for (let attempt = 1; attempt <= attempts; attempt += 1) {
      if (!this.running) return;
      try {
        const agent = await this.agentFor(key, frameType);
        this.lastError = void 0;
        const message = buildCopreeEventMessage(event, text2, {
          ...this.options.landings.agentState.endpointId === void 0 ? {} : { endpointId: this.options.landings.agentState.endpointId },
          ...this.options.landings.agentState.agentId === void 0 ? {} : { agentId: this.options.landings.agentState.agentId },
          presetId: this.options.presetId,
          ...frame === void 0 ? {} : { frameRef: frame.ref }
        });
        await this.syncTools(agent);
        if (frame !== void 0) this.beginRef(agent.id, frame.ref);
        this.options.deliverer.deliver(agent, message);
        await this.options.landings.touch(key, event.seq, "running");
        this.eventsProcessed += 1;
        await this.advance(event.seq);
        return;
      } catch (error) {
        if (error instanceof SessionGone) {
          await this.options.landings.invalidate(key, error.message);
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
    const text2 = [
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
var REQUEST_TIMEOUT_MS = 5e3;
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
        signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS)
      });
      if (!response.ok) {
        this.options.log.warn(`\u72B6\u6001\u56DE\u4F20\u672A\u6210\u529F\uFF08${state} ${frameRef}\uFF09\uFF1AHTTP ${response.status}`);
      }
    } catch (error) {
      this.options.log.warn(`\u72B6\u6001\u56DE\u4F20\u5931\u8D25\uFF08${state} ${frameRef}\uFF09\uFF1A${String(error)}`);
    }
  }
};

// src/platform/profile.ts
var REQUEST_TIMEOUT_MS2 = 5e3;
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
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS2)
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
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS2)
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
function statusPayload(plugin, snapshot, extras) {
  return {
    plugin,
    tokenConfigured: extras.tokenConfigured,
    presetId: extras.presetId,
    landing: snapshot.landing,
    memory: snapshot.memory,
    snapshot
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

// src/instances.ts
import { mkdir as mkdir3, readdir, readFile as readFile2, writeFile as writeFile2 } from "node:fs/promises";
import { homedir } from "node:os";
import { join as join3 } from "node:path";
function registryDir(home = homedir()) {
  return join3(home, ".dsh", "copree-perch-instances");
}
async function recordInstance(record) {
  const dir = registryDir();
  await mkdir3(dir, { recursive: true });
  const file = join3(dir, `${safeKey(record.key)}.json`);
  await writeFile2(file, JSON.stringify(record, null, 2) + "\n", "utf8");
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
      const raw = JSON.parse(await readFile2(join3(dir, name2), "utf8"));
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

// src/index.ts
var name = "dsh-copree-perch";
var SESSION_ROUTE = "/copree-perch/sessions";
var inject = ["sessionController", "agents", "webServer", "workspaceRegistry"];
var MAX_EVENTS_PER_FETCH = 50;
var MAX_RETRIES = 2;
function writeJson(res, status, body) {
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store"
  });
  res.end(JSON.stringify(body, null, 2));
}
var AVATAR_MAX_BYTES = 10 * 1024 * 1024;
async function readRawBody(req, limit) {
  const request = req;
  if (typeof request.on !== "function") throw new Error("\u8BF7\u6C42\u4F53\u4E0D\u53EF\u8BFB");
  const chunks = [];
  let size = 0;
  return await new Promise((resolve, reject) => {
    request.on?.("data", (chunk) => {
      const buffer = Buffer.from(chunk);
      size += buffer.byteLength;
      if (size > limit) {
        request.destroy?.();
        reject(new Error("\u6587\u4EF6\u592A\u5927"));
        return;
      }
      chunks.push(buffer);
    });
    request.on?.("error", (error) => {
      reject(error instanceof Error ? error : new Error(String(error)));
    });
    request.on?.("end", () => {
      resolve(Buffer.concat(chunks));
    });
  });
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
function typeOfFilename(filename) {
  const ext = filename.slice(filename.lastIndexOf(".") + 1).toLowerCase();
  if (ext === "png") return "image/png";
  if (ext === "webp") return "image/webp";
  if (ext === "gif") return "image/gif";
  return "image/jpeg";
}
function emptySnapshot(config, statePath) {
  return {
    enabled: config.token.length > 0,
    starting: config.token.length > 0,
    // 浏览器用不到平台地址：头像走同源代理（见 withProxyAvatar）。
    // 留空还能让旧版客户端的「baseUrl + url」拼出来仍是同源相对路径。
    baseUrl: "",
    landing: config.landing,
    memory: config.memory,
    // 还没起来：显示配置里那条（空 = 新建），面板据此画出「新建会话」被选中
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
function apply(ctx, config) {
  const resolved = resolveConfig(config, os.homedir());
  const key = resolved.pluginKey;
  const log = ctx.logger(key);
  const statusPath = `/${key}/status`;
  const panelPath = `/${key}/panel`;
  const configPath = `/${key}/config`;
  const avatarPath = `/${key}/avatar`;
  const store = new StateStore(resolved.dataDir);
  const avatarClient = new ProfileClient({ baseUrl: resolved.baseUrl, token: resolved.token });
  let landingsRef;
  ctx.effect(() => ctx.logger.exporter({
    levels: { default: 2 },
    export: (message) => {
      if (message.name !== key) return;
      const text2 = message.args.map((arg) => typeof arg === "string" ? arg : JSON.stringify(arg)).join(" ");
      process.stdout.write(`[${key}] ${text2}
`);
    }
  }), `${key}: console log`);
  let loop;
  let ring;
  const snapshot = () => {
    const fallback = emptySnapshot(resolved, store.agentPath);
    if (loop === void 0) return withProxyAvatar(fallback, key);
    return withProxyAvatar({
      enabled: resolved.token.length > 0,
      baseUrl: "",
      presetId: resolved.presetId,
      ring: ring?.status ?? (resolved.ringEnabled ? "off" : "disabled"),
      ...ring?.lastFrameAtIso === void 0 ? {} : { ringLastFrameAt: ring.lastFrameAtIso },
      ...ring?.lastErrorText === void 0 ? {} : { ringLastError: ring.lastErrorText },
      statePath: store.agentPath,
      ...loop.snapshot()
    }, key);
  };
  ctx.effect(() => {
    if (resolved.token.length === 0) {
      log.warn("\u672A\u914D\u7F6E\u5916\u9A7B\u4EE4\u724C\uFF08token\uFF09\uFF0C\u63D2\u4EF6\u4E0D\u542F\u52A8\uFF1A\u4E8B\u4EF6\u5FAA\u73AF\u4E0E\u54CD\u94C3\u90FD\u4E0D\u4F1A\u8D77\u6765\u3002");
      return () => void 0;
    }
    const mcp = new McpClient({
      baseUrl: resolved.baseUrl,
      token: resolved.token,
      log: (message) => log.info(message)
    });
    const deliverer = new Deliverer({
      agents: ctx.agents,
      sessionController: ctx.sessionController
    }, (message) => log.info(message));
    const profile = new ProfileClient({ baseUrl: resolved.baseUrl, token: resolved.token });
    const presence = new Presence({
      baseUrl: resolved.baseUrl,
      token: resolved.token,
      log: { warn: (message) => log.warn(message) }
    });
    const landings = new Landings({
      registry: ctx.workspaceRegistry,
      sessions: ctx.sessionController,
      store,
      mode: resolved.landing,
      memory: resolved.memory,
      presetId: resolved.presetId,
      sessionId: resolved.sessionId,
      workspaceMode: resolved.workspaceMode,
      workspaceRoot: resolved.workspaceRoot,
      defaultCwd: resolved.defaultCwd,
      workspaceTitle: resolved.workspaceTitle,
      log: (message) => log.info(message)
    });
    landingsRef = landings;
    ring = resolved.ringEnabled ? new RingClient({
      baseUrl: resolved.baseUrl,
      token: resolved.token,
      log: (message) => log.info(message),
      onRing: (frame) => loop?.handleRing(frame)
    }) : void 0;
    loop = new EventLoop({
      ctx,
      mcp,
      profile,
      ring,
      store,
      landings,
      deliverer,
      presence,
      log,
      presetId: resolved.presetId,
      memory: resolved.memory,
      pollIntervalMs: resolved.pollIntervalMs,
      toolRefreshMs: resolved.toolRefreshMs,
      maxEventsPerFetch: MAX_EVENTS_PER_FETCH,
      maxRetries: MAX_RETRIES,
      allowWakeFrame: resolved.landing === "per-frame"
    });
    log.info(
      `\u6816\u6728\u63D2\u4EF6\u52A0\u8F7D\uFF1AdataDir=${resolved.dataDir} workspaceRoot=${resolved.workspaceRoot} preset=${resolved.presetId} landing=${resolved.landing} workspace=${resolved.workspaceMode} memory=${resolved.memory}`
    );
    void loop.start().then((started) => {
      if (!started) return;
      ring?.start();
      return recordInstance({
        key,
        dataDir: resolved.dataDir,
        statusPath,
        configPath,
        landing: landings.agentState.landing,
        memory: landings.agentState.memory,
        // 台账写生效值：启动后 load() 可能已用状态里的会话覆盖配置默认值
        sessionId: landings.sessionId,
        ...landings.agentState.agentId === void 0 ? {} : { agentId: landings.agentState.agentId },
        ...landings.agentState.endpointId === void 0 ? {} : { endpointId: landings.agentState.endpointId },
        ...landings.agentState.agentName === void 0 ? {} : { agentName: landings.agentState.agentName },
        updatedAt: (/* @__PURE__ */ new Date()).toISOString()
      });
    }).catch((error) => {
      log.error(`\u6816\u6728\u542F\u52A8\u5F02\u5E38\uFF1A${error instanceof Error ? error.stack ?? error.message : String(error)}`);
    });
    return () => {
      const current = loop;
      loop = void 0;
      landingsRef = void 0;
      void current?.stop();
      ring = void 0;
    };
  }, `${key}: event loop`);
  ctx.effect(() => ctx.webServer.register({
    kind: "exact",
    path: statusPath,
    handler: (_req, res) => {
      const body = JSON.stringify(
        statusPayload(name, snapshot(), {
          tokenConfigured: resolved.token.length > 0,
          presetId: resolved.presetId
        }),
        null,
        2
      );
      res.writeHead(200, {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store"
      });
      res.end(body);
    }
  }), `${key}: status route`);
  ctx.effect(() => ctx.webServer.register({
    kind: "exact",
    path: panelPath,
    handler: (_req, res) => {
      res.writeHead(200, {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-store"
      });
      res.end(renderPanelHtml(snapshot()));
    }
  }), `${key}: panel route`);
  ctx.effect(() => ctx.webServer.register({
    kind: "exact",
    path: configPath,
    handler: async (req, res) => {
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
      const landings = landingsRef;
      if (landings === void 0) {
        writeJson(res, 503, { ok: false, reason: "\u4E8B\u4EF6\u5FAA\u73AF\u8FD8\u6CA1\u8D77\u6765" });
        return;
      }
      try {
        await landings.reconfigure(parsed.patch);
      } catch (error) {
        writeJson(res, 500, { ok: false, reason: error instanceof Error ? error.message : String(error) });
        return;
      }
      log.info(
        "\u843D\u70B9\u5207\u6362\uFF1Alanding=" + parsed.patch.mode + (parsed.patch.sessionId === "" ? "" : " sessionId=" + parsed.patch.sessionId)
      );
      writeJson(res, 200, statusPayload(name, snapshot(), {
        tokenConfigured: resolved.token.length > 0,
        presetId: resolved.presetId
      }));
    }
  }), `${key}: config route`);
  ctx.effect(() => ctx.webServer.register({
    kind: "exact",
    path: avatarPath,
    handler: async (req, res) => {
      const current = loop;
      if (current === void 0) {
        writeJson(res, 503, { ok: false, reason: "\u4E8B\u4EF6\u5FAA\u73AF\u8FD8\u6CA1\u8D77\u6765" });
        return;
      }
      const request = req;
      if (request.method === "GET") {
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
        const cacheDir = join4(resolved.dataDir, "avatars");
        const cachePath = join4(cacheDir, filename);
        try {
          const cached = await readFile3(cachePath);
          log.info(`\u5934\u50CF\uFF1A\u547D\u4E2D\u672C\u5730\u7F13\u5B58 ${filename}\uFF08${cached.byteLength} \u5B57\u8282\uFF09`);
          res.writeHead(200, {
            "content-type": typeOfFilename(filename),
            // 文件名不变内容就不变：可以长缓存，换头像时 URL 会变
            "cache-control": "public, max-age=604800, immutable"
          });
          res.end(cached);
          return;
        } catch {
        }
        try {
          const fetched = await avatarClient.fetchAvatarBytes(`/api/fs/download-avatar/${filename}`);
          const bytes2 = Buffer.from(fetched.bytes);
          await mkdir4(cacheDir, { recursive: true });
          await writeFile3(cachePath, bytes2);
          log.info(`\u5934\u50CF\uFF1A\u56DE\u6E90\u5E76\u843D\u76D8 ${filename}\uFF08${bytes2.byteLength} \u5B57\u8282\uFF09`);
          res.writeHead(200, {
            "content-type": fetched.type,
            "cache-control": "public, max-age=604800, immutable"
          });
          res.end(bytes2);
        } catch (error) {
          writeJson(res, 502, {
            ok: false,
            reason: error instanceof Error ? error.message : String(error)
          });
        }
        return;
      }
      const rawType = request.headers?.["content-type"];
      const contentType = String(rawType ?? "").split(";")[0]?.trim() ?? "";
      if (!contentType.startsWith("image/")) {
        writeJson(res, 415, { ok: false, reason: "\u53EA\u63A5\u53D7\u56FE\u7247\uFF08PNG / JPEG / WebP / GIF\uFF09" });
        return;
      }
      let bytes;
      try {
        bytes = await readRawBody(req, AVATAR_MAX_BYTES);
      } catch {
        writeJson(res, 413, { ok: false, reason: "\u56FE\u7247\u592A\u5927\uFF08\u4E0A\u9650 10MB\uFF09" });
        return;
      }
      if (bytes.byteLength === 0) {
        writeJson(res, 400, { ok: false, reason: "\u7A7A\u6587\u4EF6" });
        return;
      }
      try {
        await avatarClient.uploadAvatar(bytes, contentType);
        await current.refreshProfile().catch((error) => {
          log.warn("\u6362\u5934\u50CF\u540E\u5237\u65B0\u8D44\u6599\u5931\u8D25\uFF1A" + String(error));
        });
        writeJson(res, 200, { ok: true });
      } catch (error) {
        writeJson(res, 400, {
          ok: false,
          reason: error instanceof Error ? error.message : String(error)
        });
      }
    }
  }), key + ": avatar route");
  ctx.effect(() => {
    try {
      return ctx.webServer.register({
        kind: "exact",
        path: "/copree-perch/instances",
        handler: async (_req, res) => {
          writeJson(res, 200, { instances: await listInstances() });
        }
      });
    } catch (error) {
      log.info("\u5B9E\u4F8B\u805A\u5408\u5165\u53E3\u672A\u6CE8\u518C\uFF08\u53EF\u80FD\u5DF2\u7531\u53E6\u4E00\u5B9E\u4F8B\u5360\u7528\uFF09\uFF1A" + String(error));
      return () => void 0;
    }
  }, `${key}: instances route`);
  ctx.effect(() => {
    try {
      return ctx.webServer.register({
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
            writeJson(res, 500, {
              ok: false,
              reason: error instanceof Error ? error.message : String(error)
            });
          }
        }
      });
    } catch (error) {
      log.info("\u4F1A\u8BDD\u5217\u8868\u5165\u53E3\u672A\u6CE8\u518C\uFF08\u53EF\u80FD\u5DF2\u7531\u53E6\u4E00\u5B9E\u4F8B\u5360\u7528\uFF09\uFF1A" + String(error));
      return () => void 0;
    }
  }, `${key}: sessions route`);
  log.info(`\u72B6\u6001\u7AEF\u70B9\uFF1A${statusPath}\uFF1B\u843D\u70B9\u5199\u5165\uFF1A${configPath}\uFF1B\u9762\u677F\uFF1A${panelPath}\uFF08\u6570\u636E\u76EE\u5F55 ${resolved.dataDir}\uFF09`);
}
export {
  Config,
  apply,
  inject,
  name
};
//# sourceMappingURL=index.js.map
