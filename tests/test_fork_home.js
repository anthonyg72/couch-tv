// This fork's Night background that follows the focused Keep watching card (tv-home/web/fork-home.js):
// the widest picture the card has, hooked into app.js's paintFocus before any early return, and loaded
// after app.js. Off unless Home settings has fork_backdrop on.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

console.log('Running fork home tests...');
const web = path.join(__dirname, '../tv-home/web');
const sandbox = { window: {}, document: {}, setTimeout: setTimeout, clearTimeout: clearTimeout, Image: function () {} };
vm.runInNewContext(fs.readFileSync(path.join(web, 'fork-home.js'), 'utf8'), sandbox);
const F = sandbox.window.ForkHome;
const pic = (card) => JSON.parse(JSON.stringify(F._pictureOf(card)));   // out of the sandbox's realm
assert(F && typeof F.focus === 'function', 'ForkHome.focus is there');

// a TMDB backdrop comes at 1280, whatever size the row asked for
assert.deepStrictEqual(pic({ backdrop: 'https://image.tmdb.org/t/p/w780/abc.jpg', poster: 'https://image.tmdb.org/t/p/w342/p.jpg' }),
  { url: 'https://image.tmdb.org/t/p/w1280/abc.jpg', portrait: false });
// no backdrop: the poster, shown blurred (portrait)
assert.deepStrictEqual(pic({ poster: 'https://image.tmdb.org/t/p/w342/p.jpg' }),
  { url: 'https://image.tmdb.org/t/p/w1280/p.jpg', portrait: true });
// any other picture as it is
assert.deepStrictEqual(pic({ backdrop: 'http://bridge.example:5400/plex/art/1.jpg' }),
  { url: 'http://bridge.example:5400/plex/art/1.jpg', portrait: false });
assert.strictEqual(F._pictureOf(null), null);
assert.strictEqual(F._pictureOf({ title: 'No pictures' }), null);
F.focus(null);   // nothing shown yet: hides without touching the page

// app.js: the hook is at the top of paintFocus (before Home settings and the other screens return early,
// so they hide it), only in the Night look (not Loop), only with the switch on, only on the Keep watching row
const app = fs.readFileSync(path.join(web, 'app.js'), 'utf8');
const pf = /function paintFocus\(\) \{[\s\S]*?\n  \}\n/.exec(app);
assert(pf, 'paintFocus found');
const hook = pf[0].indexOf('ForkHome.focus(');
assert(hook > 0, 'paintFocus calls ForkHome.focus');
assert(hook < pf[0].indexOf('if (zone === "settings")'), 'the hook comes before the early returns');
assert(/ForkHome\.focus\(NIGHT && !LOOP && ST\.fork_backdrop === true && \(zone === "shelf" \|\| zone === "shelfmenu"\) \? data\.shows\[s\] \|\| null : null\)/.test(pf[0]),
  'only Night, only with fork_backdrop on, only the Keep watching row');

// index.html loads it after app.js
const html = fs.readFileSync(path.join(web, 'index.html'), 'utf8');
assert(html.indexOf('src="fork-home.js"') > html.indexOf('src="app.js"') && html.indexOf('src="app.js"') > 0, 'fork-home.js loads after app.js');

console.log('fork home tests passed.');
