import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { readerIdentity, mcpHandler, TurnText, remotePrompt } from '../plugin/plugin.js';

const manifest = JSON.parse(readFileSync(new URL('../plugin/manifest.json', import.meta.url)));
const grok = manifest.id === 'carlomanuali.grok';
const current = {key:'local', relay:'wss://example.test',
  type: grok ? 'carlomanuali.grok/grok' : 'carlomanuali.antigravity/gemini',
  pubkey: 'a'.repeat(64)};
const check = overrides => readerIdentity({snapshot:()=>({running:[{...current,...overrides}]})}, 'local');
const identity = {pubkey:current.pubkey, relay:current.relay};
assert.deepEqual(check({}), identity);
for (const field of Object.keys(current)) assert.equal(check({[field]:'other'}), null);
assert.equal(readerIdentity({}, 'local'), null);
let active = true, eligible = true, calls = [], output = '{"content":[]}';
const host = {runCommand: async (id, body) => {
  if (!JSON.parse(body).name) return JSON.stringify(eligible && id === "gbrain-read" && body === JSON.stringify({identity}));
  calls.push([id,JSON.parse(body)]);
  if (output === 'throw') throw Error('private');
  return output;
}};
const buzz = async ({method}) => ({result:method==='tools/list' ? {tools:[]} : {isError:true}});
const advertised = new Set();
const handler = mcpHandler(buzz, host, ()=>undefined, false, ()=>active,
  ...grok ? [advertised] : [], ()=>eligible && check({}));
const list = async () => (await handler({method:'tools/list'})).result.tools.map(t=>t.name).filter(n=>n.startsWith('gbrain'));
assert.deepEqual(await list(), ['gbrain_search','gbrain_get_page']);
const turn = new TurnText(()=>active,advertised);
function permitted(name) {
  const toolCall = grok ? {rawInput:{variant:'UseTool',tool_name:name}} : {name};
  return turn.permission({toolCall,options:[{kind:'allow_once',optionId:'ok'}]}).optionId === 'ok';
}
const prefix = grok ? 'buzz__' : 'mcp_buzz_';
const call = async (name,args={}) => (await handler({id:9,method:'tools/call',params:{name,arguments:args}})).result;
for (const [name,args] of [['gbrain_search',{query:'fixture',source_id:'example-private',limit:5}],
                           ['gbrain_get_page',{slug:'fixture',source_id:'example-public'}]]) {
  assert.ok(permitted(prefix+name));
  assert.deepEqual(await call(name,args),{content:[]});
  assert.deepEqual(calls.pop(),['gbrain-read',{identity,name,arguments:args}]);
}
for (const name of ['gbrain_query','gbrain_put_page','gbrain_search_x','gbrain_get_page2','gbrain_Search','gbrain__search','GBrain_search']) {
  turn.refused = undefined;
  assert.ok(!permitted(prefix+name));
  // The turn's post names the refused tool (Grok's permission keeps it).
  if (grok) assert.equal(turn.refused, prefix+name);
  assert.ok((await call(name)).isError);
}
if (grok) {
  // With both options offered, an unlisted GBrain name picks reject and is named.
  const both = new TurnText(()=>true, new Set(['gbrain_put_page']));
  const answer = both.permission({toolCall:{rawInput:{variant:'UseTool',tool_name:'buzz__gbrain_put_page'}},
    options:[{kind:'allow_once',optionId:'ok'},{kind:'reject_once',optionId:'no'}]});
  assert.equal(answer.optionId, 'no');
  assert.equal(both.refused, 'buzz__gbrain_put_page');
}
for (const name of ['other__search','gbrain-other__search','mcp_other_search','mcp_gbrain_search','mcp_gbrain2_search','run_command'])
  assert.ok(!permitted(name));
active = false;
assert.ok((await call('gbrain_search')).isError);
active = true;
eligible = false;
assert.deepEqual(await list(),[]);
assert.ok((await call('gbrain_get_page')).isError);
assert.equal(calls.length,0);
eligible = true;
for (output of ['throw',null,'{}','malformed']) {
  const error = await call('gbrain_search');
  assert.ok(error.isError && !JSON.stringify(error).includes('private'));
}
// The session head names the reads only when they are on, inside buzz-context.
const head = on => remotePrompt({name:'Agent'}, {where:'a channel'}, {instructions:'', allowWrites:false}, on);
assert.ok(!head(false).includes('gbrain'));
assert.ok(head(true).indexOf('gbrain_search') > 0 && head(true).indexOf('gbrain_search') < head(true).indexOf('</buzz-context>'));
assert.ok(head(true).includes('gbrain_get_page'));
console.log('GBrain adapter checks passed');
