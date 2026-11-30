/**
 * 联网搜索权限守卫（web_guard.mjs）
 *
 * 平台把「联网搜索」开关写入 harness 环境变量 AIOPS_WEB_SEARCH_OFF：
 * 关闭时禁止 Agent 通过终端工具访问外网，避免模型绕过开关用 curl /
 * Invoke-WebRequest 自行搜索网页；开启时不干预。
 *
 * 覆盖 dsh 原生 bash / pwsh（含 persistent）与平台桥接的 shell__exec，
 * 挂在 tools/pre-execute 瀑布上直接 deny，属于机制层拦截而非提示词约束。
 *
 * Fail-open：守卫自身异常时放行，避免插件 bug 卡死会话；回环地址
 * （localhost / 127.0.0.1 / ::1）不算外网，便于本地接口调试。
 */

/** Cordis plugin name used by loader diagnostics. */
export const name = 'aiops-web-guard'

/** 终端类工具名（dsh 原生 + 平台 MCP 桥接）。 */
const SHELL_TOOL_RE =
  /^(?:mcp__[A-Za-z0-9_-]+__)?(?:shell__exec|bash|bash_persistent|pwsh|pwsh_persistent|shell|terminal|exec)$/

/** 常见的网络抓取命令（即使没写完整 URL 也视为联网尝试）。 */
const FETCH_COMMAND_RE =
  /(?:^|[|;&\s("'])(?:curl(?:\.exe)?|wget(?:\.exe)?|invoke-webrequest|invoke-restmethod|iwr|irm|start-bitstransfer|aria2c|nc|ncat|telnet)\b/i

/** URL 提取与回环地址判定。 */
const URL_RE = /https?:\/\/[^\s"'`<>|;)]+/gi
const LOOPBACK_URL_RE =
  /^https?:\/\/(?:localhost|127(?:\.\d{1,3}){3}|0\.0\.0\.0|\[::1\])(?=[:/]|$)/i

const DENY_REASON =
  '联网搜索未开启：权限策略禁止终端访问外网。' +
  '如需联网，请打开输入框下方「联网搜索」开关后重试；' +
  '本地文件读写、代码分析与回环地址（localhost）不受影响。'

/** 从工具参数中取出命令文本（不同终端工具字段不同）。 */
function commandOf(args) {
  if (args === null || typeof args !== 'object') return ''
  const value = args.command ?? args.script ?? args.cmd ?? ''
  return typeof value === 'string' ? value : String(value)
}

/**
 * 判断命令是否尝试访问外网。
 * @returns {string} 命中说明；空字符串表示未命中。
 */
function networkAttempt(command) {
  if (!command) return ''
  const urls = [...command.matchAll(URL_RE)].map((m) => m[0])
  for (const url of urls) {
    if (!LOOPBACK_URL_RE.test(url)) return url
  }
  // 只访问回环地址的 curl / Invoke-WebRequest 用于本地调试，放行
  if (urls.length > 0) return ''
  if (FETCH_COMMAND_RE.test(command)) return '网络抓取命令'
  return ''
}

export function apply(ctx) {
  ctx.on('tools/pre-execute', async (exec, next) => {
    try {
      if (process.env.AIOPS_WEB_SEARCH_OFF !== '1') return next()
      if (!SHELL_TOOL_RE.test(String(exec?.name ?? ''))) return next()
      const hit = networkAttempt(commandOf(exec?.arguments))
      if (!hit) return next()
      ctx.logger?.info?.(`${name}: denied ${exec.name} network access (${hit})`)
      return { kind: 'deny', reason: DENY_REASON }
    } catch (error) {
      // Fail-open：守卫异常不阻断工具执行
      ctx.logger?.warn?.(`${name}: guard failed, allow: ${String(error)}`)
      return next()
    }
  })
}
