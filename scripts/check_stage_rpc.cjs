// Run from publish with the isolated data/pg-check test dependency.
const {PGlite} = require('../data/pg-check/node_modules/@electric-sql/pglite');
const fs = require('node:fs');
const assert = require('node:assert/strict');
(async()=>{
  const db = new PGlite();
  try {
    const sql = name => fs.readFileSync('cloudbase/migrations/'+name+'.sql','utf8');
    const schema = sql('20261210000100_backup_schema');
    await db.exec('CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role;');
    await db.exec(schema.slice(0,schema.indexOf('CREATE TABLE message_archives')));
    await db.exec('GRANT ALL ON stage_records TO service_role; GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO service_role;');
    await db.exec(sql('20261216000100_stage_versions'));
    await db.exec('SET ROLE anon');
    await assert.rejects(db.query("select public.app_excel_version('current')"), /permission denied/);
    await db.exec('SET ROLE service_role');
    const key = x => 'backups/excel/'+x.repeat(32)+'.xlsx';
    const version = async slot => (await db.query('select public.app_excel_version($1) as v',[slot])).rows[0].v.key;
    const save = async (x,rows) => (await db.query('select public.app_replace_stages($1::jsonb) as v',[JSON.stringify({key:key(x),rows})])).rows[0].v;
    const row = ['2026-12-16','X','show','song','',null];
    assert.equal((await save('a',Array(1193).fill(row))).count,1193);
    await save('b',[row,row]);
    await assert.rejects(save('c',[row,[null]]), /null value/);
    assert.equal(await version('current'),key('b'));
    assert.equal(await version('previous'),key('a'));
    assert.equal((await db.query('select * from stage_records')).rows.length,2);
    assert.equal((await save('c',[row])).expired,key('a'));
    assert.equal(await version('current'),key('c'));
    assert.equal(await version('previous'),key('b'));
    assert.equal((await db.query('select * from stage_records')).rows.length,1);
    console.log('PostgreSQL import, rollback, rotation and permissions passed');
  } finally { await db.close(); }
})().catch(e=>{console.error(e.message);process.exitCode=1;});
