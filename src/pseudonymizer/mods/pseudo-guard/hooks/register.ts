/**
 * 가명화 MCP 차단 모드 (Claude Code용).
 *
 * `pseudo claude-code <폴더>`가 만든 묶음의 start.sh가 환경 변수 PSEUDO_GUARD에
 * 설정 파일(.claude/pseudo-guard.json: root·workspace·bundle) 경로를 넣고 이 모드를 붙인다.
 * 환경 변수가 없으면 아무것도 하지 않는다(일반 Claude Code 세션).
 *
 * 기본 거부: 가명화 MCP 도구와 무해한 도구 몇 개만 허용하고, Read·Write·Edit는 묶음 폴더 안에서만,
 * 어떤 도구든 입력에 원본·작업 폴더 경로가 있으면 거부한다. Claude Code 새 버전에 새 도구가 생겨도
 * 목록에 없으면 막힌다(settings.json의 deny 목록만으로는 새 도구를 막지 못했다: docs/05 4절).
 * 설정 파일을 읽지 못하면 모든 도구를 거부한다(닫힌 쪽으로 실패).
 */
import type { EngineInterface, Register } from 'claude-code'

type Guard = { root: string; workspace: string; bundle: string; mcp: string }

const SAFE = new Set([
  'AskUserQuestion', 'ToolSearch', 'TodoWrite', 'TaskCreate', 'TaskUpdate', 'TaskList', 'TaskGet',
  'EnterPlanMode', 'ExitPlanMode',
])
const FILE_TOOLS = new Set(['Read', 'Write', 'Edit'])
const PROTECTED_IN_BUNDLE = ['.claude', '.mcp.json', 'start.sh', 'pseudo-guard']

/** 경로를 NFC로 바꾸고 `.`·`..`을 풀어 절대경로로 만든다(macOS는 한글 경로를 NFD로 줄 때가 있다). */
export function norm(p: string, base = '/'): string {
  const s = p.normalize('NFC')
  const full = s.startsWith('/') ? s : `${base}/${s}`
  const parts: string[] = []
  for (const seg of full.split('/')) {
    if (seg === '' || seg === '.') continue
    if (seg === '..') parts.pop()
    else parts.push(seg)
  }
  return '/' + parts.join('/')
}

export function inside(p: string, dir: string): boolean {
  const a = norm(p), d = norm(dir)
  return a === d || a.startsWith(d + '/')
}

/** 도구 하나를 판정한다. 반환: 거부 사유(한국어) 또는 null(허용). */
export function verdict(g: Guard, tool: string, input: Record<string, unknown>, cwd: string): string | null {
  const text = JSON.stringify(input).normalize('NFC')
  for (const dir of [g.root, g.workspace]) {
    const d = norm(dir)
    if (text.includes(d) || text.includes(d.replace(/^\/Users\/[^/]+/, '~'))) {
      return '원본·작업 폴더는 가명화 MCP 도구로만 엽니다'
    }
  }
  if (tool.startsWith(`mcp__${g.mcp}__`)) return null
  if (SAFE.has(tool)) return null
  if (FILE_TOOLS.has(tool)) {
    const fp = typeof input.file_path === 'string' ? norm(input.file_path, cwd) : ''
    if (!fp || !inside(fp, g.bundle)) return '파일 도구는 이 묶음 폴더 안에서만 씁니다'
    if (tool !== 'Read' && PROTECTED_IN_BUNDLE.some(x => inside(fp, `${norm(g.bundle)}/${x}`))) {
      return '묶음의 차단 설정 파일은 고칠 수 없습니다'
    }
    return null
  }
  return `${tool} 도구는 가명화 묶음에서 쓰지 않습니다(가명화 MCP 도구만 허용)`
}

// undefined: 아직 안 읽음, null: 꺼짐(환경 변수 없음), 'broken': 켜야 하는데 설정을 못 읽음
let guard: Guard | null | 'broken' | undefined
let blocked = 0

async function load($: EngineInterface): Promise<Guard | null | 'broken'> {
  if (guard !== undefined) return guard
  const path = await $.env.get('PSEUDO_GUARD')
  if (!path) return (guard = null)
  try {
    const g = JSON.parse(String(await $.fs.read(path)))
    if (typeof g.root !== 'string' || typeof g.workspace !== 'string' || typeof g.bundle !== 'string') throw new Error('bad')
    guard = { root: g.root, workspace: g.workspace, bundle: g.bundle, mcp: typeof g.mcp === 'string' ? g.mcp : 'pseudonymizer' }
  } catch {
    guard = 'broken'
  }
  return guard
}

export const register: Register = on => {
  guard = undefined
  blocked = 0

  on('session.start', async ($, e, next) => {
    const g = await load($)
    if (g) {
      $.ui.status(g === 'broken' ? '가명화 차단 모드: 설정을 읽지 못해 모든 도구를 막는 중' : '가명화 차단 모드 켜짐')
      await $.command.register({ name: 'pseudo-guard', description: '가명화 차단 모드 상태 보기' })
    }
    return next(e)
  })

  on('command.run', { command: 'pseudo-guard' }, async $ => {
    const g = await load($)
    if (!g) return { text: '가명화 차단 모드는 꺼져 있습니다(묶음의 start.sh로 열지 않은 세션).' }
    if (g === 'broken') return { text: '가명화 차단 모드: 설정 파일을 읽지 못해 모든 도구를 막고 있습니다. start.sh로 다시 여세요.' }
    return {
      text: [
        '가명화 차단 모드 켜짐',
        `- 허용: 가명화 MCP 도구, ${[...SAFE].join(', ')}`,
        `- Read·Write·Edit: 이 묶음 폴더 안에서만`,
        '- 원본·작업 폴더 경로가 든 호출과 그 밖의 도구: 거부',
        `- 이번 세션에서 막은 호출: ${blocked}건`,
      ].join('\n'),
    }
  })

  on('tool.call', async ($, e, next) => {
    const g = await load($)
    if (!g) return next(e)
    if (g === 'broken') {
      blocked++
      return { deny: '가명화 차단 모드: 설정 파일을 읽지 못해 모든 도구를 막았습니다. start.sh로 다시 여세요.' }
    }
    const { tool, tool_use_id, agentId, requestMeta, ...input } = e as unknown as Record<string, unknown>
    void tool_use_id; void agentId; void requestMeta
    const why = verdict(g, String(tool), input, await $.session.cwd())
    if (why) {
      blocked++
      return { deny: `가명화 차단 모드: ${why}` }
    }
    return next(e)
  }).catch(($, e, next) => (next.called ? next(e) : { deny: '가명화 차단 모드: 판정 중 오류가 나서 막았습니다.' }))
}
