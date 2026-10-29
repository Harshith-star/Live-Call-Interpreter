let account = null;
export async function securityCheck(purpose) {
  const response = await fetch('/api/auth/bot-challenge?purpose='+purpose);
  const challenge = await response.json();
  if (!response.ok) throw Error(challenge.error || 'Security check unavailable.');
  return new Promise((resolve,reject)=>{
    const worker = new Worker(new URL('./bot-worker.js',import.meta.url),{type:'module'});
    const timeout = setTimeout(()=>{worker.terminate();reject(Error('Security check timed out. Please retry.'));},50000);
    const done = () => {clearTimeout(timeout);worker.terminate();};
    worker.onmessage=({data})=>{done();if(data.error || !data.solution)reject(Error(data.error || 'Security check timed out.'));else resolve(data);};
    worker.onerror=()=>{done();reject(Error('Security check unavailable. Please reload.'));};
    worker.postMessage(challenge);
  });
}
export async function getAccount() {
  const r=await fetch('/api/auth/get-session');
  if(!r.ok)throw Error('Login service unavailable. Please retry.');
  account=(await r.json())?.user || null;
  return account;
}
export function currentAccount(){return account;}
export async function signOut(){
  const r=await fetch('/api/auth/sign-out',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  if(!r.ok)throw Error('Sign out failed. Please retry.');
  account=null;sessionStorage.clear();
}
export function showLogin(app,onSuccess,signup=false) {
  app.innerHTML=`<div class="shell"><header class="topbar"><a class="brand" href="/">interline.</a><span class="header-right">PRIVATE AUDIO / REAL-TIME TRANSLATION</span></header>
    <main class="auth-layout"><section class="form-card"><span class="card-number">WELCOME TO INTERLINE</span>
    <h2>${signup?'Create your account':'Welcome back'}</h2><p class="muted">${signup?'Anyone can sign up and create a room.':'Sign in to start or join a conversation.'}</p>
    <form id="auth-form">${signup?'<label for="auth-name">YOUR NAME</label><input id="auth-name" name="name" maxlength="48" autocomplete="name" required>':''}
    <label for="auth-email">EMAIL</label><input id="auth-email" name="email" type="email" maxlength="254" autocomplete="email" required>
    <label for="auth-password">PASSWORD</label><input id="auth-password" name="password" type="password" minlength="12" maxlength="128" autocomplete="${signup?'new-password':'current-password'}" required>
    <p class="helper">Use at least 12 characters. A local security check runs when you continue.</p>
    <button class="primary-btn" id="auth-submit" type="submit">${signup?'Create account':'Sign in'}</button><p id="auth-error" class="form-error" role="alert"></p></form>
    <button type="button" id="auth-switch" class="call-btn">${signup?'Already registered? Sign in':'New here? Create an account'}</button>
    <p class="helper">Accounts are stored on this server. Email recovery is not configured for this local demo.</p></section></main></div>`;
  document.querySelector('#auth-switch').onclick=()=>showLogin(app,onSuccess,!signup);
  document.querySelector('#auth-form').onsubmit=async e=>{
    e.preventDefault();const form=e.target;const button=document.querySelector('#auth-submit');
    button.disabled=true;button.textContent='Running security check…';document.querySelector('#auth-error').textContent='';
    try {
      const proof=await securityCheck(signup?'signup':'signin');button.textContent='Please wait…';
      const body={email:form.elements.email.value,password:form.elements.password.value};
      if(signup)body.name=form.elements.name.value.trim();
      const response=await fetch('/api/auth/'+(signup?'sign-up/email':'sign-in/email'),{
        method:'POST',headers:{'Content-Type':'application/json','X-Bot-Proof':JSON.stringify(proof)},body:JSON.stringify(body)});
      const data=await response.json();
      if(!response.ok)throw Error(data.message || data.error || 'Unable to sign in. Please retry.');
      await getAccount();form.reset();onSuccess();
    } catch(err){document.querySelector('#auth-error').textContent=err.message;}
    finally {button.disabled=false;button.textContent=signup?'Create account':'Sign in';}
  };
}
