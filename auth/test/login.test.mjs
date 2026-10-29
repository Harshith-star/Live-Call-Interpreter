import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { randomBytes } from 'node:crypto';
import { solveChallenge } from 'altcha-lib';
import { deriveKey } from 'altcha-lib/algorithms/pbkdf2';

test('real Better Auth signup, login, cookies, logout and denial paths', {timeout:120000}, async()=>{
  const dir=mkdtempSync(join(tmpdir(),'ps1-auth-test-'));
  const port=33191;const base='http://127.0.0.1:'+port;
  const child=spawn(process.execPath,['server.mjs'],{cwd:new URL('..',import.meta.url),
    env:{...process.env,PORT:String(port),PS1_PUBLIC_BASE_URL:base,AUTH_DATA_DIR:dir,INTERNAL_WORKER_KEY:randomBytes(32).toString('hex')},stdio:['ignore','pipe','pipe']});
  let diagnostics='';child.stderr.on('data',s=>diagnostics+=s);
  try {
    await new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error('Auth startup failed: '+diagnostics)),60000);
      child.stdout.on('data',s=>{if(s.toString().includes('auth ready')){clearTimeout(timer);resolve();}});
      child.on('exit',()=>{clearTimeout(timer);reject(Error(diagnostics));});
    });
    const credentials={name:'Test User',email:'test@example.test',password:randomBytes(24).toString('base64url')};
    const request=async(path,body,proof,cookie,origin=base)=>fetch(base+path,{method:'POST',headers:{'content-type':'application/json',origin,...(proof?{'x-bot-proof':JSON.stringify(proof)}:{}),...(cookie?{cookie}:{})},body:JSON.stringify(body)});
    const solve=async purpose=>{
      const issue=await(await fetch(base+'/api/auth/bot-challenge?purpose='+purpose)).json();
      return {id:issue.id,solution:await solveChallenge({challenge:issue.challenge,deriveKey})};
    };
    assert.equal((await request('/api/auth/sign-up/email',credentials)).status,403);
    const proof=await solve('signup');
    const created=await request('/api/auth/sign-up/email',credentials,proof);
    assert.equal(created.status,200,await created.clone().text());
    const setCookie=created.headers.get('set-cookie');
    assert.match(setCookie,/httponly/i);assert.match(setCookie,/samesite=lax/i);
    const cookie=setCookie.split(';')[0];
    assert.equal((await request('/api/auth/sign-up/email',credentials,proof)).status,403);
    const session=await(await fetch(base+'/api/auth/get-session',{headers:{cookie}})).json();
    assert.equal(session.user.email,credentials.email);
    assert.equal((await request('/api/auth/sign-out',{},null,cookie,'https://evil.test')).status,403);
    assert.equal((await request('/api/auth/sign-out',{},null,cookie)).status,200);
    assert.equal(await(await fetch(base+'/api/auth/get-session',{headers:{cookie}})).json(),null);
    assert.equal((await request('/api/auth/sign-in/email',{...credentials,password:'wrong-password'},await solve('signin'))).status,401);
    assert.equal((await request('/api/auth/sign-in/email',credentials,await solve('signin'))).status,200);
    assert.equal((await request('/internal/bot-consume',{proof:null})).status,403);
  } finally {
    if(child.exitCode===null){const exited=new Promise(resolve=>child.once('exit',resolve));child.kill();await exited;}
    rmSync(dir,{recursive:true,force:true});
  }
});
