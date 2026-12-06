// SPDX-License-Identifier: MIT
/**
 * esbuild 插件：CSS modules —— 把 *.module.css 编成「hash 类名 + 映射对象 + 注入调用」。
 *
 * 为什么不用 esbuild 自带的 local-css loader：它只产出「映射对象 + 一份独立 CSS 文件」，
 * 注入还得再走一步；而我们的浏览器半侧产物是「模块体 + __ModuleLoader__ 注册壳」，
 * 没有单独的 CSS 资源通道（官方包的 files 里也只有 lib/client.js）。所以在同一次 bundle
 * 里做完：类名按文件内容 hash（同一个文件永远同一套类名，跨构建稳定），CSS 文本随模块
 * 走，模块首次求值时注入。
 */
import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { dirname, join } from 'node:path'

/**
 * 把 `@import './x.css';` 就地内联。
 *
 * 为什么不用真正的 CSS @import：这份 CSS 最终是字符串、随模块注入的，没有资源通道，
 * 浏览器也拿不到相对路径。内联在 hash 之前做，生成物（色板）一变，类名 hash 跟着变，
 * 宿主那边的 immutable 缓存自然失效——不需要额外的版本号。
 */
function inlineImports(css, baseDir, depth = 0) {
  if (depth > 4) throw new Error('@import 嵌套过深：' + baseDir)
  return css.replace(/@import\s+['"]([^'"]+)['"]\s*;/g, (whole, specifier) => {
    if (!specifier.startsWith('./') && !specifier.startsWith('../')) {
      throw new Error('只支持相对路径的 @import：' + specifier)
    }
    const nested = readFileSync(join(baseDir, specifier), 'utf8')
    return inlineImports(nested, dirname(join(baseDir, specifier)), depth + 1)
  })
}

/** 只认「字母开头的 .class」，因此 0.5 / 647.98px 这类数值不会被误伤。 */
const CLASS_RE = /\.([a-zA-Z][\w-]*)/g

function shortHash(text) {
  return createHash('sha1').update(text).digest('hex').slice(0, 6)
}

export function cssModulesPlugin(injectorPath) {
  return {
    name: 'css-modules',
    setup(build) {
      build.onResolve({ filter: /\.module\.css$/ }, (args) => ({
        path: args.path,
        namespace: 'css-module',
        pluginData: { resolveDir: args.resolveDir },
      }))
      build.onLoad({ filter: /.*/, namespace: 'css-module' }, (args) => {
        const file = join(args.pluginData.resolveDir, args.path)
        // 先内联 @import（色板生成物），再算 hash：生成物变了，类名也跟着变
        const raw = inlineImports(readFileSync(file, 'utf8'), dirname(file))
        const hash = shortHash(raw)
        const mapping = {}
        // 注释里也会出现 .card 这种字样（说明性文字），不能一起 hash 掉：
        // 先把注释挖成占位符，改完类名再原样填回，注释因此保持可读。
        const holes = []
        const protectedCss = raw.replace(/\/\*[\s\S]*?\*\//g, (comment) => {
          holes.push(comment)
          return '\u0000' + (holes.length - 1) + '\u0000'
        })
        // CSS 标识符不能以数字开头：sha1 前 6 位随时可能以数字开头（真机上出过一次
        // 72b366_xxx，浏览器把整批规则当无效选择器丢掉，面板退化成裸文字）。
        // 固定加 pp 前缀，既保证合法，也让这些类名一眼能认出来自栖木。
        const local = (name) => {
          const ident = 'pp' + hash + '_' + name
          // 万一以后有人改前缀：非法标识符会让浏览器丢掉整批规则，且页面上只表现为
          // 「样式全没」，极难定位。宁可构建失败。
          if (!/^[a-zA-Z][\w-]*$/.test(ident)) {
            throw new Error('非法 CSS 标识符（必须以字母开头）：' + ident)
          }
          return ident
        }
        const renamed = protectedCss.replace(CLASS_RE, (whole, name) => {
          mapping[name] = local(name)
          return '.' + local(name)
        })
        const css = renamed.replace(/\u0000(\d+)\u0000/g, (whole, index) => holes[Number(index)])
        const tagId = 'panel-' + hash
        const contents = [
          'import { injectStyles } from ' + JSON.stringify(injectorPath),
          'const css = ' + JSON.stringify(css),
          'injectStyles(' + JSON.stringify(tagId) + ', css)',
          'export default ' + JSON.stringify(mapping),
          '',
        ].join('\n')
        return { contents, loader: 'js', resolveDir: dirname(injectorPath) }
      })
    },
  }
}
