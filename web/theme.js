/* 尽早应用已保存的外观设置，避免首屏闪一下再变色 */
(function () {
  try {
    var t = localStorage.getItem('addesk.theme.v1');
    if (t === 'light' || t === 'dark') document.documentElement.setAttribute('data-theme', t);
  } catch (e) {}
})();
