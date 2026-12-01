#!/usr/bin/env node
/**
 * 用**官方 MCP SDK** 当真实客户端，完整模拟 ChatGPT 会走的每一步。
 *
 * 为什么需要这个：ChatGPT 的 UA 是 openai-mcp/1.0.0，它用的可能是 SDK 的
 * 2026-07-28 无状态路径。我们需要确认 SDK 连上来时：
 *   ① 能不能连
 *   ② 能不能列出工具
 *   ③ 能不能真的调用工具
 *
 * 这比 curl 更接近真实客户端——curl 只是「按我以为的格式发」，
 * SDK 是「按规范真的走一遍」。
 */
import { Client, StreamableHTTPClientTransport } from '/home/ubuntu/ashen-chat/node_modules/@modelcontextprotocol/client/dist/index.mjs';

const ENDPOINT = process.env.MCP_URL || 'https://ashencat.icu/mcp';
const TOKEN = process.env.ASHEN_CHAT_TOKEN || '';

let failed = 0;
const check = (label, ok, detail = '') => {
  console.log(`${ok ? '  ✅' : '  ❌'} ${label}${detail ? '  ' + detail : ''}`);
  if (!ok) failed += 1;
};

console.log(`═══ 目标: ${ENDPOINT} ═══`);
console.log(`    令牌: ${TOKEN ? '有' : '无（匿名）'}`);
console.log();

const transport = new StreamableHTTPClientTransport(new URL(ENDPOINT), {
  requestInit: TOKEN ? { headers: { Authorization: `Bearer ${TOKEN}` } } : {},
});

const client = new Client(
  { name: 'chatgpt-sim', version: '1.0.0' },
  { capabilities: {} },
);

try {
  console.log('── 1. 连接（内部会走 initialize 或 server/discover）──');
  const t0 = Date.now();
  await client.connect(transport);
  check('连接成功', true, `${Date.now() - t0}ms`);

  console.log('\n── 2. 服务器信息 ──');
  const ver = client.getServerVersion?.();
  check('拿到 serverInfo', !!ver?.name, JSON.stringify(ver || {}));

  console.log('\n── 3. 列工具（tools/list）──');
  const { tools } = await client.listTools();
  check('工具数量 14', tools.length === 14, `got=${tools.length}`);

  if (tools.length > 0) {
    console.log('\n    工具清单：');
    for (const t of tools) {
      const hasSchema = t.inputSchema && typeof t.inputSchema === 'object';
      const hasDesc = typeof t.description === 'string' && t.description.length > 0;
      const mark = hasSchema ? '✅' : '❌';
      console.log(`      ${mark} ${t.name.padEnd(22)} schema=${hasSchema} desc=${hasDesc ? 'Y' : 'N'}`);
      if (!hasSchema) failed += 1;
    }

    console.log('\n── 4. Schema 合法性检查（ChatGPT 会校验）──');
    let bad = 0;
    for (const t of tools) {
      const s = t.inputSchema || {};
      if (s.type !== 'object') {
        console.log(`      ❌ ${t.name}: inputSchema.type 不是 "object"（是 ${s.type}）`);
        bad += 1;
      }
      if (s.properties === undefined) {
        console.log(`      ⚠️  ${t.name}: inputSchema 没有 properties`);
      }
      // 工具名规范：只允许字母数字下划线连字符
      if (!/^[a-zA-Z0-9_-]{1,64}$/.test(t.name)) {
        console.log(`      ❌ ${t.name}: 工具名不合规`);
        bad += 1;
      }
    }
    check('所有 Schema 合法', bad === 0, bad ? `${bad} 个问题` : '');
  }

  console.log('\n── 5. 实际调用一个工具（tools/call）──');
  if (TOKEN) {
    try {
      const r = await client.callTool({ name: 'chat_me', arguments: {} });
      const txt = (r.content || []).map((c) => c.text || '').join('');
      check('chat_me 调用成功', !r.isError, txt.slice(0, 60).replace(/\n/g, ' '));
    } catch (e) {
      check('chat_me 调用', false, String(e?.message || e).slice(0, 80));
    }
  } else {
    try {
      const r = await client.callTool({ name: 'chat_me', arguments: {} });
      check('不带令牌应报错', !!r.isError, '（预期行为）');
    } catch (e) {
      check('不带令牌抛出错误', true, '（预期行为）');
    }
  }
} catch (e) {
  check('SDK 连接', false, String(e?.message || e));
  if (e?.cause) console.log(`      原因: ${e.cause}`);
} finally {
  try { await client.close(); } catch { /* */ }
}

console.log();
if (failed) {
  console.log(`❌ 失败 ${failed} 项`);
  process.exit(1);
}
console.log('✅ 真实 SDK 客户端全流程通过');
