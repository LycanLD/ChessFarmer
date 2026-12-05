// ChessFarmer — cookie export
// On chess.com AFTER login, open DevTools Console (F12) and paste one of these.
//
// Full cookies include httpOnly (ACCESS_TOKEN etc). document.cookie CANNOT see
// those — so use METHOD 2 for a complete cookie.json.
//
// ---------------------------------------------------------------------------
// METHOD 1 (partial — non-httpOnly only, usually NOT enough)
// ---------------------------------------------------------------------------
// copy(JSON.stringify(document.cookie.split(/;\s*/).filter(Boolean).map(p => {
//   const i = p.indexOf('=');
//   return {
//     name: p.slice(0, i),
//     value: p.slice(i + 1),
//     domain: '.chess.com',
//     path: '/',
//     secure: true,
//     httpOnly: false,
//     sameSite: 'Lax'
//   };
// }), null, 2));
// // → clipboard has JSON. Save as cookie.json
//
// ---------------------------------------------------------------------------
// METHOD 2 (full — includes httpOnly / ACCESS_TOKEN)  ← use this
// ---------------------------------------------------------------------------
// 1. F12 → Network tab → refresh the page
// 2. Click any request to www.chess.com / api.chess.com
// 3. Headers → Request Headers → find "Cookie:"
// 4. Select the value AFTER "Cookie: " (the whole `a=b; c=d; ...` string) and copy
// 5. Paste it between the backticks below, then select all and run
//
// const cookieHeader = `PASTE_THE_COOKIE_HEADER_HERE`;
//
// If you already pasted, run this block:

(() => {
  const raw = typeof cookieHeader === 'string' ? cookieHeader : null;
  if (!raw || raw.includes('PASTE_THE_COOKIE_HEADER')) {
    console.log('%cPaste your Cookie header into cookieHeader first (see comments above).', 'color:#f60');
    return;
  }

  const expires = Math.floor(Date.now() / 1000) + 60 * 60 * 24 * 180;
  const out = raw.split(';').map(s => s.trim()).filter(Boolean).map(pair => {
    const i = pair.indexOf('=');
    const name = pair.slice(0, i);
    const value = pair.slice(i + 1);
    return {
      name,
      value,
      domain: '.chess.com',
      path: '/',
      secure: true,
      httpOnly: name === 'ACCESS_TOKEN' || name.startsWith('__') || name === 'MT3SESSID',
      sameSite: 'Lax',
      expirationDate: expires
    };
  });

  const hasToken = out.some(c => c.name === 'ACCESS_TOKEN');
  const text = JSON.stringify(out, null, 2);
  copy(text);
  console.log(`%cCopied ${out.length} cookies → clipboard${hasToken ? '' : '  (WARNING: no ACCESS_TOKEN)'}`, 'color:#0f0');
  console.log('Save the clipboard as cookie.json next to config.json');
  console.log(text);
})();
