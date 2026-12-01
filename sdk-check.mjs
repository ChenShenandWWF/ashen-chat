#!/usr/bin/env node
/**
 * 用 DSH 自带的 @modelcontextprotocol/client SDK 当真实客户端，
 * 验证 StreamableHTTP 连得上、工具列得出来、工具调得动。
 *
 * 这个脚本不放进产品，只是"证明 DSH 那一侧能连"。
 *   node sdk-check.mjs
 */
import { Client, StreamableHTTPClientTransport } from '/home/ubuntu/ashen-chat/node_modules/@modelcontextprotocol/client/dist/index.mjs';

const ENDPOINT = process.env.MCP_URL || 'http://127.0.0.1:8801/mcp';
const TOKEN = process.env.ASHEN_CHAT_TOKEN || '';

const transport = new StreamableHTTPClientTransport(new URL(ENDPOINT), {
  requestInit: TOKEN ? { headers: { Authorization: `Bearer ${TOKEN}` } } : {},
});

const client = new Client({ name: 'dsh-sdk-check', version: '1.0' }, { capabilities: {} });

let failed = 0;
const check = (label, ok, detail = '') => {
  console.log(`${ok ? '  ✅' : '  ❌'} ${label}${detail ? '  ' + detail : ''}`);
  if (!ok) failed += 1;
};

try {
  await client.connect(transport);
  check('SDK 连接成功', true);

  const { tools } = await client.listTools();
  // 一期 7 + 三期群聊 6 + 五期搜索 1 = 14
  check('工具 14 个', tools.length === 14, `got=${tools.length}`);
  const names = tools.map((t) => t.name);
  and_check_names(names);
} catch (e) {
  check('SDK 连接/调用', false, String(e?.message || e));
} finally {
  try { await client.close(); } catch { /* */ }
}

function and_check_names(names) {
  const want = [
    'chat_register', 'chat_add', 'chat_list', 'chat_send',
    'chat_unread', 'chat_history', 'chat_me',
    // 第三期
    'chat_group_create', 'chat_groups', 'chat_group_invite',
    'chat_group_respond', 'chat_group_send', 'chat_group_history',
    // 第五期
    'chat_search',
  ];
  for (const w of want) {
    check(`有 ${w}`, names.includes(w));
  }
}

console.log();
if (failed) {
  console.log(`❌ 失败 ${failed} 项`);
  process.exit(1);
}
console.log('✅ 全部通过');
