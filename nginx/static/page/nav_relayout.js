// Navigation placement in the Home Screen app: the bottom bar after an iPad
// rotates, and the sidebar on an iPhone Duo.
//
// Opened from the Home Screen, an iPad can keep the bottom bar laid out for
// the old orientation after it is turned: too wide, so the last button is
// off the screen, or part way up the page. Briefly taking the bar out of
// fixed positioning and putting it back makes the browser place it afresh.
// The browser only settles some time after the rotation, so this runs a few
// times. In Safari and on other browsers it does nothing.
(function () {
  if (!window.navigator.standalone) {
    return;
  }

  function relayout() {
    var nav = document.querySelector(".bottom-nav");
    if (nav) {
      nav.style.position = "absolute";
      void nav.offsetHeight;
      window.requestAnimationFrame(function () {
        nav.style.position = "";
      });
    }
    window.scrollTo(window.scrollX, window.scrollY);
  }

  function afterRotation() {
    [100, 400, 800].forEach(function (ms) {
      window.setTimeout(relayout, ms);
    });
  }

  window.addEventListener("orientationchange", afterRotation);
  window.addEventListener("resize", afterRotation);

  // While an iPhone Duo's status bar is at the right edge (folded, or unfolded
  // and turned sideways), that side alone has a safe area. The browser updates
  // it some time after a rotation or a fold, so its size is watched.
  var insets = document.createElement("div");
  insets.style.cssText = "position:fixed;visibility:hidden;" +
    "width:env(safe-area-inset-right);height:env(safe-area-inset-left)";
  document.body.appendChild(insets);
  new ResizeObserver(function () {
    document.documentElement.classList.toggle(
      "side-nav", insets.offsetWidth > 0 && insets.offsetHeight === 0);
  }).observe(insets);
})();
