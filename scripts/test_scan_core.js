const assert = require('assert');
// Scan page ka upload-queue logic (templates/quiz/scan_new.html ke CORE hisse) ka test.
// Chalane ke liye: node scripts/test_scan_core.js   (browser ya Django ki zaroorat nahi)
const fs = require('fs'), path = require('path'), vm = require('vm');
const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'quiz', 'scan_new.html'), 'utf8');
const coreSrc = html.split('/*CORE-START*/')[1].split('/*CORE-END*/')[0];
const m = { exports: {} };
vm.runInNewContext(coreSrc + '\nmodule.exports={createScanCore};', { module: m, setTimeout, Promise, Object, Math });
const { createScanCore } = m.exports;
let passed = 0;
async function t(name, fn) { try { await fn(); passed++; console.log('PASS', name); } catch (e) { console.log('FAIL', name, e.message); process.exitCode = 1; } }
const net = () => ({ network: true, message: 'net' });
// server ka naqli: pages list, scripted nakamiyan
function fakeServer(script = {}) {
  const s = { pages: [], calls: [], log: [], fails: script.fails || [] };
  s.api = {
    add: async (it, number) => {
      s.calls.push(number);
      const f = s.fails.shift();
      if (f === 'net-before') throw net();                    // server tak pahuncha hi nahi
      if (f === 'net-after') { s.pages.push(it.name); throw net(); }   // server ne rakh liya, jawab kho gaya
      if (f && f.status) throw f;
      if (number !== s.pages.length + 1) throw { status: 409, code: 'page_exists', next_number: s.pages.length + 1, message: 'x' };
      s.pages.push(it.name);
      return { page: { number, image_url: '/img/' + number } };
    },
    remove: async (n) => { s.pages.splice(n - 1, 1); s.log.push(['rm', n]); },
    reorder: async (order) => { s.pages = order.map(n => s.pages[n - 1]); s.log.push(['order', order.slice()]); },
    replace: async (n, d) => { s.log.push(['replace', n]); }
  };
  return s;
}
const mk = (s, o = {}) => createScanCore(s.api, Object.assign({ sleep: async () => {} }, o));
const fill = (c, names) => names.forEach(n => c.addPending({ name: n, blob: n }));
const states = c => c.items().map(i => i.state[0] + (i.number || '')).join(',');

(async () => {
  await t('10 pages sab chale, numbers 1..10 tarteeb se', async () => {
    const s = fakeServer(), c = mk(s); fill(c, 'abcdefghij'.split(''));
    const r = await c.uploadAll();
    assert.ok(r.ok); assert.deepStrictEqual(s.pages, 'abcdefghij'.split('')); assert.deepStrictEqual(s.calls, [1,2,3,4,5,6,7,8,9,10]);
  });
  await t('internet beech mein tootay (3 retry ke baad ruke), phir sirf baqi pages jayen', async () => {
    const s = fakeServer({ fails: [null, null, null, 'net-before', 'net-before', 'net-before', 'net-before'] });
    const c = mk(s); fill(c, 'abcdefghij'.split(''));
    const r1 = await c.uploadAll();
    assert.ok(!r1.ok && r1.retry); assert.strictEqual(s.pages.length, 3);
    assert.strictEqual(c.counts().done, 3); assert.strictEqual(c.counts().left, 7);
    s.calls.length = 0;
    const r2 = await c.uploadAll();                           // internet wapas
    assert.ok(r2.ok); assert.deepStrictEqual(s.calls, [4,5,6,7,8,9,10]);       // purane 3 dobara nahi bheje
    assert.deepStrictEqual(s.pages, 'abcdefghij'.split(''));
  });
  await t('ek nakami ke baad retry khud kamyab: koi page duplicate nahi', async () => {
    const s = fakeServer({ fails: ['net-before', 'net-before'] });
    const c = mk(s); fill(c, ['a', 'b']); const r = await c.uploadAll();
    assert.ok(r.ok); assert.deepStrictEqual(s.pages, ['a', 'b']);
  });
  await t('jawab kho gaya magar server ne page rakh liya: duplicate nahi banta', async () => {
    const s = fakeServer({ fails: [null, 'net-after'] });
    const c = mk(s); fill(c, ['a', 'b', 'c']); const r = await c.uploadAll();
    assert.ok(r.ok); assert.deepStrictEqual(s.pages, ['a', 'b', 'c']); assert.strictEqual(states(c), 'd1,d2,d3');
  });
  await t('server 500 par retry, 429 par bhi', async () => {
    const s = fakeServer({ fails: [{ status: 500 }, { status: 429 }] });
    const c = mk(s); fill(c, ['a']); assert.ok((await c.uploadAll()).ok);
  });
  await t('kharab image (400) par ruk jata hai, retry nahi, aage ke pages nahi jate', async () => {
    const s = fakeServer({ fails: [null, { status: 400, code: 'bad_image', message: 'kharab' }] });
    const c = mk(s); fill(c, ['a', 'b', 'c']); const r = await c.uploadAll();
    assert.ok(!r.ok && r.fatal); assert.strictEqual(s.pages.length, 1); assert.strictEqual(s.calls.length, 2);
    assert.strictEqual(c.items()[1].state, 'error'); assert.strictEqual(c.items()[2].state, 'pending');
    c.replacePending(c.items()[1].id, { name: 'b2', blob: 'b2' });            // dobara photo
    assert.ok((await c.uploadAll()).ok); assert.deepStrictEqual(s.pages, ['a', 'b2', 'c']);
  });
  await t('page_exists bina maybeSent: conflict (khamoshi se duplicate nahi)', async () => {
    const s = fakeServer(); s.pages.push('other');
    const c = mk(s); fill(c, ['a']); c.items()[0].state = 'pending';
    // client ko lagta hai 0 done, server par 1 page: number=1 -> 409
    const r = await c.uploadAll(); assert.ok(!r.ok && r.conflict); assert.deepStrictEqual(s.pages, ['other']);
  });
  await t('server ke pages load hon to naya page unke baad (resume)', async () => {
    const s = fakeServer(); s.pages = ['p1', 'p2'];
    const c = mk(s); c.loadServer([{ number: 1, image_url: '/1' }, { number: 2, image_url: '/2' }]); fill(c, ['x']);
    assert.ok((await c.uploadAll()).ok); assert.deepStrictEqual(s.calls, [3]); assert.deepStrictEqual(s.pages, ['p1', 'p2', 'x']);
  });
  await t('pending pages ki tarteeb badalna (sirf pending ke andar)', async () => {
    const s = fakeServer(), c = mk(s); c.loadServer([{ number: 1, image_url: '/1' }]); s.pages = ['p1']; fill(c, ['a', 'b', 'c']);
    const idB = c.items()[2].id;
    assert.ok(c.movePending(idB, -1)); assert.deepStrictEqual(c.items().map(i => i.name), [undefined, 'b', 'a', 'c']);
    assert.ok(!c.movePending(c.items()[1].id, -1));                           // done page ke aage nahi ja sakta
    assert.ok(!c.movePending(c.items()[3].id, 1));
    await c.uploadAll(); assert.deepStrictEqual(s.pages, ['p1', 'b', 'a', 'c']);
  });
  await t('server par ban chuke page ki tarteeb: purane numbers ki list jati hai', async () => {
    const s = fakeServer(); s.pages = ['p1', 'p2', 'p3'];
    const c = mk(s); c.loadServer([1, 2, 3].map(n => ({ number: n, image_url: '/' + n })));
    await c.moveDone(c.items()[2].id, -1);
    assert.deepStrictEqual(s.log[0], ['order', [1, 3, 2]]); assert.deepStrictEqual(s.pages, ['p1', 'p3', 'p2']);
    assert.deepStrictEqual(c.items().map(i => i.number), [1, 2, 3]); assert.strictEqual(c.items()[1].url, '/3');
    assert.ok(!(await c.moveDone(c.items()[0].id, -1)));
  });
  await t('done page delete: baqi ke numbers 1..N, agla upload sahi number par', async () => {
    const s = fakeServer(); s.pages = ['p1', 'p2', 'p3', 'p4'];
    const c = mk(s); c.loadServer([1, 2, 3, 4].map(n => ({ number: n, image_url: '/' + n })));
    await c.deleteDone(c.items()[1].id);
    assert.deepStrictEqual(c.items().map(i => i.number), [1, 2, 3]); fill(c, ['n']);
    await c.uploadAll(); assert.deepStrictEqual(s.calls, [4]); assert.deepStrictEqual(s.pages, ['p1', 'p3', 'p4', 'n']);
  });
  await t('server delete nakam ho to local list nahi badalti', async () => {
    const s = fakeServer(), c = mk(s); c.loadServer([{ number: 1, image_url: '/1' }]);
    s.api.remove = async () => { throw { status: 409, message: 'locked' }; };
    await assert.rejects(() => c.deleteDone(c.items()[0].id)); assert.strictEqual(c.items().length, 1);
  });
  await t('pending delete / replace', async () => {
    const s = fakeServer(), c = mk(s); fill(c, ['a', 'b']);
    c.removePending(c.items()[0].id); assert.strictEqual(c.items().length, 1);
    c.replacePending(c.items()[0].id, { blob: 'new' }); assert.strictEqual(c.items()[0].blob, 'new');
  });
  await t('max pages ki had', async () => {
    const c = mk(fakeServer(), { maxPages: 2 }); fill(c, ['a', 'b']); assert.throws(() => c.addPending({}));
  });
  await t('do uploadAll ek saath nahi chalte', async () => {
    const s = fakeServer(), c = mk(s); fill(c, ['a', 'b']);
    const [r1, r2] = await Promise.all([c.uploadAll(), c.uploadAll()]);
    assert.ok(r1.ok && r2.busy); assert.deepStrictEqual(s.pages, ['a', 'b']);
  });
  console.log(`\n${passed} pass`);
})();
