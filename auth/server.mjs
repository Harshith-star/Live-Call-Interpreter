import { createServer } from 'node:http';
import { DatabaseSync } from 'node:sqlite';
import { randomBytes, timingSafeEqual } from 'node:crypto';
import { mkdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs';
import { betterAuth } from 'better-auth';
import { toNodeHandler } from 'better-auth/node';
import { getMigrations } from 'better-auth/db/migration';
import { createAuthMiddleware, APIError } from 'better-auth/api';
import { BotProtection } from './bot.mjs';

const baseURL = process.env.PS1_PUBLIC_BASE_URL;
if (!baseURL || !process.env.INTERNAL_WORKER_KEY) throw Error('Auth requires public URL and internal key');
const dir = process.env.AUTH_DATA_DIR || '/data';
mkdirSync(dir,{recursive:true});
const keyFile = dir+'/auth-secret';
if (!existsSync(keyFile)) writeFileSync(keyFile,randomBytes(48).toString('base64url'),{mode:0o600,flag:'wx'});
const secret = readFileSync(keyFile,'utf8').trim();
const db = new DatabaseSync(dir+'/auth.sqlite');
db.exec('PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000');
const bot = new BotProtection(db,secret);
const auth = betterAuth({
  appName:'Interline', baseURL, secret, database:db, trustedOrigins:[baseURL],
  emailAndPassword:{enabled:true,minPasswordLength:12,maxPasswordLength:128},
  session:{expiresIn:86400,updateAge:3600,cookieCache:{enabled:false}},
  advanced:{useSecureCookies:baseURL.startsWith('https:'),
    ipAddress:{ipAddressHeaders:['x-ps1-client-ip']},
    defaultCookieAttributes:{httpOnly:true,sameSite:'lax'}},
  rateLimit:{enabled:true,storage:'database',window:60,max:60,
    customRules:{'/sign-in/email':{window:60,max:8},'/sign-up/email':{window:60,max:5}}},
  hooks:{before:createAuthMiddleware(async ctx=>{
    if (['/sign-up/email','/sign-in/email'].includes(ctx.path)) {
      let proof;
      try { proof = JSON.parse(ctx.headers?.get('x-bot-proof') || 'null'); } catch {}
      if (!await bot.consume(proof,ctx.path === '/sign-up/email' ? 'signup' : 'signin'))
        throw new APIError('FORBIDDEN',{message:'Complete the security check and try again.'});
    }
  })},
});
const migrations = await getMigrations(auth.options);
await migrations.runMigrations();
const handler = toNodeHandler(auth);
const allowed = new Set(['/api/auth/sign-up/email','/api/auth/sign-in/email','/api/auth/sign-out','/api/auth/get-session']);
const json = (res,status,value) => {res.writeHead(status,{'content-type':'application/json','cache-control':'no-store'});res.end(JSON.stringify(value));};
async function body(req) {
  if (!(req.headers['content-type'] || '').startsWith('application/json')) throw Error('json_required');
  const chunks=[]; let size=0;
  for await(const chunk of req) {size+=chunk.length;if(size>16384)throw Error('body_too_large');chunks.push(chunk);}
  return JSON.parse(Buffer.concat(chunks).toString());
}
function internal(req) {
  const a=Buffer.from(req.headers['x-worker-key'] || '');
  const b=Buffer.from(process.env.INTERNAL_WORKER_KEY);
  return a.length===b.length && timingSafeEqual(a,b);
}
const server = createServer({maxHeaderSize:16384},async(req,res)=>{
  try {
    const path = new URL(req.url,baseURL).pathname;
    if(path==='/internal/session' && req.method==='GET') {
      if(!internal(req))return json(res,403,{error:'forbidden'});
      const session=await auth.api.getSession({headers:new Headers({cookie:req.headers.cookie || ''})});
      return json(res,200,session ? {user:{id:session.user.id}} : null);
    }
    if (path==='/internal/bot-consume' && req.method==='POST') {
      if (!internal(req)) return json(res,403,{error:'forbidden'});
      const data=await body(req);
      return json(res,200,{valid:await bot.consume(data.proof,'room')});
    }
    if (req.headers.origin && req.headers.origin!==baseURL) return json(res,403,{error:'origin_not_allowed'});
    const address=req.headers['x-ps1-client-ip'] || req.socket.remoteAddress;
    if (!bot.limit(address,'requests',120)) return json(res,429,{error:'Too many requests. Please wait a minute.'});
    if (path==='/api/auth/bot-challenge' && req.method==='GET') {
      const purpose=new URL(req.url,baseURL).searchParams.get('purpose');
      if (!['signup','signin','room'].includes(purpose)) return json(res,400,{error:'invalid_purpose'});
      if (!bot.limit(address,'challenge',20)) return json(res,429,{error:'Please wait before trying again.'});
      return json(res,200,await bot.issue(purpose));
    }
    if (!allowed.has(path) || !['GET','POST'].includes(req.method)) return json(res,404,{error:'not_found'});
    if (req.method==='POST' && req.headers.origin!==baseURL) return json(res,403,{error:'origin_required'});
    if (Number(req.headers['content-length'] || 0)>16384) return json(res,413,{error:'body_too_large'});
    await handler(req,res);
  } catch { if(!res.headersSent) json(res,400,{error:'Invalid request. Please retry.'}); else res.end(); }
});
server.requestTimeout=10000;server.headersTimeout=10000;server.keepAliveTimeout=5000;
server.listen(Number(process.env.PORT || 3001),process.env.AUTH_BIND || '0.0.0.0',()=>console.log('Interline auth ready'));
