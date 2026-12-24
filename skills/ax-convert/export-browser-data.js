// 지금 열린 도구가 이 브라우저에 저장한 자료(localStorage, IndexedDB)를 파일 하나로 내려받는다. 자료를 바꾸거나 밖으로 보내지 않는다.
// JSON 에 없는 종류는 표시를 붙인다: __file(파일, 그림), __date, __map, __set, __array(빈 칸이 있는 목록. 번호와 값), __bigint, __number(NaN 등), __same(앞에 나온 같은 자료의 위치), __skipped(옮길 수 없음)
(async () => {
  const done = (q) => new Promise((ok, no) => { q.onsuccess = () => ok(q.result); q.onerror = () => no(q.error); });
  const dataUrl = (blob) => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => no(r.error); r.readAsDataURL(blob); });
  const skipped = [];
  const skip = (at, why) => { skipped.push(`${at}: ${why}`); return { __skipped: why }; };

  async function plain(v, at, seen) {
    if (typeof v === 'bigint') return { __bigint: String(v) };
    if (typeof v === 'number' && !Number.isFinite(v)) return { __number: String(v) };
    if (typeof v !== 'object' || v === null) return v;
    if (seen.has(v)) return { __same: seen.get(v) };
    seen.set(v, at);
    if (v instanceof Blob) return { __file: await dataUrl(v), name: v.name };
    if (v instanceof ArrayBuffer || ArrayBuffer.isView(v)) return { __file: await dataUrl(new Blob([v])), type: v.constructor.name };
    if (v instanceof Date) return Number.isNaN(v.getTime()) ? skip(at, '잘못된 날짜') : { __date: v.toISOString() };
    if (v instanceof Map) return { __map: await plain([...v], at, seen) };
    if (v instanceof Set) return { __set: await plain([...v], at, seen) };
    const list = Array.isArray(v);
    if (!list && Object.getPrototypeOf(v) !== Object.prototype) return skip(at, v.constructor.name);
    const out = [];
    for (const [k, x] of Object.entries(v)) out.push([k, await plain(x, `${at}.${k}`, seen)]);
    if (!list) return Object.fromEntries(out);
    return out.length === v.length ? out.map(([, x]) => x) : { __array: Object.fromEntries(out) };
  }

  const count = {};
  const parts = [`{"address":${JSON.stringify(location.origin + location.pathname)},"exportedAt":"${new Date().toISOString()}","localStorage":[`];
  for (let i = 0; i < localStorage.length; i += 1) {
    const key = localStorage.key(i), value = localStorage.getItem(key);
    let rows; try { rows = JSON.parse(value); } catch { rows = null; }
    count[`localStorage ${key}`] = Array.isArray(rows) ? rows.length : 1;
    parts.push(i ? ',\n' : '\n', JSON.stringify({ key, value }));
  }
  parts.push('\n],"indexedDB":[');
  let first = true;
  for (const { name } of await indexedDB.databases()) {
    const db = await done(indexedDB.open(name));
    for (const store of db.objectStoreNames) {
      const at = `${name}/${store}`;
      const s = db.transaction(store).objectStore(store);
      const [keys, values] = await Promise.all([done(s.getAllKeys()), done(s.getAll())]);
      count[at] = keys.length;
      for (let i = 0; i < keys.length; i += 1) {
        const where = `${at}[${i}]`;
        let row; // 한 건이 실패해도 나머지는 내려받는다
        try { row = JSON.stringify({ db: name, store, key: await plain(keys[i], where, new Map()), value: await plain(values[i], where, new Map()) }); }
        catch (e) { row = JSON.stringify({ db: name, store, value: skip(where, e.message) }); }
        parts.push(first ? '\n' : ',\n', row); first = false;
      }
    }
    db.close();
  }
  parts.push(`\n],"skipped":${JSON.stringify(skipped)}}`);

  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob(parts, { type: 'application/json' }));
  a.download = `browser-data-${location.hostname || 'file'}-${Date.now()}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  return { file: a.download, count, skipped };
})();
