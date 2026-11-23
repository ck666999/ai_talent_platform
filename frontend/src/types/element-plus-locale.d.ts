/**
 * Element Plus 中文语言包只有 .mjs 无类型声明（node_modules 内缺 zh-cn.d.ts），
 * TS 严格模式下 import 会报 TS7016，这里手动声明模块类型。
 */
declare module 'element-plus/es/locale/lang/zh-cn' {
  const zhCn: Record<string, any>
  export default zhCn
}
