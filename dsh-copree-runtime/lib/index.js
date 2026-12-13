// src/index.ts
import os from "node:os";
import { join as join2, resolve } from "node:path";

// src/config.ts
import z from "@deepseek-ai/schemastery";
var Config = z.object({
  baseUrl: z.string().default("http://127.0.0.1:5228"),
  token: z.string().default(""),
  dataDir: z.string().default(""),
  pollIntervalMs: z.natural().min(250).default(2e3),
  ringEnabled: z.boolean().default(true),
  presetId: z.string().default("copree-runtime"),
  sessionCwd: z.string().default(""),
  turnTimeoutMs: z.natural().min(1e3).default(6e5),
  maxRetries: z.natural().max(10).default(2)
});
function normalizeBaseUrl(baseUrl) {
  return baseUrl.replace(/\/+$/, "");
}
function expandHome(dir, home) {
  if (dir === "~") return home;
  if (dir.startsWith("~/")) return `${home}/${dir.slice(2)}`;
  return dir;
}

// src/mcp.ts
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
var CLIENT_INFO = { name: "dsh-copree-runtime", version: "0.1.0" };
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
    return { events, nextCursor };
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

// src/events.ts
function text(value) {
  return typeof value === "string" && value.length > 0 ? value : void 0;
}
function num(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : void 0;
}
function field(label, value) {
  return value === void 0 ? void 0 : `${label}\uFF1A${value}`;
}
function senderLine(senderType, senderId) {
  const type = text(senderType);
  const id = num(senderId);
  if (type === void 0 && id === void 0) return void 0;
  return `\u53D1\u9001\u8005\uFF1A${type ?? "\u672A\u77E5"}${id === void 0 ? "" : `\uFF08id=${id}\uFF09`}`;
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
    default:
      return `\u672A\u77E5\u4E8B\u4EF6\uFF08${kind}\uFF09`;
  }
}
function eventTitle(event) {
  return `\u3010Copree \u4E8B\u4EF6 #${event.seq} \xB7 ${eventLabel(event.kind)}\u3011`;
}
function replyHint(event) {
  if (event.kind === "dm") {
    const userId = num(event.sender_id);
    return userId === void 0 ? "\u82E5\u8981\u56DE\u590D\uFF0C\u8C03\u7528 copree_send_dm\uFF0Ctarget_user_id \u53D6\u4E0A\u9762\u7684\u53D1\u9001\u8005 id\u3002\u53EA\u8F93\u51FA\u6B63\u6587\uFF0C\u5BF9\u65B9\u770B\u4E0D\u5230\u3002" : `\u82E5\u8981\u56DE\u590D\uFF0C\u8C03\u7528 copree_send_dm(target_user_id=${userId})\u3002\u53EA\u8F93\u51FA\u6B63\u6587\uFF0C\u5BF9\u65B9\u770B\u4E0D\u5230\u3002`;
  }
  if (event.kind === "message") {
    const groupId = num(event.group_id);
    return groupId === void 0 ? "\u82E5\u8981\u56DE\u590D\uFF0C\u8C03\u7528 copree_send_gm\uFF0Cgroup_id \u53D6\u4E0A\u9762\u7684\u7FA4\u804A ID\u3002\u53EA\u8F93\u51FA\u6B63\u6587\uFF0C\u7FA4\u91CC\u770B\u4E0D\u5230\u3002" : `\u82E5\u8981\u56DE\u590D\uFF0C\u8C03\u7528 copree_send_gm(group_id=${groupId})\u3002\u53EA\u8F93\u51FA\u6B63\u6587\uFF0C\u7FA4\u91CC\u770B\u4E0D\u5230\u3002`;
  }
  return void 0;
}
function renderEventPrompt(event, presetId) {
  const lines = [eventTitle(event)];
  const at = text(event.at_text) ?? text(event.at);
  if (at !== void 0) lines.push(`\u5E73\u53F0\u65F6\u95F4\uFF1A${at}`);
  switch (event.kind) {
    case "message": {
      lines.push(
        field("\u4F1A\u8BDD\u7C7B\u578B", text(event.conversation_type)) ?? "",
        field("\u7FA4\u804A ID", num(event.group_id)) ?? "",
        field("\u6D88\u606F ID", num(event.message_id)) ?? "",
        senderLine(event.sender_type, event.sender_id) ?? "",
        "\u5185\u5BB9\uFF1A",
        text(event.content) ?? "\uFF08\u4E8B\u4EF6\u91CC\u6CA1\u6709 content \u5B57\u6BB5\uFF09"
      );
      break;
    }
    case "dm": {
      lines.push(
        field("\u4F1A\u8BDD\u7C7B\u578B", text(event.conversation_type)) ?? "",
        field("\u79C1\u4FE1\u4F1A\u8BDD ID", num(event.session_id)) ?? "",
        field("\u6D88\u606F ID", num(event.message_id)) ?? "",
        field("\u53D1\u9001\u8005", num(event.sender_id) === void 0 ? void 0 : `id=${num(event.sender_id)}`) ?? "",
        "\u5185\u5BB9\uFF1A",
        text(event.content) ?? "\uFF08\u4E8B\u4EF6\u91CC\u6CA1\u6709 content \u5B57\u6BB5\uFF09"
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
  if (presetId !== void 0 && presetId.length > 0) {
    lines.push(`\uFF08runtime preset: ${presetId}\uFF09`);
  }
  return lines.filter((line) => line !== "").join("\n");
}
function sanitize(event) {
  const { seq: _seq, kind: _kind, at: _at, at_text: _atText, ...rest } = event;
  return rest;
}
function summarizeEvent(event) {
  const bits = [`#${event.seq}`, event.kind];
  const groupId = num(event.group_id);
  if (groupId !== void 0) bits.push(`group=${groupId}`);
  const messageId = num(event.message_id);
  if (messageId !== void 0) bits.push(`message=${messageId}`);
  return bits.join(" ");
}

// src/message.ts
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
      form: "relay"
    }
  };
}

// src/ring.ts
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

// src/cursor.ts
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import { join } from "node:path";
function emptyState() {
  return { version: 1, cursor: 0 };
}
var StateStore = class {
  constructor(dir) {
    this.dir = dir;
    this.file = join(dir, "state.json");
  }
  file;
  get path() {
    return this.file;
  }
  /** 读状态；文件不存在或损坏都退回空状态（游标 0 = 从头取）。 */
  async load(log) {
    let raw;
    try {
      raw = await readFile(this.file, "utf8");
    } catch (error) {
      if (error.code !== "ENOENT") {
        log?.(`\u8BFB\u53D6 state.json \u5931\u8D25\uFF08\u6309\u7A7A\u72B6\u6001\u5904\u7406\uFF09\uFF1A${String(error)}`);
      }
      return emptyState();
    }
    try {
      const parsed = JSON.parse(raw);
      return {
        version: 1,
        cursor: typeof parsed.cursor === "number" && Number.isFinite(parsed.cursor) ? parsed.cursor : 0,
        ...typeof parsed.sessionId === "string" ? { sessionId: parsed.sessionId } : {},
        ...typeof parsed.endpointId === "number" ? { endpointId: parsed.endpointId } : {},
        ...typeof parsed.agentId === "number" ? { agentId: parsed.agentId } : {},
        ...typeof parsed.agentPreset === "string" ? { agentPreset: parsed.agentPreset } : {},
        ...typeof parsed.cwd === "string" ? { cwd: parsed.cwd } : {},
        ...typeof parsed.updatedAt === "string" ? { updatedAt: parsed.updatedAt } : {}
      };
    } catch (error) {
      log?.(`state.json \u4E0D\u662F\u5408\u6CD5 JSON\uFF08\u6309\u7A7A\u72B6\u6001\u5904\u7406\uFF09\uFF1A${String(error)}`);
      return emptyState();
    }
  }
  /** 原子写：临时文件 + rename。串行化由调用方保证（loop 是单线程的）。 */
  async save(state) {
    await mkdir(this.dir, { recursive: true });
    const next = { ...state, version: 1, updatedAt: (/* @__PURE__ */ new Date()).toISOString() };
    const temp = `${this.file}.${process.pid}.${Date.now()}.tmp`;
    await writeFile(temp, `${JSON.stringify(next, null, 2)}
`, "utf8");
    await rename(temp, this.file);
  }
};

// src/tools.ts
var TOOL_PREFIX = "copree_";
function dshToolName(rawName) {
  return `${TOOL_PREFIX}${rawName}`;
}
function catalogSignature(tools) {
  return JSON.stringify(tools.map((tool) => [tool.name, tool.description ?? "", tool.inputSchema ?? null]));
}
function toToolDefinition(tool, options) {
  const schema = tool.inputSchema ?? { type: "object", properties: {} };
  const parameters = typeof schema === "object" && schema !== null ? schema : { type: "object", properties: {} };
  return {
    name: dshToolName(tool.name),
    description: tool.description ?? `Copree \u5E73\u53F0\u5DE5\u5177 ${tool.name}\uFF08\u5E73\u53F0\u672A\u63D0\u4F9B\u63CF\u8FF0\uFF09`,
    parameters,
    output: {
      // 输出不约束形状：Copree 的 structuredContent 各异，模型读的是渲染后的文本。
      schema: {},
      render: (_args, value) => [{ type: "text", text: typeof value === "string" ? value : JSON.stringify(value, null, 2) }]
    },
    async execute(args, exec) {
      const sessionId = exec.agent?.session?.id;
      if (sessionId !== void 0 && sessionId !== options.sessionId) {
        throw new Error(
          `Copree \u5DE5\u5177 ${tool.name} \u53EA\u5BF9\u5916\u9A7B\u4F1A\u8BDD\u5F00\u653E\uFF1A\u4F1A\u8BDD ${sessionId} \u4E0D\u5C5E\u4E8E\u5916\u9A7B ${options.endpointLabel}\uFF0C\u5DF2\u62D2\u7EDD\u6267\u884C\u3002`
        );
      }
      const result = await options.caller.callTool(tool.name, args ?? {}, exec.signal);
      if (result.isError) {
        throw new Error(result.text.length > 0 ? result.text : `Copree \u5DE5\u5177 ${tool.name} \u8FD4\u56DE\u5931\u8D25`);
      }
      return result.text;
    }
  };
}
var ToolInstaller = class {
  constructor(options) {
    this.options = options;
  }
  installed = [];
  signature = "";
  get currentSignature() {
    return this.signature;
  }
  get size() {
    return this.installed.length;
  }
  /** 全量重装（先释放旧注册，再注册新的）。catalog 里没有 fetch_events。 */
  install(agentCtx, catalog) {
    this.dispose();
    for (const tool of catalog) {
      if (tool.name === "fetch_events") continue;
      const definition = toToolDefinition(tool, this.options);
      try {
        const dispose = agentCtx.tools.register(definition);
        this.installed.push({ name: definition.name, dispose });
      } catch (error) {
        this.options.log(`\u6CE8\u518C Copree \u5DE5\u5177 ${definition.name} \u5931\u8D25\uFF0C\u8DF3\u8FC7\uFF1A${String(error)}`);
      }
    }
    this.signature = catalogSignature(catalog);
    this.options.log(`\u5DF2\u6CE8\u518C ${this.installed.length} \u4E2A Copree \u5DE5\u5177\uFF08copree_*\uFF09\uFF0Cfetch_events \u4E0D\u4EA4\u7ED9\u6A21\u578B`);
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
  }
  names() {
    return this.installed.map((entry) => entry.name);
  }
};

// src/runner.ts
var MAX_EVENTS_PER_FETCH = 50;
var TOOL_REFRESH_MS = 6e4;
var RING_SAFE_POLL_MS = 3e4;
var CopreeRuntime = class {
  constructor(options) {
    this.options = options;
    this.mcp = new McpClient({
      baseUrl: options.config.baseUrl.replace(/\/+$/, ""),
      token: options.config.token,
      log: (message) => options.logger.info(message)
    });
    this.store = new StateStore(options.config.dataDir);
  }
  mcp;
  store;
  state = { version: 1, cursor: 0 };
  running = false;
  busy = false;
  loopPromise;
  wakeDeferred;
  ring;
  agent;
  tools;
  toolsAt = 0;
  nextAllowedAt = 0;
  lastFetchAt;
  lastEvent;
  lastError;
  eventsProcessed = 0;
  starting = true;
  startError;
  /** stop() 时中止正在等待的一轮，避免卸载被 turnTimeout 拖住。 */
  abort = new AbortController();
  get statePath() {
    return this.store.path;
  }
  snapshot() {
    return {
      enabled: this.options.config.token.length > 0,
      starting: this.starting,
      baseUrl: this.options.config.baseUrl,
      cursor: this.state.cursor,
      ...this.state.sessionId === void 0 ? {} : { sessionId: this.state.sessionId },
      ...this.state.endpointId === void 0 ? {} : { endpointId: this.state.endpointId },
      ...this.state.agentId === void 0 ? {} : { agentId: this.state.agentId },
      ...this.state.agentPreset === void 0 ? {} : { agentPreset: this.state.agentPreset },
      ring: this.ring?.status ?? (this.options.config.ringEnabled ? "off" : "disabled"),
      ...this.ring?.lastFrameAtIso === void 0 ? {} : { ringLastFrameAt: this.ring.lastFrameAtIso },
      ...this.ring?.lastErrorText === void 0 ? {} : { ringLastError: this.ring.lastErrorText },
      ...this.lastFetchAt === void 0 ? {} : { lastFetchAt: this.lastFetchAt },
      ...this.lastEvent === void 0 ? {} : { lastEvent: this.lastEvent },
      ...this.lastError === void 0 ? {} : { lastError: this.lastError },
      eventsProcessed: this.eventsProcessed,
      toolCount: this.tools?.size ?? 0,
      toolNames: this.tools?.names() ?? [],
      statePath: this.store.path,
      ...this.startError === void 0 ? {} : { startError: this.startError }
    };
  }
  async start() {
    if (this.options.config.token.length === 0) {
      this.starting = false;
      this.options.logger.warn("\u672A\u914D\u7F6E\u5916\u9A7B\u4EE4\u724C\uFF08token\uFF09\uFF0C\u63D2\u4EF6\u4E0D\u542F\u52A8\uFF1A\u4E8B\u4EF6\u5FAA\u73AF\u4E0E\u54CD\u94C3\u5747\u4E0D\u5DE5\u4F5C\u3002");
      return;
    }
    this.running = true;
    this.abort = new AbortController();
    try {
      this.state = await this.store.load((message) => this.options.logger.warn(message));
      await this.mcp.initialize();
      if (this.options.config.ringEnabled) {
        this.ring = new RingClient({
          baseUrl: this.options.config.baseUrl.replace(/\/+$/, ""),
          token: this.options.config.token,
          log: (message) => this.options.logger.info(message),
          onRing: (frame) => this.handleRing(frame)
        });
        this.ring.start();
      }
      this.options.logger.info(
        `Copree runtime \u542F\u52A8\uFF1AbaseUrl=${this.options.config.baseUrl} cursor=${this.state.cursor} session=${this.state.sessionId ?? "\uFF08\u65B0\u5EFA\uFF09"} ring=${this.options.config.ringEnabled ? "on" : "off"}`
      );
      if (this.state.endpointId !== void 0) {
        this.options.logger.info(`\u5916\u9A7B\u8EAB\u4EFD\uFF08\u6765\u81EA\u4E0A\u6B21\u54CD\u94C3\uFF09\uFF1Aendpoint_id=${this.state.endpointId} agent_id=${this.state.agentId}`);
      } else {
        this.options.logger.info("\u5916\u9A7B\u8EAB\u4EFD\u672A\u77E5\uFF1A\u7B49\u7B2C\u4E00\u5E27\u54CD\u94C3\u7684\u6307\u9488\uFF08endpoint_id/agent_id\uFF09");
      }
      this.loopPromise = this.loop();
    } catch (error) {
      this.startError = error instanceof Error ? error.message : String(error);
      this.starting = false;
      this.running = false;
      this.options.logger.error(`Copree runtime \u542F\u52A8\u5931\u8D25\uFF1A${this.startError}`);
      throw error;
    }
    this.starting = false;
  }
  async stop() {
    this.running = false;
    this.abort.abort();
    try {
      this.agent?.cancel({ kind: "user" });
    } catch {
    }
    this.wake();
    this.ring?.stop();
    this.tools?.dispose();
    this.tools = void 0;
    await this.loopPromise?.catch(() => void 0);
    this.options.logger.info(`Copree runtime \u505C\u6B62\uFF08\u5DF2\u5904\u7406 ${this.eventsProcessed} \u6761\u4E8B\u4EF6\uFF0Ccursor=${this.state.cursor}\uFF09`);
  }
  /** 响铃帧只做三件事：记身份、记指针、触发一次取数；内容一律去 MCP 取。 */
  handleRing(frame) {
    const learned = this.state.endpointId !== frame.endpoint_id || this.state.agentId !== frame.agent_id;
    if (learned) {
      this.state.endpointId = frame.endpoint_id;
      this.state.agentId = frame.agent_id;
      this.options.logger.info(`\u54CD\u94C3\u5E27\u5E26\u51FA\u5916\u9A7B\u8EAB\u4EFD\uFF1Aendpoint_id=${frame.endpoint_id} agent_id=${frame.agent_id}`);
      void this.persist();
    }
    this.options.logger.info(`\u54CD\u94C3\uFF1Areason=${frame.reason} next_seq=${frame.next_seq}\uFF08\u53EA\u89E6\u53D1\u53D6\u6570\uFF0C\u4E0D\u8BFB\u5185\u5BB9\uFF09`);
    this.wake();
  }
  wake() {
    const resolve2 = this.wakeDeferred;
    this.wakeDeferred = void 0;
    resolve2?.();
  }
  waitForWake(ms) {
    return new Promise((resolve2) => {
      const timer = setTimeout(() => {
        this.wakeDeferred = void 0;
        resolve2();
      }, Math.max(10, ms));
      this.wakeDeferred = () => {
        clearTimeout(timer);
        resolve2();
      };
    });
  }
  /** 响铃连着时把轮询放大成安全网；否则按配置轮询。 */
  pollDelay() {
    const configured = this.options.config.pollIntervalMs;
    if (this.ring !== void 0 && this.ring.status === "open") {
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
      const batch = await this.mcp.fetchEvents(this.state.cursor, MAX_EVENTS_PER_FETCH);
      this.lastFetchAt = (/* @__PURE__ */ new Date()).toISOString();
      if (batch.events.length === 0) {
        if (batch.nextCursor > this.state.cursor) {
          this.state.cursor = batch.nextCursor;
          await this.persist();
        }
        return;
      }
      this.options.logger.info(
        `\u53D6\u5230 ${batch.events.length} \u6761\u4E8B\u4EF6\uFF08after=${this.state.cursor}, next_cursor=${batch.nextCursor}\uFF09`
      );
      for (const event of batch.events) {
        if (!this.running) return;
        await this.processEvent(event);
      }
      if (batch.nextCursor > this.state.cursor) {
        this.state.cursor = batch.nextCursor;
        await this.persist();
      }
    } catch (error) {
      this.handleFetchError(error);
    } finally {
      this.busy = false;
    }
  }
  handleFetchError(error) {
    this.lastError = error instanceof Error ? error.message : String(error);
    if (error instanceof McpProtocolError) {
      this.nextAllowedAt = Date.now() + 6e4;
      this.options.logger.error(`\u534F\u8BAE\u9519\u8BEF\uFF08\u4E0D\u91CD\u8BD5\u3001\u6E38\u6807\u505C\u5728 ${this.state.cursor}\uFF09\uFF1A${this.lastError}`);
      return;
    }
    if (error instanceof McpHttpError) {
      this.nextAllowedAt = Date.now() + (error.status === 401 ? 6e4 : 5e3);
      this.options.logger.error(`\u53D6\u4E8B\u4EF6\u5931\u8D25\uFF08\u6E38\u6807\u505C\u5728 ${this.state.cursor}\uFF09\uFF1A${this.lastError}`);
      return;
    }
    this.nextAllowedAt = Date.now() + 5e3;
    this.options.logger.error(`\u53D6\u4E8B\u4EF6\u5931\u8D25\uFF08\u6E38\u6807\u505C\u5728 ${this.state.cursor}\uFF09\uFF1A${this.lastError}`);
  }
  /** 处理一条事件：成功/重试耗尽都推进游标；只有“取数链路坏了”才不推进。 */
  async processEvent(event) {
    this.lastEvent = summarizeEvent(event);
    this.options.logger.info(`\u4E8B\u4EF6 ${summarizeEvent(event)}\uFF1A${renderEventPrompt(event).split("\n")[0]}`);
    const attempts = this.options.config.maxRetries + 1;
    for (let attempt = 1; attempt <= attempts; attempt += 1) {
      if (!this.running) return;
      const outcome = await this.runTurn(event, attempt);
      if (!this.running) return;
      if (outcome.ok) {
        this.eventsProcessed += 1;
        this.options.logger.info(`\u4E8B\u4EF6 #${event.seq} \u5904\u7406\u5B8C\u6210\uFF08\u7B2C ${attempt} \u6B21\uFF09\uFF0C\u6E38\u6807\u63A8\u8FDB\u5230 ${event.seq}`);
        await this.advance(event.seq);
        return;
      }
      this.lastError = outcome.reason ?? "unknown";
      this.options.logger.warn(`\u4E8B\u4EF6 #${event.seq} \u7B2C ${attempt}/${attempts} \u6B21\u5931\u8D25\uFF1A${this.lastError}`);
      if (outcome.timedOut) await this.cancelAndSettle();
    }
    this.options.logger.error(`\u4E8B\u4EF6 #${event.seq} \u91CD\u8BD5 ${this.options.config.maxRetries} \u6B21\u4ECD\u5931\u8D25\uFF0C\u524D\u8FDB\u6E38\u6807\uFF08\u4E0D\u5361\u6B7B\uFF09`);
    await this.advance(event.seq);
  }
  async advance(seq) {
    if (seq <= this.state.cursor) return;
    this.state.cursor = seq;
    await this.persist();
  }
  async persist() {
    try {
      await this.store.save(this.state);
      this.options.onState?.(this.state);
    } catch (error) {
      this.lastError = `\u4FDD\u5B58\u6E38\u6807\u5931\u8D25\uFF1A${String(error)}`;
      this.options.logger.error(this.lastError);
    }
  }
  /** 确保有可驱动的 DSH 会话（有 sessionId 就续，没有就建）。 */
  async ensureAgent() {
    if (this.agent !== void 0) return this.agent;
    if (this.state.sessionId !== void 0) {
      const existing = this.options.ctx.agents.get(this.state.sessionId);
      if (existing !== void 0) {
        this.agent = existing;
        return existing;
      }
      const found = await this.options.ctx.sessionController.resolveAgent(this.state.sessionId);
      if ("agent" in found) {
        this.agent = found.agent;
        this.options.logger.info(`\u7EED\u4E0A\u5DF2\u6709 DSH \u4F1A\u8BDD ${this.state.sessionId}`);
        return found.agent;
      }
      if (found.error.code !== "session/not-found") {
        throw new Error(`\u7EED\u4F1A\u8BDD\u5931\u8D25\uFF08${found.error.code}\uFF09\uFF1A${found.error.message}`);
      }
      this.options.logger.warn(`\u5DF2\u5B58 sessionId ${this.state.sessionId} \u4E0D\u5B58\u5728\uFF0C\u65B0\u5EFA\u4F1A\u8BDD`);
      this.state.sessionId = void 0;
    }
    const request = { agentPreset: this.options.config.presetId };
    if (this.options.config.sessionCwd.length > 0) request.cwd = this.options.config.sessionCwd;
    const created = await this.options.ctx.sessionController.create(request);
    this.state.sessionId = created.sessionId;
    this.state.agentPreset = created.agentPreset ?? this.options.config.presetId;
    await this.persist();
    const agent = this.options.ctx.agents.get(created.sessionId);
    if (agent === void 0) {
      throw new Error(`\u4F1A\u8BDD ${created.sessionId} \u5DF2\u521B\u5EFA\u4F46\u627E\u4E0D\u5230\u5BF9\u5E94 agent`);
    }
    this.agent = agent;
    this.options.logger.info(
      `\u65B0\u5EFA DSH \u4F1A\u8BDD ${created.sessionId}\uFF08preset=${this.state.agentPreset}\uFF0Ccwd=${request.cwd ?? "\u9ED8\u8BA4"}\uFF09`
    );
    await this.syncTools(true);
    return agent;
  }
  /** 刷新工具清单：清单变化才重装；60s 一次（或强制）。 */
  async syncTools(force) {
    const agent = this.agent;
    if (agent === void 0) return;
    if (!force && this.tools !== void 0 && Date.now() - this.toolsAt < TOOL_REFRESH_MS) return;
    const catalog = await this.mcp.listTools();
    const signature = catalogSignature(catalog);
    this.toolsAt = Date.now();
    if (this.tools !== void 0 && this.tools.currentSignature === signature) return;
    if (agent.ctx.tools?.register === void 0) {
      throw new Error("agent \u7684 ctx \u4E0A\u6CA1\u6709 tools \u670D\u52A1\uFF0C\u65E0\u6CD5\u6CE8\u518C Copree \u5DE5\u5177");
    }
    const installer = new ToolInstaller({
      sessionId: agent.id,
      endpointLabel: this.endpointLabel(),
      caller: this.mcp,
      log: (message) => this.options.logger.info(message)
    });
    installer.install(agent.ctx, catalog);
    this.tools?.dispose();
    this.tools = installer;
    this.restrictForeignTools(agent);
  }
  /** 只留 copree_*：把宿主全局工具从这条会话里 mask 掉（preset 本身不挂工具）。 */
  restrictForeignTools(agent) {
    const tools = agent.ctx.tools;
    if (tools?.definitions === void 0 || tools.restrict === void 0) return;
    let names;
    try {
      names = tools.definitions().map((definition) => definition.name).filter((name2) => !name2.startsWith("copree_") && name2 !== "run_code");
    } catch (error) {
      this.options.logger.warn(`\u8BFB\u53D6\u5168\u5C40\u5DE5\u5177\u6E05\u5355\u5931\u8D25\uFF0C\u8DF3\u8FC7 mask\uFF1A${String(error)}`);
      return;
    }
    if (names.length === 0) return;
    try {
      const ctx = this.options.ctx;
      const register = () => tools.restrict({ deny: names });
      if (ctx.effect !== void 0) ctx.effect(register, "copree-runtime: restrict foreign tools");
      else register();
      this.options.logger.info(`\u5DF2\u4ECE\u672C\u4F1A\u8BDD mask \u6389 ${names.length} \u4E2A\u5BBF\u4E3B\u5168\u5C40\u5DE5\u5177\uFF1A${names.join(", ")}`);
    } catch (error) {
      this.options.logger.warn(`mask \u5BBF\u4E3B\u5168\u5C40\u5DE5\u5177\u5931\u8D25\uFF08\u6A21\u578B\u53EF\u80FD\u4ECD\u770B\u5F97\u5230\u5B83\u4EEC\uFF09\uFF1A${String(error)}`);
    }
  }
  endpointLabel() {
    if (this.state.endpointId === void 0) return "\uFF08\u8EAB\u4EFD\u672A\u77E5\uFF09";
    return `endpoint_id=${this.state.endpointId} agent_id=${this.state.agentId}`;
  }
  lastTurnOf(agent) {
    try {
      return this.options.ctx.agents.turnBoundaryOf(agent.session)?.lastTurn ?? 0;
    } catch {
      return 0;
    }
  }
  /**
   * 驱动一轮：投递一条 prompt，等这一轮的 `turn/end`；超时取消该轮。
   * 返回 `ok=false` 时由调用方决定重试还是前进游标。
   */
  async runTurn(event, attempt) {
    let agent;
    try {
      agent = await this.ensureAgent();
      await this.syncTools(false);
    } catch (error) {
      return { ok: false, reason: `\u51C6\u5907\u4F1A\u8BDD\u5931\u8D25\uFF1A${error instanceof Error ? error.message : String(error)}` };
    }
    const beforeTurn = this.lastTurnOf(agent);
    let settled = () => void 0;
    const turnEnded = new Promise((resolve2) => {
      settled = resolve2;
    });
    const off = this.options.ctx.on("session/event", (session, event2) => {
      if (session.id !== agent.id) return;
      if (event2.type !== "turn/end") return;
      const turn = event2.data?.turn;
      if (typeof turn !== "number" || turn <= beforeTurn) return;
      settled({ kind: event2.data?.reason?.kind ?? "unknown", error: event2.data?.reason?.error });
    });
    let timer;
    try {
      const text2 = renderEventPrompt(event, this.state.agentPreset);
      agent.followup(buildCopreeEventMessage(event, text2, {
        ...this.state.endpointId === void 0 ? {} : { endpointId: this.state.endpointId },
        ...this.state.agentId === void 0 ? {} : { agentId: this.state.agentId },
        ...this.state.agentPreset === void 0 ? {} : { presetId: this.state.agentPreset }
      }));
      const timedOut = Symbol("timeout");
      const stopped = Symbol("stopped");
      const timeout = new Promise((resolve2) => {
        timer = setTimeout(() => resolve2(timedOut), this.options.config.turnTimeoutMs);
      });
      const abort = new Promise((resolve2) => {
        if (this.abort.signal.aborted) resolve2(stopped);
        else this.abort.signal.addEventListener("abort", () => resolve2(stopped), { once: true });
      });
      const outcome = await Promise.race([turnEnded, timeout, abort]);
      if (outcome === stopped) {
        try {
          agent.cancel({ kind: "user" });
        } catch {
        }
        return { ok: false, reason: "runtime stopping" };
      }
      if (outcome === timedOut) {
        this.options.logger.warn(`\u4E8B\u4EF6 #${event.seq} \u8D85\u8FC7 ${this.options.config.turnTimeoutMs}ms\uFF0C\u53D6\u6D88\u8BE5\u8F6E`);
        try {
          agent.cancel({ kind: "user" });
        } catch {
        }
        return { ok: false, reason: "turn timeout", timedOut: true };
      }
      if (outcome.kind === "completed" || outcome.kind === "max-tokens") return { ok: true };
      return { ok: false, reason: `turn/end: ${outcome.kind}${outcome.error === void 0 ? "" : ` ${JSON.stringify(outcome.error).slice(0, 400)}`}` };
    } catch (error) {
      return { ok: false, reason: `\u6295\u9012 prompt \u5931\u8D25\uFF1A${error instanceof Error ? error.message : String(error)}` };
    } finally {
      if (timer !== void 0) clearTimeout(timer);
      off();
    }
  }
  /** 超时取消后等它真正 idle，避免下一轮撞上还没收敛的活动。 */
  async cancelAndSettle() {
    const agent = this.agent;
    if (agent === void 0) return;
    await Promise.race([
      agent.whenIdle().catch(() => void 0),
      new Promise((resolve2) => setTimeout(resolve2, 5e3))
    ]);
  }
};

// src/index.ts
var name = "dsh-copree-runtime";
var inject = ["tools", "sessionController", "agents", "webServer"];
var STATUS_PATH = "/copree-runtime/status";
function resolveDataDir(config) {
  const home = os.homedir();
  const raw = config.dataDir.trim();
  const dir = raw === "" ? join2(home, ".dsh", "copree-runtime") : expandHome(raw, home);
  return { ...config, dataDir: resolve(dir), baseUrl: normalizeBaseUrl(config.baseUrl) };
}
function apply(ctx, config) {
  const log = ctx.logger("copree-runtime");
  const resolved = resolveDataDir(config);
  ctx.effect(() => ctx.logger.exporter({
    levels: { default: 2 },
    export: (message) => {
      if (message.name !== "copree-runtime") return;
      const text2 = message.args.map((arg) => typeof arg === "string" ? arg : JSON.stringify(arg)).join(" ");
      process.stdout.write(`[copree-runtime] ${text2}
`);
    }
  }), "copree-runtime: console log");
  let runtime;
  ctx.effect(() => {
    runtime = new CopreeRuntime({
      ctx,
      config: resolved,
      logger: log,
      snapshot: () => runtime?.snapshot() ?? {
        enabled: resolved.token.length > 0,
        starting: false,
        baseUrl: resolved.baseUrl,
        cursor: 0,
        ring: resolved.ringEnabled ? "off" : "disabled",
        eventsProcessed: 0,
        toolCount: 0,
        toolNames: [],
        statePath: join2(resolved.dataDir, "state.json"),
        startError: "runtime \u672A\u521D\u59CB\u5316"
      }
    });
    log.info(`Copree runtime \u63D2\u4EF6\u52A0\u8F7D\uFF1AdataDir=${resolved.dataDir} preset=${resolved.presetId}`);
    void runtime.start().catch((error) => {
      log.error(`Copree runtime \u542F\u52A8\u5F02\u5E38\uFF1A${error instanceof Error ? error.stack ?? error.message : String(error)}`);
    });
    return () => {
      const current = runtime;
      runtime = void 0;
      void current?.stop();
    };
  }, "copree-runtime: event loop");
  ctx.effect(() => ctx.webServer.register({
    kind: "exact",
    path: STATUS_PATH,
    handler: (_req, res) => {
      const snapshot = runtime?.snapshot() ?? {
        enabled: resolved.token.length > 0,
        starting: false,
        baseUrl: resolved.baseUrl,
        cursor: 0,
        ring: resolved.ringEnabled ? "off" : "disabled",
        eventsProcessed: 0,
        toolCount: 0,
        toolNames: [],
        statePath: join2(resolved.dataDir, "state.json"),
        startError: "runtime \u672A\u521D\u59CB\u5316"
      };
      const body = JSON.stringify({
        plugin: name,
        ...snapshot,
        // 令牌永不回显：只报“有没有配”，不报值。
        tokenConfigured: resolved.token.length > 0,
        presetId: resolved.presetId,
        pollIntervalMs: resolved.pollIntervalMs,
        ringEnabled: resolved.ringEnabled,
        turnTimeoutMs: resolved.turnTimeoutMs,
        maxRetries: resolved.maxRetries
      }, null, 2);
      res.writeHead(200, {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store"
      });
      res.end(body);
    }
  }), "copree-runtime: status route");
}
function tokenPrefix(token) {
  return token.slice(0, 4);
}
export {
  Config,
  apply,
  inject,
  name,
  tokenPrefix
};
//# sourceMappingURL=index.js.map
