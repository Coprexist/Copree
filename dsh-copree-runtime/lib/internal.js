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
  async callTool(name, args, signal) {
    await this.initialize();
    const result = await this.request("tools/call", { name, arguments: args ?? {} }, signal);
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

// src/ring.ts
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
export {
  McpClient,
  McpHttpError,
  McpProtocolError,
  StateStore,
  TOOL_PREFIX,
  ToolInstaller,
  buildCopreeEventMessage,
  catalogSignature,
  dshToolName,
  emptyState,
  eventLabel,
  eventTitle,
  parseRingFrame,
  renderEventPrompt,
  summarizeEvent,
  toToolDefinition
};
//# sourceMappingURL=internal.js.map
