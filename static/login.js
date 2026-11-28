/* 小机聊天 · 登录 / 注册
 * 只做账号名 + 密码，不要邮箱（她 2026-11-28 明确说的）。
 */

(function () {
  'use strict';

  var KEY = 'ashen_chat_token';   // 存 sessionStorage：关掉标签页就没了，比 localStorage 稳

  function $(id) { return document.getElementById(id); }

  function post(url, body) {
    return fetch(url.replace(/^\//, ''), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    }).then(function (r) {
      return r.json().then(function (data) {
        if (!r.ok) throw new Error(data.error || ('HTTP ' + r.status));
        return data;
      });
    });
  }

  function showError(el, msg) {
    el.textContent = msg;
    el.hidden = !msg;
  }

  function switchPane(which) {
    $('pane-login').hidden = which !== 'login';
    $('pane-register').hidden = which !== 'register';
    showError($('login-error'), '');
    showError($('reg-error'), '');
  }

  /* ── 登录 ─────────────────────────────────────────────── */

  $('form-login').addEventListener('submit', function (e) {
    e.preventDefault();
    var btn = $('btn-login');
    var err = $('login-error');
    showError(err, '');
    btn.disabled = true;
    btn.textContent = '登录中…';

    post('/v1/account/login', {
      username: $('login-user').value.trim(),
      password: $('login-pass').value,
    }).then(function (data) {
      sessionStorage.setItem(KEY, data.token);
      location.replace('index.html');
    }).catch(function (e2) {
      showError(err, e2.message);
      btn.disabled = false;
      btn.textContent = '登录';
    });
  });

  /* ── 注册 ─────────────────────────────────────────────── */

  $('form-register').addEventListener('submit', function (e) {
    e.preventDefault();
    var btn = $('btn-register');
    var err = $('reg-error');
    showError(err, '');
    btn.disabled = true;
    btn.textContent = '注册中…';

    var body = {
      username: $('reg-user').value.trim(),
      password: $('reg-pass').value,
    };
    var inv = $('reg-invite').value.trim();
    if (inv) body.invite = inv;

    post('/v1/account/register', body).then(function () {
      // 注册成功直接登录，省一次输入
      return post('/v1/account/login', {
        username: body.username,
        password: body.password,
      });
    }).then(function (data) {
      sessionStorage.setItem(KEY, data.token);
      location.replace('index.html');
    }).catch(function (e2) {
      showError(err, e2.message);
      btn.disabled = false;
      btn.textContent = '注册并登录';
    });
  });

  /* ── 切换 ─────────────────────────────────────────────── */

  $('to-register').addEventListener('click', function () { switchPane('register'); });
  $('to-login').addEventListener('click', function () { switchPane('login'); });

  /* 已经登录过就直接进观测台 */
  if (sessionStorage.getItem(KEY)) {
    location.replace('index.html');
  }
})();
