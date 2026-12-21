import { expect, mock, test } from 'claude-code/testing'

const CFG = '/u/demo/claude-code/.claude/pseudo-guard.json'
const G = { root: '/u/demo/원본', workspace: '/u/demo/작업', bundle: '/u/demo/claude-code', mcp: 'pseudonymizer' }

function world(on: Parameters<Parameters<typeof test>[1]>[1], env: Record<string, string>, file: string | null) {
  mock.env(on, env)
  on('fs.read', (_, e) => {
    if (file === null || e.path !== CFG) throw new Error('없음')
    return { value: file }
  })
  on('session.cwd', () => ({ value: G.bundle }))
  on('session.root', () => ({ value: G.bundle }))
  on('tool.call', () => ({ result: {} }))   // 엔진 대신: 통과한 호출은 빈 결과
}

const denied = (r: unknown) => typeof (r as { deny?: unknown }).deny === 'string'

test('PSEUDO_GUARD가 없으면 아무것도 막지 않는다', async ($, on) => {
  world(on, {}, null)
  expect(denied(await $.tool.call({ tool: 'Bash', command: 'ls' }))).toBe(false)
  expect(denied(await $.tool.call({ tool: 'Read', file_path: '/u/demo/원본/명부.xlsx' }))).toBe(false)
})

test('켜지면 가명화 MCP와 묶음 폴더 안 파일만 허용한다', async ($, on) => {
  world(on, { PSEUDO_GUARD: CFG }, JSON.stringify(G))
  expect(denied(await $.tool.call({ tool: 'mcp__pseudonymizer__list_files' } as never))).toBe(false)
  expect(denied(await $.tool.call({ tool: 'AskUserQuestion', questions: [] } as never))).toBe(false)
  expect(denied(await $.tool.call({ tool: 'Read', file_path: '/u/demo/claude-code/사용법.md' }))).toBe(false)
  expect(denied(await $.tool.call({ tool: 'Write', file_path: 'report.md', content: 'x' }))).toBe(false)  // 상대경로 = 묶음 안
})

test('켜지면 원본·작업 폴더와 그 밖의 도구를 막는다', async ($, on) => {
  world(on, { PSEUDO_GUARD: CFG }, JSON.stringify(G))
  const cases = [
    { tool: 'Read', file_path: '/u/demo/원본/명부.xlsx' },
    { tool: 'Read', file_path: '/u/demo/claude-code/../원본/명부.xlsx' },        // .. 우회
    { tool: 'Read', file_path: '/u/demo/원본/명부.xlsx'.normalize('NFD') },        // NFD 한글 경로
    { tool: 'Read', file_path: '/u/demo/작업/outputs/c_1/명부.xlsx' },
    { tool: 'Read', file_path: '/etc/hosts' },                                    // 묶음 밖
    { tool: 'Edit', file_path: '/u/demo/claude-code/.claude/settings.json', old_string: 'a', new_string: 'b' },
    { tool: 'Write', file_path: '/u/demo/claude-code/start.sh', content: 'x' },
    { tool: 'Bash', command: 'cat ~/x' },
    { tool: 'WebFetch', url: 'https://example.com', prompt: 'p' },
    { tool: 'mcp__kordoc__parse_document', file_path: '/tmp/a.hwp' },            // 다른 MCP
    { tool: 'mcp__pseudonymizer__read_file', file_id: '/u/demo/원본/명부.xlsx' }, // 가명화 MCP라도 경로가 들면
    { tool: 'BrandNewTool', anything: 1 },                                          // 새 버전의 새 도구
  ]
  for (const c of cases) expect([c.tool, denied(await $.tool.call(c as never))]).toEqual([c.tool, true])
})

test('설정 파일을 못 읽으면 모든 도구를 막는다', async ($, on) => {
  world(on, { PSEUDO_GUARD: CFG }, null)
  expect(denied(await $.tool.call({ tool: 'mcp__pseudonymizer__list_files' } as never))).toBe(true)
  expect(denied(await $.tool.call({ tool: 'Read', file_path: '/u/demo/claude-code/사용법.md' }))).toBe(true)
})
