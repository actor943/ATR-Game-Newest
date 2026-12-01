/* ATR Game 0.5 — 中八本地双人 HUD。
 * Chinese8Ball 规则把 1P/2P 球组、当前击球者写到 globalThis.__atrHotseat；
 * 这里只负责显示，不参与任何规则判定。
 */
(function () {
  'use strict';

  function label(group) {
    if (group === 1) return '全色 1-7';
    if (group === 2) return '花色 9-15';
    return '未定组';
  }

  function netParams() {
    try {
      return new URLSearchParams(location.search);
    } catch (e) {
      return new URLSearchParams();
    }
  }

  function render() {
    var state = globalThis.__atrHotseat;
    var box = document.getElementById('atrHotseatHud');
    if (!state) {
      if (box) box.style.display = 'none';
      setTimeout(render, 300);
      return;
    }
    if (!box) {
      box = document.createElement('div');
      box.id = 'atrHotseatHud';
      document.body.appendChild(box);
    }
    box.style.display = 'block';
    var params = netParams();
    var online = params.has('websocketserver');
    var g = state.groups || [0, 0];
    var active = state.active || 1;
    var s = state.scores || [0, 0];
    if (online) {
      // 房间联机：1P/2P 由房间席位固定，比分读上游 ScoreEvent 同步后的 HUD。
      active = params.has('first') ? 1 : 2;
      var hud = globalThis.container && globalThis.container.hudScores;
      if (hud) s = [hud.p1 || 0, hud.p2 || 0];
      var sess = globalThis.__atrSession;
      if (sess) {
        var p1 = sess.p1type || 0;
        var flip = p1 === 1 ? 2 : p1 === 2 ? 1 : 0;
        g = sess.playerIndex === 0 ? [p1, flip] : [flip, p1];
      }
    }
    box.textContent =
      '1P ' + label(g[0]) + ' (' + (s[0] || 0) + ')' +
      '   |   2P ' + label(g[1]) + ' (' + (s[1] || 0) + ')' +
      '   |   ' + (online ? '本机' : '当前') + ' ' + active + 'P';
    setTimeout(render, 200);
  }

  document.addEventListener('DOMContentLoaded', render);
  setTimeout(render, 200);
})();
