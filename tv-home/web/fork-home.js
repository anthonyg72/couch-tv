// This fork (anthonyg72/couch-tv): the Night look's background follows the focused Keep watching card, as
// Projectivy's "focused program" wallpaper does. Off unless Home settings has fork_backdrop on (the Look lab,
// http://<bridge>:5400/look). app.js calls ForkHome.focus(card or null) on every focus paint (paintFocus).
//
// The show's picture fades in over the scene (its clock too) and under the scrim, the rows and the top bar,
// darkened toward the bottom so the cards stay readable; it fades out when the focus leaves the row. A short
// pause first, so running along the row does not load every picture on the way.
//
// Also this fork's speed rules (measured on a Google TV Streamer, 26 Dec 2026): an endless animation makes
// the TV draw a new frame 60 times a second, and with the home's full-screen layers that kept 2 of its 4
// cores busy with nobody touching it, and every key press waited behind those frames (93 ms a frame, all of
// them late). With none running, the home sits at about 5% and a press draws in about 12 ms. So the endless
// ones that show on the home are off (the waveform behind the dock, the scrolling Now playing title, its
// equaliser, the focused tile's sway and glint, Classic's drifting photo), and any other endless animation
// is frozen after 4 s without a key press. Moving an app (its wiggle) is never frozen.
(function () {
  var css = ".amb-wave{display:none!important}" +
    ".np-title-track,.np-title-track *{animation:none!important;transform:none!important}" +
    ".np-eq i,.tile.focus .face,.tile.focus .face::after,.bg img.on{animation:none!important}" +
    "html.fork-still *:not(.lifted):not(.lifted *),html.fork-still *::before,html.fork-still *::after{animation-play-state:paused!important}";
  var el = document.createElement("style");
  el.textContent = css;
  (document.head || document.documentElement).appendChild(el);
  var still = 0, root = document.documentElement;
  function wake() {
    if (still) clearTimeout(still);
    root.classList.remove("fork-still");
    still = setTimeout(function () { root.classList.add("fork-still"); }, 4000);
  }
  ["keydown", "keyup", "pointerdown"].forEach(function (t) { window.addEventListener(t, wake, true); });
  wake();
})();

// After a deploy (fork/auto-deploy.sh) the home reloads itself, so it never keeps an old page until the TV
// restarts: it asks the bridge for its commit (/api/fork/version, no key) every 5 minutes and when it comes
// back on screen, and once that changed it reloads the next time it is on screen and the remote has been
// left alone for a minute (never mid-press, never while an app is in front).
(function () {
  if (!window.fetch || !/^https?:$/.test(location.protocol)) return;
  var base = null, pending = false, lastKey = Date.now();
  ["keydown", "keyup", "pointerdown"].forEach(function (t) { window.addEventListener(t, function () { lastKey = Date.now(); }, true); });
  function ask() {
    fetch("/api/fork/version", { cache: "no-store", credentials: "omit" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        var rev = j && typeof j.rev === "string" ? j.rev : "";
        if (!rev) return;
        if (base === null) base = rev;
        else if (rev !== base) pending = true;
      }, function () {});
  }
  function maybeReload() {
    if (pending && document.visibilityState === "visible" && Date.now() - lastKey > 60000) location.reload();
  }
  ask();
  setInterval(function () { ask(); maybeReload(); }, 5 * 60000);
  setInterval(maybeReload, 15000);
  document.addEventListener("visibilitychange", function () { if (document.visibilityState === "visible") ask(); });
})();

(function () {
  var layer = null, imgs = [], cur = 0, shown = "", timer = 0, ticket = 0;

  function style() {
    var css = ".fork-backdrop{position:fixed;top:0;right:0;bottom:0;left:0;pointer-events:none;opacity:0;transition:opacity .45s ease}" +
      ".fork-backdrop.on{opacity:1}" +
      ".fork-backdrop img{position:absolute;top:0;left:0;width:100%;height:100%;object-fit:cover;opacity:0;transition:opacity .4s ease}" +
      ".fork-backdrop img.on{opacity:1}" +
      // darkened by a layer over it, not a CSS filter: a filter on a full-screen picture is redrawn on every frame of a fade
      ".fork-backdrop::after{content:'';position:absolute;top:0;right:0;bottom:0;left:0;" +
      "background:linear-gradient(to top,rgba(0,0,0,.9) 0%,rgba(0,0,0,.6) 45%,rgba(0,0,0,.45) 70%,rgba(0,0,0,.6) 100%)}" +
      "@media (prefers-reduced-motion: reduce){.fork-backdrop,.fork-backdrop img{transition:none}}";
    var el = document.createElement("style");
    el.textContent = css;
    document.head.appendChild(el);
  }

  function ensure() {
    if (layer) return layer;
    style();
    layer = document.createElement("div");
    layer.className = "fork-backdrop";
    layer.setAttribute("aria-hidden", "true");
    for (var i = 0; i < 2; i++) {
      var im = document.createElement("img");
      im.alt = ""; im.decoding = "async";
      layer.appendChild(im); imgs.push(im);
    }
    // just before the scrim: over the scenes and the weather, under the rows (.home, z-index 1) and the top bar (2)
    var scrim = document.querySelector(".scrim");
    if (scrim && scrim.parentNode) scrim.parentNode.insertBefore(layer, scrim);
    else document.body.appendChild(layer);
    return layer;
  }

  function hide() {
    clearTimeout(timer);
    ticket++;
    shown = "";
    if (layer) layer.classList.remove("on");
  }

  // The card's wide picture: a TMDB backdrop at 1280 rather than the row's smaller copy. A card with only a
  // tall poster keeps the scene (a poster blown up to the screen needs a blur, too slow to draw on this TV).
  function pictureOf(card) {
    if (!card) return null;
    var u = card.backdrop || "";
    if (typeof u !== "string" || !u) return null;
    u = u.replace(/\/t\/p\/w(300|342|500|780)\//, "/t/p/w1280/");
    return { url: u, portrait: false };
  }

  function show(pic) {
    if (!pic) { hide(); return; }
    if (pic.url === shown) { if (layer) layer.classList.add("on"); return; }
    clearTimeout(timer);
    var t = ++ticket;
    timer = setTimeout(function () {
      var pre = new Image();
      pre.onload = function () {
        if (t !== ticket) return;   // the focus moved on meanwhile
        ensure();
        var next = imgs[cur = 1 - cur], prev = imgs[1 - cur];
        next.src = pic.url;
        next.classList.add("on");
        prev.classList.remove("on");
        layer.classList.add("on");
        shown = pic.url;
      };
      pre.onerror = function () { if (t === ticket) hide(); };
      pre.src = pic.url;
    }, 300);
  }

  window.ForkHome = {
    focus: function (card) {
      try { show(pictureOf(card)); } catch (e) { hide(); }
    },
    // for the tests
    _pictureOf: pictureOf
  };
})();
